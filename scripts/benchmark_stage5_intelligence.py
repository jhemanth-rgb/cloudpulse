#!/usr/bin/env python3
"""Reproducible Stage 5 Intelligence Engine benchmark on 50,000 billing records.

Run inside the backend container:
    docker compose exec -T -e ENVIRONMENT=test backend python - < scripts/benchmark_stage5_intelligence.py
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import resource
import sys
import tempfile
import time
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.storage import get_storage_backend
from app.modules.analytics import repository as analytics_repo
from app.modules.ingestion.pipeline import run_ingestion_job
from app.modules.intelligence import repository as intel_repo
from app.modules.intelligence.anomalies import detect_cost_anomalies
from app.modules.intelligence.pvm import compute_pvm_analysis
from app.modules.intelligence.waste import evaluate_waste_rules


def _get_peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(usage / (1024 * 1024), 2)
    return round(usage / 1024, 2)


def _generate_50k_focus_csv(dest: Path) -> None:
    services = [
        ("aws", "Compute", "AmazonEC2", "us-east-1", "BoxUsage:m5.large", "2.400000", "2.000000", "24"),
        ("aws", "Storage", "AmazonEBS", "us-east-1", "EBS:VolumeUsage.gp2", "0.350000", "0.350000", "10"),
        ("azure", "Compute", "Virtual Machines", "eastus", "D4s_v3", "3.100000", "2.400000", "24"),
        ("gcp", "Analytics", "BigQuery", "us-central1", "BQ-Analysis", "1.950000", "1.750000", "100"),
    ]
    start_d = date(2026, 1, 1)
    lines = [
        "BilledCost,EffectiveCost,BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        "ChargePeriodStart,ChargePeriodEnd,ProviderName,BillingAccountId,SubAccountId,"
        "ServiceCategory,ServiceName,ChargeCategory,SkuId,ConsumedQuantity,ConsumedUnit,"
        "ResourceId,RegionId,Tags"
    ]
    # 50,000 rows distributed across 28 days (~1,785 rows/day), with anomaly spike on day 25
    for i in range(50_000):
        day_offset = i % 28
        d = start_d + timedelta(days=day_offset)
        next_d = d + timedelta(days=1)
        prov, cat, svc, reg, sku, billed, eff, qty = services[i % len(services)]
        if day_offset == 25 and (i % 4 == 1):
            billed = "12.000000"
            eff = "10.000000"
            qty = "96"
        res_idx = i % 250
        tag_val = "dev" if res_idx % 5 == 0 else "prod"
        lines.append(
            f"{billed},{eff},USD,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,"
            f"{d.isoformat()}T00:00:00Z,{next_d.isoformat()}T00:00:00Z,{prov.upper()},"
            f"acct-{prov}-01,sub-{res_idx % 12},{cat},{svc},Usage,{sku},{qty},Units,"
            f"res-{prov}-{res_idx},{reg},\"{{\\\"env\\\":\\\"{tag_val}\\\"}}\""
        )
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")


async def run_benchmark() -> dict[str, object]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    owner_engine = create_async_engine(settings.migration_database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    storage = get_storage_backend()
    storage.ensure_bucket_exists()

    org_id = uuid.uuid4()
    slug = f"bench-s5-{org_id.hex[:8]}"

    try:
        async with owner_engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    INSERT INTO organizations (id, name, slug, reporting_currency, scale_tier)
                    VALUES (:id, :name, :slug, 'USD', 'enterprise')
                    """
                ),
                {"id": org_id, "name": "Benchmark Stage5 50K", "slug": slug},
            )

        with tempfile.TemporaryDirectory(prefix="cp_bench_s5_") as tmpdir:
            csv_path = Path(tmpdir) / "bench_50k_s5.csv"
            _generate_50k_focus_csv(csv_path)
            staging_key = storage.build_staging_key(org_id, uuid.uuid4(), "bench_50k_s5.csv")
            storage.upload_from_path(csv_path, staging_key, content_type="text/csv")

            job_id = uuid.uuid4()
            async with session_factory() as session:
                await set_tenant_context(session, org_id)
                await session.execute(
                    text(
                        """
                        INSERT INTO billing_import_jobs (
                            id, organization_id, provider_key, billing_period_start,
                            billing_period_end, period_status, snapshot_version, status
                        ) VALUES (:jid, :org_id, 'multi_cloud', :bp_start, :bp_end, 'open', 1, 'queued')
                        """
                    ),
                    {
                        "jid": job_id,
                        "org_id": org_id,
                        "bp_start": date(2026, 1, 1),
                        "bp_end": date(2026, 2, 1),
                    },
                )
                await session.commit()

            t_ing0 = time.perf_counter()
            async with session_factory() as session:
                job = await run_ingestion_job(
                    session,
                    organization_id=org_id,
                    job_id=job_id,
                    staging_key=staging_key,
                    original_filename="bench_50k_s5.csv",
                    provider_hint="auto",
                    storage=storage,
                )
            ingest_ms = round((time.perf_counter() - t_ing0) * 1000.0, 2)

            async with session_factory() as session:
                async with session.begin():
                    await set_tenant_context(session, org_id)

                    # 1. PVM Benchmark (14d baseline vs 14d comparison over 50k records)
                    t_pvm0 = time.perf_counter()
                    base_rows = await intel_repo.fetch_pvm_window_rows(
                        session,
                        organization_id=org_id,
                        start_date=date(2026, 1, 1),
                        end_date=date(2026, 1, 14),
                        cost_metric="effective",
                    )
                    comp_rows = await intel_repo.fetch_pvm_window_rows(
                        session,
                        organization_id=org_id,
                        start_date=date(2026, 1, 15),
                        end_date=date(2026, 1, 28),
                        cost_metric="effective",
                    )
                    pvm_res = compute_pvm_analysis(
                        baseline_rows=base_rows,
                        comparison_rows=comp_rows,
                        baseline_start=date(2026, 1, 1),
                        baseline_end=date(2026, 1, 14),
                        comparison_start=date(2026, 1, 15),
                        comparison_end=date(2026, 1, 28),
                    )
                    pvm_ms = round((time.perf_counter() - t_pvm0) * 1000.0, 2)

                    # 2. Resource Cost Attribution Benchmark (direct scan of 50k canonical rows)
                    t_attr0 = time.perf_counter()
                    _, res_groups, _, _ = await analytics_repo.fetch_breakdown(
                        session,
                        organization_id=org_id,
                        dimension="resource_id",
                        start_date=None,
                        end_date=None,
                        provider_key=None,
                        limit=50,
                        offset=0,
                    )
                    attr_resource_ms = round((time.perf_counter() - t_attr0) * 1000.0, 2)

                    # 3. Seasonal MAD Anomaly Detection Benchmark
                    t_anom0 = time.perf_counter()
                    series = await intel_repo.fetch_daily_cost_series(
                        session, organization_id=org_id, cost_metric="effective"
                    )
                    anom_res = detect_cost_anomalies(points=series)
                    anom_ms = round((time.perf_counter() - t_anom0) * 1000.0, 2)

                    # 4. Waste Intelligence Evaluation Benchmark
                    t_waste0 = time.perf_counter()
                    profiles, floor_s, compute_keys = await intel_repo.build_waste_inputs(
                        session, organization_id=org_id, max_date=date(2026, 1, 28)
                    )
                    findings = evaluate_waste_rules(
                        resource_profiles=profiles,
                        daily_ondemand_compute_series=floor_s,
                        compute_service_keys_by_account_region=compute_keys,
                        window_start=date(2026, 1, 1),
                        window_end=date(2026, 1, 28),
                    )
                    waste_ms = round((time.perf_counter() - t_waste0) * 1000.0, 2)

        return {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "dataset_rows": job.rows_inserted,
            "ingest_50k_ms": ingest_ms,
            "pvm_explain_query_and_calc_ms": pvm_ms,
            "pvm_reconciliation_diff": str(pvm_res.components.reconciliation_diff),
            "resource_attribution_50k_ms": attr_resource_ms,
            "resource_attribution_groups": res_groups,
            "anomaly_detection_ms": anom_ms,
            "anomaly_mode": anom_res.detection_mode,
            "anomalies_flagged": len(anom_res.anomalies),
            "waste_evaluation_ms": waste_ms,
            "waste_profiles_analyzed": len(profiles),
            "waste_findings_generated": len(findings),
            "process_peak_rss_mb": _get_peak_rss_mb(),
        }
    finally:
        async with owner_engine.begin() as conn:
            await conn.execute(text("DELETE FROM organizations WHERE id = :id"), {"id": org_id})
        await engine.dispose()
        await owner_engine.dispose()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_benchmark()), indent=2))
