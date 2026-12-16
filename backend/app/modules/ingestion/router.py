import secrets
import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.exceptions import ForbiddenError, ServiceUnavailableError
from app.core.rate_limit import enforce_rate_limit
from app.core.redis import get_redis
from app.dependencies.auth import TenantContext, require_permission
from app.modules.ingestion import service
from app.modules.ingestion.schemas import (
    AuthorizeClientUploadResponse,
    CompleteUploadRequest,
    FreshnessSummaryResponse,
    ImportJobListResponse,
    ImportJobOut,
    PresignUploadRequest,
    PresignUploadResponse,
    ReconcileStaleJobsResponse,
)

router = APIRouter(prefix="/ingestion", tags=["Billing Ingestion"])
internal_router = APIRouter(prefix="/internal/ingestion", tags=["Internal Ingestion Maintenance"])


async def _enforce_presign_quota(redis: Redis, tenant: TenantContext) -> None:
    settings = get_settings()
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:presign:{tenant.organization_id}",
        limit=settings.presign_rate_limit_per_hour,
        window_seconds=3600,
        message="Upload presign quota exceeded for this organization; please wait.",
    )


@router.post("/uploads/presign", response_model=PresignUploadResponse)
async def presign_upload(
    payload: PresignUploadRequest,
    tenant: TenantContext = Depends(require_permission("uploads:create")),
    redis: Redis = Depends(get_redis),
) -> PresignUploadResponse:
    await _enforce_presign_quota(redis, tenant)
    return await service.presign_upload(tenant, payload)


@router.post("/uploads/authorize-client", response_model=AuthorizeClientUploadResponse)
async def authorize_client_upload(
    payload: PresignUploadRequest,
    tenant: TenantContext = Depends(require_permission("uploads:create")),
    redis: Redis = Depends(get_redis),
) -> AuthorizeClientUploadResponse:
    """Validate upload metadata & RBAC before issuing a short-lived BFF Blob client token."""
    await _enforce_presign_quota(redis, tenant)
    return await service.authorize_client_upload(tenant, payload)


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


@router.post(
    "/jobs/{job_id}/retry",
    response_model=ImportJobOut,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_import_job(
    job_id: uuid.UUID,
    tenant: TenantContext = Depends(require_permission("uploads:create")),
    session: AsyncSession = Depends(get_db_session),
) -> ImportJobOut:
    return await service.retry_import_job(session, tenant, job_id)


@router.get("/freshness", response_model=FreshnessSummaryResponse)
async def get_freshness_summary(
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> FreshnessSummaryResponse:
    return await service.get_freshness_summary(session, tenant)


def _authorize_cron_request(authorization: str | None, x_cron_secret: str | None) -> None:
    """Validate internal cron bearer/header credentials fail-closed in constant time."""
    expected_secrets = get_settings().accepted_cron_secrets
    if not expected_secrets:
        raise ServiceUnavailableError(
            "Internal cron reconciliation is not configured.",
            code="INTERNAL_CRON_UNCONFIGURED",
        )
    provided = ""
    if x_cron_secret:
        provided = x_cron_secret.strip()
    elif authorization:
        scheme, _, token = authorization.strip().partition(" ")
        if scheme.lower() == "bearer":
            provided = token.strip()

    matched = False
    for expected in expected_secrets:
        if provided and secrets.compare_digest(provided, expected):
            matched = True
    if not matched:
        raise ForbiddenError("Invalid or missing internal cron authorization.")


@internal_router.get("/reconcile-stale", response_model=ReconcileStaleJobsResponse)
@internal_router.post("/reconcile-stale", response_model=ReconcileStaleJobsResponse)
async def reconcile_stale_ingestion_jobs(
    authorization: str | None = Header(default=None),
    x_cron_secret: str | None = Header(default=None, alias="X-Cron-Secret"),
    session: AsyncSession = Depends(get_db_session),
) -> ReconcileStaleJobsResponse:
    """Reconcile stale queued/processing jobs via Vercel Cron GET (or POST) under RLS."""
    _authorize_cron_request(authorization, x_cron_secret)
    return await service.reconcile_stale_jobs(session)
