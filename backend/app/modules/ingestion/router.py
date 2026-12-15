import uuid

from fastapi import APIRouter, Depends, Query, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.rate_limit import enforce_rate_limit
from app.core.redis import get_redis
from app.dependencies.auth import TenantContext, require_permission
from app.modules.ingestion import service
from app.modules.ingestion.schemas import (
    CompleteUploadRequest,
    FreshnessSummaryResponse,
    ImportJobListResponse,
    ImportJobOut,
    PresignUploadRequest,
    PresignUploadResponse,
)

router = APIRouter(prefix="/ingestion", tags=["Billing Ingestion"])


@router.post("/uploads/presign", response_model=PresignUploadResponse)
async def presign_upload(
    payload: PresignUploadRequest,
    tenant: TenantContext = Depends(require_permission("uploads:create")),
    redis: Redis = Depends(get_redis),
) -> PresignUploadResponse:
    settings = get_settings()
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:presign:{tenant.organization_id}",
        limit=settings.presign_rate_limit_per_hour,
        window_seconds=3600,
        message="Upload presign quota exceeded for this organization; please wait.",
    )
    return await service.presign_upload(tenant, payload)


@router.post(
    "/uploads/complete",
    response_model=ImportJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def complete_upload(
    payload: CompleteUploadRequest,
    tenant: TenantContext = Depends(require_permission("uploads:create")),
    session: AsyncSession = Depends(get_db_session),
) -> ImportJobOut:
    return await service.complete_upload(session, tenant, payload)


@router.get("/jobs", response_model=ImportJobListResponse)
async def list_import_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ImportJobListResponse:
    return await service.list_jobs(session, tenant, limit=limit, offset=offset)


@router.get("/jobs/{job_id}", response_model=ImportJobOut)
async def get_import_job(
    job_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> ImportJobOut:
    return await service.get_job(session, tenant, job_id)


@router.get("/freshness", response_model=FreshnessSummaryResponse)
async def get_freshness_summary(
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> FreshnessSummaryResponse:
    return await service.get_freshness_summary(session, tenant)
