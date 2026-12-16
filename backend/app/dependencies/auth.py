import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session, set_tenant_context
from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.core.logging import get_logger
from app.core.redis import classify_redis_error, get_redis
from app.core.security import decode_access_token
from app.modules.auth import repository as auth_repository
from app.modules.auth.models import User
from app.modules.auth.service import REVOKED_JTI_PREFIX

bearer_scheme = HTTPBearer(auto_error=False)
logger = get_logger("cloudpulse.auth_dependency")


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user: User
    jti: str
    exp: int
    is_demo: bool = False


@dataclass(frozen=True)
class TenantContext:
    user: User
    organization_id: uuid.UUID
    role_name: str
    permissions: frozenset[str]
    ip_address: str | None
    user_agent: str | None
    is_demo: bool = False


async def get_authenticated_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> AuthenticatedPrincipal:
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Missing bearer token")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("Invalid or expired access token") from exc

    raw_jti = payload.get("jti")
    if not isinstance(raw_jti, str) or not raw_jti.strip():
        raise UnauthorizedError("Malformed token identifier")
    jti = raw_jti

    try:
        is_revoked = await redis.get(f"{REVOKED_JTI_PREFIX}{jti}")
    except RedisError as exc:
        logger.warning(
            "auth_revocation_check_unavailable",
            reason=classify_redis_error(exc),
            error_type=type(exc).__name__,
        )
        raise ServiceUnavailableError(
            "Authentication service cannot verify token revocation status; try again shortly.",
            code="AUTH_REVOCATION_UNAVAILABLE",
        ) from exc

    if is_revoked:
        raise UnauthorizedError("Access token has been revoked")

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        exp_ts = int(payload["exp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UnauthorizedError("Malformed token claims") from exc

    user = await auth_repository.get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("User account not found or inactive")

    token_is_demo = bool(payload.get("is_demo", False))
    if token_is_demo != bool(user.is_demo_user):
        raise UnauthorizedError("Token session mode mismatch")

    return AuthenticatedPrincipal(
        user=user,
        jti=jti,
        exp=exp_ts,
        is_demo=token_is_demo,
    )


async def get_tenant_context(
    request: Request,
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    principal: AuthenticatedPrincipal = Depends(get_authenticated_principal),
    session: AsyncSession = Depends(get_db_session),
) -> TenantContext:
    memberships = await auth_repository.get_user_memberships_via_fn(session, principal.user.id)
    if not memberships:
        raise ForbiddenError("User has no active organization memberships")

    if x_organization_id:
        try:
            requested_org_id = uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise BadRequestError("X-Organization-Id must be a valid UUID") from exc
        selected = next((m for m in memberships if m.organization_id == requested_org_id), None)
        if selected is None:
            raise ForbiddenError("Access denied for requested organization")
    else:
        selected = memberships[0]

    # Strict read-only sandbox guard for Explore Demo tokens
    if principal.is_demo:
        demo_ids = {
            row[0]
            for row in (
                await session.execute(text("SELECT organization_id FROM demo_list_workspaces()"))
            ).all()
        }
        if selected.organization_id not in demo_ids:
            raise ForbiddenError("Demo session cannot access non-demo organizations")

        # Block all persistent write/mutation methods in demo mode; allow strictly stateless
        # What-If simulation reads on /api/v1/optimization/simulate.
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and (
            request.url.path.rstrip("/") != "/api/v1/optimization/simulate"
        ):
            raise ForbiddenError(
                "Explore Demo is strictly read-only. Create a workspace account to modify "
                "budgets, connections, settings, or lifecycle records."
            )

        await set_tenant_context(session, selected.organization_id)
        return TenantContext(
            user=principal.user,
            organization_id=selected.organization_id,
            role_name="viewer",
            permissions=frozenset({"analytics:read", "org:read"}),
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            is_demo=True,
        )

    perms = await auth_repository.get_permissions_for_role(session, selected.role_name)
    await set_tenant_context(session, selected.organization_id)

    ip_address = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    return TenantContext(
        user=principal.user,
        organization_id=selected.organization_id,
        role_name=selected.role_name,
        permissions=frozenset(perms),
        ip_address=ip_address,
        user_agent=user_agent,
        is_demo=False,
    )


def require_permission(
    permission_code: str,
) -> Callable[[TenantContext], Coroutine[Any, Any, TenantContext]]:
    """Dependency factory enforcing RBAC permissions on the backend."""

    async def _dependency(tenant: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if permission_code not in tenant.permissions:
            raise ForbiddenError(f"Missing required permission: {permission_code}")
        return tenant

    return _dependency
