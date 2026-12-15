import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import Date, String, bindparam, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.forecasting.models import Budget, BudgetAlert, ForecastObservation, ForecastRun
from app.modules.forecasting.schemas import CostMetric, ForecastPointOut

_HISTORICAL_DAILY_BY_SCOPE_SQL = text(
    """
    SELECT
        usage_date,
        COALESCE(
            SUM(
                CASE WHEN :cost_metric = 'billed'
                     THEN billed_cost_normalized
                     ELSE effective_cost_normalized
                END
            ),
            0
        ) AS total_cost
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:start_date IS NULL OR usage_date >= :start_date)
      AND (:end_date IS NULL OR usage_date <= :end_date)
      AND (
          :scope_type = 'organization'
          OR (:scope_type = 'provider' AND provider_key = :scope_ref)
          OR (:scope_type = 'service' AND service_name = :scope_ref)
          OR (:scope_type = 'cost_center' AND CAST(cost_center_id AS TEXT) = :scope_ref)
      )
    GROUP BY usage_date
    ORDER BY usage_date ASC
    """
).bindparams(
    bindparam("cost_metric", type_=String),
    bindparam("start_date", type_=Date),
    bindparam("end_date", type_=Date),
    bindparam("scope_type", type_=String),
    bindparam("scope_ref", type_=String),
)

_LATEST_BILLING_DATE_SQL = text(
    """
    SELECT MAX(usage_date) FROM cost_daily_rollups WHERE organization_id = :org_id
    """
)

_DISTINCT_SCOPES_SQL = text(
    """
    SELECT
        ARRAY_AGG(DISTINCT provider_key ORDER BY provider_key) AS providers,
        ARRAY_AGG(DISTINCT service_name ORDER BY service_name) AS services
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
    """
)

_COST_CENTERS_SQL = text(
    """
    SELECT id, name, code
    FROM cost_centers
    WHERE organization_id = :org_id
    ORDER BY name ASC
    """
)


async def acquire_forecast_lock(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    scope_type: str,
    scope_ref: str,
    cost_metric: str,
    granularity: str,
) -> None:
    lock_key = f"{organization_id}:fc:{scope_type}:{scope_ref}:{cost_metric}:{granularity}"
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lk))"),
        {"lk": lock_key},
    )


async def fetch_scoped_daily_history(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    scope_type: str,
    scope_ref: str,
    cost_metric: CostMetric = "effective",
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[tuple[date, Decimal]]:
    res = await session.execute(
        _HISTORICAL_DAILY_BY_SCOPE_SQL,
        {
            "org_id": organization_id,
            "cost_metric": cost_metric,
            "start_date": start_date,
            "end_date": end_date,
            "scope_type": scope_type,
            "scope_ref": scope_ref,
        },
    )
    return [(r["usage_date"], Decimal(r["total_cost"])) for r in res.mappings().all()]


async def get_latest_billing_date(session: AsyncSession, organization_id: uuid.UUID) -> date | None:
    val = (
        await session.execute(_LATEST_BILLING_DATE_SQL, {"org_id": organization_id})
    ).scalar_one_or_none()
    return val if isinstance(val, date) else None


async def get_available_scopes(
    session: AsyncSession, organization_id: uuid.UUID
) -> dict[str, object]:
    res = await session.execute(_DISTINCT_SCOPES_SQL, {"org_id": organization_id})
    row = res.mappings().one()
    cc_rows = (
        (await session.execute(_COST_CENTERS_SQL, {"org_id": organization_id})).mappings().all()
    )
    latest = await get_latest_billing_date(session, organization_id)
    return {
        "latest_billing_date": latest.isoformat() if latest else None,
        "providers": list(row["providers"] or []),
        "services": list(row["services"] or []),
        "cost_centers": [
            {"id": str(c["id"]), "name": str(c["name"]), "code": str(c["code"])} for c in cc_rows
        ],
    }


async def create_forecast_run(
    session: AsyncSession,
    *,
    run: ForecastRun,
    observations: list[ForecastObservation],
) -> ForecastRun:
    session.add(run)
    await session.flush()
    for obs in observations:
        obs.forecast_id = run.id
        session.add(obs)
    await session.flush()
    return run


async def get_latest_forecast(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    scope_type: str,
    scope_ref: str,
    cost_metric: str,
    granularity: str,
) -> ForecastRun | None:
    stmt = (
        select(ForecastRun)
        .where(
            ForecastRun.organization_id == organization_id,
            ForecastRun.scope_type == scope_type,
            ForecastRun.scope_ref == scope_ref,
            ForecastRun.cost_metric == cost_metric,
            ForecastRun.granularity == granularity,
        )
        .order_by(ForecastRun.generated_at.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_latest_daily_forecast_for_scope(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    scope_type: str,
    scope_ref: str,
    cost_metric: str,
) -> ForecastRun | None:
    stmt = (
        select(ForecastRun)
        .where(
            ForecastRun.organization_id == organization_id,
            ForecastRun.scope_type == scope_type,
            ForecastRun.scope_ref == scope_ref,
            ForecastRun.cost_metric == cost_metric,
            ForecastRun.granularity == "daily",
            ForecastRun.status == "completed",
        )
        .order_by(ForecastRun.generated_at.desc())
        .limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_forecast_by_id(
    session: AsyncSession, *, organization_id: uuid.UUID, forecast_id: uuid.UUID
) -> ForecastRun | None:
    return (
        await session.execute(
            select(ForecastRun).where(
                ForecastRun.organization_id == organization_id, ForecastRun.id == forecast_id
            )
        )
    ).scalar_one_or_none()


async def get_forecast_observations(
    session: AsyncSession, *, organization_id: uuid.UUID, forecast_id: uuid.UUID
) -> list[ForecastPointOut]:
    rows = (
        (
            await session.execute(
                select(ForecastObservation)
                .where(
                    ForecastObservation.organization_id == organization_id,
                    ForecastObservation.forecast_id == forecast_id,
                )
                .order_by(ForecastObservation.target_date.asc())
            )
        )
        .scalars()
        .all()
    )
    return [
        ForecastPointOut(
            target_date=r.target_date,
            p10_cost=r.p10_cost,
            p50_cost=r.p50_cost,
            p90_cost=r.p90_cost,
        )
        for r in rows
    ]


async def list_forecast_history(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    scope_type: str | None = None,
    scope_ref: str | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[ForecastRun], int]:
    filters = [ForecastRun.organization_id == organization_id]
    if scope_type:
        filters.append(ForecastRun.scope_type == scope_type)
    if scope_ref:
        filters.append(ForecastRun.scope_ref == scope_ref)

    rows = list(
        (
            await session.execute(
                select(ForecastRun)
                .where(*filters)
                .order_by(ForecastRun.generated_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    total_rows = (await session.execute(select(ForecastRun.id).where(*filters))).scalars().all()
    return rows, len(list(total_rows))


async def list_budgets(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    active_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Budget], int]:
    filters = [Budget.organization_id == organization_id]
    if active_only:
        filters.append(Budget.is_active.is_(True))

    rows = list(
        (
            await session.execute(
                select(Budget)
                .where(*filters)
                .order_by(Budget.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    total = len(list((await session.execute(select(Budget.id).where(*filters))).scalars().all()))
    return rows, total


async def get_budget_by_id(
    session: AsyncSession, *, organization_id: uuid.UUID, budget_id: uuid.UUID
) -> Budget | None:
    return (
        await session.execute(
            select(Budget).where(Budget.organization_id == organization_id, Budget.id == budget_id)
        )
    ).scalar_one_or_none()


async def upsert_budget_alert(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    budget_id: uuid.UUID,
    period_start: date,
    period_end: date,
    threshold_pct: int,
    trigger_type: str,
    actual_spend: Decimal,
    projected_spend: Decimal,
    utilization_pct: Decimal,
    message: str,
) -> BudgetAlert:
    stmt = (
        pg_insert(BudgetAlert)
        .values(
            organization_id=organization_id,
            budget_id=budget_id,
            period_start=period_start,
            period_end=period_end,
            threshold_pct=threshold_pct,
            trigger_type=trigger_type,
            actual_spend=actual_spend,
            projected_spend=projected_spend,
            utilization_pct=utilization_pct,
            status="open",
            message=message,
        )
        .on_conflict_do_update(
            constraint="uq_budget_alert_period_threshold",
            set_={
                "actual_spend": actual_spend,
                "projected_spend": projected_spend,
                "utilization_pct": utilization_pct,
                "message": message,
            },
        )
        .returning(BudgetAlert)
    )
    return (await session.execute(stmt)).scalar_one()


async def list_budget_alerts(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    status: str | None = None,
    budget_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[BudgetAlert], int]:
    filters = [BudgetAlert.organization_id == organization_id]
    if status:
        filters.append(BudgetAlert.status == status)
    if budget_id:
        filters.append(BudgetAlert.budget_id == budget_id)

    rows = list(
        (
            await session.execute(
                select(BudgetAlert)
                .where(*filters)
                .order_by(BudgetAlert.created_at.desc(), BudgetAlert.threshold_pct.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    total = len(
        list((await session.execute(select(BudgetAlert.id).where(*filters))).scalars().all())
    )
    return rows, total


async def get_budget_alert_by_id(
    session: AsyncSession, *, organization_id: uuid.UUID, alert_id: uuid.UUID
) -> BudgetAlert | None:
    return (
        await session.execute(
            select(BudgetAlert).where(
                BudgetAlert.organization_id == organization_id, BudgetAlert.id == alert_id
            )
        )
    ).scalar_one_or_none()


def utcnow_naive_or_aware() -> datetime:
    return datetime.now(UTC)
