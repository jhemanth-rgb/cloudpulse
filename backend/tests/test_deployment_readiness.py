from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError as RedisResponseError
from sqlalchemy import text
from starlette.requests import Request

from app.core import rate_limit as rate_limit_mod
from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionFactory, set_tenant_context
from app.core.rate_limit import extract_client_ip
from app.dependencies import auth as auth_dep


def _make_req(headers: list[tuple[bytes, bytes]], client_ip: str = "10.0.0.5") -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/health",
        "headers": headers,
        "client": (client_ip, 50000),
    }
    return Request(scope)


def test_trusted_proxy_ip_extraction_ignores_spoofed_leftmost_hops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = get_settings()

    hops1 = base.model_copy(update={"trusted_proxy_hops": 1})
    monkeypatch.setattr(rate_limit_mod, "get_settings", lambda: hops1)
    req = _make_req([(b"x-forwarded-for", b"1.1.1.1, 198.51.100.42")])
    assert extract_client_ip(req) == "198.51.100.42"

    # Two trusted edges (e.g. Vercel Edge + Cloud Run Load Balancer) -> index -2
    hops2 = base.model_copy(update={"trusted_proxy_hops": 2})
    monkeypatch.setattr(rate_limit_mod, "get_settings", lambda: hops2)
    req_multi = _make_req([(b"x-forwarded-for", b"9.9.9.9, 203.0.113.10, 10.1.2.3")])
    assert extract_client_ip(req_multi) == "203.0.113.10"

    # When trusted_proxy_hops=0, ignore X-Forwarded-For completely and use socket peer
    hops0 = base.model_copy(update={"trusted_proxy_hops": 0})
    monkeypatch.setattr(rate_limit_mod, "get_settings", lambda: hops0)
    assert extract_client_ip(req) == "10.0.0.5"

    # Out-of-bounds proxy hops must fail Pydantic validation
    with pytest.raises(ValidationError):
        Settings(trusted_proxy_hops=9)


@pytest.mark.asyncio
async def test_demo_security_enforces_jwt_redis_fail_closed_and_strict_readonly(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Create an ordinary organization so we can verify demo isolation against real tenants
    suf = uuid.uuid4().hex[:8]
    real_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"p4-real-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Real User",
            "organization_name": f"RealOrg {suf}",
        },
    )
    assert real_reg.status_code == 201
    real_org_id = real_reg.json()["active_organization_id"]

    # Mint a read-only demo session
    ws_resp = await client.get("/api/v1/demo/workspaces")
    assert ws_resp.status_code == 200
    workspaces = ws_resp.json()["workspaces"]
    assert len(workspaces) == 3

    sess_resp = await client.post(
        "/api/v1/demo/session",
        json={"workspace_key": "enterprise-multicloud"},
    )
    assert sess_resp.status_code == 200
    demo_body = sess_resp.json()
    demo_token = demo_body["access_token"]
    demo_org_id = demo_body["active_organization_id"]
    assert demo_body.get("refresh_token", "") == ""
    assert demo_body["user"]["is_demo_user"] is True

    # 1. Invalid/corrupted demo token must be rejected 401 before Redis
    bad_tok_resp = await client.get(
        "/api/v1/analytics/summary",
        headers={
            "Authorization": f"Bearer {demo_token}tampered",
            "X-Organization-Id": demo_org_id,
        },
    )
    assert bad_tok_resp.status_code == 401

    # 2. Demo session MUST NOT bypass fail-closed Redis revocation checks on outages/quotas
    class _FailingRedis:
        def __init__(self, exc: Exception) -> None:
            self._exc = exc

        async def get(self, _key: str) -> None:
            raise self._exc

        async def eval(self, *_args: object, **_kwargs: object) -> int:
            raise self._exc

    app_ref: Any = getattr(getattr(client, "_transport", None), "app", None)
    assert app_ref is not None

    for err in (
        RedisConnectionError("redis down"),
        RedisResponseError("ERR max requests limit exceeded"),
    ):
        app_ref.dependency_overrides[auth_dep.get_redis] = lambda exc=err: _FailingRedis(exc)
        try:
            outage_resp = await client.get(
                "/api/v1/analytics/summary",
                headers={
                    "Authorization": f"Bearer {demo_token}",
                    "X-Organization-Id": demo_org_id,
                },
            )
            assert outage_resp.status_code == 503
            assert outage_resp.json()["error"]["code"] == "AUTH_REVOCATION_UNAVAILABLE"
        finally:
            app_ref.dependency_overrides.pop(auth_dep.get_redis, None)

    # 3. Demo session blocked from non-demo real tenant ID
    idor_resp = await client.get(
        "/api/v1/analytics/summary",
        headers={
            "Authorization": f"Bearer {demo_token}",
            "X-Organization-Id": real_org_id,
        },
    )
    assert idor_resp.status_code == 403

    # 4. Demo user blocked from every persistent write/admin/ingestion operation on its own org
    demo_hdrs = {
        "Authorization": f"Bearer {demo_token}",
        "X-Organization-Id": demo_org_id,
    }
    blocked_mutations = [
        client.post(
            "/api/v1/ingestion/uploads/presign",
            headers=demo_hdrs,
            json={"filename": "cur.csv", "content_type": "text/csv", "file_size_bytes": 128},
        ),
        client.post(
            "/api/v1/connections",
            headers=demo_hdrs,
            json={"provider_key": "aws", "display_name": "Bad", "auth_mode": "upload_only"},
        ),
        client.post(
            "/api/v1/budgets",
            headers=demo_hdrs,
            json={"name": "Bad", "period_type": "monthly", "amount": "100.00"},
        ),
        client.patch(
            "/api/v1/organizations/current",
            headers=demo_hdrs,
            json={"name": "Renamed Demo"},
        ),
        client.get("/api/v1/audit-logs", headers=demo_hdrs),
    ]
    for coro in blocked_mutations:
        res = await coro
        assert res.status_code == 403

    # 5. Demo stateless What-If simulation succeeds without persisting database rows
    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, uuid.UUID(demo_org_id))
        before_cnt = (
            await s.execute(text("SELECT COUNT(*) FROM simulation_scenarios"))
        ).scalar_one()

    sim_resp = await client.post(
        "/api/v1/optimization/simulate",
        headers=demo_hdrs,
        json={
            "name": "P4 Demo Stateless Probe",
            "base_period_days": 30,
            "storage_tier_shift_pct": "10",
        },
    )
    assert sim_resp.status_code == 200
    assert sim_resp.json()["reproducibility_hash"]

    async with AsyncSessionFactory() as s:
        await set_tenant_context(s, uuid.UUID(demo_org_id))
        after_cnt = (
            await s.execute(text("SELECT COUNT(*) FROM simulation_scenarios"))
        ).scalar_one()
    assert after_cnt == before_cnt
    monkeypatch.undo()
