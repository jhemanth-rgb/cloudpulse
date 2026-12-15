from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import TenantContext, require_permission
from app.modules.analytics import service
from app.modules.analytics.schemas import (
    BreakdownDimension,
    CanonicalRecordsResponse,
    CostBreakdownResponse,
    CostSummaryResponse,
    CostTimeseriesResponse,
    ParquetAnalyticsResponse,
)
from app.modules.intelligence import service as intelligence_service
from app.modules.intelligence.schemas import CostExplainResponse, CostMetric

router = APIRouter(prefix="/analytics", tags=["Cost Analytics"])


@router.get("/summary", response_model=CostSummaryResponse)
async def analytics_summary(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    sub_account_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    cost_center_id: str | None = Query(default=None),
    billing_currency: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CostSummaryResponse:
    return await service.get_summary(
        session,
        tenant,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )


@router.get("/timeseries", response_model=CostTimeseriesResponse)
async def analytics_timeseries(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    sub_account_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    cost_center_id: str | None = Query(default=None),
    billing_currency: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CostTimeseriesResponse:
    return await service.get_timeseries(
        session,
        tenant,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )


@router.get("/breakdown", response_model=CostBreakdownResponse)
async def analytics_breakdown(
    dimension: BreakdownDimension = Query(default="service_name"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    sub_account_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    cost_center_id: str | None = Query(default=None),
    billing_currency: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CostBreakdownResponse:
    return await service.get_breakdown(
        session,
        tenant,
        dimension=dimension,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
        limit=limit,
        offset=offset,
    )


@router.get("/explain", response_model=CostExplainResponse)
async def analytics_explain_movement(
    baseline_start: date | None = Query(default=None),
    baseline_end: date | None = Query(default=None),
    comparison_start: date | None = Query(default=None),
    comparison_end: date | None = Query(default=None),
    cost_metric: CostMetric = Query(default="effective"),
    provider_key: str | None = Query(default=None),
    sub_account_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    cost_center_id: str | None = Query(default=None),
    billing_currency: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CostExplainResponse:
    return await intelligence_service.explain_cost_movement(
        session,
        tenant,
        baseline_start=baseline_start,
        baseline_end=baseline_end,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        cost_metric=cost_metric,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )


@router.get("/records", response_model=CanonicalRecordsResponse)
async def analytics_records(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    service_name: str | None = Query(default=None),
    sub_account_id: str | None = Query(default=None),
    region_id: str | None = Query(default=None),
    cost_center_id: str | None = Query(default=None),
    billing_currency: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CanonicalRecordsResponse:
    return await service.get_canonical_records(
        session,
        tenant,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        service_name=service_name,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
        limit=limit,
        offset=offset,
    )


@router.get("/parquet-summary", response_model=ParquetAnalyticsResponse)
async def analytics_parquet_summary(
    provider_key: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ParquetAnalyticsResponse:
    return await service.get_parquet_summary(
        session,
        tenant,
        provider_key=provider_key,
    )


@router.get("/export.csv")
async def export_analytics_csv(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    service_name: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    csv_body = await service.export_sanitized_csv(
        session,
        tenant,
        start_date=start_date,
        end_date=end_date,
        provider_key=provider_key,
        service_name=service_name,
    )
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="cloudpulse-canonical-costs.csv"'},
    )
