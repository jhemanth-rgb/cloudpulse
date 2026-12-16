import re
import uuid
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import set_tenant_context
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.core.logging import get_logger
from app.core.redis import classify_redis_error
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.modules.audit import service as audit_service
from app.modules.auth import repository
from app.modules.auth.models import User
from app.modules.auth.schemas import (
    AuthResponse,
    LoginRequest,
    MeResponse,
    RefreshRequest,
    RegisterRequest,
    UserOut,
)
from app.modules.organizations import repository as org_repository

REVOKED_JTI_PREFIX = "cp:v1:revoked_jti:"
logger = get_logger("cloudpulse.auth_service")


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    suffix = uuid.uuid4().hex[:6]
    return f"{base[:80]}-{suffix}"


def _to_user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        is_demo_user=bool(getattr(user, "is_demo_user", False)),
        created_at=user.created_at,
    )


async def register(
    session: AsyncSession,
    payload: RegisterRequest,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuthResponse:
    existing = await repository.get_user_by_email(session, payload.email)
    if existing is not None:
        raise ConflictError("An account with this email already exists")

    owner_role = await repository.get_role_by_name(session, "owner")
    if owner_role is None:
        raise RuntimeError("System role 'owner' is not seeded")

    pw_hash = hash_password(payload.password)
    user = await repository.create_user(
        session,
        email=payload.email,
        password_hash=pw_hash,
        full_name=payload.full_name,
    )

    new_org_id = uuid.uuid4()
    # Set transaction-local RLS tenant context for the newly provisioned organization
    await set_tenant_context(session, new_org_id)

    org = await org_repository.create_organization(
        session,
        organization_id=new_org_id,
        name=payload.organization_name,
        slug=_slugify(payload.organization_name),
        reporting_currency=payload.reporting_currency.upper(),
        scale_tier=payload.scale_tier,
    )
    await org_repository.create_membership(
        session,
        organization_id=org.id,
        user_id=user.id,
        role_id=owner_role.id,
    )

    await audit_service.record_event(
        session,
        organization_id=org.id,
        actor_user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
        details={"email": user.email, "organization_slug": org.slug},
    )

    settings = get_settings()
    access_token, _, expires_in = create_access_token(user_id=user.id, email=user.email)
    raw_refresh, refresh_hash = generate_refresh_token()
    await repository.create_refresh_token_record(
        session,
        user_id=user.id,
        family_id=uuid.uuid4(),
        token_hash=refresh_hash,
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
    )

    memberships = await repository.get_user_memberships_via_fn(session, user.id)
    return AuthResponse(
        user=_to_user_out(user),
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        memberships=memberships,
        active_organization_id=org.id,
    )


async def login(
    session: AsyncSession,
    payload: LoginRequest,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuthResponse:
    user = await repository.get_user_by_email(session, payload.email)
    if (
        user is None
        or user.is_demo_user
        or not verify_password(payload.password, user.password_hash)
    ):
        raise UnauthorizedError("Invalid email or password")
    if not user.is_active:
        raise ForbiddenError("User account is inactive")

    user.last_login_at = datetime.now(UTC)
    await session.flush()

    memberships = await repository.get_user_memberships_via_fn(session, user.id)
    active_org_id = memberships[0].organization_id if memberships else None

    if active_org_id is not None:
        await set_tenant_context(session, active_org_id)
        await audit_service.record_event(
            session,
            organization_id=active_org_id,
            actor_user_id=user.id,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
            ip_address=ip_address,
            user_agent=user_agent,
        )

    settings = get_settings()
    access_token, _, expires_in = create_access_token(user_id=user.id, email=user.email)
    raw_refresh, refresh_hash = generate_refresh_token()
    await repository.create_refresh_token_record(
        session,
        user_id=user.id,
        family_id=uuid.uuid4(),
        token_hash=refresh_hash,
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
    )

    return AuthResponse(
        user=_to_user_out(user),
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        memberships=memberships,
        active_organization_id=active_org_id,
    )


async def refresh(session: AsyncSession, payload: RefreshRequest) -> AuthResponse:
    token_hash = hash_token(payload.refresh_token)
    stored = await repository.get_refresh_token_by_hash(session, token_hash)
    if stored is None:
        raise UnauthorizedError("Invalid refresh token")

    # Reuse detection: if a rotated/revoked token is replayed, invalidate the whole token family
    if stored.revoked_at is not None:
        await repository.revoke_token_family(session, stored.family_id)
        await session.commit()
        raise UnauthorizedError("Refresh token reuse detected; session revoked")

    if stored.expires_at <= datetime.now(UTC):
        raise UnauthorizedError("Refresh token has expired")

    user = await repository.get_user_by_id(session, stored.user_id)
    if user is None or not user.is_active or user.is_demo_user:
        raise UnauthorizedError("User account unavailable")

    settings = get_settings()
    new_raw, new_hash = generate_refresh_token()
    new_record = await repository.create_refresh_token_record(
        session,
        user_id=user.id,
        family_id=stored.family_id,
        token_hash=new_hash,
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
    )
    await repository.mark_refresh_token_rotated(
        session, token_id=stored.id, replaced_by_id=new_record.id
    )

    access_token, _, expires_in = create_access_token(user_id=user.id, email=user.email)
    memberships = await repository.get_user_memberships_via_fn(session, user.id)
    active_org_id = memberships[0].organization_id if memberships else None

    return AuthResponse(
        user=_to_user_out(user),
        access_token=access_token,
        refresh_token=new_raw,
        expires_in=expires_in,
        memberships=memberships,
        active_organization_id=active_org_id,
    )


async def logout(
    session: AsyncSession,
    redis: Redis,
    *,
    user: User,
    access_jti: str,
    access_exp: int,
    refresh_token: str | None = None,
    active_org_id: uuid.UUID | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> None:
    if refresh_token:
        stored = await repository.get_refresh_token_by_hash(session, hash_token(refresh_token))
        if stored is not None and stored.user_id == user.id:
            await repository.revoke_token_family(session, stored.family_id)

    if active_org_id is not None:
        memberships = await repository.get_user_memberships_via_fn(session, user.id)
        if any(m.organization_id == active_org_id for m in memberships):
            await set_tenant_context(session, active_org_id)
            await audit_service.record_event(
                session,
                organization_id=active_org_id,
                actor_user_id=user.id,
                action="auth.logout",
                resource_type="user",
                resource_id=str(user.id),
                ip_address=ip_address,
                user_agent=user_agent,
            )

    remaining_ttl = max(1, access_exp - int(datetime.now(UTC).timestamp()))
    try:
        await redis.setex(f"{REVOKED_JTI_PREFIX}{access_jti}", remaining_ttl, "1")
    except RedisError as exc:
        # Persist refresh-token family revocation & audit event before failing closed on Redis.
        await session.commit()
        logger.warning(
            "auth_logout_revocation_store_unavailable",
            reason=classify_redis_error(exc),
            error_type=type(exc).__name__,
        )
        raise ServiceUnavailableError(
            "Refresh session revoked, but access-token revocation store is unavailable.",
            code="AUTH_REVOCATION_UNAVAILABLE",
        ) from exc


async def build_me_response(
    session: AsyncSession,
    *,
    user: User,
    requested_org_id: uuid.UUID | None,
) -> MeResponse:
    from sqlalchemy import text

    memberships = await repository.get_user_memberships_via_fn(session, user.id)
    demo_map: dict[uuid.UUID, str] = {}
    if user.is_demo_user:
        demo_rows = (
            await session.execute(
                text("SELECT organization_id, demo_profile_key FROM demo_list_workspaces()")
            )
        ).all()
        demo_map = {r[0]: str(r[1]) for r in demo_rows}
        memberships = [m for m in memberships if m.organization_id in demo_map]

    active_membership = None

    if requested_org_id is not None:
        active_membership = next(
            (m for m in memberships if m.organization_id == requested_org_id), None
        )
        if active_membership is None:
            raise ForbiddenError("You are not an active member of the requested organization")
    elif memberships:
        active_membership = memberships[0]

    perms: list[str] = []
    if active_membership is not None:
        if user.is_demo_user:
            perms = ["analytics:read", "org:read"]
        else:
            perms = await repository.get_permissions_for_role(session, active_membership.role_name)

    demo_profile_key: str | None = (
        demo_map.get(active_membership.organization_id)
        if user.is_demo_user and active_membership is not None
        else None
    )

    resolved_role = (
        "viewer"
        if user.is_demo_user
        else (active_membership.role_name if active_membership else None)
    )
    return MeResponse(
        user=_to_user_out(user),
        memberships=memberships,
        active_organization_id=active_membership.organization_id if active_membership else None,
        active_role=resolved_role,
        permissions=perms,
        is_demo=bool(user.is_demo_user),
        demo_profile_key=demo_profile_key,
    )
