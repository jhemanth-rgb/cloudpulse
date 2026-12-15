import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit import repository
from app.modules.audit.schemas import AuditLogListResponse, AuditLogOut


async def record_event(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    await repository.insert_audit_log(
        session,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        user_agent=user_agent,
        details=details,
    )


async def get_audit_logs(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditLogListResponse:
    rows, total = await repository.list_audit_logs(
        session,
        organization_id=organization_id,
        action=action,
        limit=limit,
        offset=offset,
    )
    items = [
        AuditLogOut(
            id=row.id,
            organization_id=row.organization_id,
            actor_user_id=row.actor_user_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            ip_address=str(row.ip_address) if row.ip_address else None,
            details=row.details,
            created_at=row.created_at,
        )
        for row in rows
    ]
    return AuditLogListResponse(items=items, total_count=total, limit=limit, offset=offset)
