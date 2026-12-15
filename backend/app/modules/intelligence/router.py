import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import TenantContext, require_permission
from app.modules.intelligence import service
from app.modules.intelligence.schemas import (
    AnomalyEvaluationResponse,
    AnomalyListResponse,
    AnomalyOut,
    AnomalyTriageRequest,
    CostMetric,
    RecommendationDetailResponse,
    RecommendationEvaluationResponse,
    RecommendationListResponse,
    RecommendationOut,
    RecommendationTriageRequest,
)

anomalies_router = APIRouter(prefix="/anomalies", tags=["Anomaly Detection"])
waste_router = APIRouter(prefix="/waste", tags=["Waste Intelligence"])


@anomalies_router.post("/evaluate", response_model=AnomalyEvaluationResponse)
async def evaluate_cost_anomalies(
    cost_metric: CostMetric = Query(default="effective"),
    provider_key: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> AnomalyEvaluationResponse:
    return await service.evaluate_anomalies(
        session, tenant, cost_metric=cost_metric, provider_key=provider_key
    )


@anomalies_router.get("", response_model=AnomalyListResponse)
async def list_anomalies(
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> AnomalyListResponse:
    return await service.list_anomalies(
        session,
        tenant,
        status=status,
        severity=severity,
        provider_key=provider_key,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )


@anomalies_router.get("/{anomaly_id}", response_model=AnomalyOut)
async def get_anomaly_detail(
    anomaly_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> AnomalyOut:
    return await service.get_anomaly_detail(session, tenant, anomaly_id)


@anomalies_router.patch("/{anomaly_id}", response_model=AnomalyOut)
async def triage_anomaly(
    anomaly_id: uuid.UUID,
    payload: AnomalyTriageRequest,
    tenant: TenantContext = Depends(require_permission("waste:triage")),
    session: AsyncSession = Depends(get_db_session),
) -> AnomalyOut:
    return await service.triage_anomaly(session, tenant, anomaly_id, payload)


@waste_router.post("/evaluate", response_model=RecommendationEvaluationResponse)
async def evaluate_waste_intelligence(
    provider_key: str | None = Query(default=None),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> RecommendationEvaluationResponse:
    return await service.evaluate_waste(session, tenant, provider_key=provider_key)


@waste_router.get("/recommendations", response_model=RecommendationListResponse)
async def list_waste_recommendations(
    status: str | None = Query(default=None),
    confidence_tier: str | None = Query(default=None),
    evidence_source: str | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    recommendation_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> RecommendationListResponse:
    return await service.list_recommendations(
        session,
        tenant,
        status=status,
        confidence_tier=confidence_tier,
        evidence_source=evidence_source,
        provider_key=provider_key,
        recommendation_type=recommendation_type,
        limit=limit,
        offset=offset,
    )


@waste_router.get("/recommendations/{rec_id}", response_model=RecommendationDetailResponse)
async def get_recommendation_detail(
    rec_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> RecommendationDetailResponse:
    return await service.get_recommendation_detail(session, tenant, rec_id)


@waste_router.patch("/recommendations/{rec_id}", response_model=RecommendationOut)
async def triage_recommendation(
    rec_id: uuid.UUID,
    payload: RecommendationTriageRequest,
    tenant: TenantContext = Depends(require_permission("waste:triage")),
    session: AsyncSession = Depends(get_db_session),
) -> RecommendationOut:
    return await service.triage_recommendation(session, tenant, rec_id, payload)
