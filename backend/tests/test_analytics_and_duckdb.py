import uuid
from datetime import date
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.storage import get_storage_backend
from app.modules.ingestion.pipeline import run_ingestion_job


def _email(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


@pytest.mark.asyncio
async def test_analytics_endpoints_duckdb_parquet_and_csv_injection_safety(
    client: AsyncClient, tmp_path: Path
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _email("analytics"),
            "password": "AnalyticsPass#2026",
            "full_name": "Analytics Owner",
            "organization_name": "Analytics Corp",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    org_id = uuid.UUID(reg.json()["active_organization_id"])
    user_id = uuid.UUID(reg.json()["user"]["id"])

    # Empty state check before import
    empty_sum = await client.get(
        "/api/v1/analytics/summary",
        headers={"Authorization": f"Bearer {token}", "X-Organization-Id": str(org_id)},
    )
    assert empty_sum.status_code == 200
    assert empty_sum.json()["has_any_data"] is False

    # Ingest a FOCUS CSV containing both AWS and Azure records plus a formula-injection payload
    focus_csv = (
        b"BilledCost,EffectiveCost,BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        b"ChargePeriodStart,ChargePeriodEnd,ProviderName,BillingAccountId,SubAccountId,"
        b"ServiceCategory,ServiceName,ChargeCategory,ResourceId,RegionId,Tags,x_CustomNotes\n"
        b"25.000000,18.500000,USD,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,"
        b"2026-01-10T00:00:00Z,2026-01-11T00:00:00Z,AWS,aws-01,acct-1,Compute,=AmazonEC2,"
        b'Usage,i-safe,us-east-1,"{\\"env\\":\\"prod\\"}",reserved\n'
        b"15.000000,12.000000,USD,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,"
        b"2026-01-11T00:00:00Z,2026-01-12T00:00:00Z,Azure,az-01,sub-1,Databases,"
        b'Azure SQL Database,Usage,/subs/1/sql1,eastus,"{\\"env\\":\\"stage\\"}",sql-tier\n'
    )

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    csv_path = tmp_path / "multi-focus.csv"
    csv_path.write_bytes(focus_csv)
    key = storage.build_staging_key(org_id, uuid.uuid4(), "multi-focus.csv")
    storage.upload_from_path(csv_path, key)

    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    job_id = uuid.uuid4()

    try:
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

        async with session_factory() as session:
            job = await run_ingestion_job(
                session,
                organization_id=org_id,
                job_id=job_id,
                staging_key=key,
                original_filename="multi-focus.csv",
                provider_hint="auto",
                storage=storage,
                uploaded_by=user_id,
            )
        assert job.status == "completed"

        headers = {"Authorization": f"Bearer {token}", "X-Organization-Id": str(org_id)}

        # Summary query
        summary = (await client.get("/api/v1/analytics/summary", headers=headers)).json()
        assert summary["has_any_data"] is True
        assert summary["total_billed_cost"] == "40.000000"
        assert summary["total_effective_cost"] == "30.500000"
        assert summary["billed_vs_effective_delta"] == "9.500000"
        assert set(summary["active_providers"]) == {"aws", "azure"}

        # Timeseries query
        ts = (await client.get("/api/v1/analytics/timeseries", headers=headers)).json()
        assert len(ts["points"]) == 2

        # Breakdown query
        bd = (
            await client.get("/api/v1/analytics/breakdown?dimension=provider_key", headers=headers)
        ).json()
        assert len(bd["items"]) == 2

        # Records provenance & preserved extensions
        recs = (await client.get("/api/v1/analytics/records", headers=headers)).json()
        assert recs["total"] == 2
        assert recs["items"][0]["provider_extensions"]["x_CustomNotes"] in {"reserved", "sql-tier"}

        # DuckDB Parquet summary endpoint
        pq = (await client.get("/api/v1/analytics/parquet-summary", headers=headers)).json()
        assert pq["engine"] == "duckdb"
        assert pq["files_scanned"] == 1
        assert pq["total_rows"] == 2
        assert pq["total_effective_cost"] == "30.500000"
        assert pq["total_billed_cost"] == "40.000000"

        # CSV export must neutralize leading `=` formula trigger
        export_resp = await client.get("/api/v1/analytics/export.csv", headers=headers)
        assert export_resp.status_code == 200
        assert "'=AmazonEC2" in export_resp.text
        assert "\n=AmazonEC2" not in export_resp.text
    finally:
        await engine.dispose()
