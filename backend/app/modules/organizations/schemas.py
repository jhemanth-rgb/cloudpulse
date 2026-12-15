import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    reporting_currency: str = Field(default="USD", min_length=3, max_length=3)
    scale_tier: Literal["startup", "growth", "enterprise"] = "startup"


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    reporting_currency: str | None = Field(default=None, min_length=3, max_length=3)
    scale_tier: Literal["startup", "growth", "enterprise"] | None = None
    retention_months: int | None = Field(default=None, ge=3, le=84)


class OrganizationOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    reporting_currency: str
    scale_tier: str
    retention_months: int
    created_at: datetime


class MemberInviteRequest(BaseModel):
    email: EmailStr
    role_name: Literal["admin", "analyst", "viewer"] = "analyst"


class MemberRoleUpdateRequest(BaseModel):
    role_name: Literal["owner", "admin", "analyst", "viewer"]


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role_name: str
    status: str
    joined_at: datetime
