import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ForbiddenError, NotFoundError
from app.dependencies.auth import TenantContext
from app.modules.audit import service as audit_service
from app.modules.forecasting import repository
from app.modules.forecasting.budgets import compute_budget_period, evaluate_budget_performance
from app.modules.forecasting.engine import fill_daily_history, generate_cost_forecast
from app.modules.forecasting.models import Budget, BudgetAlert, ForecastObservation, ForecastRun
from app.modules.forecasting.schemas import (
    AlertTriageRequest,
    BudgetAlertListResponse,
    BudgetAlertOut,
    BudgetListResponse,
    BudgetOut,
    BudgetPerformanceItem,
    CostMetric,
    CreateBudgetRequest,
    ForecastAccuracyResponse,
    ForecastDetailResponse,
    ForecastGranularity,
    ForecastHistoryListResponse,
    ForecastPointOut,
    ForecastRunOut,
    ForecastScopeType,
    ForecastVsBudgetComparisonItem,
    ForecastVsBudgetResponse,
    GenerateForecastRequest,
    HistoricalDailyPoint,
    ModelBacktestComparison,
    MonthlyForecastBucket,
    UpdateBudgetRequest,
)
from app.modules.organizations import repository as org_repository


async def _get_org_currency(session: AsyncSession, org_id: uuid.UUID) -> str:
    org = await org_repository.get_organization_by_id(session, org_id)
    return str(org.reporting_currency).strip().upper() if org else "USD"


def _to_run_out(run: ForecastRun) -> ForecastRunOut:
    return ForecastRunOut(
        id=run.id,
        scope_type=run.scope_type,
        scope_ref=run.scope_ref,
        cost_metric=run.cost_metric,
        granularity=run.granularity,
        currency=str(run.currency).strip(),
        status=run.status,
        model_name=run.model_name,
        model_version=run.model_version,
        training_window_start=run.training_window_start,
        training_window_end=run.training_window_end,
        history_days_used=run.history_days_used,
        forecast_horizon_days=run.forecast_horizon_days,
        backtest_mae=run.backtest_mae,
        backtest_wape_pct=run.backtest_wape,
        backtest_bias=run.backtest_bias,
        interval_coverage_pct=run.interval_coverage_pct,
        model_comparison=[ModelBacktestComparison(**m) for m in (run.model_comparison or [])],
        limitations=run.limitations,
        data_freshness=run.data_freshness,
        generated_at=run.generated_at,
    )


def _to_budget_out(b: Budget) -> BudgetOut:
    return BudgetOut(
        id=b.id,
        name=b.name,
        scope_type=b.scope_type,
        scope_ref=b.scope_ref,
        period_type=b.period_type,
        cost_metric=b.cost_metric,
        amount_limit=b.amount_limit,
        currency=str(b.currency).strip(),
        alert_thresholds=[int(t) for t in (b.alert_thresholds or [80, 100])],
        is_active=b.is_active,
        created_at=b.created_at,
        updated_at=b.updated_at,
    )


def _to_alert_out(a: BudgetAlert) -> BudgetAlertOut:
    return BudgetAlertOut(
        id=a.id,
        budget_id=a.budget_id,
        period_start=a.period_start,
        period_end=a.period_end,
        threshold_pct=a.threshold_pct,
        trigger_type=a.trigger_type,
        actual_spend=a.actual_spend,
        projected_spend=a.projected_spend,
        utilization_pct=a.utilization_pct,
        status=a.status,
        message=a.message,
        created_at=a.created_at,
    )


def _build_monthly_summary(obs: list[ForecastPointOut]) -> list[MonthlyForecastBucket]:
    buckets: dict[date, tuple[int, Decimal, Decimal, Decimal]] = {}
    for pt in obs:
        m = pt.target_date.replace(day=1)
        cnt, p10, p50, p90 = buckets.get(m, (0, Decimal("0"), Decimal("0"), Decimal("0")))
        buckets[m] = (cnt + 1, p10 + pt.p10_cost, p50 + pt.p50_cost, p90 + pt.p90_cost)
    return [
        MonthlyForecastBucket(
            month_start=m,
            days_count=cnt,
            p10_total=p10.quantize(Decimal("0.000001")),
            p50_total=p50.quantize(Decimal("0.000001")),
            p90_total=p90.quantize(Decimal("0.000001")),
        )
        for m, (cnt, p10, p50, p90) in sorted(buckets.items())
    ]


async def _compute_stateless_forecast(
    session: AsyncSession,
    tenant: TenantContext,
    payload: GenerateForecastRequest,
) -> ForecastDetailResponse:
    currency = await _get_org_currency(session, tenant.organization_id)
    raw_history = await repository.fetch_scoped_daily_history(
        session,
        organization_id=tenant.organization_id,
        scope_type=payload.scope_type,
        scope_ref=payload.scope_ref,
        cost_metric=payload.cost_metric,
    )
    result = generate_cost_forecast(
        raw_history=raw_history,
        horizon_days=payload.horizon_days,
        granularity=payload.granularity,
    )
    freshness = (
        f"Training window {result.training_window_start} to {result.training_window_end} "
        f"({result.history_days_used} days)"
        if result.training_window_start and result.training_window_end
        else "No ingested billing history"
    )
    obs_out = [
        ForecastPointOut(
            target_date=pt.target_date, p10_cost=pt.p10, p50_cost=pt.p50, p90_cost=pt.p90
        )
        for pt in result.points
    ]
    hist_out = [HistoricalDailyPoint(usage_date=d, cost=c) for d, c in result.filled_history]
    return ForecastDetailResponse(
        forecast=ForecastRunOut(
            id=uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"demo:{tenant.organization_id}:{payload.scope_type}:{payload.scope_ref}:{payload.cost_metric}:{payload.granularity}",
            ),
            scope_type=payload.scope_type,
            scope_ref=payload.scope_ref,
            cost_metric=payload.cost_metric,
            granularity=payload.granularity,
            currency=currency,
            status=result.status,
            model_name=result.model_name,
            model_version=result.model_version,
            training_window_start=result.training_window_start,
            training_window_end=result.training_window_end,
            history_days_used=result.history_days_used,
            forecast_horizon_days=result.forecast_horizon_days,
            backtest_mae=result.backtest_mae,
            backtest_wape_pct=result.backtest_wape_pct,
            backtest_bias=result.backtest_bias,
            interval_coverage_pct=result.interval_coverage_pct,
            model_comparison=result.model_comparison,
            limitations=result.limitations,
            data_freshness=freshness,
            generated_at=datetime.now(UTC),
        ),
        historical_series=hist_out,
        observations=obs_out,
        monthly_summary=_build_monthly_summary(obs_out),
    )


async def generate_forecast(
    session: AsyncSession,
    tenant: TenantContext,
    payload: GenerateForecastRequest,
) -> ForecastDetailResponse:
    if tenant.is_demo:
        raise ForbiddenError("Demo sessions cannot persist new forecast runs.")
    currency = await _get_org_currency(session, tenant.organization_id)
    await repository.acquire_forecast_lock(
        session,
        organization_id=tenant.organization_id,
        scope_type=payload.scope_type,
        scope_ref=payload.scope_ref,
        cost_metric=payload.cost_metric,
        granularity=payload.granularity,
    )

    raw_history = await repository.fetch_scoped_daily_history(
        session,
        organization_id=tenant.organization_id,
        scope_type=payload.scope_type,
        scope_ref=payload.scope_ref,
        cost_metric=payload.cost_metric,
    )

    result = generate_cost_forecast(
        raw_history=raw_history,
        horizon_days=payload.horizon_days,
        granularity=payload.granularity,
    )
    freshness = (
        f"Training window {result.training_window_start} to {result.training_window_end} "
        f"({result.history_days_used} days)"
        if result.training_window_start and result.training_window_end
        else "No ingested billing history"
    )

    run = ForecastRun(
        organization_id=tenant.organization_id,
        scope_type=payload.scope_type,
        scope_ref=payload.scope_ref,
        cost_metric=payload.cost_metric,
        granularity=payload.granularity,
        currency=currency,
        status=result.status,
        model_name=result.model_name,
        model_version=result.model_version,
        training_window_start=result.training_window_start,
        training_window_end=result.training_window_end,
        history_days_used=result.history_days_used,
        forecast_horizon_days=result.forecast_horizon_days,
        backtest_mae=result.backtest_mae,
        backtest_wape=result.backtest_wape_pct,
        backtest_bias=result.backtest_bias,
        interval_coverage_pct=result.interval_coverage_pct,
        model_comparison=[m.model_dump(mode="json") for m in result.model_comparison],
        limitations=result.limitations,
        data_freshness=freshness,
    )
    obs_models = [
        ForecastObservation(
            organization_id=tenant.organization_id,
            target_date=pt.target_date,
            p10_cost=pt.p10,
            p50_cost=pt.p50,
            p90_cost=pt.p90,
        )
        for pt in result.points
    ]
    await repository.create_forecast_run(session, run=run, observations=obs_models)

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="forecast.generated",
        resource_type="forecast",
        resource_id=str(run.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "scope_type": payload.scope_type,
            "scope_ref": payload.scope_ref,
            "granularity": payload.granularity,
            "horizon_days": payload.horizon_days,
            "status": result.status,
            "model_name": result.model_name,
        },
    )

    obs_out = [
        ForecastPointOut(
            target_date=pt.target_date, p10_cost=pt.p10, p50_cost=pt.p50, p90_cost=pt.p90
        )
        for pt in result.points
    ]
    hist_out = [HistoricalDailyPoint(usage_date=d, cost=c) for d, c in result.filled_history]
    detail = ForecastDetailResponse(
        forecast=_to_run_out(run),
        historical_series=hist_out,
        observations=obs_out,
        monthly_summary=_build_monthly_summary(obs_out),
    )
    await session.commit()
    return detail


async def get_latest_or_generate_forecast(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    scope_type: ForecastScopeType,
    scope_ref: str,
    cost_metric: CostMetric,
    granularity: ForecastGranularity,
    horizon_days: int,
) -> ForecastDetailResponse:
    run = await repository.get_latest_forecast(
        session,
        organization_id=tenant.organization_id,
        scope_type=scope_type,
        scope_ref=scope_ref,
        cost_metric=cost_metric,
        granularity=granularity,
    )
    if run is None:
        req = GenerateForecastRequest(
            scope_type=scope_type,
            scope_ref=scope_ref,
            cost_metric=cost_metric,
            granularity=granularity,
            horizon_days=horizon_days,
        )
        if tenant.is_demo:
            return await _compute_stateless_forecast(session, tenant, req)
        return await generate_forecast(session, tenant, req)
    return await get_forecast_detail(session, tenant, run.id)


async def get_forecast_detail(
    session: AsyncSession, tenant: TenantContext, forecast_id: uuid.UUID
) -> ForecastDetailResponse:
    run = await repository.get_forecast_by_id(
        session, organization_id=tenant.organization_id, forecast_id=forecast_id
    )
    if run is None:
        raise NotFoundError("Forecast not found.")

    obs = await repository.get_forecast_observations(
        session, organization_id=tenant.organization_id, forecast_id=run.id
    )
    metric: CostMetric = "billed" if run.cost_metric == "billed" else "effective"
    raw_hist = await repository.fetch_scoped_daily_history(
        session,
        organization_id=tenant.organization_id,
        scope_type=run.scope_type,
        scope_ref=run.scope_ref,
        cost_metric=metric,
    )
    filled = fill_daily_history(raw_hist)
    return ForecastDetailResponse(
        forecast=_to_run_out(run),
        historical_series=[HistoricalDailyPoint(usage_date=d, cost=c) for d, c in filled],
        observations=obs,
        monthly_summary=_build_monthly_summary(obs),
    )


async def list_forecast_history(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    scope_type: str | None,
    scope_ref: str | None,
    limit: int,
    offset: int,
) -> ForecastHistoryListResponse:
    rows, total = await repository.list_forecast_history(
        session,
        organization_id=tenant.organization_id,
        scope_type=scope_type,
        scope_ref=scope_ref,
        limit=limit,
        offset=offset,
    )
    return ForecastHistoryListResponse(
        items=[_to_run_out(r) for r in rows],
        total_count=total,
        limit=limit,
        offset=offset,
    )


async def get_forecast_accuracy(
    session: AsyncSession, tenant: TenantContext, forecast_id: uuid.UUID
) -> ForecastAccuracyResponse:
    run = await repository.get_forecast_by_id(
        session, organization_id=tenant.organization_id, forecast_id=forecast_id
    )
    if run is None:
        raise NotFoundError("Forecast not found.")
    return ForecastAccuracyResponse(
        forecast_id=run.id,
        model_name=run.model_name,
        model_version=run.model_version,
        training_window_start=run.training_window_start,
        training_window_end=run.training_window_end,
        history_days_used=run.history_days_used,
        mae=run.backtest_mae,
        wape_pct=run.backtest_wape,
        bias=run.backtest_bias,
        interval_coverage_pct=run.interval_coverage_pct,
        model_comparison=[ModelBacktestComparison(**m) for m in (run.model_comparison or [])],
        limitations=run.limitations,
    )


async def _evaluate_budget_item(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    budget: Budget,
    anchor_date: date,
    persist_alerts: bool,
) -> BudgetPerformanceItem:
    metric: CostMetric = "billed" if budget.cost_metric == "billed" else "effective"
    p_start, p_end = compute_budget_period(anchor_date, budget.period_type)
    actual_rows = await repository.fetch_scoped_daily_history(
        session,
        organization_id=organization_id,
        scope_type=budget.scope_type,
        scope_ref=budget.scope_ref,
        cost_metric=metric,
        start_date=p_start,
        end_date=min(anchor_date, p_end),
    )

    fc_run = await repository.get_latest_daily_forecast_for_scope(
        session,
        organization_id=organization_id,
        scope_type=budget.scope_type,
        scope_ref=budget.scope_ref,
        cost_metric=metric,
    )
    fc_points: list[tuple[date, Decimal, Decimal, Decimal]] | None = None
    fc_limit_note: str | None = None
    if fc_run is not None:
        obs = await repository.get_forecast_observations(
            session, organization_id=organization_id, forecast_id=fc_run.id
        )
        fc_points = [(o.target_date, o.p10_cost, o.p50_cost, o.p90_cost) for o in obs]
        fc_limit_note = fc_run.limitations
    else:
        fc_limit_note = (
            "No completed daily forecast found for this budget scope yet; generate a forecast to "
            "view P50/P90 end-of-period projections."
        )

    ev = evaluate_budget_performance(
        budget=budget,
        as_of_date=anchor_date,
        actual_daily_rows=actual_rows,
        forecast_daily_points=fc_points,
    )

    if persist_alerts and budget.is_active:
        for thr, trig_type, util_pct, msg in ev.triggered_alerts:
            await repository.upsert_budget_alert(
                session,
                organization_id=organization_id,
                budget_id=budget.id,
                period_start=ev.period_start,
                period_end=ev.period_end,
                threshold_pct=thr,
                trigger_type=trig_type,
                actual_spend=ev.actual_spend,
                projected_spend=ev.projected_period_p50 or ev.actual_spend,
                utilization_pct=util_pct,
                message=msg,
            )

    return BudgetPerformanceItem(
        budget=_to_budget_out(budget),
        period_start=ev.period_start,
        period_end=ev.period_end,
        actual_spend=ev.actual_spend,
        remaining_budget=ev.remaining_budget,
        utilization_pct=ev.utilization_pct,
        daily_burn_rate=ev.daily_burn_rate,
        projected_period_p50=ev.projected_period_p50,
        projected_period_p90=ev.projected_period_p90,
        forecast_vs_budget_delta_p50=ev.forecast_vs_budget_delta_p50,
        estimated_exhaustion_date=ev.estimated_exhaustion_date,
        status_indicator=ev.status_indicator,
        forecast_limitations=fc_limit_note,
    )


async def create_budget(
    session: AsyncSession, tenant: TenantContext, payload: CreateBudgetRequest
) -> BudgetPerformanceItem:
    currency = await _get_org_currency(session, tenant.organization_id)
    cleaned_thresholds = sorted(
        {int(t) for t in payload.alert_thresholds if 1 <= int(t) <= 500}
    ) or [80, 100]
    budget = Budget(
        organization_id=tenant.organization_id,
        name=payload.name.strip(),
        scope_type=payload.scope_type,
        scope_ref=payload.scope_ref.strip() or "all",
        period_type=payload.period_type,
        cost_metric=payload.cost_metric,
        amount_limit=payload.amount_limit.quantize(Decimal("0.000001")),
        currency=currency,
        alert_thresholds=cleaned_thresholds,
        is_active=True,
        created_by=tenant.user.id,
    )
    session.add(budget)
    await session.flush()
    await session.refresh(budget)

    latest = await repository.get_latest_billing_date(session, tenant.organization_id)
    anchor = latest or date.today()
    perf = await _evaluate_budget_item(
        session,
        organization_id=tenant.organization_id,
        budget=budget,
        anchor_date=anchor,
        persist_alerts=True,
    )
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="budget.created",
        resource_type="budget",
        resource_id=str(budget.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "name": budget.name,
            "scope_type": budget.scope_type,
            "scope_ref": budget.scope_ref,
            "amount_limit": str(budget.amount_limit),
        },
    )
    await session.commit()
    return perf


async def update_budget(
    session: AsyncSession,
    tenant: TenantContext,
    budget_id: uuid.UUID,
    payload: UpdateBudgetRequest,
) -> BudgetPerformanceItem:
    budget = await repository.get_budget_by_id(
        session, organization_id=tenant.organization_id, budget_id=budget_id
    )
    if budget is None:
        raise NotFoundError("Budget not found.")

    if payload.name is not None:
        budget.name = payload.name.strip()
    if payload.amount_limit is not None:
        budget.amount_limit = payload.amount_limit.quantize(Decimal("0.000001"))
    if payload.alert_thresholds is not None:
        budget.alert_thresholds = sorted(
            {int(t) for t in payload.alert_thresholds if 1 <= int(t) <= 500}
        ) or [80, 100]
    if payload.is_active is not None:
        budget.is_active = payload.is_active
    budget.updated_at = repository.utcnow_naive_or_aware()

    await session.flush()
    await session.refresh(budget)

    latest = await repository.get_latest_billing_date(session, tenant.organization_id)
    anchor = latest or date.today()
    perf = await _evaluate_budget_item(
        session,
        organization_id=tenant.organization_id,
        budget=budget,
        anchor_date=anchor,
        persist_alerts=True,
    )
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="budget.updated",
        resource_type="budget",
        resource_id=str(budget.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"amount_limit": str(budget.amount_limit), "is_active": budget.is_active},
    )
    await session.commit()
    return perf


async def delete_budget(session: AsyncSession, tenant: TenantContext, budget_id: uuid.UUID) -> None:
    budget = await repository.get_budget_by_id(
        session, organization_id=tenant.organization_id, budget_id=budget_id
    )
    if budget is None:
        raise NotFoundError("Budget not found.")
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="budget.deleted",
        resource_type="budget",
        resource_id=str(budget.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"name": budget.name},
    )
    await session.delete(budget)
    await session.commit()


async def list_budgets_with_performance(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    as_of_date: date | None,
    active_only: bool,
    limit: int,
    offset: int,
) -> BudgetListResponse:
    rows, total = await repository.list_budgets(
        session,
        organization_id=tenant.organization_id,
        active_only=active_only,
        limit=limit,
        offset=offset,
    )
    anchor = (
        as_of_date
        or (await repository.get_latest_billing_date(session, tenant.organization_id))
        or date.today()
    )
    items = [
        await _evaluate_budget_item(
            session,
            organization_id=tenant.organization_id,
            budget=b,
            anchor_date=anchor,
            persist_alerts=False,
        )
        for b in rows
    ]
    return BudgetListResponse(items=items, total_count=total, limit=limit, offset=offset)


async def evaluate_all_budgets(
    session: AsyncSession, tenant: TenantContext, *, as_of_date: date | None
) -> BudgetListResponse:
    rows, total = await repository.list_budgets(
        session,
        organization_id=tenant.organization_id,
        active_only=True,
        limit=200,
        offset=0,
    )
    anchor = (
        as_of_date
        or (await repository.get_latest_billing_date(session, tenant.organization_id))
        or date.today()
    )
    items = [
        await _evaluate_budget_item(
            session,
            organization_id=tenant.organization_id,
            budget=b,
            anchor_date=anchor,
            persist_alerts=True,
        )
        for b in rows
    ]
    await session.commit()
    return BudgetListResponse(items=items, total_count=total, limit=200, offset=0)


async def list_budget_alerts(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    status: str | None,
    budget_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> BudgetAlertListResponse:
    rows, total = await repository.list_budget_alerts(
        session,
        organization_id=tenant.organization_id,
        status=status,
        budget_id=budget_id,
        limit=limit,
        offset=offset,
    )
    return BudgetAlertListResponse(
        items=[_to_alert_out(a) for a in rows],
        total_count=total,
        limit=limit,
        offset=offset,
    )


async def triage_budget_alert(
    session: AsyncSession,
    tenant: TenantContext,
    alert_id: uuid.UUID,
    payload: AlertTriageRequest,
) -> BudgetAlertOut:
    alert = await repository.get_budget_alert_by_id(
        session, organization_id=tenant.organization_id, alert_id=alert_id
    )
    if alert is None:
        raise NotFoundError("Budget alert not found.")
    prev = alert.status
    alert.status = payload.status
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="budget_alert.triaged",
        resource_type="budget_alert",
        resource_id=str(alert.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"from": prev, "to": payload.status},
    )
    await session.flush()
    out = _to_alert_out(alert)
    await session.commit()
    return out


async def compare_forecast_vs_budget(
    session: AsyncSession, tenant: TenantContext, *, as_of_date: date | None
) -> ForecastVsBudgetResponse:
    currency = await _get_org_currency(session, tenant.organization_id)
    rows, _ = await repository.list_budgets(
        session, organization_id=tenant.organization_id, active_only=True, limit=100, offset=0
    )
    anchor = (
        as_of_date
        or (await repository.get_latest_billing_date(session, tenant.organization_id))
        or date.today()
    )
    comparisons: list[ForecastVsBudgetComparisonItem] = []

    for b in rows:
        perf = await _evaluate_budget_item(
            session,
            organization_id=tenant.organization_id,
            budget=b,
            anchor_date=anchor,
            persist_alerts=False,
        )
        fc_run = await repository.get_latest_daily_forecast_for_scope(
            session,
            organization_id=tenant.organization_id,
            scope_type=b.scope_type,
            scope_ref=b.scope_ref,
            cost_metric=b.cost_metric,
        )
        p10_total: Decimal | None = None
        if fc_run is not None:
            obs = await repository.get_forecast_observations(
                session, organization_id=tenant.organization_id, forecast_id=fc_run.id
            )
            eff_as_of = min(max(anchor, perf.period_start), perf.period_end)
            rem_p10 = sum(
                (o.p10_cost for o in obs if eff_as_of < o.target_date <= perf.period_end),
                Decimal("0"),
            )
            p10_total = (perf.actual_spend + rem_p10).quantize(Decimal("0.000001"))

        var_amt = perf.forecast_vs_budget_delta_p50
        var_pct = (
            ((var_amt / b.amount_limit) * Decimal("100")).quantize(Decimal("0.0001"))
            if var_amt is not None and b.amount_limit > Decimal("0")
            else None
        )
        comparisons.append(
            ForecastVsBudgetComparisonItem(
                budget_id=b.id,
                budget_name=b.name,
                scope_type=b.scope_type,
                scope_ref=b.scope_ref,
                period_start=perf.period_start,
                period_end=perf.period_end,
                amount_limit=b.amount_limit,
                actual_to_date=perf.actual_spend,
                forecast_p10_period_total=p10_total,
                forecast_p50_period_total=perf.projected_period_p50,
                forecast_p90_period_total=perf.projected_period_p90,
                p50_variance_amount=var_amt,
                p50_variance_pct=var_pct,
                forecast_available=perf.projected_period_p50 is not None,
                note=perf.forecast_limitations or "",
                metadata={
                    "status_indicator": perf.status_indicator,
                    "daily_burn_rate": str(perf.daily_burn_rate),
                    "estimated_exhaustion_date": (
                        perf.estimated_exhaustion_date.isoformat()
                        if perf.estimated_exhaustion_date
                        else None
                    ),
                },
            )
        )

    return ForecastVsBudgetResponse(currency=currency, items=comparisons)
