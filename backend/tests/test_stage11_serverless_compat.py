from __future__ import annotations

import asyncio
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.pool import NullPool

from app.core import redis as redis_mod
from app.core.config import Settings, get_settings
from app.core.database import (
    AsyncSessionFactory,
    build_async_engine,
    set_tenant_context,
)
from app.core.redis import close_redis_client, get_redis_client
from app.core.storage import get_storage_backend
from app.modules.ingestion.models import BillingImportJob
from app.modules.ingestion.pipeline import run_ingestion_job


def test_serverless_config_cron_secret_and_redis_health_interval(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_vq = Settings(job_runner_mode="vercel_queue")
    assert cfg_vq.effective_redis_health_check_interval == 0

    cfg_arq = Settings(job_runner_mode="arq")
    assert cfg_arq.effective_redis_health_check_interval == 30

    with pytest.raises(ValidationError):
        Settings(internal_cron_secret="short")
    with pytest.raises(ValidationError):
        Settings(internal_cron_secret="REPLACE_WITH_REAL_CRON_SECRET_123456")
    with pytest.raises(ValidationError):
        Settings(cron_secret="short")
    with pytest.raises(ValidationError):
        Settings(cron_secret="REPLACE_WITH_REAL_CRON_SECRET_123456")

    valid_cron = Settings(cron_secret="vercel-cron-secret-stage11-minimum-32-chars")
    assert valid_cron.accepted_cron_secrets == ("vercel-cron-secret-stage11-minimum-32-chars",)

    # Separate asyncio event loops must each get healthy Redis & NullPool DB clients
    vq_loop_cfg = get_settings().model_copy(
        update={"job_runner_mode": "vercel_queue", "db_use_null_pool": True}
    )
    monkeypatch.setattr(redis_mod, "get_settings", lambda: vq_loop_cfg)
    null_engine = build_async_engine(vq_loop_cfg)
    assert isinstance(null_engine.sync_engine.pool, NullPool)

    async def _probe_loop() -> tuple[bool, int]:
        client = get_redis_client()
        pong = await client.ping()
        await close_redis_client()
        async with null_engine.connect() as conn:
            val = int((await conn.execute(text("SELECT 1"))).scalar_one())
        return bool(pong), val

    r1 = asyncio.run(_probe_loop())
    r2 = asyncio.run(_probe_loop())
    assert r1 == (True, 1) and r2 == (True, 1)


@pytest.mark.asyncio
async def test_client_upload_authorization_tenant_isolation_and_demo_block(
    client: AsyncClient,
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s11-a-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Org A Owner",
            "organization_name": f"S11 OrgA {suf}",
        },
    )
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s11-b-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Org B Owner",
            "organization_name": f"S11 OrgB {suf}",
        },
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    tok_a = reg_a.json()["access_token"]
    org_a = reg_a.json()["active_organization_id"]
    org_b = reg_b.json()["active_organization_id"]

    # Unauthenticated authorize-client rejected 401
    unauth = await client.post(
        "/api/v1/ingestion/uploads/authorize-client",
        json={"filename": "cur.csv", "content_type": "text/csv", "file_size_bytes": 128},
    )
    assert unauth.status_code == 401

    # Cross-tenant X-Organization-Id rejected 403
    cross = await client.post(
        "/api/v1/ingestion/uploads/authorize-client",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_b},
        json={"filename": "cur.csv", "content_type": "text/csv", "file_size_bytes": 128},
    )
    assert cross.status_code == 403

    # Bad extension rejected 400
    bad_ext = await client.post(
        "/api/v1/ingestion/uploads/authorize-client",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a},
        json={"filename": "payload.exe", "content_type": "text/csv", "file_size_bytes": 128},
    )
    assert bad_ext.status_code == 400

    # Valid tenant-scoped authorization returns deterministic prefix for org_a only
    ok = await client.post(
        "/api/v1/ingestion/uploads/authorize-client",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": org_a},
        json={"filename": "../billing.csv", "content_type": "text/csv", "file_size_bytes": 512},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["organization_id"] == org_a
    assert body["storage_key"].startswith(f"orgs/{org_a}/staging/{body['upload_id']}/")
    assert body["content_type"] == "text/csv"

    # Demo visitor blocked from client upload authorization (403)
    demo_sess = await client.post("/api/v1/demo/session", json={"workspace_key": "startup-aws"})
    assert demo_sess.status_code == 200
    demo_tok = demo_sess.json()["access_token"]
    demo_org = demo_sess.json()["active_organization_id"]
    demo_deny = await client.post(
        "/api/v1/ingestion/uploads/authorize-client",
        headers={"Authorization": f"Bearer {demo_tok}", "X-Organization-Id": demo_org},
        json={"filename": "cur.csv", "content_type": "text/csv", "file_size_bytes": 128},
    )
    assert demo_deny.status_code == 403


@pytest.mark.asyncio
async def test_pipeline_uses_scan_not_keys_and_stale_reconciliation_rls(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s11-rec-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Reconcile Tester",
            "organization_name": f"ReconcileOrg {suf}",
        },
    )
    assert reg.status_code == 201
    org_id = uuid.UUID(reg.json()["active_organization_id"])
    user_id = uuid.UUID(reg.json()["user"]["id"])

    # 1. Verify pipeline cache invalidation uses SCAN (never blocking KEYS)
    import app.modules.ingestion.pipeline as pipeline_mod

    scan_calls: list[str] = []
    deleted_keys: list[str] = []

    class _ScanOnlyRedis:
        async def keys(self, *_args: Any) -> list[str]:
            raise AssertionError("Blocking KEYS command must not be called")

        async def scan_iter(self, match: str, count: int = 100) -> Any:
            scan_calls.append(match)
            yield f"cp:v1:org:{org_id}:summary"

        async def delete(self, *keys: str) -> int:
            deleted_keys.extend(keys)
            return len(keys)

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    uid = uuid.uuid4()
    skey = storage.build_staging_key(org_id, uid, "scan_test.csv")
    csv_bytes = (
        b"BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        b"ChargePeriodStart,ChargePeriodEnd,ProviderName,ServiceName,"
        b"BillingAccountId,SubAccountId,BilledCost,EffectiveCost\n"
        b"USD,2026-02-01T00:00:00Z,2026-03-01T00:00:00Z,"
        b"2026-02-10T00:00:00Z,2026-02-11T00:00:00Z,AWS,AmazonEC2,"
        b"111122223333,444455556666,15.000000,12.000000\n"
    )
    with tempfile.NamedTemporaryFile(mode="wb", suffix=".csv") as tmp:
        tmp.write(csv_bytes)
        tmp.flush()
        storage.upload_from_path(Path(tmp.name), skey, content_type="text/csv")

    monkeypatch.setattr(pipeline_mod, "get_redis_client", lambda: _ScanOnlyRedis())
    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_id)
        done_job = BillingImportJob(
            organization_id=org_id,
            provider_key="focus",
            billing_period_start=datetime(2026, 2, 1, tzinfo=UTC).date(),
            billing_period_end=datetime(2026, 3, 1, tzinfo=UTC).date(),
            period_status="open",
            status="queued",
        )
        s.add(done_job)
        await s.commit()

        await run_ingestion_job(
            s,
            organization_id=org_id,
            job_id=done_job.id,
            staging_key=skey,
            original_filename="scan_test.csv",
            provider_hint="focus",
            uploaded_by=user_id,
        )
    assert scan_calls == [f"cp:v1:org:{org_id}:*"]
    assert deleted_keys == [f"cp:v1:org:{org_id}:summary"]

    # 2. Verify /api/v1/internal/ingestion/reconcile-stale auth & RLS updates
    # Unconfigured secret fails closed 503
    no_secret = await client.post("/api/v1/internal/ingestion/reconcile-stale")
    assert no_secret.status_code == 503

    import app.modules.ingestion.router as router_mod

    cron_secret = "cron-secret-stage11-minimum-32-chars-value"
    cron_cfg = get_settings().model_copy(
        update={"internal_cron_secret": cron_secret, "stale_ingestion_job_minutes": 15}
    )
    monkeypatch.setattr(router_mod, "get_settings", lambda: cron_cfg)

    wrong_secret = await client.post(
        "/api/v1/internal/ingestion/reconcile-stale",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert wrong_secret.status_code == 403

    # Seed one stale queued job (> 2 hours old) and one fresh queued job (< 1 min old)
    stale_time = datetime.now(UTC) - timedelta(hours=2)
    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_id)
        stale_job = BillingImportJob(
            organization_id=org_id,
            provider_key="aws",
            billing_period_start=datetime(2026, 2, 1, tzinfo=UTC).date(),
            billing_period_end=datetime(2026, 3, 1, tzinfo=UTC).date(),
            status="queued",
            created_at=stale_time,
        )
        fresh_job = BillingImportJob(
            organization_id=org_id,
            provider_key="aws",
            billing_period_start=datetime(2026, 2, 1, tzinfo=UTC).date(),
            billing_period_end=datetime(2026, 3, 1, tzinfo=UTC).date(),
            status="queued",
        )
        s.add_all([stale_job, fresh_job])
        await s.commit()
        stale_id = stale_job.id
        fresh_id = fresh_job.id

    rec_resp = await client.post(
        "/api/v1/internal/ingestion/reconcile-stale",
        headers={"Authorization": f"Bearer {cron_secret}"},
    )
    assert rec_resp.status_code == 200
    rec_data = rec_resp.json()
    assert str(stale_id) in rec_data["job_ids"]
    assert str(fresh_id) not in rec_data["job_ids"]

    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_id)
        refreshed_stale = await s.get(BillingImportJob, stale_id)
        refreshed_fresh = await s.get(BillingImportJob, fresh_id)
        assert refreshed_stale is not None and refreshed_stale.status == "failed"
        assert refreshed_fresh is not None and refreshed_fresh.status == "queued"


@pytest.mark.asyncio
async def test_vercel_cron_get_bearer_auth_and_security_boundaries(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s11-cron-get-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Cron GET Tester",
            "organization_name": f"CronGetOrg {suf}",
        },
    )
    assert reg.status_code == 201
    user_token = reg.json()["access_token"]
    org_id = uuid.UUID(reg.json()["active_organization_id"])

    demo_sess = await client.post("/api/v1/demo/session", json={"workspace_key": "startup-aws"})
    assert demo_sess.status_code == 200
    demo_token = demo_sess.json()["access_token"]

    # Unconfigured GET fails closed 503
    no_secret_get = await client.get("/api/v1/internal/ingestion/reconcile-stale")
    assert no_secret_get.status_code == 503
    assert no_secret_get.json()["error"]["code"] == "INTERNAL_CRON_UNCONFIGURED"

    import app.modules.ingestion.router as router_mod

    vercel_cron_secret = "vercel-native-cron-secret-stage11-2-minimum-32-chars"
    cron_cfg = get_settings().model_copy(
        update={
            "cron_secret": vercel_cron_secret,
            "internal_cron_secret": None,
            "stale_ingestion_job_minutes": 15,
        }
    )
    monkeypatch.setattr(router_mod, "get_settings", lambda: cron_cfg)

    # Missing, wrong, ordinary user JWT, and demo JWT all get 403 on GET
    for hdrs in (
        {},
        {"Authorization": "Bearer wrong-cron-secret-value"},
        {"Authorization": f"Bearer {user_token}"},
        {"Authorization": f"Bearer {demo_token}"},
    ):
        denied = await client.get("/api/v1/internal/ingestion/reconcile-stale", headers=hdrs)
        assert denied.status_code == 403
        assert vercel_cron_secret not in denied.text

    stale_time = datetime.now(UTC) - timedelta(hours=3)
    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_id)
        stale_job = BillingImportJob(
            organization_id=org_id,
            provider_key="aws",
            billing_period_start=datetime(2026, 2, 1, tzinfo=UTC).date(),
            billing_period_end=datetime(2026, 3, 1, tzinfo=UTC).date(),
            status="validating",
            created_at=stale_time,
        )
        fresh_job = BillingImportJob(
            organization_id=org_id,
            provider_key="aws",
            billing_period_start=datetime(2026, 2, 1, tzinfo=UTC).date(),
            billing_period_end=datetime(2026, 3, 1, tzinfo=UTC).date(),
            status="validating",
        )
        s.add_all([stale_job, fresh_job])
        await s.commit()
        stale_id = stale_job.id
        fresh_id = fresh_job.id

    ok = await client.get(
        "/api/v1/internal/ingestion/reconcile-stale",
        headers={"Authorization": f"Bearer {vercel_cron_secret}"},
    )
    assert ok.status_code == 200
    payload = ok.json()
    assert str(stale_id) in payload["job_ids"]
    assert str(fresh_id) not in payload["job_ids"]

    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, org_id)
        refreshed_stale = await s.get(BillingImportJob, stale_id)
        refreshed_fresh = await s.get(BillingImportJob, fresh_id)
        assert refreshed_stale is not None and refreshed_stale.status == "failed"
        assert refreshed_fresh is not None and refreshed_fresh.status == "validating"


def test_vercel_blob_real_sdk_timeout_cancellation_and_no_env_mutation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import httpx2

    import app.core.storage as storage_mod
    from app.core.storage import StorageTimeoutError, VercelBlobStorageBackend

    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    monkeypatch.delenv("VERCEL_BLOB_READ_WRITE_TOKEN", raising=False)
    monkeypatch.delenv("BLOB_STORE_ID", raising=False)

    secret_token = "vercel_blob_rw_TestStore01_TimeoutAuditSecret999"
    base = get_settings()
    vb_cfg = base.model_copy(
        update={
            "storage_backend": "vercel_blob",
            "blob_read_write_token": secret_token,
            "blob_store_id": "TestStore01",
            "blob_access": "private",
            "blob_timeout_seconds": 0.25,
            "blob_max_retries": 1,
        }
    )
    monkeypatch.setattr(storage_mod, "get_settings", lambda: vb_cfg)
    monkeypatch.setattr(storage_mod.time, "sleep", lambda _s: None)

    vb = VercelBlobStorageBackend()
    # Initializing backend must NOT mutate process-wide environment variables
    import os

    assert "BLOB_READ_WRITE_TOKEN" not in os.environ
    assert "BLOB_STORE_ID" not in os.environ

    # Verify underlying httpx2 client inherits exact configured timeout
    real_client = vb._build_httpx_client()
    assert real_client.timeout == httpx2.Timeout(0.25)
    real_client.close()

    org_id = uuid.uuid4()
    test_key = vb.build_staging_key(org_id, uuid.uuid4(), "timeout.csv")

    # 1. Exercise real vercel-blob SDK + Transport timeout across all 5 SDK operations
    sdk_calls: list[tuple[str, str, httpx2.Timeout]] = []

    def _timeout_handler(request: httpx2.Request) -> httpx2.Response:
        sdk_calls.append((request.method, str(request.url), httpx2.Timeout(vb._timeout_seconds)))
        raise httpx2.ReadTimeout("simulated upstream read timeout", request=request)

    def _mock_httpx_client(*, timeout_seconds: float | None = None) -> httpx2.Client:
        effective = vb._timeout_seconds if timeout_seconds is None else timeout_seconds
        return httpx2.Client(
            timeout=httpx2.Timeout(effective),
            transport=httpx2.MockTransport(_timeout_handler),
            follow_redirects=False,
        )

    monkeypatch.setattr(vb, "_build_httpx_client", _mock_httpx_client)

    with pytest.raises(StorageTimeoutError) as head_err:
        vb.head_object(test_key)
    assert "timed out" in str(head_err.value)
    assert secret_token not in str(head_err.value)
    assert any(method == "GET" for method, _url, _to in sdk_calls)

    with pytest.raises(StorageTimeoutError):
        vb.download_to_path(test_key, tmp_path / "dl.csv")
    assert not (tmp_path / "dl.csv").exists()
    assert not list(tmp_path.glob(".vblob_*.part"))

    sdk_calls.clear()
    src_csv = tmp_path / "up.csv"
    src_csv.write_bytes(b"a,b\n1,2\n")
    with pytest.raises(StorageTimeoutError):
        vb.upload_from_path(src_csv, test_key, content_type="text/csv")
    assert any(method == "PUT" for method, _url, _to in sdk_calls)
    assert any(method == "POST" and url.endswith("/delete") for method, url, _to in sdk_calls)

    sdk_calls.clear()
    dest_key = vb.build_raw_key(org_id, uuid.uuid4(), "copy.csv")
    with pytest.raises(StorageTimeoutError):
        vb.copy_object(test_key, dest_key)
    assert any(method == "PUT" and "fromUrl=" in url for method, url, _to in sdk_calls)

    sdk_calls.clear()
    with pytest.raises(StorageTimeoutError):
        vb.delete_object(test_key)
    assert any(method == "POST" and url.endswith("/delete") for method, url, _to in sdk_calls)

    # Still zero os.environ mutation after full SDK session usage
    assert "BLOB_READ_WRITE_TOKEN" not in os.environ
    assert "BLOB_STORE_ID" not in os.environ

    # 2. Chunk-level stream stall timeout & cancellation clean temp files without corruption
    monkeypatch.undo()
    monkeypatch.setattr(storage_mod, "get_settings", lambda: vb_cfg)
    monkeypatch.setattr(storage_mod.time, "sleep", lambda _s: None)
    vb_stream = VercelBlobStorageBackend()

    clock = {"now": 100.0}
    monkeypatch.setattr(storage_mod.time, "monotonic", lambda: clock["now"])

    class _SlowChunkStream:
        def __enter__(self) -> _SlowChunkStream:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def __iter__(self) -> Any:
            yield b"header\n"
            clock["now"] += 1.0  # exceeds 0.25s deadline before second chunk
            yield b"partial_corrupt_row\n"

    monkeypatch.setattr(
        storage_mod.blob_sync,
        "stream_blob",
        lambda _k, *, access: _SlowChunkStream(),
    )
    corrupt_target = tmp_path / "never_partial.csv"
    with pytest.raises(StorageTimeoutError):
        vb_stream.download_to_path(test_key, corrupt_target)
    assert not corrupt_target.exists()
    assert not list(tmp_path.glob(".vblob_*.part"))

    # 3. Cancelled upload aborts cleanly and deletes staging key without leaving partial data
    deleted_on_cancel: list[str] = []

    def _cancelled_put(*_args: Any, **_kwargs: Any) -> Any:
        raise asyncio.CancelledError("simulated request cancellation")

    monkeypatch.setattr(storage_mod.blob_sync, "put_blob", _cancelled_put)
    monkeypatch.setattr(
        storage_mod.blob_sync,
        "delete_blob",
        lambda target, **_kw: deleted_on_cancel.append(str(target)),
    )
    with pytest.raises(asyncio.CancelledError):
        vb_stream.upload_from_path(src_csv, test_key, content_type="text/csv")
    assert deleted_on_cancel == [test_key]
