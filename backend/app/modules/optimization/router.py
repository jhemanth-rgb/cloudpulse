import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.core.redis import get_redis
from app.dependencies.auth import TenantContext, require_permission
from app.modules.optimization import service
from app.modules.optimization.schemas import (
    OptimizationDetailResponse,
    OptimizationEvaluateRequest,
    OptimizationEvaluateResponse,
    OptimizationListResponse,
    OptimizationOpportunityOut,
    RecommendationLifecycleRequest,
    SavingsLedgerDetailResponse,
    SavingsLedgerEntryOut,
    SavingsLedgerListResponse,
    ScenarioListResponse,
    ScenarioOut,
    SimulateScenarioRequest,
    SimulationResultResponse,
)

optimization_router = APIRouter(prefix="/optimization", tags=["Optimization Studio"])
savings_ledger_router = APIRouter(prefix="/savings-ledger", tags=["Savings Ledger"])


@optimization_router.post("/evaluate", response_model=OptimizationEvaluateResponse)
async def evaluate_optimization_opportunities(
    payload: OptimizationEvaluateRequest | None = None,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationEvaluateResponse:
    return await service.evaluate_recommendations(
        session, tenant, provider_key=payload.provider_key if payload else None
    )


@optimization_router.get("/recommendations", response_model=OptimizationListResponse)
async def list_optimization_recommendations(
    optimization_category: str | None = Query(default=None),
    confidence_tier: str | None = Query(default=None),
    evidence_source: str | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationListResponse:
    return await service.list_recommendations(
        session,
        tenant,
        optimization_category=optimization_category,
        confidence_tier=confidence_tier,
        evidence_source=evidence_source,
        provider_key=provider_key,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@optimization_router.get("/recommendations/{rec_id}", response_model=OptimizationDetailResponse)
async def get_optimization_recommendation_detail(
    rec_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationDetailResponse:
    return await service.get_recommendation_detail(session, tenant, rec_id)


@optimization_router.patch("/recommendations/{rec_id}", response_model=OptimizationOpportunityOut)
async def update_optimization_recommendation_lifecycle(
    rec_id: uuid.UUID,
    payload: RecommendationLifecycleRequest,
    tenant: TenantContext = Depends(require_permission("waste:triage")),
    session: AsyncSession = Depends(get_db_session),
) -> OptimizationOpportunityOut:
    return await service.transition_recommendation_lifecycle(session, tenant, rec_id, payload)


@optimization_router.post("/simulate", response_model=SimulationResultResponse)
async def run_simulation(
    payload: SimulateScenarioRequest,
    request: Request,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> SimulationResultResponse:
    if tenant.is_demo:
        settings = get_settings()
        client_ip = extract_client_ip(request)
        await enforce_rate_limit(
            redis,
            key=f"cp:v1:rate:demo_sim:{client_ip}",
            limit=settings.demo_session_rate_limit_per_minute,
            window_seconds=60,
            message="Demo simulation rate limit exceeded; please retry shortly.",
        )
    return await service.simulate_scenario(session, tenant, payload)


@optimization_router.get("/scenarios", response_model=ScenarioListResponse)
async def list_saved_scenarios(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ScenarioListResponse:
    return await service.list_scenarios(session, tenant, limit=limit, offset=offset)


@optimization_router.post(
    "/scenarios", response_model=ScenarioOut, status_code=status.HTTP_201_CREATED
)
async def save_simulation_scenario(
    payload: SimulateScenarioRequest,
    tenant: TenantContext = Depends(require_permission("waste:triage")),
    session: AsyncSession = Depends(get_db_session),
) -> ScenarioOut:
    return await service.save_scenario(session, tenant, payload)


@savings_ledger_router.get("", response_model=SavingsLedgerListResponse)
async def list_savings_ledger(
    record_stage: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    provider_key: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> SavingsLedgerListResponse:
    return await service.list_savings_ledger(
        session,
        tenant,
        record_stage=record_stage,
        verification_status=verification_status,
        provider_key=provider_key,
        limit=limit,
        offset=offset,
    )


@savings_ledger_router.get("/{ledger_id}", response_model=SavingsLedgerDetailResponse)
async def get_savings_ledger_detail(
    ledger_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("analytics:read")),
    session: AsyncSession = Depends(get_db_session),
) -> SavingsLedgerDetailResponse:
    return await service.get_ledger_detail(session, tenant, ledger_id)


@savings_ledger_router.post("/{ledger_id}/reevaluate", response_model=SavingsLedgerEntryOut)
async def reevaluate_savings_ledger(
    ledger_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("waste:triage")),
    session: AsyncSession = Depends(get_db_session),
) -> SavingsLedgerEntryOut:
    return await service.reevaluate_ledger_entry(session, tenant, ledger_id)
