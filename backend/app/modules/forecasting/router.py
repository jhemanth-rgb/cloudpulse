import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import TenantContext, require_permission
from app.modules.forecasting import repository, service
from app.modules.forecasting.schemas import (
    AlertTriageRequest,
    BudgetAlertListResponse,
    BudgetAlertOut,
    BudgetListResponse,
    BudgetPerformanceItem,
    CostMetric,
    CreateBudgetRequest,
    ForecastAccuracyResponse,
    ForecastDetailResponse,
    ForecastGranularity,
    ForecastHistoryListResponse,
    ForecastScopeType,
    ForecastVsBudgetResponse,
    GenerateForecastRequest,
    UpdateBudgetRequest,
)

forecasting_router = APIRouter(prefix="/forecasting", tags=["Cost Forecasting"])
budgets_router = APIRouter(prefix="/budgets", tags=["Budget Intelligence"])


@forecasting_router.post("/generate", response_model=ForecastDetailResponse)
async def generate_forecast(
    payload: GenerateForecastRequest,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ForecastDetailResponse:
    return await service.generate_forecast(session, tenant, payload)


@forecasting_router.get("/scopes")
async def get_forecast_scopes(
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    return await repository.get_available_scopes(session, tenant.organization_id)


@forecasting_router.get("/history", response_model=ForecastHistoryListResponse)
async def list_forecast_history(
    scope_type: str | None = Query(default=None),
    scope_ref: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ForecastHistoryListResponse:
    return await service.list_forecast_history(
        session,
        tenant,
        scope_type=scope_type,
        scope_ref=scope_ref,
        limit=limit,
        offset=offset,
    )


@forecasting_router.get("/vs-budget", response_model=ForecastVsBudgetResponse)
async def forecast_vs_budget(
    as_of_date: date | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ForecastVsBudgetResponse:
    return await service.compare_forecast_vs_budget(session, tenant, as_of_date=as_of_date)


@forecasting_router.get("", response_model=ForecastDetailResponse)
async def get_latest_forecast(
    scope_type: ForecastScopeType = Query(default="organization"),
    scope_ref: str = Query(default="all"),
    cost_metric: CostMetric = Query(default="effective"),
    granularity: ForecastGranularity = Query(default="daily"),
    horizon_days: int = Query(default=30, ge=7, le=365),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ForecastDetailResponse:
    return await service.get_latest_or_generate_forecast(
        session,
        tenant,
        scope_type=scope_type,
        scope_ref=scope_ref,
        cost_metric=cost_metric,
        granularity=granularity,
        horizon_days=horizon_days,
    )


@forecasting_router.get("/{forecast_id}", response_model=ForecastDetailResponse)
async def get_forecast_by_id(
    forecast_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ForecastDetailResponse:
    return await service.get_forecast_detail(session, tenant, forecast_id)


@forecasting_router.get("/{forecast_id}/accuracy", response_model=ForecastAccuracyResponse)
async def get_forecast_accuracy(
    forecast_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ForecastAccuracyResponse:
    return await service.get_forecast_accuracy(session, tenant, forecast_id)


@budgets_router.get("", response_model=BudgetListResponse)
async def list_budgets(
    as_of_date: date | None = Query(default=None),
    active_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> BudgetListResponse:
    return await service.list_budgets_with_performance(
        session,
        tenant,
        as_of_date=as_of_date,
        active_only=active_only,
        limit=limit,
        offset=offset,
    )


@budgets_router.post("", response_model=BudgetPerformanceItem, status_code=status.HTTP_201_CREATED)
async def create_budget(
    payload: CreateBudgetRequest,
    tenant: TenantContext = Depends(require_permission("budgets:write")),
    session: AsyncSession = Depends(get_db_session),
) -> BudgetPerformanceItem:
    return await service.create_budget(session, tenant, payload)


@budgets_router.post("/evaluate", response_model=BudgetListResponse)
async def evaluate_budgets(
    as_of_date: date | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> BudgetListResponse:
    return await service.evaluate_all_budgets(session, tenant, as_of_date=as_of_date)


@budgets_router.get("/alerts", response_model=BudgetAlertListResponse)
async def list_budget_alerts(
    alert_status: str | None = Query(default=None, alias="status"),
    budget_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> BudgetAlertListResponse:
    return await service.list_budget_alerts(
        session,
        tenant,
        status=alert_status,
        budget_id=budget_id,
        limit=limit,
        offset=offset,
    )


@budgets_router.patch("/alerts/{alert_id}", response_model=BudgetAlertOut)
async def triage_budget_alert(
    alert_id: uuid.UUID,
    payload: AlertTriageRequest,
    tenant: TenantContext = Depends(require_permission("waste:triage")),
    session: AsyncSession = Depends(get_db_session),
) -> BudgetAlertOut:
    return await service.triage_budget_alert(session, tenant, alert_id, payload)


@budgets_router.patch("/{budget_id}", response_model=BudgetPerformanceItem)
async def update_budget(
    budget_id: uuid.UUID,
    payload: UpdateBudgetRequest,
    tenant: TenantContext = Depends(require_permission("budgets:write")),
    session: AsyncSession = Depends(get_db_session),
) -> BudgetPerformanceItem:
    return await service.update_budget(session, tenant, budget_id, payload)


@budgets_router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_budget(
    budget_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("budgets:write")),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    await service.delete_budget(session, tenant, budget_id)
