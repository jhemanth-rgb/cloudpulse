import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import set_tenant_context
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.dependencies.auth import TenantContext
from app.modules.audit import service as audit_service
from app.modules.auth import repository as auth_repository
from app.modules.auth.models import User
from app.modules.organizations import repository
from app.modules.organizations.models import Organization
from app.modules.organizations.schemas import (
    MemberInviteRequest,
    MemberOut,
    MemberRoleUpdateRequest,
    OrganizationCreate,
    OrganizationOut,
    OrganizationUpdate,
)


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return f"{base[:80]}-{uuid.uuid4().hex[:6]}"


def _to_org_out(org: Organization) -> OrganizationOut:
    return OrganizationOut(
        id=org.id,
        name=org.name,
        slug=org.slug,
        reporting_currency=str(org.reporting_currency).strip(),
        scale_tier=org.scale_tier,
        retention_months=org.retention_months,
        created_at=org.created_at,
    )


async def create_organization_for_user(
    session: AsyncSession,
    *,
    user: User,
    payload: OrganizationCreate,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> OrganizationOut:
    owner_role = await auth_repository.get_role_by_name(session, "owner")
    if owner_role is None:
        raise RuntimeError("System role 'owner' not seeded")

    new_org_id = uuid.uuid4()
    await set_tenant_context(session, new_org_id)

    org = await repository.create_organization(
        session,
        organization_id=new_org_id,
        name=payload.name,
        slug=_slugify(payload.name),
        reporting_currency=payload.reporting_currency,
        scale_tier=payload.scale_tier,
    )
    await repository.create_membership(
        session,
        organization_id=org.id,
        user_id=user.id,
        role_id=owner_role.id,
    )
    await audit_service.record_event(
        session,
        organization_id=org.id,
        actor_user_id=user.id,
        action="organization.created",
        resource_type="organization",
        resource_id=str(org.id),
        ip_address=ip_address,
        user_agent=user_agent,
        details={"name": org.name, "scale_tier": org.scale_tier},
    )
    return _to_org_out(org)


async def get_current_organization(session: AsyncSession, tenant: TenantContext) -> OrganizationOut:
    org = await repository.get_organization_by_id(session, tenant.organization_id)
    if org is None:
        raise NotFoundError("Organization not found")
    return _to_org_out(org)


async def update_current_organization(
    session: AsyncSession, tenant: TenantContext, payload: OrganizationUpdate
) -> OrganizationOut:
    org = await repository.get_organization_by_id(session, tenant.organization_id)
    if org is None:
        raise NotFoundError("Organization not found")

    changes: dict[str, str | int] = {}
    if payload.name is not None:
        org.name = payload.name.strip()
        changes["name"] = org.name
    if payload.reporting_currency is not None:
        org.reporting_currency = payload.reporting_currency.upper()
        changes["reporting_currency"] = org.reporting_currency
    if payload.scale_tier is not None:
        org.scale_tier = payload.scale_tier
        changes["scale_tier"] = org.scale_tier
    if payload.retention_months is not None:
        org.retention_months = payload.retention_months
        changes["retention_months"] = org.retention_months

    await session.flush()
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="organization.updated",
        resource_type="organization",
        resource_id=str(org.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details=changes,
    )
    return _to_org_out(org)


async def list_members(session: AsyncSession, tenant: TenantContext) -> list[MemberOut]:
    rows = await repository.list_members_with_details(session, tenant.organization_id)
    return [
        MemberOut(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role_name=role.name,
            status=membership.status,
            joined_at=membership.created_at,
        )
        for membership, user, role in rows
    ]


async def add_member(
    session: AsyncSession, tenant: TenantContext, payload: MemberInviteRequest
) -> MemberOut:
    if payload.role_name == "owner" and tenant.role_name != "owner":
        raise ForbiddenError("Only an organization owner can assign the owner role")

    target_user = await auth_repository.get_user_by_email(session, payload.email)
    if target_user is None:
        raise NotFoundError(
            "User with that email has not registered yet; ask them to register first"
        )
    if getattr(target_user, "is_demo_user", False):
        raise ForbiddenError("Demo system principals cannot be added to organizations")

    existing = await repository.get_membership_for_user(
        session, organization_id=tenant.organization_id, user_id=target_user.id
    )
    if existing is not None:
        raise ConflictError("User is already a member of this organization")

    role = await auth_repository.get_role_by_name(session, payload.role_name)
    if role is None:
        raise NotFoundError(f"Role '{payload.role_name}' not found")

    membership = await repository.create_membership(
        session,
        organization_id=tenant.organization_id,
        user_id=target_user.id,
        role_id=role.id,
    )
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="member.added",
        resource_type="organization_membership",
        resource_id=str(membership.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"member_email": target_user.email, "role": role.name},
    )
    return MemberOut(
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role_name=role.name,
        status=membership.status,
        joined_at=membership.created_at,
    )


async def update_member_role(
    session: AsyncSession,
    tenant: TenantContext,
    target_user_id: uuid.UUID,
    payload: MemberRoleUpdateRequest,
) -> MemberOut:
    existing = await repository.get_membership_for_user(
        session, organization_id=tenant.organization_id, user_id=target_user_id
    )
    if existing is None:
        raise NotFoundError("Member not found in this organization")

    membership, current_role = existing
    if (
        payload.role_name == "owner" or current_role.name == "owner"
    ) and tenant.role_name != "owner":
        raise ForbiddenError("Only an organization owner can assign or change the owner role")

    new_role = await auth_repository.get_role_by_name(session, payload.role_name)
    if new_role is None:
        raise NotFoundError(f"Role '{payload.role_name}' not found")

    membership.role_id = new_role.id
    await session.flush()

    target_user = await auth_repository.get_user_by_id(session, target_user_id)
    assert target_user is not None
    if getattr(target_user, "is_demo_user", False):
        raise ForbiddenError("Demo system principals cannot be modified")

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="member.role_updated",
        resource_type="organization_membership",
        resource_id=str(membership.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "target_user_id": str(target_user_id),
            "old_role": current_role.name,
            "new_role": new_role.name,
        },
    )
    return MemberOut(
        user_id=target_user.id,
        email=target_user.email,
        full_name=target_user.full_name,
        role_name=new_role.name,
        status=membership.status,
        joined_at=membership.created_at,
    )
