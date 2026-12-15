import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.auth.schemas import MembershipSummary, UserOut

DemoWorkspaceKey = Literal["startup-aws", "enterprise-multicloud", "ai-gpu-infra"]


class DemoWorkspaceProfileOut(BaseModel):
    profile_key: DemoWorkspaceKey
    organization_id: uuid.UUID
    organization_name: str
    scale_tier: str
    reporting_currency: str
    providers: list[str]
    headline: str
    description: str
    highlights: list[str]
    disclaimer: str = (
        "Synthetic demonstration dataset only. Contains zero real customer data or credentials."
    )


class DemoWorkspaceListResponse(BaseModel):
    workspaces: list[DemoWorkspaceProfileOut]
    synthetic_notice: str = (
        "Explore Demo launches short-lived, strictly read-only sessions isolated to synthetic "
        "workspaces via PostgreSQL Row-Level Security."
    )


class CreateDemoSessionRequest(BaseModel):
    workspace_key: DemoWorkspaceKey = "enterprise-multicloud"


class DemoSessionResponse(BaseModel):
    user: UserOut
    access_token: str
    refresh_token: str = ""
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    memberships: list[MembershipSummary]
    active_organization_id: uuid.UUID
    is_demo: bool = True
    demo_profile_key: DemoWorkspaceKey
    workspace_name: str
    disclaimer: str = Field(
        default=(
            "Synthetic Demonstration Mode · Read-Only Sandbox · No access to customer "
            "organizations, real billing data, cloud credentials, or admin mutations."
        )
    )
