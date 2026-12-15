import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.security import create_access_token
from app.modules.demo.seeder import DEMO_VISITOR_EMAIL


@pytest.mark.asyncio
async def test_demo_workspaces_data_coherence_isolation_and_security(client: AsyncClient) -> None:
    """Verify isolated 3-workspace demo catalog, read-only enforcement, and zero tenant leakage."""
    # 1. Create a real customer organization to test isolation against demo tokens
    cust_reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"real-cust-{uuid.uuid4().hex[:8]}@example.com",
            "password": "RealCustomer#2026",
            "full_name": "Real Customer",
            "organization_name": "Real Private Corp",
        },
    )
    assert cust_reg.status_code == 201
    real_org_id = cust_reg.json()["active_organization_id"]
    real_token = cust_reg.json()["access_token"]

    # 2. Publicly list the 3 synthetic demo workspaces (must NOT expose Real Private Corp)
    ws_res = await client.get("/api/v1/demo/workspaces")
    assert ws_res.status_code == 200
    workspaces = ws_res.json()["workspaces"]
    keys = [w["profile_key"] for w in workspaces]
    assert keys == ["startup-aws", "enterprise-multicloud", "ai-gpu-infra"]
    assert all(w["organization_id"] != real_org_id for w in workspaces)

    # 3. Launch a read-only Enterprise Multi-Cloud demo session
    sess_res = await client.post(
        "/api/v1/demo/session", json={"workspace_key": "enterprise-multicloud"}
    )
    assert sess_res.status_code == 200
    demo_data = sess_res.json()
    assert demo_data["is_demo"] is True
    assert demo_data["refresh_token"] == ""
    assert demo_data["expires_in"] == 1800
    demo_token = demo_data["access_token"]
    demo_org_id = demo_data["active_organization_id"]
    demo_headers = {
        "Authorization": f"Bearer {demo_token}",
        "X-Organization-Id": demo_org_id,
    }

    # 4. Direct password login must reject the synthetic demo principal
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_VISITOR_EMAIL, "password": "anything-at-all"},
    )
    assert bad_login.status_code == 401

    # 5. Demo visitor can read coherent data across EVERY product module + run stateless simulation
    me = await client.get("/api/v1/auth/me", headers=demo_headers)
    assert me.status_code == 200
    assert me.json()["is_demo"] is True
    assert me.json()["active_role"] == "viewer"

    summary = (await client.get("/api/v1/analytics/summary", headers=demo_headers)).json()
    assert summary["has_any_data"] is True
    assert set(summary["active_providers"]) == {"aws", "azure", "gcp"}

    recs = (await client.get("/api/v1/optimization/recommendations", headers=demo_headers)).json()
    assert recs["total_count"] >= 3
    first_rec_id = recs["items"][0]["id"]

    forecast = (await client.get("/api/v1/forecasting", headers=demo_headers)).json()
    assert forecast["forecast"]["status"] == "completed"
    assert len(forecast["observations"]) == 30

    budgets = (await client.get("/api/v1/budgets", headers=demo_headers)).json()
    assert budgets["total_count"] >= 1

    ledger = (await client.get("/api/v1/savings-ledger", headers=demo_headers)).json()
    assert ledger["total_count"] >= 2
    assert Decimal(ledger["summary"]["total_verified_realized_to_date"]) > Decimal("0")
    first_ledger_id = ledger["items"][0]["id"]

    sim = await client.post(
        "/api/v1/optimization/simulate",
        headers=demo_headers,
        json={"base_period_days": 30, "commitment_coverage_pct": 50},
    )
    assert sim.status_code == 200
    assert sim.json()["has_baseline_data"] is True

    # 6. Journey D security verification: block real orgs, admin endpoints & ALL mutations
    assert (
        await client.get(
            "/api/v1/analytics/summary",
            headers={"Authorization": f"Bearer {demo_token}", "X-Organization-Id": real_org_id},
        )
    ).status_code == 403

    for admin_get in (
        "/api/v1/audit-logs",
        "/api/v1/connections",
        "/api/v1/organizations/members",
    ):
        assert (await client.get(admin_get, headers=demo_headers)).status_code == 403

    blocked_mutations = [
        ("POST", "/api/v1/organizations", {"name": "Hack Org", "scale_tier": "startup"}),
        ("PATCH", "/api/v1/organizations/current", {"name": "Mutated"}),
        (
            "POST",
            "/api/v1/budgets",
            {"name": "Hack", "scope_type": "organization", "amount_limit": 500},
        ),
        (
            "POST",
            "/api/v1/connections",
            {
                "provider_key": "aws",
                "display_name": "X",
                "auth_mode": "upload_only",
                "credentials": {},
            },
        ),
        (
            "POST",
            "/api/v1/ingestion/uploads/presign",
            {"filename": "x.csv", "content_type": "text/csv", "file_size_bytes": 100},
        ),
        (
            "POST",
            "/api/v1/optimization/scenarios",
            {"name": "Save Blocked", "base_period_days": 30},
        ),
        ("PATCH", f"/api/v1/optimization/recommendations/{first_rec_id}", {"status": "rejected"}),
        ("POST", f"/api/v1/savings-ledger/{first_ledger_id}/reevaluate", None),
        ("POST", "/api/v1/optimization/evaluate", {}),
        ("POST", "/api/v1/forecasting/generate", {"horizon_days": 30}),
    ]
    for method, path, body in blocked_mutations:
        res = await client.request(method, path, headers=demo_headers, json=body)
        assert res.status_code == 403, f"Expected 403 for {method} {path}, got {res.status_code}"

    # 7. Expired demo token rejected with 401
    expired_tok, _, _ = create_access_token(
        user_id=uuid.UUID(demo_data["user"]["id"]),
        email=DEMO_VISITOR_EMAIL,
        expires_delta=timedelta(seconds=-5),
        is_demo=True,
    )
    assert (
        await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_tok}"},
        )
    ).status_code == 401

    # 8. Real customer never sees demo workspaces in org summary or SQL RLS context
    real_sum = await client.get(
        "/api/v1/analytics/summary",
        headers={"Authorization": f"Bearer {real_token}", "X-Organization-Id": demo_org_id},
    )
    assert real_sum.status_code == 403

    engine = create_async_engine(get_settings().database_url)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as sess:
            await set_tenant_context(sess, uuid.UUID(real_org_id))
            cnt = (
                await sess.execute(text("SELECT COUNT(*) FROM organizations WHERE is_demo = true"))
            ).scalar_one()
            assert cnt == 0
    finally:
        await engine.dispose()
