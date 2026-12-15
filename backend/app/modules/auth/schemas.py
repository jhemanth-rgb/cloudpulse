import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    organization_name: str = Field(min_length=2, max_length=160)
    scale_tier: Literal["startup", "growth", "enterprise"] = "startup"
    reporting_currency: str = Field(default="USD", min_length=3, max_length=3)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=256)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=16, max_length=256)


class MembershipSummary(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    organization_slug: str
    reporting_currency: str
    scale_tier: str
    role_name: str
    membership_status: str


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    is_demo_user: bool = False
    created_at: datetime


class AuthResponse(BaseModel):
    user: UserOut
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    memberships: list[MembershipSummary]
    active_organization_id: uuid.UUID | None = None
    is_demo: bool = False


class MeResponse(BaseModel):
    user: UserOut
    memberships: list[MembershipSummary]
    active_organization_id: uuid.UUID | None = None
    active_role: str | None = None
    permissions: list[str] = Field(default_factory=list)
    is_demo: bool = False
    demo_profile_key: str | None = None
