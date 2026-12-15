import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, String, bindparam, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.intelligence.models import OptimizationRecommendation
from app.modules.optimization.engine import ZERO, OptimizationDraft, q6
from app.modules.optimization.models import SavingsLedgerEntry, SimulationScenario
from app.modules.optimization.simulator import BaselineCostBucket
from app.modules.organizations.models import Organization

_SIM_BASELINE_SQL = text(
    """
    SELECT
        provider_key,
        service_category,
        service_name,
        charge_category,
        (
            LOWER(COALESCE(tags->>'env', tags->>'environment', ''))
            IN ('dev', 'development', 'staging', 'stage', 'test', 'qa', 'sandbox')
        ) AS is_nonprod,
        COALESCE(SUM(billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(effective_cost_normalized), 0) AS effective_cost
    FROM canonical_cost_records
    WHERE organization_id = :org_id
      AND is_active_snapshot = true
      AND (charge_period_start AT TIME ZONE 'UTC')::date BETWEEN :start_d AND :end_d
      AND (:provider_key IS NULL OR provider_key = :provider_key)
    GROUP BY
        provider_key,
        service_category,
        service_name,
        charge_category,
        (
            LOWER(COALESCE(tags->>'env', tags->>'environment', ''))
            IN ('dev', 'development', 'staging', 'stage', 'test', 'qa', 'sandbox')
        )
    """
).bindparams(
    bindparam("start_d", type_=Date),
    bindparam("end_d", type_=Date),
    bindparam("provider_key", type_=String),
)

_OBSERVED_DAYS_SQL = text(
    """
    SELECT COUNT(DISTINCT (charge_period_start AT TIME ZONE 'UTC')::date) AS day_count
    FROM canonical_cost_records
    WHERE organization_id = :org_id
      AND is_active_snapshot = true
      AND (charge_period_start AT TIME ZONE 'UTC')::date BETWEEN :start_d AND :end_d
      AND (:provider_key IS NULL OR provider_key = :provider_key)
    """
).bindparams(
    bindparam("start_d", type_=Date),
    bindparam("end_d", type_=Date),
    bindparam("provider_key", type_=String),
)

_SCOPE_DAILY_COST_SQL = text(
    """
    SELECT
        (charge_period_start AT TIME ZONE 'UTC')::date AS usage_date,
        COALESCE(SUM(effective_cost_normalized), 0) AS daily_effective,
        COALESCE(SUM(COALESCE(usage_quantity, 0)), 0) AS daily_quantity
    FROM canonical_cost_records
    WHERE organization_id = :org_id
      AND is_active_snapshot = true
      AND (charge_period_start AT TIME ZONE 'UTC')::date BETWEEN :start_d AND :end_d
      AND (:provider_key = 'multi_cloud' OR provider_key = :provider_key)
      AND (
          (:is_compute_floor = true AND service_category = 'Compute' AND charge_category = 'Usage')
          OR (:is_compute_floor = false AND service_name = :service_name)
      )
      AND (:sub_account_id IS NULL OR sub_account_id = :sub_account_id)
      AND (:resource_id IS NULL OR resource_id = :resource_id)
    GROUP BY (charge_period_start AT TIME ZONE 'UTC')::date
    ORDER BY usage_date ASC
    """
).bindparams(
    bindparam("start_d", type_=Date),
    bindparam("end_d", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("service_name", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("resource_id", type_=String),
)


async def acquire_org_advisory_lock(
    session: AsyncSession, organization_id: uuid.UUID, namespace: str
) -> None:
    lock_key = f"cp_stage7:{namespace}:{organization_id}"
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lk))"),
        {"lk": lock_key},
    )


async def get_org_reporting_currency(session: AsyncSession, organization_id: uuid.UUID) -> str:
    row = (
        await session.execute(
            select(Organization.reporting_currency).where(Organization.id == organization_id)
        )
    ).scalar_one_or_none()
    return str(row or "USD").strip() or "USD"


async def upsert_optimization_recommendations(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    drafts: list[OptimizationDraft],
) -> list[OptimizationRecommendation]:
    if not drafts:
        return []

    saved: list[OptimizationRecommendation] = []
    now_utc = datetime.now(UTC)
    for d in drafts:
        stmt = (
            pg_insert(OptimizationRecommendation)
            .values(
                organization_id=organization_id,
                dedupe_key=d.dedupe_key,
                provider_key=d.provider_key,
                sub_account_id=d.sub_account_id,
                resource_id=d.resource_id,
                service_category=d.service_category,
                service_name=d.service_name,
                recommendation_type=d.recommendation_type,
                optimization_category=d.optimization_category,
                title=d.title,
                rationale=d.explanation,
                confidence_tier=d.confidence_tier,
                confidence_score=d.confidence_score,
                evidence_source=d.evidence_source,
                impact_calculable=d.impact_calculable,
                estimated_monthly_savings=d.estimated_monthly_savings,
                estimated_annual_savings=d.estimated_annual_savings,
                currency=d.currency,
                evidence_payload=d.evidence_payload,
                calculation_methodology=d.calculation_methodology,
                assumptions=d.assumptions,
                implementation_complexity=d.implementation_complexity,
                risk_level=d.risk_level,
                operational_impact=d.operational_impact,
                overlap_group_key=d.overlap_group_key,
                data_freshness=d.data_freshness,
                limitations=d.limitations,
                next_investigation=d.next_investigation,
            )
            .on_conflict_do_update(
                constraint="uq_recs_org_dedupe",
                set_={
                    "service_category": d.service_category,
                    "optimization_category": d.optimization_category,
                    "title": d.title,
                    "rationale": d.explanation,
                    "confidence_tier": d.confidence_tier,
                    "confidence_score": d.confidence_score,
                    "evidence_source": d.evidence_source,
                    "impact_calculable": d.impact_calculable,
                    "estimated_monthly_savings": d.estimated_monthly_savings,
                    "estimated_annual_savings": d.estimated_annual_savings,
                    "evidence_payload": d.evidence_payload,
                    "calculation_methodology": d.calculation_methodology,
                    "assumptions": d.assumptions,
                    "implementation_complexity": d.implementation_complexity,
                    "risk_level": d.risk_level,
                    "operational_impact": d.operational_impact,
                    "overlap_group_key": d.overlap_group_key,
                    "data_freshness": d.data_freshness,
                    "limitations": d.limitations,
                    "next_investigation": d.next_investigation,
                    "updated_at": now_utc,
                },
            )
            .returning(OptimizationRecommendation)
        )
        obj = (await session.execute(stmt)).scalar_one()
        saved.append(obj)
    return saved


async def list_all_org_recommendations(
    session: AsyncSession, *, organization_id: uuid.UUID
) -> list[OptimizationRecommendation]:
    return list(
        (
            await session.execute(
                select(OptimizationRecommendation)
                .where(OptimizationRecommendation.organization_id == organization_id)
                .order_by(
                    OptimizationRecommendation.impact_calculable.desc(),
                    OptimizationRecommendation.confidence_score.desc(),
                    OptimizationRecommendation.estimated_monthly_savings.desc(),
                    OptimizationRecommendation.created_at.desc(),
                )
            )
        )
        .scalars()
        .all()
    )


async def fetch_recommendations_by_ids(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    rec_ids: list[uuid.UUID],
) -> list[OptimizationRecommendation]:
    if not rec_ids:
        return []
    return list(
        (
            await session.execute(
                select(OptimizationRecommendation).where(
                    OptimizationRecommendation.organization_id == organization_id,
                    OptimizationRecommendation.id.in_(rec_ids),
                )
            )
        )
        .scalars()
        .all()
    )


async def fetch_simulation_baseline(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    start_date: date,
    end_date: date,
    provider_key: str | None = None,
) -> tuple[list[BaselineCostBucket], int]:
    res = await session.execute(
        _SIM_BASELINE_SQL,
        {
            "org_id": organization_id,
            "start_d": start_date,
            "end_d": end_date,
            "provider_key": provider_key or None,
        },
    )
    buckets = [
        BaselineCostBucket(
            provider_key=str(r["provider_key"]),
            service_category=str(r["service_category"]),
            service_name=str(r["service_name"]),
            charge_category=str(r["charge_category"]),
            is_nonprod=bool(r["is_nonprod"]),
            billed_cost=Decimal(r["billed_cost"]),
            effective_cost=Decimal(r["effective_cost"]),
        )
        for r in res.mappings().all()
    ]
    days_row = (
        await session.execute(
            _OBSERVED_DAYS_SQL,
            {
                "org_id": organization_id,
                "start_d": start_date,
                "end_d": end_date,
                "provider_key": provider_key or None,
            },
        )
    ).scalar_one()
    return buckets, int(days_row or 0)


async def insert_simulation_scenario(
    session: AsyncSession, scenario: SimulationScenario
) -> SimulationScenario:
    session.add(scenario)
    await session.flush()
    await session.refresh(scenario)
    return scenario


async def list_simulation_scenarios(
    session: AsyncSession, *, organization_id: uuid.UUID, limit: int = 30, offset: int = 0
) -> tuple[list[SimulationScenario], int]:
    rows = list(
        (
            await session.execute(
                select(SimulationScenario)
                .where(SimulationScenario.organization_id == organization_id)
                .order_by(SimulationScenario.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    total = len(
        (
            await session.execute(
                select(SimulationScenario.id).where(
                    SimulationScenario.organization_id == organization_id
                )
            )
        )
        .scalars()
        .all()
    )
    return rows, total


async def get_simulation_scenario(
    session: AsyncSession, *, organization_id: uuid.UUID, scenario_id: uuid.UUID
) -> SimulationScenario | None:
    return (
        await session.execute(
            select(SimulationScenario).where(
                SimulationScenario.organization_id == organization_id,
                SimulationScenario.id == scenario_id,
            )
        )
    ).scalar_one_or_none()


async def fetch_scope_daily_series(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    provider_key: str,
    service_name: str,
    sub_account_id: str | None,
    resource_id: str | None,
    start_date: date,
    end_date: date,
) -> list[tuple[date, Decimal, Decimal]]:
    is_compute_floor = service_name == "Compute (On-Demand Floor)"
    res = await session.execute(
        _SCOPE_DAILY_COST_SQL,
        {
            "org_id": organization_id,
            "start_d": start_date,
            "end_d": end_date,
            "provider_key": provider_key,
            "is_compute_floor": is_compute_floor,
            "service_name": service_name,
            "sub_account_id": sub_account_id,
            "resource_id": resource_id,
        },
    )
    return [
        (r["usage_date"], q6(Decimal(r["daily_effective"])), Decimal(r["daily_quantity"]))
        for r in res.mappings().all()
    ]


async def get_ledger_by_recommendation_id(
    session: AsyncSession, *, organization_id: uuid.UUID, rec_id: uuid.UUID
) -> SavingsLedgerEntry | None:
    return (
        await session.execute(
            select(SavingsLedgerEntry).where(
                SavingsLedgerEntry.organization_id == organization_id,
                SavingsLedgerEntry.recommendation_id == rec_id,
            )
        )
    ).scalar_one_or_none()


async def get_ledger_entry(
    session: AsyncSession, *, organization_id: uuid.UUID, ledger_id: uuid.UUID
) -> SavingsLedgerEntry | None:
    return (
        await session.execute(
            select(SavingsLedgerEntry).where(
                SavingsLedgerEntry.organization_id == organization_id,
                SavingsLedgerEntry.id == ledger_id,
            )
        )
    ).scalar_one_or_none()


async def list_all_ledger_entries(
    session: AsyncSession, *, organization_id: uuid.UUID
) -> list[SavingsLedgerEntry]:
    return list(
        (
            await session.execute(
                select(SavingsLedgerEntry)
                .where(SavingsLedgerEntry.organization_id == organization_id)
                .order_by(
                    SavingsLedgerEntry.realized_savings_to_date.desc(),
                    SavingsLedgerEntry.expected_monthly_savings.desc(),
                    SavingsLedgerEntry.updated_at.desc(),
                )
            )
        )
        .scalars()
        .all()
    )


async def ensure_ledger_for_recommendation(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    rec: OptimizationRecommendation,
    baseline_start: date,
    baseline_end: date,
    baseline_daily_effective: Decimal,
    baseline_monthly_effective: Decimal,
    expected_monthly_savings: Decimal,
    record_stage: str,
    verification_status: str,
    created_by: uuid.UUID | None,
) -> SavingsLedgerEntry:
    now_utc = datetime.now(UTC)
    target_filter: dict[str, Any] = {
        "provider_key": rec.provider_key,
        "sub_account_id": rec.sub_account_id,
        "service_name": rec.service_name,
        "resource_id": rec.resource_id,
    }
    methodology = (
        rec.calculation_methodology
        or "Counterfactual daily spend delta vs. immutable 14-day pre-action baseline."
    )
    stmt = (
        pg_insert(SavingsLedgerEntry)
        .values(
            organization_id=organization_id,
            recommendation_id=rec.id,
            record_stage=record_stage,
            verification_status=verification_status,
            provider_key=rec.provider_key,
            service_name=rec.service_name,
            sub_account_id=rec.sub_account_id,
            resource_id=rec.resource_id,
            target_scope_filter=target_filter,
            currency=rec.currency,
            baseline_window_start=baseline_start,
            baseline_window_end=baseline_end,
            baseline_daily_effective=q6(baseline_daily_effective),
            baseline_monthly_effective=q6(baseline_monthly_effective),
            expected_monthly_savings=q6(expected_monthly_savings),
            evidence_source=rec.evidence_source,
            attribution_methodology=methodology,
            overlap_group_key=rec.overlap_group_key,
            created_by=created_by,
        )
        .on_conflict_do_update(
            constraint="uq_savings_ledger_rec",
            set_={
                "expected_monthly_savings": q6(expected_monthly_savings),
                "evidence_source": rec.evidence_source,
                "overlap_group_key": rec.overlap_group_key,
                "updated_at": now_utc,
            },
        )
        .returning(SavingsLedgerEntry)
    )
    return (await session.execute(stmt)).scalar_one()


async def compute_baseline_snapshot_for_rec(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    rec: OptimizationRecommendation,
    anchor_date: date,
) -> tuple[date, date, Decimal, Decimal, Decimal]:
    """Compute [anchor - 14d, anchor - 1d] baseline daily effective & quantity."""
    b_start = anchor_date - timedelta(days=14)
    b_end = anchor_date - timedelta(days=1)
    rows = await fetch_scope_daily_series(
        session,
        organization_id=organization_id,
        provider_key=rec.provider_key,
        service_name=rec.service_name,
        sub_account_id=rec.sub_account_id,
        resource_id=rec.resource_id,
        start_date=b_start,
        end_date=b_end,
    )
    if not rows:
        # Fallback if action date predates or matches window start: inspect prior available 14 days
        proj = ZERO
        if isinstance(rec.evidence_payload, dict) and rec.evidence_payload.get(
            "projected_30d_spend"
        ):
            try:
                proj = Decimal(str(rec.evidence_payload["projected_30d_spend"]))
            except Exception:
                proj = ZERO
        daily = q6(proj / Decimal("30")) if proj > ZERO else ZERO
        return b_start, b_end, daily, q6(proj), ZERO

    total_cost = sum((r[1] for r in rows), ZERO)
    total_qty = sum((r[2] for r in rows), ZERO)
    n = Decimal(len(rows))
    daily_eff = q6(total_cost / n)
    daily_qty = (total_qty / n).quantize(Decimal("0.0001"))
    monthly_eff = q6(daily_eff * Decimal("30"))
    return b_start, b_end, daily_eff, monthly_eff, daily_qty
