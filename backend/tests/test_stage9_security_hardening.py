import base64
import os
import tempfile
import uuid
from pathlib import Path

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.database import AsyncSessionFactory, set_tenant_context
from app.core.logging import _sanitize_value
from app.core.storage import get_storage_backend
from app.modules.forecasting.models import ForecastRun


def _valid_prod_kwargs() -> dict[str, object]:
    return {
        "environment": "production",
        "database_url": (
            "postgresql+asyncpg://cloudpulse_app:ProdStrongAppPass987@db.example.com:5432/cloudpulse"
        ),
        "migration_database_url": (
            "postgresql+asyncpg://cloudpulse_owner:ProdStrongOwnerPass987"
            "@db.example.com:5432/cloudpulse"
        ),
        "redis_url": "rediss://default:StrongRedisPass@redis.example.com:6379/0",
        "jwt_secret_key": "prod-only-high-entropy-secret-key-min-32-chars-verified",
        "master_kek_b64": base64.b64encode(os.urandom(32)).decode("ascii"),
        "storage_backend": "s3",
        "s3_endpoint_url": "https://s3.us-east-1.amazonaws.com",
        "s3_public_endpoint_url": "https://s3.us-east-1.amazonaws.com",
        "s3_access_key": "AKIA_PROD_KEY_EXAMPLE",
        "s3_secret_key": "prod-strong-s3-secret-key-value",
        "cors_origins": ["https://cloudpulse.example.com"],
    }


def test_production_config_rejects_dev_secrets_and_unsafe_urls() -> None:
    valid = Settings(**_valid_prod_kwargs())  # type: ignore[arg-type]
    assert valid.environment == "production"

    bad_cases = [
        {"jwt_secret_key": "local-dev-jwt-secret-change-in-production-32chars-min"},
        {"master_kek_b64": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="},
        {
            "database_url": (
                "postgresql+asyncpg://cloudpulse_app:dev_app_change_me@db.example.com:5432/cloudpulse"
            )
        },
        {"s3_access_key": "minioadmin"},
        {"storage_backend": "local"},
        {"cors_origins": ["*"]},
        {"cors_origins": ["http://localhost:3000"]},
        {"cors_origins": ["http://cloudpulse.example.com"]},
        {"s3_public_endpoint_url": "http://localhost:9000"},
    ]
    for override in bad_cases:
        kw = _valid_prod_kwargs()
        kw.update(override)
        with pytest.raises(ValidationError):
            Settings(**kw)  # type: ignore[arg-type]


def test_log_sanitization_redacts_nested_secrets_and_strips_crlf() -> None:
    dirty = {
        "user": "alice\r\nFAKE_LOG_LINE",
        "nested": {"aws_secret_access_key": "top-secret-key", "api_token": "tok-123"},
        "items": [{"password": "p1"}, {"safe": "ok\nnext"}],
    }
    clean = _sanitize_value(dirty)
    assert clean["user"] == "alice  FAKE_LOG_LINE"
    assert clean["nested"]["aws_secret_access_key"] == "[REDACTED]"
    assert clean["nested"]["api_token"] == "[REDACTED]"
    assert clean["items"][0]["password"] == "[REDACTED]"
    assert clean["items"][1]["safe"] == "ok next"


async def test_security_headers_validation_redaction_and_auth_rate_limiting(
    client: AsyncClient,
) -> None:
    # CRLF injection attempt in X-Request-Id must be rejected and replaced cleanly
    r_health = await client.get("/health", headers={"X-Request-Id": "bad\r\ninjected"})
    assert r_health.status_code == 200
    assert r_health.headers["X-Request-Id"] != "bad\r\ninjected"
    assert r_health.headers["X-Content-Type-Options"] == "nosniff"
    assert r_health.headers["X-Frame-Options"] == "DENY"
    assert r_health.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"

    # RequestValidationError must never echo rejected sensitive input payloads back
    r_bad = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "not-an-email",
            "password": "SensitiveRejectedPassword123!",
            "full_name": "A",
            "organization_name": "Org",
        },
    )
    assert r_bad.status_code == 422
    assert r_bad.headers["Cache-Control"] == "no-store"
    assert "SensitiveRejectedPassword123!" not in r_bad.text

    # Auth brute-force protection: 11th rapid login attempt from same IP hits 429 RATE_LIMITED
    for i in range(10):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": f"nobody-{i}@example.com", "password": "WrongPassword123!"},
        )
        assert resp.status_code == 401
    throttled = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody-overflow@example.com", "password": "WrongPassword123!"},
    )
    assert throttled.status_code == 429
    assert throttled.json()["error"]["code"] == "RATE_LIMITED"


async def test_admin_cannot_escalate_member_to_owner_or_invite_demo_user(
    client: AsyncClient,
) -> None:
    suf = uuid.uuid4().hex[:8]
    owner_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s9-owner-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Org Owner",
            "organization_name": f"SecOrg {suf}",
        },
    )
    assert owner_reg.status_code == 201
    owner_tok = owner_reg.json()["access_token"]
    org_id = owner_reg.json()["active_organization_id"]

    # Register an admin-to-be user and an accomplice user
    admin_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s9-admin-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Org Admin",
            "organization_name": f"Other {suf}",
        },
    )
    assert admin_reg.status_code == 201
    admin_tok = admin_reg.json()["access_token"]

    acc_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s9-acc-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Accomplice",
            "organization_name": f"Acc {suf}",
        },
    )
    assert acc_reg.status_code == 201

    # Owner adds admin_user as 'admin'
    r_add_admin = await client.post(
        "/api/v1/organizations/members",
        headers={"Authorization": f"Bearer {owner_tok}", "X-Organization-Id": org_id},
        json={"email": f"s9-admin-{suf}@example.com", "role_name": "admin"},
    )
    assert r_add_admin.status_code == 201

    # Admin attempts to invite accomplice as 'owner' -> rejected by schema (422)
    r_esc_invite = await client.post(
        "/api/v1/organizations/members",
        headers={"Authorization": f"Bearer {admin_tok}", "X-Organization-Id": org_id},
        json={"email": f"s9-acc-{suf}@example.com", "role_name": "owner"},
    )
    assert r_esc_invite.status_code == 422

    # Admin adds accomplice as 'analyst', then attempts PATCH escalation to 'owner' -> 403
    r_add_acc = await client.post(
        "/api/v1/organizations/members",
        headers={"Authorization": f"Bearer {admin_tok}", "X-Organization-Id": org_id},
        json={"email": f"s9-acc-{suf}@example.com", "role_name": "analyst"},
    )
    assert r_add_acc.status_code == 201
    acc_uid = r_add_acc.json()["user_id"]

    r_esc_patch = await client.patch(
        f"/api/v1/organizations/members/{acc_uid}",
        headers={"Authorization": f"Bearer {admin_tok}", "X-Organization-Id": org_id},
        json={"role_name": "owner"},
    )
    assert r_esc_patch.status_code == 403

    # Seed demo visitor if needed (after migration roundtrip), then verify invite -> 403
    r_demo_ws = await client.get("/api/v1/demo/workspaces")
    assert r_demo_ws.status_code == 200
    r_demo = await client.post(
        "/api/v1/organizations/members",
        headers={"Authorization": f"Bearer {owner_tok}", "X-Organization-Id": org_id},
        json={"email": "demo-visitor@cloudpulse.example.com", "role_name": "viewer"},
    )
    assert r_demo.status_code == 403


async def test_demo_get_forecasting_is_stateless_and_cross_tenant_connection_idor_blocked(
    client: AsyncClient,
) -> None:
    # 1. Start demo session & inspect forecast_runs row count before/after uncached GET scope
    sess = await client.post(
        "/api/v1/demo/session", json={"workspace_key": "enterprise-multicloud"}
    )
    assert sess.status_code == 200
    demo_tok = sess.json()["access_token"]
    demo_org = sess.json()["active_organization_id"]

    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, uuid.UUID(demo_org))
        before_cnt = (
            await s.execute(
                select(func.count(ForecastRun.id)).where(
                    ForecastRun.organization_id == uuid.UUID(demo_org)
                )
            )
        ).scalar_one()

    r_fc = await client.get(
        "/api/v1/forecasting",
        params={
            "scope_type": "service",
            "scope_ref": "NonExistentStatelessCheckSvc",
            "cost_metric": "effective",
            "granularity": "daily",
            "horizon_days": 30,
        },
        headers={"Authorization": f"Bearer {demo_tok}", "X-Organization-Id": demo_org},
    )
    assert r_fc.status_code == 200

    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, uuid.UUID(demo_org))
        after_cnt = (
            await s.execute(
                select(func.count(ForecastRun.id)).where(
                    ForecastRun.organization_id == uuid.UUID(demo_org)
                )
            )
        ).scalar_one()
    assert after_cnt == before_cnt

    # 2. Cross-tenant connection_id IDOR check on /ingestion/uploads/complete
    suf = uuid.uuid4().hex[:8]
    org_a = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s9-idor-a-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Tenant A",
            "organization_name": f"IdorA {suf}",
        },
    )
    org_b = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s9-idor-b-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Tenant B",
            "organization_name": f"IdorB {suf}",
        },
    )
    tok_a = org_a.json()["access_token"]
    oid_a = org_a.json()["active_organization_id"]
    tok_b = org_b.json()["access_token"]
    oid_b = org_b.json()["active_organization_id"]

    conn_a = await client.post(
        "/api/v1/connections",
        headers={"Authorization": f"Bearer {tok_a}", "X-Organization-Id": oid_a},
        json={"provider_key": "aws", "display_name": "Tenant A Conn", "auth_mode": "upload_only"},
    )
    assert conn_a.status_code == 201
    conn_a_id = conn_a.json()["id"]

    # Presign as Tenant B, upload bytes to S3/MinIO, then try binding Tenant A's connection_id
    presign_b = await client.post(
        "/api/v1/ingestion/uploads/presign",
        headers={"Authorization": f"Bearer {tok_b}", "X-Organization-Id": oid_b},
        json={"filename": "b.csv", "content_type": "text/csv", "file_size_bytes": 120},
    )
    assert presign_b.status_code == 200
    pb = presign_b.json()

    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv") as tf:
        tf.write("BillingAccountId,ProviderName,ServiceName,BilledCost,EffectiveCost\n")
        tf.flush()
        get_storage_backend().upload_from_path(
            Path(tf.name), pb["storage_key"], content_type="text/csv"
        )

    r_complete = await client.post(
        "/api/v1/ingestion/uploads/complete",
        headers={"Authorization": f"Bearer {tok_b}", "X-Organization-Id": oid_b},
        json={
            "upload_id": pb["upload_id"],
            "storage_key": pb["storage_key"],
            "original_filename": "b.csv",
            "connection_id": conn_a_id,
        },
    )
    assert r_complete.status_code == 403
