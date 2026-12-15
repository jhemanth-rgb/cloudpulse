#!/usr/bin/env python3
"""Reproducible multi-size billing ingestion & analytical query benchmark.

Run inside the backend container:
    docker compose exec -T -e ENVIRONMENT=test backend python - < scripts/benchmark_ingestion.py
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
import json
from pathlib import Path
import resource
import sys
import tempfile
import time
import tracemalloc
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.storage import get_storage_backend
from app.modules.analytics import duckdb_service, repository as analytics_repo
from app.modules.ingestion import repository as ingestion_repo
from app.modules.ingestion.pipeline import run_ingestion_job


def _get_peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux reports KiB; macOS reports bytes.
    if sys.platform == "darwin":
        return round(usage / (1024 * 1024), 2)
    return round(usage / 1024, 2)


def _generate_focus_csv(dest: Path, row_count: int) -> Decimal:
    services = [
        ("aws", "Compute", "AmazonEC2", "us-east-1", "1.250000", "0.950000"),
        ("aws", "Storage", "AmazonS3", "us-east-1", "0.420000", "0.420000"),
        ("azure", "Compute", "Virtual Machines", "eastus", "1.800000", "1.350000"),
        ("gcp", "Analytics", "BigQuery", "us-central1", "2.100000", "1.850000"),
    ]
    expected_effective = Decimal("0")
    lines = [
        "BilledCost,EffectiveCost,BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        "ChargePeriodStart,ChargePeriodEnd,ProviderName,BillingAccountId,SubAccountId,"
        "ServiceCategory,ServiceName,ChargeCategory,ResourceId,RegionId,Tags"
    ]
    for i in range(row_count):
        prov, cat, svc, reg, billed, eff = services[i % len(services)]
        day = (i % 28) + 1
        eff_dec = Decimal(eff)
        expected_effective += eff_dec
        lines.append(
            f"{billed},{eff},USD,2026-04-01T00:00:00Z,2026-05-01T00:00:00Z,"
            f"2026-04-{day:02d}T00:00:00Z,2026-04-{day:02d}T01:00:00Z,{prov.upper()},"
            f"acct-{prov}-01,sub-{i % 10},{cat},{svc},Usage,res-{i},{reg},"
            f"\"{{\\\"env\\\":\\\"prod\\\",\\\"idx\\\":\\\"{i % 25}\\\"}}\""
        )
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return expected_effective


async def run_benchmark(sizes: list[int]) -> dict[str, object]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    owner_engine = create_async_engine(settings.migration_database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    storage = get_storage_backend()
    storage.ensure_bucket_exists()

    results: list[dict[str, object]] = []

    try:
        for row_count in sizes:
            org_id = uuid.uuid4()
            slug = f"bench-{org_id.hex[:8]}"
            async with owner_engine.begin() as conn:
                await conn.execute(
                    text(
                        """
                        INSERT INTO organizations (id, name, slug, reporting_currency, scale_tier)
                        VALUES (:id, :name, :slug, 'USD', 'enterprise')
                        """
                    ),
                    {"id": org_id, "name": f"Benchmark {row_count}", "slug": slug},
                )

            with tempfile.TemporaryDirectory(prefix="cp_bench_") as tmpdir:
                csv_path = Path(tmpdir) / f"bench_{row_count}.csv"
                expected_effective = _generate_focus_csv(csv_path, row_count)
                file_size_bytes = csv_path.stat().st_size

                staging_key = storage.build_staging_key(
                    org_id, uuid.uuid4(), f"bench_{row_count}.csv"
                )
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
                            "bp_start": date(2026, 4, 1),
                            "bp_end": date(2026, 5, 1),
                        },
                    )
                    await session.commit()

                db_insert_elapsed_ms = 0.0
                orig_copy = ingestion_repo.copy_canonical_records_batch

                async def _timed_copy(sess: AsyncSession, recs: list[tuple[object, ...]]) -> None:
                    nonlocal db_insert_elapsed_ms
                    dt0 = time.perf_counter()
                    await orig_copy(sess, recs)
                    db_insert_elapsed_ms += (time.perf_counter() - dt0) * 1000.0

                ingestion_repo.copy_canonical_records_batch = _timed_copy  # type: ignore[assignment]
                tracemalloc.start()
                t0 = time.perf_counter()
                try:
                    async with session_factory() as session:
                        job = await run_ingestion_job(
                            session,
                            organization_id=org_id,
                            job_id=job_id,
                            staging_key=staging_key,
                            original_filename=f"bench_{row_count}.csv",
                            provider_hint="auto",
                            storage=storage,
                        )
                finally:
                    ingestion_repo.copy_canonical_records_batch = orig_copy
                ingest_total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                db_insert_ms = round(db_insert_elapsed_ms, 2)
                _, peak_heap_bytes = tracemalloc.get_traced_memory()
                tracemalloc.stop()

                # Time PostgreSQL rollup query
                t_pg = time.perf_counter()
                async with session_factory() as session:
                    async with session.begin():
                        await set_tenant_context(session, org_id)
                        summary = await analytics_repo.fetch_summary_totals(
                            session,
                            organization_id=org_id,
                            start_date=None,
                            end_date=None,
                            provider_key=None,
                        )
                        parquet_uris = await analytics_repo.list_active_parquet_uris(session, org_id)
                pg_query_ms = round((time.perf_counter() - t_pg) * 1000.0, 2)

                # Time DuckDB Parquet analytical query
                pq_res = duckdb_service.query_parquet_summary(
                    organization_id=org_id,
                    parquet_keys=parquet_uris,
                    storage=storage,
                )

                recon_diff = abs(summary["total_effective"] - expected_effective)
                results.append(
                    {
                        "input_rows": row_count,
                        "csv_size_bytes": file_size_bytes,
                        "status": job.status,
                        "rows_inserted": job.rows_inserted,
                        "end_to_end_ingest_ms": ingest_total_ms,
                        "db_insert_ms": db_insert_ms,
                        "processing_overhead_ms": round(max(ingest_total_ms - db_insert_ms, 0.0), 2),
                        "throughput_rows_per_sec": round(
                            row_count / max(ingest_total_ms / 1000.0, 0.001), 1
                        ),
                        "peak_tracemalloc_mb": round(peak_heap_bytes / (1024 * 1024), 2),
                        "process_peak_rss_mb": _get_peak_rss_mb(),
                        "postgres_summary_query_ms": pg_query_ms,
                        "duckdb_parquet_query_ms": pq_res.query_duration_ms,
                        "expected_effective_cost": str(expected_effective),
                        "actual_effective_cost": str(summary["total_effective"]),
                        "duckdb_effective_cost": str(pq_res.total_effective_cost),
                        "reconciliation_diff": str(recon_diff),
                    }
                )

            # Cleanup benchmark tenant cleanly
            async with owner_engine.begin() as conn:
                await conn.execute(
                    text("DELETE FROM organizations WHERE id = :id"), {"id": org_id}
                )

        return {
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "benchmarks": results,
        }
    finally:
        await engine.dispose()
        await owner_engine.dispose()


if __name__ == "__main__":
    output = asyncio.run(run_benchmark([1_000, 10_000, 50_000]))
    print(json.dumps(output, indent=2))
