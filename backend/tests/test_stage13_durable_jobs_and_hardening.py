from __future__ import annotations

import uuid
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionFactory, set_tenant_context
from app.core.storage import get_storage_backend
from app.modules.ingestion import dispatcher as dispatcher_mod
from app.modules.ingestion import queue_contract as queue_contract_mod
from app.modules.ingestion import repository as ingestion_repository
from app.modules.ingestion import service as ingestion_service
from app.modules.ingestion.dispatcher import DbDurableIngestionDispatcher, get_ingestion_dispatcher
from app.modules.ingestion.models import BillingImportJob
from app.modules.ingestion.pipeline import run_ingestion_job


def _sample_focus_csv(org_name: str, *, billed: str = "42.50") -> bytes:
    header = (
        "BillingPeriodStart,BillingPeriodEnd,ChargePeriodStart,ChargePeriodEnd,"
        "ProviderName,BillingAccountId,BillingAccountName,SubAccountId,SubAccountName,"
        "ServiceCategory,ServiceName,ChargeCategory,ChargeDescription,SkuId,"
        "ConsumedQuantity,ConsumedUnit,RegionId,RegionName,ResourceId,ResourceName,"
        "ResourceType,BillingCurrency,BilledCost,EffectiveCost,ListCost,ContractedCost,Tags\n"
    )
    row = (
        f"2026-12-01T00:00:00Z,2027-01-01T00:00:00Z,2026-12-10T00:00:00Z,2026-12-11T00:00:00Z,"
        f"AWS,111122223333,{org_name} Main,acct-1,prod-acct,Compute,AmazonEC2,Usage,"
        f"OnDemand m6i.large,SKU-M6I,24,Hours,us-east-1,US East,i-0abc12345,web-01,ec2,"
        f'USD,{billed},{billed},{billed},{billed},"{{}}"\n'
    )
    return (header + row).encode("utf-8")


def test_db_durable_config_disables_idle_redis_ping(monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Settings(job_runner_mode="db_durable")
    assert cfg.effective_redis_health_check_interval == 0
    monkeypatch.setattr(dispatcher_mod, "get_settings", lambda: cfg)
    assert isinstance(get_ingestion_dispatcher(), DbDurableIngestionDispatcher)


@pytest.mark.asyncio
async def test_atomic_claim_prevents_duplicate_concurrent_execution(client: AsyncClient) -> None:
    suf = uuid.uuid4().hex[:8]
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s13-claim-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Claim Tester",
            "organization_name": f"S13 Claim {suf}",
        },
    )
    assert reg.status_code == 201
    org_id = uuid.UUID(reg.json()["active_organization_id"])
    job_id = uuid.uuid4()

    async with AsyncSessionFactory() as s1:
        await set_tenant_context(s1, org_id)
        job = BillingImportJob(
            id=job_id,
            organization_id=org_id,
            provider_key="aws",
            billing_period_start=date.fromisoformat("2026-12-01"),
            billing_period_end=date.fromisoformat("2027-01-01"),
            period_status="open",
            status="queued",
        )
        s1.add(job)
        await s1.commit()

    async with AsyncSessionFactory() as s_a, AsyncSessionFactory() as s_b:
        await set_tenant_context(s_a, org_id)
        await set_tenant_context(s_b, org_id)
        claim_1 = await ingestion_repository.claim_import_job_for_execution(
            s_a, organization_id=org_id, job_id=job_id
        )
        claim_2 = await ingestion_repository.claim_import_job_for_execution(
            s_b, organization_id=org_id, job_id=job_id
        )
        assert claim_1 is not None and claim_1.status == "validating"
        assert claim_2 is None


@pytest.mark.asyncio
async def test_db_durable_complete_upload_and_duplicate_skip_and_retry_flow(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s13-a-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Org A Owner",
            "organization_name": f"S13 OrgA {suf}",
        },
    )
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s13-b-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Org B Owner",
            "organization_name": f"S13 OrgB {suf}",
        },
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    tok_a = reg_a.json()["access_token"]
    tok_b = reg_b.json()["access_token"]
    org_a = reg_a.json()["active_organization_id"]
    org_b = reg_b.json()["active_organization_id"]
    hdr_a = {"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a}

    durable_cfg = get_settings().model_copy(
        update={"job_runner_mode": "db_durable", "vercel_queue_max_attempts": 2}
    )
    monkeypatch.setattr(ingestion_service, "get_settings", lambda: durable_cfg)
    monkeypatch.setattr(dispatcher_mod, "get_settings", lambda: durable_cfg)
    monkeypatch.setattr(queue_contract_mod, "get_settings", lambda: durable_cfg)

    storage = get_storage_backend()

    # 1. Stage a valid synthetic FOCUS CSV and complete upload under db_durable
    upload_1 = uuid.uuid4()
    key_1 = storage.build_staging_key(uuid.UUID(org_a), upload_1, "focus.csv")
    tmp_1 = tmp_path / f"s13-{upload_1}.csv"
    tmp_1.write_bytes(_sample_focus_csv(f"S13 OrgA {suf}"))
    storage.upload_from_path(tmp_1, key_1, content_type="text/csv")

    complete_1 = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers=hdr_a,
        json={
            "upload_id": str(upload_1),
            "storage_key": key_1,
            "original_filename": "focus.csv",
            "provider_hint": "focus",
            "period_status": "open",
        },
    )
    assert complete_1.status_code == 202
    job_1 = complete_1.json()
    assert job_1["status"] == "completed"
    assert job_1["rows_inserted"] == 1
    assert job_1["original_filename"] == "focus.csv"

    # Retrying an already-completed job must fail cleanly with 409 Conflict
    retry_completed = await client.post(
        f"/api/v1/ingestion/jobs/{job_1['id']}/retry",
        headers=hdr_a,
    )
    assert retry_completed.status_code == 409

    # Cross-tenant RLS hides Org A's job from Org B (404), and header spoofing returns 403
    retry_cross_rls = await client.post(
        f"/api/v1/ingestion/jobs/{job_1['id']}/retry",
        headers={"Authorization": f"Bearer {tok_b}", "X-Organization-Id": org_b},
    )
    assert retry_cross_rls.status_code == 404

    retry_cross_spoof = await client.post(
        f"/api/v1/ingestion/jobs/{job_1['id']}/retry",
        headers={"Authorization": f"Bearer {tok_b}", "X-Organization-Id": org_a},
    )
    assert retry_cross_spoof.status_code == 403

    # 2. Re-uploading identical CSV triggers SHA-256 duplicate_skipped
    upload_2 = uuid.uuid4()
    key_2 = storage.build_staging_key(uuid.UUID(org_a), upload_2, "focus-dup.csv")
    tmp_2 = tmp_path / f"s13-{upload_2}.csv"
    tmp_2.write_bytes(_sample_focus_csv(f"S13 OrgA {suf}"))
    storage.upload_from_path(tmp_2, key_2, content_type="text/csv")

    complete_2 = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers=hdr_a,
        json={
            "upload_id": str(upload_2),
            "storage_key": key_2,
            "original_filename": "focus-dup.csv",
            "provider_hint": "focus",
            "period_status": "open",
        },
    )
    assert complete_2.status_code == 202
    assert complete_2.json()["status"] == "duplicate_skipped"

    # 3. Permanent validation error cleans up malformed staging blob & blocks retry
    upload_3 = uuid.uuid4()
    key_3 = storage.build_staging_key(uuid.UUID(org_a), upload_3, "bad.csv")
    tmp_3 = tmp_path / f"s13-{upload_3}.csv"
    tmp_3.write_bytes(b"not_a_billing_header\nonly_bad_row\n")
    storage.upload_from_path(tmp_3, key_3, content_type="text/csv")

    complete_3 = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers=hdr_a,
        json={
            "upload_id": str(upload_3),
            "storage_key": key_3,
            "original_filename": "bad.csv",
            "provider_hint": "auto",
            "period_status": "open",
        },
    )
    assert complete_3.status_code == 202
    job_3 = complete_3.json()
    assert job_3["status"] == "failed"
    assert job_3["data_completeness_flags"]["dispatch"]["retryable"] is False

    retry_perm_fail = await client.post(
        f"/api/v1/ingestion/jobs/{job_3['id']}/retry",
        headers=hdr_a,
    )
    assert retry_perm_fail.status_code == 400

    # 4. Failed retryable job recovery via POST /api/v1/ingestion/jobs/{id}/retry
    upload_4 = uuid.uuid4()
    key_4 = storage.build_staging_key(uuid.UUID(org_a), upload_4, "recover.csv")
    tmp_4 = tmp_path / f"s13-{upload_4}.csv"
    tmp_4.write_bytes(_sample_focus_csv(f"S13 OrgA {suf}", billed="99.00"))
    storage.upload_from_path(tmp_4, key_4, content_type="text/csv")

    async def _always_boom(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("transient_storage_glitch")

    monkeypatch.setattr(queue_contract_mod, "run_ingestion_job", _always_boom)
    complete_4 = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers=hdr_a,
        json={
            "upload_id": str(upload_4),
            "storage_key": key_4,
            "original_filename": "recover.csv",
            "provider_hint": "focus",
            "period_status": "open",
        },
    )
    assert complete_4.status_code == 202
    job_4 = complete_4.json()
    assert job_4["status"] == "failed"
    assert job_4["data_completeness_flags"]["dispatch"]["dead_letter"] is True
    assert job_4["data_completeness_flags"]["dispatch"]["attempt_count"] == 2

    # Restore real pipeline and manually retry the failed job via API
    monkeypatch.setattr(queue_contract_mod, "run_ingestion_job", run_ingestion_job)
    retried_4 = await client.post(
        f"/api/v1/ingestion/jobs/{job_4['id']}/retry",
        headers=hdr_a,
    )
    assert retried_4.status_code == 202
    assert retried_4.json()["status"] == "completed"
    assert retried_4.json()["rows_inserted"] == 1

    # Demo readonly guard blocks retry 403
    demo_sess = await client.post("/api/v1/demo/session", json={"profile_key": "startup-aws"})
    if demo_sess.status_code == 200:
        d_tok = demo_sess.json()["access_token"]
        d_org = demo_sess.json()["active_organization_id"]
        d_retry = await client.post(
            f"/api/v1/ingestion/jobs/{job_4['id']}/retry",
            headers={"Authorization": f"Bearer {d_tok}", "X-Organization-Id": d_org},
        )
        assert d_retry.status_code == 403
