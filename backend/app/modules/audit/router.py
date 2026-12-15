from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.dependencies.auth import TenantContext, require_permission
from app.modules.audit import service
from app.modules.audit.schemas import AuditLogListResponse

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    action: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant: TenantContext = Depends(require_permission("audit:read")),
    session: AsyncSession = Depends(get_db_session),
) -> AuditLogListResponse:
    return await service.get_audit_logs(
        session,
        organization_id=tenant.organization_id,
        action=action,
        limit=limit,
        offset=offset,
    )
