import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ConnectionCreate(BaseModel):
    provider_key: Literal["aws", "azure", "gcp", "manual"]
    display_name: str = Field(min_length=2, max_length=160)
    auth_mode: Literal["upload_only", "aws_iam_role", "azure_sp", "gcp_sa"]
    config_metadata: dict[str, Any] = Field(default_factory=dict)
    credentials: dict[str, Any] | None = None


class ConnectionOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    provider_key: str
    display_name: str
    auth_mode: str
    external_id: str | None
    config_metadata: dict[str, Any]
    capabilities: dict[str, Any]
    status: str
    last_synced_at: datetime | None
    last_error_message: str | None
    created_at: datetime


class CloudAccountOut(BaseModel):
    id: uuid.UUID
    provider_key: str
    billing_account_id: str
    sub_account_id: str
    account_name: str | None
    hierarchy_path: list[Any]
    first_seen_at: datetime
    last_seen_at: datetime
