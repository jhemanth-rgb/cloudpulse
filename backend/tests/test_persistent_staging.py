from __future__ import annotations

import asyncio
import base64
import os
import sys
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool
from vercel.blob.errors import (
    BlobCredentialsError,
    BlobNotFoundError,
    BlobServiceRateLimited,
    BlobStoreSuspendedError,
)
from vercel.blob.models import CopyResult, DownloadMetadata, HeadResult, PutResult

from app.core import storage as storage_mod
from app.core.config import Settings, get_settings
from app.core.database import (
    AsyncSessionFactory,
    build_async_engine,
    is_neon_pooled_url,
    prepare_asyncpg_connection,
    set_tenant_context,
    worker_db_session,
)
from app.core.storage import (
    LocalFilesystemStorageBackend,
    ObjectNotFoundError,
    S3StorageBackend,
    StorageOperationNotSupportedError,
    StorageProviderError,
    VercelBlobStorageBackend,
    get_storage_backend,
    validate_org_key,
)
from app.modules.analytics import duckdb_service


def _prod_base_kwargs() -> dict[str, object]:
    return {
        "environment": "staging",
        "database_url": (
            "postgresql+asyncpg://cloudpulse_app:StrongAppPass987"
            "@ep-calm-sun-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
        ),
        "migration_database_url": (
            "postgresql+asyncpg://neondb_owner:StrongOwnerPass987"
            "@ep-calm-sun.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
        ),
        "redis_url": "rediss://default:StrongRedisPass@redis.example.com:6379/0",
        "jwt_secret_key": "staging-only-high-entropy-secret-key-min-32-chars",
        "master_kek_b64": base64.b64encode(os.urandom(32)).decode("ascii"),
        "storage_backend": "vercel_blob",
        "blob_read_write_token": "vercel_blob_rw_TestStore01_SecretTokenValue",
        "blob_access": "private",
        "cors_origins": ["https://cloudpulse-staging.vercel.app"],
    }


def test_neon_connection_normalization_and_migration_url_safety() -> None:
    pooled = (
        "postgresql+asyncpg://app:pw@ep-calm-sun-pooler.us-east-2.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )
    direct = (
        "postgresql+asyncpg://owner:pw@ep-calm-sun.us-east-2.aws.neon.tech/neondb"
        "?sslmode=require&channel_binding=require"
    )

    assert is_neon_pooled_url(pooled) is True
    assert is_neon_pooled_url(direct) is False

    clean_pooled, pooled_args = prepare_asyncpg_connection(pooled)
    assert "sslmode" not in clean_pooled
    assert "channel_binding" not in clean_pooled
    assert pooled_args == {"ssl": "require", "statement_cache_size": 0}

    clean_direct, direct_args = prepare_asyncpg_connection(direct)
    assert "sslmode" not in clean_direct
    assert "channel_binding" not in clean_direct
    assert direct_args == {"ssl": "require"}

    cfg = Settings(**_prod_base_kwargs())  # type: ignore[arg-type]
    null_cfg = cfg.model_copy(update={"db_use_null_pool": True})
    null_engine = build_async_engine(null_cfg)
    assert isinstance(null_engine.sync_engine.pool, NullPool)

    pool_cfg = cfg.model_copy(update={"db_use_null_pool": False, "db_pool_size": 3})
    queue_engine = build_async_engine(pool_cfg)
    assert not isinstance(queue_engine.sync_engine.pool, NullPool)

    # Pooled migration_database_url must be rejected cleanly in staging/production
    bad_mig = _prod_base_kwargs()
    bad_mig["migration_database_url"] = pooled
    with pytest.raises(ValidationError):
        Settings(**bad_mig)  # type: ignore[arg-type]

    # Placeholder Blob tokens must be rejected
    bad_blob = _prod_base_kwargs()
    bad_blob["blob_read_write_token"] = "vercel_blob_rw_REPLACE_ME"
    with pytest.raises(ValidationError):
        Settings(**bad_blob)  # type: ignore[arg-type]


def test_storage_backend_selection_and_key_isolation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    base = get_settings()
    assert isinstance(get_storage_backend(), S3StorageBackend)

    local_cfg = base.model_copy(
        update={"storage_backend": "local", "local_storage_dir": str(tmp_path)}
    )
    monkeypatch.setattr(storage_mod, "get_settings", lambda: local_cfg)
    assert isinstance(get_storage_backend(), LocalFilesystemStorageBackend)

    vb_cfg = base.model_copy(
        update={
            "storage_backend": "vercel_blob",
            "blob_read_write_token": "vercel_blob_rw_TestStore01_SecretToken",
            "blob_access": "private",
        }
    )
    monkeypatch.setattr(storage_mod, "get_settings", lambda: vb_cfg)
    vb = get_storage_backend()
    assert isinstance(vb, VercelBlobStorageBackend)

    org_a = uuid.uuid4()
    org_b = uuid.uuid4()
    good_key = vb.build_canonical_parquet_key(org_a, "aws", "2026-02", uuid.uuid4())
    assert validate_org_key(good_key, expected_organization_id=org_a) == good_key

    for bad in (
        f"orgs/{org_a}/staging/../secret.csv",
        f"orgs/{org_a}/staging/file\x00.csv",
        f"orgs\\{org_a}\\staging\\file.csv",
        "public/cur.csv",
        "orgs/not-a-uuid/staging/file.csv",
    ):
        with pytest.raises(ValueError):
            validate_org_key(bad)

    with pytest.raises(ValueError):
        validate_org_key(good_key, expected_organization_id=org_b)


def test_vercel_blob_operations_streaming_errors_retries_and_duckdb(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    secret_token = "vercel_blob_rw_TestStore01_SensitiveToken999"
    base = get_settings()
    vb_cfg = base.model_copy(
        update={
            "storage_backend": "vercel_blob",
            "blob_read_write_token": secret_token,
            "blob_access": "private",
            "blob_max_retries": 2,
        }
    )
    monkeypatch.setattr(storage_mod, "get_settings", lambda: vb_cfg)

    store: dict[str, tuple[bytes, str]] = {}
    calls: dict[str, list[str]] = {"access": []}

    class _FakeDownloadStream:
        def __init__(self, data: bytes, url: str) -> None:
            self._chunks = [data[i : i + 5] for i in range(0, len(data), 5)] or [b""]
            self.metadata = DownloadMetadata(url=url, status_code=200, size=len(data))

        def __enter__(self) -> _FakeDownloadStream:
            return self

        def __exit__(self, *_args: object) -> None:
            return None

        def __iter__(self) -> Any:
            return iter(self._chunks)

    def _fake_put(
        pathname: str,
        body: Any,
        *,
        access: str,
        content_length: int | None = None,
        content_type: str | None = None,
        **_kwargs: Any,
    ) -> PutResult:
        assert access == "private"
        calls["access"].append(access)
        data = body.read() if hasattr(body, "read") else bytes(body)
        if content_length is not None:
            assert len(data) == content_length
        store[pathname] = (data, content_type or "application/octet-stream")
        url = f"https://teststore01.private.blob.vercel-storage.com/{pathname}"
        return PutResult(
            url=url,
            download_url=f"{url}?download=1",
            pathname=pathname,
            content_type=content_type or "application/octet-stream",
            content_disposition="inline",
            etag='"etag-1"',
        )

    def _fake_head(url_or_pathname: str) -> HeadResult:
        if url_or_pathname not in store:
            raise BlobNotFoundError("not found")
        data, ctype = store[url_or_pathname]
        url = f"https://teststore01.private.blob.vercel-storage.com/{url_or_pathname}"
        return HeadResult(
            url=url,
            download_url=f"{url}?download=1",
            pathname=url_or_pathname,
            size=len(data),
            etag='"etag-1"',
            uploaded_at=datetime.now(UTC),
            content_type=ctype,
            content_disposition="inline",
            cache_control="private",
        )

    def _fake_stream(url_or_pathname: str, *, access: str) -> _FakeDownloadStream:
        assert access == "private"
        calls["access"].append(access)
        if url_or_pathname not in store:
            raise BlobNotFoundError("missing")
        data, _ = store[url_or_pathname]
        return _FakeDownloadStream(
            data, f"https://teststore01.private.blob.vercel-storage.com/{url_or_pathname}"
        )

    def _fake_copy(source: str, pathname: str, *, access: str, **_kwargs: Any) -> CopyResult:
        assert access == "private"
        if source not in store:
            raise BlobNotFoundError("source missing")
        data, ctype = store[source]
        store[pathname] = (data, ctype)
        url = f"https://teststore01.private.blob.vercel-storage.com/{pathname}"
        return CopyResult(
            url=url,
            download_url=f"{url}?download=1",
            pathname=pathname,
            content_type=ctype,
            content_disposition="inline",
            etag='"etag-2"',
        )

    def _fake_delete(target: str | Any, **_kwargs: Any) -> None:
        if isinstance(target, str):
            store.pop(target, None)

    monkeypatch.setattr(storage_mod.blob_sync, "put_blob", _fake_put)
    monkeypatch.setattr(storage_mod.blob_sync, "head_blob", _fake_head)
    monkeypatch.setattr(storage_mod.blob_sync, "stream_blob", _fake_stream)
    monkeypatch.setattr(storage_mod.blob_sync, "copy_blob", _fake_copy)
    monkeypatch.setattr(storage_mod.blob_sync, "delete_blob", _fake_delete)

    vb = VercelBlobStorageBackend()
    org_a = uuid.uuid4()
    org_b = uuid.uuid4()

    # Presign operations must refuse cleanly without exposing secret tokens
    staging_key = vb.build_staging_key(org_a, uuid.uuid4(), "cur.csv")
    with pytest.raises(StorageOperationNotSupportedError):
        vb.generate_presigned_put_url(staging_key, content_type="text/csv")
    with pytest.raises(StorageOperationNotSupportedError):
        vb.generate_presigned_get_url(staging_key)

    # Check readiness succeeds cleanly via HEAD sentinel (without leaking missing object error)
    assert vb.check_ready() is True

    # Parquet upload -> copy -> head -> DuckDB download/query -> delete
    pq_src = tmp_path / "sample.parquet"
    pl.DataFrame(
        {
            "provider_key": ["aws"],
            "service_name": ["AmazonEC2"],
            "billed_cost_normalized": ["25.000000"],
            "effective_cost_normalized": ["20.500000"],
        }
    ).write_parquet(pq_src)

    pq_key = vb.build_canonical_parquet_key(org_a, "aws", "2026-02", uuid.uuid4())
    uri = vb.upload_from_path(pq_src, pq_key, content_type="application/octet-stream")
    assert uri == f"vercel-blob://{pq_key}"
    assert vb.head_object(pq_key) == pq_src.stat().st_size

    copied_key = vb.build_raw_key(org_a, uuid.uuid4(), "copy.parquet")
    copied_uri = vb.copy_object(pq_key, copied_key)
    assert copied_uri == f"vercel-blob://{copied_key}"

    summary = duckdb_service.query_parquet_summary(
        organization_id=org_a,
        parquet_keys=[uri],
        storage=vb,
    )
    assert summary.files_scanned == 1
    assert summary.total_rows == 1
    assert summary.total_billed_cost == Decimal("25.000000")
    assert summary.total_effective_cost == Decimal("20.500000")

    # Cross-tenant Parquet read must be denied before touching storage
    with pytest.raises(ValueError):
        duckdb_service.query_parquet_summary(
            organization_id=org_b,
            parquet_keys=[uri],
            storage=vb,
        )

    # Missing object mapping & idempotent delete
    missing = vb.build_staging_key(org_a, uuid.uuid4(), "missing.csv")
    with pytest.raises(ObjectNotFoundError):
        vb.head_object(missing)
    with pytest.raises(ObjectNotFoundError):
        vb.download_to_path(missing, tmp_path / "never.csv")
    vb.delete_object(missing)

    vb.delete_object(pq_key)
    with pytest.raises(ObjectNotFoundError):
        vb.head_object(pq_key)

    # Retry resilience recovers from transient rate limiting without exponential delay bloat
    monkeypatch.setattr(storage_mod.time, "sleep", lambda _s: None)
    attempts = {"count": 0}

    def _flaky_head(pathname: str) -> HeadResult:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise BlobServiceRateLimited(seconds=1)
        return _fake_head(pathname)

    monkeypatch.setattr(storage_mod.blob_sync, "head_blob", _flaky_head)
    assert vb.head_object(copied_key) == pq_src.stat().st_size
    assert attempts["count"] == 2

    # Permanent auth failure maps to StorageProviderError cleanly & readiness reports error
    def _auth_fail(_pathname: str) -> HeadResult:
        raise BlobCredentialsError(f"bad token {secret_token}")

    monkeypatch.setattr(storage_mod.blob_sync, "head_blob", _auth_fail)
    with pytest.raises(StorageProviderError) as err:
        vb.head_object(copied_key)
    assert secret_token not in str(err.value)

    def _suspended(_pathname: str) -> HeadResult:
        raise BlobStoreSuspendedError("store paused")

    monkeypatch.setattr(storage_mod.blob_sync, "head_blob", _suspended)
    with pytest.raises(StorageProviderError):
        vb.check_ready()
    assert all(acc == "private" for acc in calls["access"])


@pytest.mark.asyncio
async def test_presign_route_returns_501_for_vercel_blob_and_preserves_s3(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"vb-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "VB Tester",
            "organization_name": f"VB Org {suf}",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    # Default S3 still returns 200 presigned URL
    ok_resp = await client.post(
        "/api/v1/ingestion/uploads/presign",
        headers={"Authorization": f"Bearer {token}"},
        json={"filename": "cur.csv", "content_type": "text/csv", "file_size_bytes": 128},
    )
    assert ok_resp.status_code == 200

    # Vercel Blob cleanly rejects browser direct presign with HTTP 501 and no token leakage
    vb_cfg = get_settings().model_copy(
        update={
            "storage_backend": "vercel_blob",
            "blob_read_write_token": "vercel_blob_rw_TestStore01_SecretToken",
            "blob_access": "private",
        }
    )
    monkeypatch.setattr(storage_mod, "get_settings", lambda: vb_cfg)
    assert isinstance(get_storage_backend(), VercelBlobStorageBackend)

    unsupported = await client.post(
        "/api/v1/ingestion/uploads/presign",
        headers={"Authorization": f"Bearer {token}"},
        json={"filename": "cur.csv", "content_type": "text/csv", "file_size_bytes": 128},
    )
    assert unsupported.status_code == 501
    assert unsupported.json()["error"]["code"] == "PRESIGNED_URL_UNSUPPORTED"
    assert "vercel_blob_rw_" not in unsupported.text


@pytest.mark.asyncio
async def test_pooled_transaction_scoped_rls_and_alembic_direct_url(
    client: AsyncClient,
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"pool-a-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Pool A",
            "organization_name": f"Pool OrgA {suf}",
        },
    )
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"pool-b-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Pool B",
            "organization_name": f"Pool OrgB {suf}",
        },
    )
    assert reg_a.status_code == 201 and reg_b.status_code == 201
    org_a = uuid.UUID(reg_a.json()["active_organization_id"])
    org_b = uuid.UUID(reg_b.json()["active_organization_id"])

    # Simulate pooled connection reuse: NullPool + statement_cache_size=0 across 2 txns
    settings = get_settings()
    pooled_engine = create_async_engine(
        settings.database_url,
        poolclass=NullPool,
        connect_args={"statement_cache_size": 0},
    )
    try:
        async with pooled_engine.connect() as conn:
            async with conn.begin():
                await conn.execute(
                    text("SELECT set_config('app.current_tenant_id', :oid, true)"),
                    {"oid": str(org_a)},
                )
                count_a = (
                    await conn.execute(text("SELECT COUNT(*) FROM organizations"))
                ).scalar_one()
                assert count_a == 1

            # Subsequent transaction on same physical connection must NOT retain Org A context
            async with conn.begin():
                count_none = (
                    await conn.execute(text("SELECT COUNT(*) FROM organizations"))
                ).scalar_one()
                assert count_none == 0

                await conn.execute(
                    text("SELECT set_config('app.current_tenant_id', :oid, true)"),
                    {"oid": str(org_b)},
                )
                rows_b = (await conn.execute(text("SELECT id FROM organizations"))).scalars().all()
                assert rows_b == [org_b]
    finally:
        await pooled_engine.dispose()

    # worker_db_session cleans up context on commit and rollback
    async with worker_db_session() as s:
        assert isinstance(s, AsyncSession)
        await set_tenant_context(s, org_a)
        assert (await s.execute(text("SELECT COUNT(*) FROM organizations"))).scalar_one() == 1
    async with AsyncSessionFactory() as fresh:
        assert (await fresh.execute(text("SELECT COUNT(*) FROM organizations"))).scalar_one() == 0

    # Alembic must strictly use MIGRATION_DATABASE_URL (ignoring bogus pooled DATABASE_URL)
    env = dict(os.environ)
    env["DATABASE_URL"] = "postgresql+asyncpg://invalid:invalid@unreachable-pooler.neon.tech/db"
    env["MIGRATION_DATABASE_URL"] = settings.migration_database_url
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "alembic",
        "current",
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    assert proc.returncode == 0, stderr.decode()
    assert b"(head)" in stdout
