import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import Role, User
from app.modules.organizations.models import Organization, OrganizationMembership


async def create_organization(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    name: str,
    slug: str,
    reporting_currency: str,
    scale_tier: str,
) -> Organization:
    org = Organization(
        id=organization_id,
        name=name.strip(),
        slug=slug,
        reporting_currency=reporting_currency.upper(),
        scale_tier=scale_tier,
    )
    session.add(org)
    await session.flush()
    return org


async def create_membership(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    role_id: uuid.UUID,
) -> OrganizationMembership:
    membership = OrganizationMembership(
        organization_id=organization_id,
        user_id=user_id,
        role_id=role_id,
        status="active",
    )
    session.add(membership)
    await session.flush()
    return membership


async def get_organization_by_id(
    session: AsyncSession, organization_id: uuid.UUID
) -> Organization | None:
    stmt = select(Organization).where(Organization.id == organization_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_members_with_details(
    session: AsyncSession, organization_id: uuid.UUID
) -> list[tuple[OrganizationMembership, User, Role]]:
    stmt = (
        select(OrganizationMembership, User, Role)
        .join(User, User.id == OrganizationMembership.user_id)
        .join(Role, Role.id == OrganizationMembership.role_id)
        .where(OrganizationMembership.organization_id == organization_id)
        .order_by(OrganizationMembership.created_at.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [(row[0], row[1], row[2]) for row in rows]


async def get_membership_for_user(
    session: AsyncSession, *, organization_id: uuid.UUID, user_id: uuid.UUID
) -> tuple[OrganizationMembership, Role] | None:
    stmt = (
        select(OrganizationMembership, Role)
        .join(Role, Role.id == OrganizationMembership.role_id)
        .where(
            OrganizationMembership.organization_id == organization_id,
            OrganizationMembership.user_id == user_id,
        )
    )
    row = (await session.execute(stmt)).one_or_none()
    return (row[0], row[1]) if row else None
