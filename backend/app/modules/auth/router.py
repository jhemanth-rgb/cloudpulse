import uuid

from fastapi import APIRouter, Depends, Header, Request, Response, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.exceptions import BadRequestError
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.core.redis import get_redis
from app.dependencies.auth import AuthenticatedPrincipal, get_authenticated_principal
from app.modules.auth import service
from app.modules.auth.schemas import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    RefreshRequest,
    RegisterRequest,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> AuthResponse:
    settings = get_settings()
    client_ip = extract_client_ip(request)
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:auth:register:{client_ip}",
        limit=settings.auth_rate_limit_per_minute,
        window_seconds=60,
        message="Too many registration attempts; please retry shortly.",
    )
    return await service.register(
        session,
        payload,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> AuthResponse:
    settings = get_settings()
    client_ip = extract_client_ip(request)
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:auth:login:{client_ip}",
        limit=settings.auth_rate_limit_per_minute,
        window_seconds=60,
        message="Too many login attempts from this IP; please wait a minute.",
    )
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:auth:login_acct:{payload.email.lower()}",
        limit=settings.auth_rate_limit_per_minute,
        window_seconds=60,
        message="Too many login attempts for this account; please wait a minute.",
    )
    return await service.login(
        session,
        payload,
        ip_address=client_ip,
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/refresh", response_model=AuthResponse)
async def refresh_tokens(
    payload: RefreshRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> AuthResponse:
    settings = get_settings()
    client_ip = extract_client_ip(request)
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:auth:refresh:{client_ip}",
        limit=settings.auth_rate_limit_per_minute * 2,
        window_seconds=60,
        message="Too many token refresh requests; please wait a minute.",
    )
    return await service.refresh(session, payload)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    payload: LogoutRequest | None = None,
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    principal: AuthenticatedPrincipal = Depends(get_authenticated_principal),
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> Response:
    org_uuid: uuid.UUID | None = None
    if x_organization_id:
        try:
            org_uuid = uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise BadRequestError("X-Organization-Id must be a valid UUID") from exc

    await service.logout(
        session,
        redis,
        user=principal.user,
        access_jti=principal.jti,
        access_exp=principal.exp,
        refresh_token=payload.refresh_token if payload else None,
        active_org_id=org_uuid,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeResponse)
async def get_me(
    x_organization_id: str | None = Header(default=None, alias="X-Organization-Id"),
    principal: AuthenticatedPrincipal = Depends(get_authenticated_principal),
    session: AsyncSession = Depends(get_db_session),
) -> MeResponse:
    org_uuid: uuid.UUID | None = None
    if x_organization_id:
        try:
            org_uuid = uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise BadRequestError("X-Organization-Id must be a valid UUID") from exc

    return await service.build_me_response(
        session,
        user=principal.user,
        requested_org_id=org_uuid,
    )
