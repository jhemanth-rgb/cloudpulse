import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import AsyncSessionFactory, set_tenant_context
from app.modules.ingestion.models import BillingImportJob, CanonicalCostRecord


def test_enable_public_demo_flag_blocks_demo_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Confirm enable_public_demo=False blocks demo routes in pre-cutover environments."""
    import app.modules.demo.router as demo_router_mod

    fake_settings = get_settings().model_copy(update={"enable_public_demo": False})
    monkeypatch.setattr(demo_router_mod, "get_settings", lambda: fake_settings)

    import asyncio

    from fastapi import HTTPException
    from starlette.requests import Request

    from app.modules.demo.schemas import CreateDemoSessionRequest

    async def _probe() -> None:
        async with AsyncSessionFactory() as s:
            with pytest.raises(Exception) as exc1:
                await demo_router_mod.list_demo_workspaces(session=s)
            assert getattr(exc1.value, "status_code", None) == 403

            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/demo/session",
                "headers": [],
                "client": ("127.0.0.1", 12345),
            }
            req = Request(scope)
            from app.core.redis import get_redis_client

            with pytest.raises((Exception, HTTPException)) as exc2:
                await demo_router_mod.create_demo_session(
                    CreateDemoSessionRequest(workspace_key="startup-aws"),
                    req,
                    session=s,
                    redis=get_redis_client(),
                )
            assert getattr(exc2.value, "status_code", None) == 403

    asyncio.run(_probe())


async def test_partitions_extend_to_2029_and_default_partition_routes(
    client: AsyncClient,
) -> None:
    suf = uuid.uuid4().hex[:8]
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": f"s10-part-{suf}@example.com",
            "password": "StrongPassword!123",
            "full_name": "Partition Tester",
            "organization_name": f"PartOrg {suf}",
        },
    )
    assert reg.status_code == 201
    org_id = uuid.UUID(reg.json()["active_organization_id"])

    async with AsyncSessionFactory() as s:
        p2029 = (
            await s.execute(text("SELECT to_regclass('public.canonical_cost_records_2029_12')"))
        ).scalar_one()
        assert p2029 == "canonical_cost_records_2029_12"

        # Insert far-future record (2031-03-15) into default partition under tenant RLS
        await set_tenant_context(s, org_id)
        job = BillingImportJob(
            organization_id=org_id,
            provider_key="aws",
            billing_period_start=datetime(2031, 3, 1, tzinfo=UTC).date(),
            billing_period_end=datetime(2031, 4, 1, tzinfo=UTC).date(),
            status="completed",
        )
        s.add(job)
        await s.flush()

        rec = CanonicalCostRecord(
            organization_id=org_id,
            import_job_id=job.id,
            raw_file_id=None,
            source_row_ref="s10-default-part-1",
            idempotency_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            billing_period_start=datetime(2031, 3, 1, tzinfo=UTC),
            billing_period_end=datetime(2031, 4, 1, tzinfo=UTC),
            charge_period_start=datetime(2031, 3, 15, tzinfo=UTC),
            charge_period_end=datetime(2031, 3, 16, tzinfo=UTC),
            provider_key="aws",
            billing_account_id="111122223333",
            sub_account_id="444455556666",
            service_category="Compute",
            service_name="AmazonEC2",
            charge_category="Usage",
            billing_currency="USD",
            normalized_currency="USD",
            fx_rate_applied=Decimal("1.00000000"),
            billed_cost=Decimal("10.000000"),
            effective_cost=Decimal("9.000000"),
            billed_cost_normalized=Decimal("10.000000"),
            effective_cost_normalized=Decimal("9.000000"),
            amortization_status="amortized",
        )
        s.add(rec)
        await s.flush()
        cnt = (
            await s.execute(
                text(
                    "SELECT COUNT(*) FROM canonical_cost_records_default "
                    "WHERE organization_id = :oid AND source_row_ref = 's10-default-part-1'"
                ),
                {"oid": str(org_id)},
            )
        ).scalar_one()
        assert cnt == 1
        await s.rollback()
