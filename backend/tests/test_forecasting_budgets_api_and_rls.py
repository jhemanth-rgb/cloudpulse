import asyncio
import uuid
from datetime import date, timedelta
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


async def _register_org(client: AsyncClient, tag: str) -> tuple[str, uuid.UUID, uuid.UUID]:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": _email(tag),
            "password": "Stage6Pass#2026",
            "full_name": f"{tag} Owner",
            "organization_name": f"{tag} Org",
        },
    )
    assert reg.status_code == 201
    d = reg.json()
    return d["access_token"], uuid.UUID(d["active_organization_id"]), uuid.UUID(d["user"]["id"])


def _build_35d_focus_csv() -> bytes:
    header = (
        "BilledCost,EffectiveCost,BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        "ChargePeriodStart,ChargePeriodEnd,ProviderName,BillingAccountId,SubAccountId,"
        "ServiceCategory,ServiceName,ChargeCategory,SkuId,ConsumedQuantity,ConsumedUnit,"
        "ResourceId,RegionId\n"
    )
    rows: list[str] = []
    start = date(2026, 1, 1)
    for day_idx in range(35):
        d = start + timedelta(days=day_idx)
        next_d = d + timedelta(days=1)
        bp_start = f"{d.replace(day=1).isoformat()}T00:00:00Z"
        bp_end = "2026-03-01T00:00:00Z" if d.month == 2 else "2026-02-01T00:00:00Z"
        cp_start = f"{d.isoformat()}T00:00:00Z"
        cp_end = f"{next_d.isoformat()}T00:00:00Z"

        aws_cost = "70.000000" if d.weekday() < 5 else "40.000000"
        rows.append(
            f"{aws_cost},{aws_cost},USD,{bp_start},{bp_end},{cp_start},{cp_end},"
            f"AWS,aws-01,acct-1,Compute,AmazonEC2,Usage,m5,{day_idx + 10},Hours,i-1,us-east-1"
        )
        rows.append(
            f"25.000000,20.000000,EUR,{bp_start},{bp_end},{cp_start},{cp_end},"
            f"Azure,az-01,sub-1,Databases,Azure SQL,Usage,dtu,10,Hours,sql-1,westeurope"
        )
    return (header + "\n".join(rows) + "\n").encode("utf-8")


@pytest.mark.asyncio
async def test_stage6_forecasting_budgets_concurrency_rbac_and_rls_isolation(
    client: AsyncClient, tmp_path: Path
) -> None:
    token_a, org_a, user_a = await _register_org(client, "s6-a")
    token_b, org_b, _ = await _register_org(client, "s6-b")
    headers_a = {"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)}
    headers_b = {"Authorization": f"Bearer {token_b}", "X-Organization-Id": str(org_b)}

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    csv_file = tmp_path / "stage6-35d.csv"
    csv_file.write_bytes(_build_35d_focus_csv())
    key = storage.build_staging_key(org_a, uuid.uuid4(), "stage6-35d.csv")
    storage.upload_from_path(csv_file, key)

    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    job_id = uuid.uuid4()

    try:
        async with session_factory() as session:
            await set_tenant_context(session, org_a)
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
                    "org_id": org_a,
                    "bp_start": date(2026, 1, 1),
                    "bp_end": date(2026, 2, 1),
                },
            )
            await session.commit()

        async with session_factory() as session:
            job = await run_ingestion_job(
                session,
                organization_id=org_a,
                job_id=job_id,
                staging_key=key,
                original_filename="stage6-35d.csv",
                provider_hint="auto",
                storage=storage,
                uploaded_by=user_a,
            )
        assert job.status == "completed"

        # 1. Generate org daily forecast + concurrent generation check
        fc_req = {
            "scope_type": "organization",
            "scope_ref": "all",
            "cost_metric": "effective",
            "granularity": "daily",
            "horizon_days": 30,
        }
        r1, r2 = await asyncio.gather(
            client.post("/api/v1/forecasting/generate", headers=headers_a, json=fc_req),
            client.post("/api/v1/forecasting/generate", headers=headers_a, json=fc_req),
        )
        assert r1.status_code == 200
        assert r2.status_code == 200
        fc_data = r1.json()
        forecast_id = fc_data["forecast"]["id"]
        assert fc_data["forecast"]["status"] == "completed"
        assert fc_data["forecast"]["history_days_used"] == 35
        assert len(fc_data["observations"]) == 30

        # Provider + Service + Monthly forecasts
        prov_fc = await client.post(
            "/api/v1/forecasting/generate",
            headers=headers_a,
            json={
                "scope_type": "provider",
                "scope_ref": "aws",
                "cost_metric": "effective",
                "granularity": "monthly",
                "horizon_days": 60,
            },
        )
        assert prov_fc.status_code == 200
        assert prov_fc.json()["forecast"]["granularity"] == "monthly"

        # History & Accuracy endpoints
        hist_res = await client.get("/api/v1/forecasting/history", headers=headers_a)
        assert hist_res.status_code == 200
        assert hist_res.json()["total_count"] >= 3

        acc_res = await client.get(f"/api/v1/forecasting/{forecast_id}/accuracy", headers=headers_a)
        assert acc_res.status_code == 200
        assert acc_res.json()["mae"] is not None

        # 2. Budgets CRUD, performance, Forecast vs Budget & Alerts
        create_b = await client.post(
            "/api/v1/budgets",
            headers=headers_a,
            json={
                "name": "Q1 Cloud Budget",
                "scope_type": "organization",
                "scope_ref": "all",
                "period_type": "monthly",
                "cost_metric": "effective",
                "amount_limit": 500.0,
                "alert_thresholds": [50, 80, 100],
            },
        )
        assert create_b.status_code == 201
        budget_id = create_b.json()["budget"]["id"]

        b_list = await client.get("/api/v1/budgets?as_of_date=2026-01-20", headers=headers_a)
        assert b_list.status_code == 200
        assert b_list.json()["items"][0]["status_indicator"] == "exceeded"

        ev_b = await client.post(
            "/api/v1/budgets/evaluate?as_of_date=2026-01-20", headers=headers_a
        )
        assert ev_b.status_code == 200

        alerts_res = await client.get("/api/v1/budgets/alerts", headers=headers_a)
        assert alerts_res.status_code == 200
        assert alerts_res.json()["total_count"] >= 1
        alert_id = alerts_res.json()["items"][0]["id"]

        vs_res = await client.get(
            "/api/v1/forecasting/vs-budget?as_of_date=2026-02-04", headers=headers_a
        )
        assert vs_res.status_code == 200
        assert vs_res.json()["items"][0]["forecast_available"] is True

        # Update & Triage alert
        upd_b = await client.patch(
            f"/api/v1/budgets/{budget_id}",
            headers=headers_a,
            json={"amount_limit": 2500.0},
        )
        assert upd_b.status_code == 200
        assert upd_b.json()["budget"]["amount_limit"] == "2500.000000"

        triaged_alert = await client.patch(
            f"/api/v1/budgets/alerts/{alert_id}",
            headers=headers_a,
            json={"status": "acknowledged"},
        )
        assert triaged_alert.status_code == 200
        assert triaged_alert.json()["status"] == "acknowledged"

        # 3. RBAC negative test for viewer
        v_email = _email("s6-viewer")
        v_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": v_email,
                "password": "Stage6Pass#2026",
                "full_name": "Viewer S6",
                "organization_name": "Viewer S6 Org",
            },
        )
        assert v_reg.status_code == 201
        v_token = v_reg.json()["access_token"]
        assert (
            await client.post(
                "/api/v1/organizations/members",
                headers=headers_a,
                json={"email": v_email, "role_name": "viewer"},
            )
        ).status_code == 201
        v_headers = {"Authorization": f"Bearer {v_token}", "X-Organization-Id": str(org_a)}
        assert (
            await client.post(
                "/api/v1/budgets",
                headers=v_headers,
                json={"name": "Nope", "amount_limit": 100.0},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/budgets/alerts/{alert_id}",
                headers=v_headers,
                json={"status": "resolved"},
            )
        ).status_code == 403

        # 4. Cross-tenant API & RLS isolation across all Stage 6 tables
        assert (await client.get("/api/v1/forecasting/history", headers=headers_b)).json()[
            "total_count"
        ] == 0
        assert (await client.get("/api/v1/budgets", headers=headers_b)).json()["total_count"] == 0
        assert (
            await client.get(f"/api/v1/forecasting/{forecast_id}", headers=headers_b)
        ).status_code == 404

        async with session_factory() as session:
            async with session.begin():
                for q in (
                    text("SELECT COUNT(*) FROM forecasts"),
                    text("SELECT COUNT(*) FROM forecast_observations"),
                    text("SELECT COUNT(*) FROM budgets"),
                    text("SELECT COUNT(*) FROM budget_alerts"),
                ):
                    assert (await session.execute(q)).scalar_one() == 0

                await set_tenant_context(session, org_b)
                for q in (
                    text("SELECT COUNT(*) FROM forecasts"),
                    text("SELECT COUNT(*) FROM forecast_observations"),
                    text("SELECT COUNT(*) FROM budgets"),
                    text("SELECT COUNT(*) FROM budget_alerts"),
                ):
                    assert (await session.execute(q)).scalar_one() == 0

        # Delete budget cleanly
        assert (
            await client.delete(f"/api/v1/budgets/{budget_id}", headers=headers_a)
        ).status_code == 204
    finally:
        await engine.dispose()
