import uuid

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import ForbiddenError
from app.dependencies.auth import (
    AuthenticatedPrincipal,
    TenantContext,
    get_authenticated_principal,
    require_permission,
)
from app.modules.auth import repository as auth_repository
from app.modules.auth.schemas import MembershipSummary
from app.modules.organizations import service
from app.modules.organizations.schemas import (
    MemberInviteRequest,
    MemberOut,
    MemberRoleUpdateRequest,
    OrganizationCreate,
    OrganizationOut,
    OrganizationUpdate,
)

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get("", response_model=list[MembershipSummary])
async def list_my_organizations(
    principal: AuthenticatedPrincipal = Depends(get_authenticated_principal),
    session: AsyncSession = Depends(get_db_session),
) -> list[MembershipSummary]:
    memberships = await auth_repository.get_user_memberships_via_fn(session, principal.user.id)
    if principal.is_demo:
        demo_ids = {
            row[0]
            for row in (
                await session.execute(text("SELECT organization_id FROM demo_list_workspaces()"))
            ).all()
        }
        return [m for m in memberships if m.organization_id in demo_ids]
    return memberships


@router.post("", response_model=OrganizationOut, status_code=status.HTTP_201_CREATED)
async def create_organization(
    payload: OrganizationCreate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(get_authenticated_principal),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationOut:
    if principal.is_demo:
        raise ForbiddenError("Demo sessions cannot create organizations.")
    return await service.create_organization_for_user(
        session,
        user=principal.user,
        payload=payload,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.get("/current", response_model=OrganizationOut)
async def get_current_organization(
    tenant: TenantContext = Depends(require_permission("org:read")),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationOut:
    return await service.get_current_organization(session, tenant)


@router.patch("/current", response_model=OrganizationOut)
async def update_current_organization(
    payload: OrganizationUpdate,
    tenant: TenantContext = Depends(require_permission("org:manage")),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationOut:
    return await service.update_current_organization(session, tenant, payload)


@router.get("/members", response_model=list[MemberOut])
async def list_members(
    tenant: TenantContext = Depends(require_permission("members:read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[MemberOut]:
    return await service.list_members(session, tenant)


@router.post("/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def add_member(
    payload: MemberInviteRequest,
    tenant: TenantContext = Depends(require_permission("members:manage")),
    session: AsyncSession = Depends(get_db_session),
) -> MemberOut:
    return await service.add_member(session, tenant, payload)


@router.patch("/members/{user_id}", response_model=MemberOut)
async def update_member_role(
    user_id: uuid.UUID,
    payload: MemberRoleUpdateRequest,
    tenant: TenantContext = Depends(require_permission("members:manage")),
    session: AsyncSession = Depends(get_db_session),
) -> MemberOut:
    return await service.update_member_role(session, tenant, user_id, payload)
