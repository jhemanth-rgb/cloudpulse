import uuid
from datetime import UTC, datetime

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.auth.models import Permission, RefreshToken, Role, RolePermission, User
from app.modules.auth.schemas import MembershipSummary


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    stmt = select(User).where(User.email == email.lower().strip())
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    stmt = select(User).where(User.id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_user(
    session: AsyncSession, *, email: str, password_hash: str, full_name: str
) -> User:
    user = User(
        email=email.lower().strip(),
        password_hash=password_hash,
        full_name=full_name.strip(),
    )
    session.add(user)
    await session.flush()
    return user


async def get_role_by_name(session: AsyncSession, role_name: str) -> Role | None:
    stmt = select(Role).where(Role.name == role_name)
    return (await session.execute(stmt)).scalar_one_or_none()


async def get_permissions_for_role(session: AsyncSession, role_name: str) -> list[str]:
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .where(Role.name == role_name)
        .order_by(Permission.code)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_user_memberships_via_fn(
    session: AsyncSession, user_id: uuid.UUID
) -> list[MembershipSummary]:
    """Enumerate active memberships safely via SECURITY DEFINER function."""
    result = await session.execute(
        text("SELECT * FROM auth_get_user_memberships(:uid)"),
        {"uid": str(user_id)},
    )
    rows = result.mappings().all()
    return [
        MembershipSummary(
            organization_id=row["organization_id"],
            organization_name=row["organization_name"],
            organization_slug=row["organization_slug"],
            reporting_currency=str(row["reporting_currency"]).strip(),
            scale_tier=row["scale_tier"],
            role_name=row["role_name"],
            membership_status=row["membership_status"],
        )
        for row in rows
    ]


async def create_refresh_token_record(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    family_id: uuid.UUID,
    token_hash: str,
    expires_at: datetime,
) -> RefreshToken:
    record = RefreshToken(
        user_id=user_id,
        family_id=family_id,
        token_hash=token_hash,
        expires_at=expires_at,
    )
    session.add(record)
    await session.flush()
    return record


async def get_refresh_token_by_hash(session: AsyncSession, token_hash: str) -> RefreshToken | None:
    stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    return (await session.execute(stmt)).scalar_one_or_none()


async def mark_refresh_token_rotated(
    session: AsyncSession, *, token_id: uuid.UUID, replaced_by_id: uuid.UUID
) -> None:
    stmt = (
        update(RefreshToken)
        .where(RefreshToken.id == token_id)
        .values(revoked_at=datetime.now(UTC), replaced_by_id=replaced_by_id)
    )
    await session.execute(stmt)


async def revoke_token_family(session: AsyncSession, family_id: uuid.UUID) -> None:
    stmt = (
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await session.execute(stmt)
