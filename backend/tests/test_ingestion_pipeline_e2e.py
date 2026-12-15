import asyncio
import gzip
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.storage import StorageBackend, get_storage_backend
from app.modules.ingestion.models import BillingImportJob
from app.modules.ingestion.pipeline import run_ingestion_job


def _email(tag: str) -> str:
    return f"{tag}-{uuid.uuid4().hex[:8]}@example.com"


async def _register_org(client: AsyncClient, tag: str) -> tuple[str, uuid.UUID, uuid.UUID]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _email(tag),
            "password": "Stage4Test#Password2026",
            "full_name": f"{tag} Owner",
            "organization_name": f"{tag} Org",
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    return (
        data["access_token"],
        uuid.UUID(data["active_organization_id"]),
        uuid.UUID(data["user"]["id"]),
    )


def _aws_cur_csv_bytes(extra_cost: str = "10.000000", tag_val: str = "alpha") -> bytes:
    header = (
        "identity_line_item_id,bill_billing_period_start_date,bill_billing_period_end_date,"
        "line_item_usage_start_date,line_item_usage_end_date,bill_payer_account_id,"
        "line_item_usage_account_id,line_item_product_code,product_servicecode,"
        "line_item_line_item_type,line_item_resource_id,product_region_code,"
        "line_item_currency_code,line_item_unblended_cost,"
        "savings_plan_savings_plan_effective_cost,resource_tags,bill_invoice_id\n"
    )
    rows = [
        f"li-1,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,2026-01-05T00:00:00Z,"
        f"2026-01-05T01:00:00Z,001122334455,001122334455,AmazonEC2,AmazonEC2,"
        f'Usage,i-001,us-east-1,USD,{extra_cost},8.500000,"{{\\"team\\":\\"{tag_val}\\"}}",INV-1',
        "li-2,2026-01-01T00:00:00Z,2026-02-01T00:00:00Z,2026-01-06T00:00:00Z,"
        "2026-01-06T01:00:00Z,001122334455,001122334455,AmazonS3,AmazonS3,"
        'Usage,bucket-cp,us-east-1,USD,5.250000,5.250000,"{\\"team\\":\\"storage\\"}",INV-1',
    ]
    return (header + "\n".join(rows) + "\n").encode("utf-8")


async def _insert_and_run_job(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    org_id: uuid.UUID,
    provider_key: str,
    bp_start: date,
    bp_end: date,
    staging_key: str,
    filename: str,
    provider_hint: str,
    storage: StorageBackend,
    uploaded_by: uuid.UUID | None = None,
) -> BillingImportJob:
    job_id = uuid.uuid4()
    async with session_factory() as session:
        await set_tenant_context(session, org_id)
        await session.execute(
            text(
                """
                INSERT INTO billing_import_jobs (
                    id, organization_id, provider_key, billing_period_start,
                    billing_period_end, period_status, snapshot_version, status
                ) VALUES (:jid, :org_id, :pk, :bp_start, :bp_end, 'open', 1, 'queued')
                """
            ),
            {
                "jid": job_id,
                "org_id": org_id,
                "pk": provider_key,
                "bp_start": bp_start,
                "bp_end": bp_end,
            },
        )
        await session.commit()

    async with session_factory() as session:
        return await run_ingestion_job(
            session,
            organization_id=org_id,
            job_id=job_id,
            staging_key=staging_key,
            original_filename=filename,
            provider_hint=provider_hint,
            storage=storage,
            uploaded_by=uploaded_by,
        )


@pytest.mark.asyncio
async def test_e2e_presign_worker_pipeline_formats_idempotency_partitions_and_rls(
    client: AsyncClient, tmp_path: Path
) -> None:
    token_a, org_a, user_a = await _register_org(client, "ing-a")
    token_b, org_b, _ = await _register_org(client, "ing-b")
    storage = get_storage_backend()
    storage.ensure_bucket_exists()

    # 1. Presign upload for AWS CUR 2.0 CSV
    aws_bytes = _aws_cur_csv_bytes("10.000000", "alpha")
    presign_resp = await client.post(
        "/api/v1/ingestion/uploads/presign",
        headers={"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)},
        json={
            "filename": "aws-jan-2026.csv",
            "file_size_bytes": len(aws_bytes),
            "content_type": "text/csv",
            "provider_hint": "aws",
        },
    )
    assert presign_resp.status_code == 200
    presign_data = presign_resp.json()
    assert f"orgs/{org_a}/staging/{presign_data['upload_id']}/" in presign_data["storage_key"]

    aws_file = tmp_path / "aws-jan-2026.csv"
    aws_file.write_bytes(aws_bytes)
    storage.upload_from_path(aws_file, presign_data["storage_key"], content_type="text/csv")

    complete_resp = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers={"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)},
        json={
            "upload_id": presign_data["upload_id"],
            "storage_key": presign_data["storage_key"],
            "original_filename": "aws-jan-2026.csv",
            "provider_hint": "aws",
            "period_status": "open",
        },
    )
    assert complete_resp.status_code == 202
    job1_id = uuid.UUID(complete_resp.json()["id"])

    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    try:
        job1_data: dict[str, object] = {}
        for _ in range(40):
            poll = await client.get(
                f"/api/v1/ingestion/jobs/{job1_id}",
                headers={"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)},
            )
            assert poll.status_code == 200
            job1_data = poll.json()
            if job1_data["status"] in {"completed", "failed", "duplicate_skipped"}:
                break
            await asyncio.sleep(0.25)

        assert job1_data.get("status") == "completed", f"Worker job failed: {job1_data}"
        assert job1_data["rows_read"] == 2
        assert job1_data["rows_inserted"] == 2
        assert job1_data["total_billed_cost"] == "15.250000"
        assert job1_data["total_effective_cost"] == "13.750000"
        assert job1_data["reconciliation_delta"] == "0.000000"
        assert job1_data["is_active_snapshot"] is True
        assert job1_data["canonical_parquet_uri"] is not None

        # 2. Idempotent duplicate SHA-256 re-import must skip without double counting
        dup_presign = await client.post(
            "/api/v1/ingestion/uploads/presign",
            headers={"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)},
            json={
                "filename": "aws-jan-2026-copy.csv",
                "file_size_bytes": len(aws_bytes),
                "content_type": "text/csv",
                "provider_hint": "aws",
            },
        )
        dup_data = dup_presign.json()
        storage.upload_from_path(aws_file, dup_data["storage_key"], content_type="text/csv")
        dup_job = await _insert_and_run_job(
            session_factory,
            org_id=org_a,
            provider_key="aws",
            bp_start=date(2026, 1, 1),
            bp_end=date(2026, 2, 1),
            staging_key=dup_data["storage_key"],
            filename="aws-jan-2026-copy.csv",
            provider_hint="aws",
            storage=storage,
            uploaded_by=user_a,
        )
        assert dup_job.status == "duplicate_skipped"

        # 3. Open-month replacement with modified .csv.gz supersedes v1
        aws_v2_bytes = _aws_cur_csv_bytes("20.000000", "beta")
        gz_path = tmp_path / "aws-jan-2026-v2.csv.gz"
        with gzip.open(gz_path, "wb") as gz:
            gz.write(aws_v2_bytes)
        v2_key = storage.build_staging_key(org_a, uuid.uuid4(), "aws-jan-2026-v2.csv.gz")
        storage.upload_from_path(gz_path, v2_key, content_type="application/gzip")
        v2_job = await _insert_and_run_job(
            session_factory,
            org_id=org_a,
            provider_key="aws",
            bp_start=date(2026, 1, 1),
            bp_end=date(2026, 2, 1),
            staging_key=v2_key,
            filename="aws-jan-2026-v2.csv.gz",
            provider_hint="aws",
            storage=storage,
            uploaded_by=user_a,
        )
        assert v2_job.status == "completed"
        assert v2_job.snapshot_version == 2
        assert v2_job.total_billed_cost == Decimal("25.250000")

        # 4. Parquet ingestion into 2026-02 partition (GCP format)
        pq_path = tmp_path / "gcp-feb-2026.parquet"
        pl.DataFrame(
            {
                "billing_account_id": ["012345-ABCDEF"],
                "project.id": ["cp-prod"],
                "project.name": ["Prod"],
                "service.description": ["BigQuery"],
                "sku.id": ["SKU-1"],
                "usage_start_time": ["2026-02-10T00:00:00Z"],
                "usage_end_time": ["2026-02-11T00:00:00Z"],
                "invoice.month": ["202602"],
                "currency": ["USD"],
                "cost": ["42.500000"],
                "credits_amount": ["-2.500000"],
                "resource.global_name": [
                    "//bigquery.googleapis.com/projects/cp-prod/datasets/main"
                ],
            }
        ).write_parquet(pq_path)
        gcp_key = storage.build_staging_key(org_a, uuid.uuid4(), "gcp-feb-2026.parquet")
        storage.upload_from_path(pq_path, gcp_key)
        gcp_job = await _insert_and_run_job(
            session_factory,
            org_id=org_a,
            provider_key="gcp",
            bp_start=date(2026, 2, 1),
            bp_end=date(2026, 3, 1),
            staging_key=gcp_key,
            filename="gcp-feb-2026.parquet",
            provider_hint="gcp",
            storage=storage,
            uploaded_by=user_a,
        )
        assert gcp_job.status == "completed"
        assert gcp_job.total_billed_cost == Decimal("42.500000")
        assert gcp_job.total_effective_cost == Decimal("40.000000")

        # Verify PostgreSQL monthly partition routing via tableoid::regclass
        async with session_factory() as session:
            async with session.begin():
                await set_tenant_context(session, org_a)
                parts = (
                    (
                        await session.execute(
                            text(
                                "SELECT DISTINCT tableoid::regclass::text "
                                "FROM canonical_cost_records ORDER BY 1"
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                assert "canonical_cost_records_2026_01" in parts
                assert "canonical_cost_records_2026_02" in parts

                v1_active = (
                    await session.execute(
                        text("SELECT is_active_snapshot FROM billing_import_jobs WHERE id = :id"),
                        {"id": job1_id},
                    )
                ).scalar_one()
                assert v1_active is False

        # 5. Failure recovery: unrecognized CSV marks job failed cleanly
        bad_file = tmp_path / "bad-schema.csv"
        bad_file.write_text("col_a,col_b\n1,2\n", encoding="utf-8")
        bad_key = storage.build_staging_key(org_a, uuid.uuid4(), "bad-schema.csv")
        storage.upload_from_path(bad_file, bad_key)
        bad_job = await _insert_and_run_job(
            session_factory,
            org_id=org_a,
            provider_key="aws",
            bp_start=date(2026, 1, 1),
            bp_end=date(2026, 2, 1),
            staging_key=bad_key,
            filename="bad-schema.csv",
            provider_hint="aws",
            storage=storage,
            uploaded_by=user_a,
        )
        assert bad_job.status == "failed"
        assert bad_job.error_detail is not None
        assert "Unable to detect billing export schema" in bad_job.error_detail

        # 6. RLS isolation across Org B and unset context on all Stage 4 tables
        rls_count_queries = (
            text("SELECT COUNT(*) FROM raw_billing_files"),
            text("SELECT COUNT(*) FROM billing_import_jobs"),
            text("SELECT COUNT(*) FROM canonical_cost_records"),
            text("SELECT COUNT(*) FROM cost_daily_rollups"),
        )
        async with session_factory() as session:
            async with session.begin():
                for q in rls_count_queries:
                    cnt_unset = (await session.execute(q)).scalar_one()
                    assert cnt_unset == 0

                await set_tenant_context(session, org_b)
                for q in rls_count_queries:
                    cnt_org_b = (await session.execute(q)).scalar_one()
                    assert cnt_org_b == 0

        resp_b = await client.get(
            "/api/v1/analytics/summary",
            headers={"Authorization": f"Bearer {token_b}", "X-Organization-Id": str(org_b)},
        )
        assert resp_b.status_code == 200
        assert resp_b.json()["has_any_data"] is False

        # 7. Concurrent imports for the same org/provider/month serialize safely
        c1_bytes = _aws_cur_csv_bytes("30.000000", "c1")
        c2_bytes = _aws_cur_csv_bytes("35.000000", "c2")
        c1_path, c2_path = tmp_path / "c1.csv", tmp_path / "c2.csv"
        c1_path.write_bytes(c1_bytes)
        c2_path.write_bytes(c2_bytes)
        c1_key = storage.build_staging_key(org_b, uuid.uuid4(), "c1.csv")
        c2_key = storage.build_staging_key(org_b, uuid.uuid4(), "c2.csv")
        storage.upload_from_path(c1_path, c1_key)
        storage.upload_from_path(c2_path, c2_key)

        r1_job, r2_job = await asyncio.gather(
            _insert_and_run_job(
                session_factory,
                org_id=org_b,
                provider_key="aws",
                bp_start=date(2026, 3, 1),
                bp_end=date(2026, 4, 1),
                staging_key=c1_key,
                filename="c1.csv",
                provider_hint="aws",
                storage=storage,
            ),
            _insert_and_run_job(
                session_factory,
                org_id=org_b,
                provider_key="aws",
                bp_start=date(2026, 3, 1),
                bp_end=date(2026, 4, 1),
                staging_key=c2_key,
                filename="c2.csv",
                provider_hint="aws",
                storage=storage,
            ),
        )
        assert r1_job.status == "completed"
        assert r2_job.status == "completed"

        async with session_factory() as s:
            async with s.begin():
                await set_tenant_context(s, org_b)
                active_cnt = (
                    await s.execute(
                        text(
                            "SELECT COUNT(*) FROM billing_import_jobs "
                            "WHERE provider_key='aws' AND is_active_snapshot=true"
                        )
                    )
                ).scalar_one()
                assert active_cnt == 1
    finally:
        await engine.dispose()
