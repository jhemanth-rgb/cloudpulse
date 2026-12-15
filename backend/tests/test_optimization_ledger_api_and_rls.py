import asyncio
import csv
import io
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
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
            "password": "Stage7Pass#2026",
            "full_name": f"{tag} Owner",
            "organization_name": f"{tag} Corp",
        },
    )
    assert reg.status_code == 201
    d = reg.json()
    return d["access_token"], uuid.UUID(d["active_organization_id"]), uuid.UUID(d["user"]["id"])


def _build_45d_optimization_csv() -> bytes:
    """Generate 30d pre-action baseline + 15d post-action billing where gp2 drops 20%."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "BilledCost",
            "EffectiveCost",
            "BillingCurrency",
            "BillingPeriodStart",
            "BillingPeriodEnd",
            "ChargePeriodStart",
            "ChargePeriodEnd",
            "ProviderName",
            "BillingAccountId",
            "SubAccountId",
            "ServiceCategory",
            "ServiceName",
            "ChargeCategory",
            "SkuId",
            "ConsumedQuantity",
            "ConsumedUnit",
            "ResourceId",
            "RegionId",
            "Tags",
            "telemetry_cpu_p95_pct",
            "iops_p95",
        ]
    )
    start = date(2026, 1, 1)
    for idx in range(45):
        d = start + timedelta(days=idx)
        next_d = d + timedelta(days=1)
        bp_start = f"{d.year:04d}-{d.month:02d}-01T00:00:00Z"
        bp_end = "2026-02-01T00:00:00Z" if d.month == 1 else "2026-03-01T00:00:00Z"
        cp_start = f"{d.isoformat()}T00:00:00Z"
        cp_end = f"{next_d.isoformat()}T00:00:00Z"

        post_action = idx >= 31

        # 1. Idle Dev Compute (CPU P95 = 3.1%, halved post-action from $20/d to $10/d)
        ec2_cost = "10.000000" if post_action else "20.000000"
        writer.writerow(
            [
                ec2_cost,
                ec2_cost,
                "USD",
                bp_start,
                bp_end,
                cp_start,
                cp_end,
                "AWS",
                "aws-01",
                "acct-dev",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:m4.large",
                "24.0",
                "Hours",
                "i-dev-idle-01",
                "us-east-1",
                '{"env":"dev"}',
                "3.1",
                "",
            ]
        )
        # 1b. Flat 24/7 Dev Compute (triggers Idle + NonProd + Legacy m4 => overlap cap)
        writer.writerow(
            [
                "20.000000",
                "20.000000",
                "USD",
                bp_start,
                bp_end,
                cp_start,
                cp_end,
                "AWS",
                "aws-01",
                "acct-dev",
                "Compute",
                "AmazonEC2",
                "Usage",
                "BoxUsage:m4.large",
                "24.0",
                "Hours",
                "i-dev-flat-overlap",
                "us-east-1",
                '{"env":"dev"}',
                "2.8",
                "",
            ]
        )
        # 2. Legacy EBS gp2 volume ($10/d baseline -> $8/d post-action after Feb 1)
        ebs_cost = "8.000000" if post_action else "10.000000"
        writer.writerow(
            [
                ebs_cost,
                ebs_cost,
                "USD",
                bp_start,
                bp_end,
                cp_start,
                cp_end,
                "AWS",
                "aws-01",
                "acct-dev",
                "Storage",
                "AmazonEBS",
                "Usage",
                "EBS:VolumeUsage.gp2",
                "100.0",
                "GB-Mo",
                "vol-gp2-main",
                "us-east-1",
                "{}",
                "",
                "650",
            ]
        )
        # 3. Steady Azure compute floor ($15/day)
        writer.writerow(
            [
                "15.000000",
                "15.000000",
                "USD",
                bp_start,
                bp_end,
                cp_start,
                cp_end,
                "Azure",
                "az-01",
                "sub-prod",
                "Compute",
                "Virtual Machines",
                "Usage",
                "Standard_D4s_v5",
                "24.0",
                "Hours",
                "vm-prod-steady",
                "eastus",
                '{"env":"prod"}',
                "",
                "",
            ]
        )
    return buf.getvalue().encode("utf-8")


@pytest.mark.asyncio
async def test_stage7_optimization_simulation_ledger_concurrency_rbac_and_rls(
    client: AsyncClient, tmp_path: Path
) -> None:
    token_a, org_a, user_a = await _register_org(client, "s7-a")
    token_b, org_b, _ = await _register_org(client, "s7-b")

    storage = get_storage_backend()
    storage.ensure_bucket_exists()
    csv_file = tmp_path / "stage7-45d.csv"
    csv_file.write_bytes(_build_45d_optimization_csv())
    key = storage.build_staging_key(org_a, uuid.uuid4(), "stage7-45d.csv")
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
                    "bp_end": date(2026, 3, 1),
                },
            )
            await session.commit()

        async with session_factory() as session:
            job = await run_ingestion_job(
                session,
                organization_id=org_a,
                job_id=job_id,
                staging_key=key,
                original_filename="stage7-45d.csv",
                provider_hint="auto",
                storage=storage,
                uploaded_by=user_a,
            )
        assert job.status == "completed"

        headers_a = {"Authorization": f"Bearer {token_a}", "X-Organization-Id": str(org_a)}
        headers_b = {"Authorization": f"Bearer {token_b}", "X-Organization-Id": str(org_b)}

        # 1. Concurrent evaluation must be idempotent without duplicate rows
        eval_a, eval_b = await asyncio.gather(
            client.post("/api/v1/optimization/evaluate", headers=headers_a),
            client.post("/api/v1/optimization/evaluate", headers=headers_a),
        )
        assert eval_a.status_code == 200
        assert eval_b.status_code == 200

        list_res = await client.get("/api/v1/optimization/recommendations", headers=headers_a)
        assert list_res.status_code == 200
        recs_data = list_res.json()
        assert recs_data["total_count"] >= 3
        assert Decimal(recs_data["summary"]["overlap_deduction_amount"]) > Decimal("0")

        # Locate gp2 recommendation to verify full counterfactual lifecycle
        gp2_rec = next(
            r for r in recs_data["items"] if r["recommendation_type"] == "STORAGE_TIER_UPGRADE"
        )
        rec_id = gp2_rec["id"]

        detail_res = await client.get(
            f"/api/v1/optimization/recommendations/{rec_id}", headers=headers_a
        )
        assert detail_res.status_code == 200
        assert detail_res.json()["recommendation"]["calculation_methodology"]
        assert len(detail_res.json()["recent_daily_costs"]) >= 14

        # 2. Simulate + Save Scenario (verifying separate simulated vs verified metrics)
        sim_res = await client.post(
            "/api/v1/optimization/simulate",
            headers=headers_a,
            json={
                "base_period_days": 30,
                "selected_rec_ids": [rec_id],
                "commitment_coverage_pct": 40,
                "commitment_term": "1yr_no_upfront",
                "nonprod_schedule_reduction_pct": 50,
            },
        )
        assert sim_res.status_code == 200
        sim_body = sim_res.json()
        assert sim_body["has_baseline_data"] is True
        assert Decimal(sim_body["projected_monthly_effective"]) < Decimal(
            sim_body["baseline_monthly_effective"]
        )

        save_scen = await client.post(
            "/api/v1/optimization/scenarios",
            headers=headers_a,
            json={
                "name": "Q1 Rightsizing + Commitments",
                "base_period_days": 30,
                "selected_rec_ids": [rec_id],
                "commitment_coverage_pct": 40,
            },
        )
        assert save_scen.status_code == 201
        scen_id = save_scen.json()["id"]

        # Verify Savings Ledger has simulated savings > 0 while verified == 0 pre-action
        ledger_before = (await client.get("/api/v1/savings-ledger", headers=headers_a)).json()
        assert Decimal(ledger_before["summary"]["total_simulated_monthly_savings"]) > Decimal("0")
        assert Decimal(ledger_before["summary"]["total_verified_realized_to_date"]) == Decimal("0")

        # 3. Implement gp2 recommendation at 2026-01-31 -> auto-verifies across Feb 1..Feb 14!
        impl_res = await client.patch(
            f"/api/v1/optimization/recommendations/{rec_id}",
            headers=headers_a,
            json={
                "status": "implemented",
                "implemented_at": "2026-01-31T00:00:00Z",
            },
        )
        assert impl_res.status_code == 200
        assert impl_res.json()["status"] in {"implemented", "verified"}

        ledger_after = (await client.get("/api/v1/savings-ledger", headers=headers_a)).json()
        assert Decimal(ledger_after["summary"]["total_verified_realized_to_date"]) > Decimal("0")
        gp2_ledger = next(e for e in ledger_after["items"] if e["recommendation_id"] == rec_id)
        assert gp2_ledger["verification_status"] == "verified"

        # Reevaluate endpoint returns consistent verified figures & detail series
        reeval = await client.post(
            f"/api/v1/savings-ledger/{gp2_ledger['id']}/reevaluate", headers=headers_a
        )
        assert reeval.status_code == 200
        assert len(reeval.json()["daily_verification_series"]) >= 7

        # 4. RBAC negative test: Viewer can read/simulate, denied on mutations
        viewer_email = _email("s7-viewer")
        reg_v = await client.post(
            "/api/v1/auth/register",
            json={
                "email": viewer_email,
                "password": "ViewerPass#2026",
                "full_name": "Demo Viewer",
                "organization_name": "Viewer Placeholder",
            },
        )
        assert reg_v.status_code == 201
        add_v = await client.post(
            "/api/v1/organizations/members",
            headers=headers_a,
            json={"email": viewer_email, "role_name": "viewer"},
        )
        assert add_v.status_code == 201
        viewer_headers = {
            "Authorization": f"Bearer {reg_v.json()['access_token']}",
            "X-Organization-Id": str(org_a),
        }
        assert (
            await client.get("/api/v1/optimization/recommendations", headers=viewer_headers)
        ).status_code == 200
        assert (
            await client.post(
                "/api/v1/optimization/simulate",
                headers=viewer_headers,
                json={"base_period_days": 30},
            )
        ).status_code == 200
        assert (
            await client.post(
                "/api/v1/optimization/scenarios",
                headers=viewer_headers,
                json={"name": "Blocked", "base_period_days": 30},
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/optimization/recommendations/{rec_id}",
                headers=viewer_headers,
                json={"status": "rejected"},
            )
        ).status_code == 403
        assert (
            await client.post(
                f"/api/v1/savings-ledger/{gp2_ledger['id']}/reevaluate", headers=viewer_headers
            )
        ).status_code == 403

        # 5. Cross-tenant isolation via API
        assert (await client.get("/api/v1/optimization/recommendations", headers=headers_b)).json()[
            "total_count"
        ] == 0
        assert (await client.get("/api/v1/savings-ledger", headers=headers_b)).json()[
            "total_count"
        ] == 0
        assert (
            await client.get(f"/api/v1/optimization/recommendations/{rec_id}", headers=headers_b)
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/savings-ledger/{gp2_ledger['id']}", headers=headers_b)
        ).status_code == 404

        # 6. Direct SQL RLS probe as least-privilege cloudpulse_app
        async with session_factory() as rls_sess:
            unset_scen = (
                await rls_sess.execute(text("SELECT COUNT(*) FROM simulation_scenarios"))
            ).scalar_one()
            unset_ledg = (
                await rls_sess.execute(text("SELECT COUNT(*) FROM savings_ledger"))
            ).scalar_one()
            assert unset_scen == 0
            assert unset_ledg == 0

            await set_tenant_context(rls_sess, org_b)
            b_scen = (
                await rls_sess.execute(
                    text("SELECT COUNT(*) FROM simulation_scenarios WHERE id = :sid"),
                    {"sid": uuid.UUID(scen_id)},
                )
            ).scalar_one()
            b_ledg = (
                await rls_sess.execute(
                    text("SELECT COUNT(*) FROM savings_ledger WHERE id = :lid"),
                    {"lid": uuid.UUID(gp2_ledger["id"])},
                )
            ).scalar_one()
            assert b_scen == 0
            assert b_ledg == 0

            with pytest.raises(DBAPIError):
                await rls_sess.execute(
                    text(
                        """
                        INSERT INTO savings_ledger (
                            organization_id, record_stage, verification_status,
                            provider_key, service_name, baseline_window_start,
                            baseline_window_end, baseline_daily_effective,
                            baseline_monthly_effective, expected_monthly_savings,
                            evidence_source, attribution_methodology
                        ) VALUES (
                            :org_a, 'identified', 'pending', 'aws', 'EC2',
                            '2026-01-01', '2026-01-14', 10, 300, 50, 'billing_only', 'probe'
                        )
                        """
                    ),
                    {"org_a": org_a},
                )
    finally:
        await engine.dispose()
