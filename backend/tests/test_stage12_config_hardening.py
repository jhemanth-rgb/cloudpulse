"""Stage 12 configuration hardening, secret redaction, and v1 health alias tests."""

from __future__ import annotations

import base64
import os

import pytest
from httpx import AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import _sanitize_value


def _valid_staging_kwargs() -> dict[str, object]:
    return {
        "environment": "staging",
        "database_url": (
            "postgresql+asyncpg://cloudpulse_app:StrongAppPass987"
            "@ep-calm-sun-pooler.us-east-1.aws.neon.tech/neondb?sslmode=require"
        ),
        "migration_database_url": (
            "postgresql+asyncpg://neondb_owner:StrongOwnerPass987"
            "@ep-calm-sun.us-east-1.aws.neon.tech/neondb?sslmode=require"
        ),
        "redis_url": "rediss://default:StrongRedisPass@example.upstash.io:6379",
        "jwt_secret_key": "staging-only-high-entropy-secret-key-min-32-chars",
        "master_kek_b64": base64.b64encode(os.urandom(32)).decode("ascii"),
        "storage_backend": "vercel_blob",
        "blob_read_write_token": "vercel_blob_rw_TestStore01_SecretTokenValue",
        "blob_access": "private",
        "cors_origins": ["https://cloudpulse-staging.vercel.app"],
    }


def test_staging_and_production_reject_plaintext_redis_owner_db_and_insecure_cors() -> None:
    valid = Settings(**_valid_staging_kwargs())  # type: ignore[arg-type]
    assert valid.environment == "staging"

    bad_overrides: list[dict[str, object]] = [
        {"redis_url": "redis://default:StrongRedisPass@example.upstash.io:6379"},
        {"redis_url": "rediss://default:StrongRedisPass@localhost:6379"},
        {"redis_url": "rediss://default:StrongRedisPass@redis:6379"},
        {"redis_url": "rediss://example.upstash.io:6379"},
        {"redis_url": "rediss://default:REPLACE_ME@example.upstash.io:6379"},
        {
            "database_url": (
                "postgresql+asyncpg://neondb_owner:StrongPass@ep-calm-pooler.aws.neon.tech/neondb"
            )
        },
        {
            "database_url": (
                "postgresql+asyncpg://cloudpulse_owner:StrongPass@db.example.com:5432/cloudpulse"
            )
        },
        {"database_url": "postgresql+asyncpg://app:StrongPass@postgres:5432/cloudpulse"},
        {"cors_origins": ["http://cloudpulse-staging.vercel.app"]},
        {"cors_origins": []},
        {"jwt_secret_key": "REPLACE_WITH_REAL_JWT_SECRET_32_CHARS_MIN"},
    ]

    for override in bad_overrides:
        kw = _valid_staging_kwargs()
        kw.update(override)
        with pytest.raises(ValidationError):
            Settings(**kw)  # type: ignore[arg-type]


def test_logging_redacts_dsn_urls_and_embedded_credentials() -> None:
    payload = {
        "database_url": "postgresql+asyncpg://cloudpulse_app:SuperSecret@host/neondb",
        "redis_url": "rediss://default:RedisSecret@example.upstash.io:6379",
        "detail": "Connection error on rediss://default:InlineSecret@example.upstash.io:6379",
        "pg_err": "failed postgresql+asyncpg://neondb_owner:OwnerPw@ep-x.aws.neon.tech/neondb",
    }
    clean = _sanitize_value(payload)
    assert clean["database_url"] == "[REDACTED]"
    assert clean["redis_url"] == "[REDACTED]"
    assert "InlineSecret" not in clean["detail"]
    assert "OwnerPw" not in clean["pg_err"]
    assert "[REDACTED]" in clean["detail"]
    assert "[REDACTED]" in clean["pg_err"]


@pytest.mark.asyncio
async def test_api_v1_health_and_ready_aliases(client: AsyncClient) -> None:
    r_health = await client.get("/api/v1/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_ready = await client.get("/api/v1/health/ready")
    assert r_ready.status_code == 200
    assert r_ready.json()["status"] == "ready"
    assert r_ready.json()["checks"] == {
        "postgres": "ok",
        "redis": "ok",
        "storage": "ok",
    }
