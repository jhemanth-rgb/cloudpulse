import uuid
from datetime import date, timedelta
from decimal import Decimal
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
            "password": "Stage5Pass#2026",
            "full_name": f"{tag} Owner",
            "organization_name": f"{tag} Corp",
        },
    )
    assert reg.status_code == 201
    d = reg.json()
    return d["access_token"], uuid.UUID(d["active_organization_id"]), uuid.UUID(d["user"]["id"])


def _build_multi_day_focus_csv() -> bytes:
    header = (
        "BilledCost,EffectiveCost,BillingCurrency,BillingPeriodStart,BillingPeriodEnd,"
        "ChargePeriodStart,ChargePeriodEnd,ProviderName,BillingAccountId,SubAccountId,"
        "ServiceCategory,ServiceName,ChargeCategory,SkuId,ConsumedQuantity,ConsumedUnit,"
        "ResourceId,RegionId,Tags,x_VolumeType\n"
    )
    rows: list[str] = []
    start = date(2026, 1, 1)
    for day_idx in range(25):
        d = start + timedelta(days=day_idx)
        next_d = d + timedelta(days=1)
        bp_start = "2026-01-01T00:00:00Z"
        bp_end = "2026-02-01T00:00:00Z"
        cp_start = f"{d.isoformat()}T00:00:00Z"
        cp_end = f"{next_d.isoformat()}T00:00:00Z"

        # Baseline Compute EC2 (tag env=dev, spikes sharply on day 22)
        ec2_cost = "540.000000" if day_idx == 22 else "20.000000"
        ec2_qty = "240.0" if day_idx == 22 else "24.0"
        rows.append(
            f"{ec2_cost},{ec2_cost},USD,{bp_start},{bp_end},{cp_start},{cp_end},"
            f"AWS,aws-01,acct-prod,Compute,AmazonEC2,Usage,BoxUsage:m5.large,{ec2_qty},Hours,"
            'i-dev-steady,us-east-1,"{\\"env\\":\\"dev\\"}",standard'
        )
        # gp2 Storage volume accruing every day
        rows.append(
            f"3.000000,3.000000,USD,{bp_start},{bp_end},{cp_start},{cp_end},"
            f"AWS,aws-01,acct-prod,Storage,AmazonEBS,Usage,EBS:VolumeUsage.gp2,10.0,GB-Mo,"
            "vol-gp2-01,us-east-1,{},gp2"
        )
        # Azure DB in EUR to verify multi-provider + multi-currency attribution
        rows.append(
            f"5.000000,4.500000,EUR,{bp_start},{bp_end},{cp_start},{cp_end},"
            f"Azure,az-01,sub-eu,Databases,Azure SQL,Usage,SQL-DTU,10.0,Hours,"
            '/subs/eu/sql1,westeurope,"{\\"env\\":\\"prod\\"}",sql'
        )

    return (header + "\n".join(rows) + "\n").encode("utf-8")


@pytest.mark.asyncio
async def test_stage5_pvm_attribution_anomalies_waste_and_rls_isolation(
    client: AsyncClient, tmp_path: Path
) -> None:
    token_a, org_a, user_a = await _register_org(client, "s5-a")
    token_b, org_b, _ = await _register_org(client, "s5-b")

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    csv_file = tmp_path / "stage5-25d.csv"
    csv_file.write_bytes(_build_multi_day_focus_csv())
    key = storage.build_staging_key(org_a, uuid.uuid4(), "stage5-25d.csv")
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
                original_filename="stage5-25d.csv",
                provider_hint="auto",
                storage=storage,
                uploaded_by=user_a,
            )
        assert job.status == "completed"

        headers_a = {"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)}
        headers_b = {"Authorization": f"Bearer {token_b}", "X-Organization-Id": str(org_b)}

        # 1. Verify ALL 8 cost attribution dimensions + pagination
        for dim in (
            "provider_key",
            "service_name",
            "sub_account_id",
            "region_id",
            "resource_id",
            "cost_center_id",
            "billing_period",
            "billing_currency",
        ):
            r = await client.get(
                f"/api/v1/analytics/breakdown?dimension={dim}&limit=5&offset=0",
                headers=headers_a,
            )
            assert r.status_code == 200
            body = r.json()
            assert body["dimension"] == dim
            assert body["total_count"] >= 1
            assert len(body["items"]) >= 1

        # Filter by currency=EUR returns only Azure SQL
        eur_bd = (
            await client.get(
                "/api/v1/analytics/breakdown?dimension=provider_key&billing_currency=EUR",
                headers=headers_a,
            )
        ).json()
        assert eur_bd["total_count"] == 1
        assert eur_bd["items"][0]["key"] == "azure"

        # 2. PVM Explanation endpoint & exact reconciliation
        explain = (
            await client.get(
                "/api/v1/analytics/explain?baseline_start=2026-01-10&baseline_end=2026-01-16"
                "&comparison_start=2026-01-19&comparison_end=2026-01-25",
                headers=headers_a,
            )
        ).json()
        assert explain["has_sufficient_data"] is True
        assert explain["components"]["reconciliation_diff"] == "0.000000"
        assert Decimal(explain["components"]["volume_delta"]) > Decimal("0")

        # 3. Evaluate & triage Anomalies
        anom_eval = await client.post("/api/v1/anomalies/evaluate", headers=headers_a)
        assert anom_eval.status_code == 200
        ae_data = anom_eval.json()
        assert ae_data["status"] == "completed"
        assert ae_data["history_days_available"] == 25
        assert ae_data["seasonal_baseline_used"] is True
        assert ae_data["anomalies_detected"] >= 1
        anomaly_id = ae_data["anomalies"][0]["id"]
        assert ae_data["anomalies"][0]["detected_date"] == "2026-01-23"
        assert len(ae_data["anomalies"][0]["top_contributors"]) >= 1

        # Detail & Triage
        assert (
            await client.get(f"/api/v1/anomalies/{anomaly_id}", headers=headers_a)
        ).status_code == 200
        triaged_a = await client.patch(
            f"/api/v1/anomalies/{anomaly_id}",
            headers=headers_a,
            json={"status": "acknowledged"},
        )
        assert triaged_a.status_code == 200
        assert triaged_a.json()["status"] == "acknowledged"

        # 4. Evaluate & inspect Waste Evidence Cards
        waste_eval = await client.post("/api/v1/waste/evaluate", headers=headers_a)
        assert waste_eval.status_code == 200
        w_data = waste_eval.json()
        assert w_data["findings_upserted"] >= 2
        rec_id = w_data["recommendations"][0]["id"]

        rec_detail = await client.get(f"/api/v1/waste/recommendations/{rec_id}", headers=headers_a)
        assert rec_detail.status_code == 200
        detail_json = rec_detail.json()
        assert len(detail_json["recent_daily_costs"]) >= 1
        assert detail_json["recommendation"]["evidence_source"] in {
            "billing_only",
            "provider_metadata",
            "telemetry_supported",
        }

        triaged_w = await client.patch(
            f"/api/v1/waste/recommendations/{rec_id}",
            headers=headers_a,
            json={"status": "triaged"},
        )
        assert triaged_w.status_code == 200
        assert triaged_w.json()["status"] == "triaged"

        # 4b. Viewer invited to Org A can read intelligence but gets 403 on triage
        v_email = _email("s5-viewer")
        v_reg = await client.post(
            "/api/v1/auth/register",
            json={
                "email": v_email,
                "password": "Stage5Pass#2026",
                "full_name": "Viewer User",
                "organization_name": "Viewer Temp Org",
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
        viewer_headers = {"Authorization": f"Bearer {v_token}", "X-Organization-Id": str(org_a)}
        assert (
            await client.get("/api/v1/waste/recommendations", headers=viewer_headers)
        ).status_code == 200
        assert (
            await client.patch(
                f"/api/v1/anomalies/{anomaly_id}",
                headers=viewer_headers,
                json={"status": "resolved"},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/waste/recommendations/{rec_id}",
                headers=viewer_headers,
                json={"status": "dismissed"},
            )
        ).status_code == 403

        # 5. Cross-tenant API & RLS Isolation on anomalies + optimization_recommendations
        assert (await client.get("/api/v1/anomalies", headers=headers_b)).json()["total_count"] == 0
        assert (await client.get("/api/v1/waste/recommendations", headers=headers_b)).json()[
            "total_count"
        ] == 0
        assert (
            await client.get(f"/api/v1/anomalies/{anomaly_id}", headers=headers_b)
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/waste/recommendations/{rec_id}", headers=headers_b)
        ).status_code == 404

        async with session_factory() as session:
            async with session.begin():
                for q in (
                    text("SELECT COUNT(*) FROM anomalies"),
                    text("SELECT COUNT(*) FROM optimization_recommendations"),
                ):
                    assert (await session.execute(q)).scalar_one() == 0

                await set_tenant_context(session, org_b)
                for q in (
                    text("SELECT COUNT(*) FROM anomalies"),
                    text("SELECT COUNT(*) FROM optimization_recommendations"),
                ):
                    assert (await session.execute(q)).scalar_one() == 0
    finally:
        await engine.dispose()
