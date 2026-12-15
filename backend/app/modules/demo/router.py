from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db_session
from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.core.redis import get_redis
from app.core.security import create_access_token
from app.modules.auth import repository as auth_repo
from app.modules.auth.models import User
from app.modules.auth.schemas import UserOut
from app.modules.demo.schemas import (
    CreateDemoSessionRequest,
    DemoSessionResponse,
    DemoWorkspaceListResponse,
)
from app.modules.demo.seeder import ensure_demo_workspaces_seeded

router = APIRouter(prefix="/demo", tags=["Explore Demo"])

DEMO_TOKEN_TTL_MINUTES = 30


@router.get("/workspaces", response_model=DemoWorkspaceListResponse)
async def list_demo_workspaces(
    session: AsyncSession = Depends(get_db_session),
) -> DemoWorkspaceListResponse:
    """List the three isolated synthetic demo workspaces publicly."""
    if not get_settings().enable_public_demo:
        raise ForbiddenError("Public Explore Demo is disabled in this environment.")
    workspaces = await ensure_demo_workspaces_seeded(session)
    return DemoWorkspaceListResponse(workspaces=workspaces)


@router.post("/session", response_model=DemoSessionResponse)
async def create_demo_session(
    payload: CreateDemoSessionRequest,
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    redis: Redis = Depends(get_redis),
) -> DemoSessionResponse:
    """Issue a short-lived (30 min), read-only JWT scoped strictly to synthetic demo orgs."""
    settings = get_settings()
    if not settings.enable_public_demo:
        raise ForbiddenError("Public Explore Demo is disabled in this environment.")
    client_ip = extract_client_ip(request)
    await enforce_rate_limit(
        redis,
        key=f"cp:v1:rate:demo_session:{client_ip}",
        limit=settings.demo_session_rate_limit_per_minute,
        window_seconds=60,
        message="Too many demo session requests; please wait a minute.",
    )

    workspaces = await ensure_demo_workspaces_seeded(session)
    target = next((w for w in workspaces if w.profile_key == payload.workspace_key), None)
    if target is None:
        raise NotFoundError(f"Demo workspace '{payload.workspace_key}' not found.")

    demo_user = (
        await session.execute(select(User).where(User.is_demo_user.is_(True)))
    ).scalar_one_or_none()
    if demo_user is None:
        raise NotFoundError("Demo visitor principal unavailable.")

    all_memberships = await auth_repo.get_user_memberships_via_fn(session, demo_user.id)
    demo_org_ids = {w.organization_id for w in workspaces}
    # Strictly filter memberships to demo organizations only
    demo_memberships = [m for m in all_memberships if m.organization_id in demo_org_ids]

    access_token, _, expires_in = create_access_token(
        user_id=demo_user.id,
        email=demo_user.email,
        expires_delta=timedelta(minutes=DEMO_TOKEN_TTL_MINUTES),
        is_demo=True,
    )

    return DemoSessionResponse(
        user=UserOut(
            id=demo_user.id,
            email=demo_user.email,
            full_name=demo_user.full_name,
            is_active=demo_user.is_active,
            is_demo_user=True,
            created_at=demo_user.created_at or datetime.now(UTC),
        ),
        access_token=access_token,
        refresh_token="",
        expires_in=expires_in,
        memberships=demo_memberships,
        active_organization_id=target.organization_id,
        is_demo=True,
        demo_profile_key=target.profile_key,
        workspace_name=target.organization_name,
    )
