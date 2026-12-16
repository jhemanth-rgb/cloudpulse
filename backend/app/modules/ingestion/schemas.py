import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class PresignUploadRequest(BaseModel):
    filename: str = Field(min_length=3, max_length=255)
    content_type: str = Field(default="text/csv", max_length=120)
    file_size_bytes: int = Field(gt=0)
    provider_hint: Literal["auto", "aws", "azure", "gcp", "focus"] = "auto"


class PresignUploadResponse(BaseModel):
    upload_id: uuid.UUID
    storage_key: str
    upload_url: str
    method: Literal["PUT", "POST"] = "PUT"
    expires_in_seconds: int
    max_upload_bytes: int


class AuthorizeClientUploadResponse(BaseModel):
    upload_id: uuid.UUID
    organization_id: uuid.UUID
    storage_key: str
    content_type: str
    max_upload_bytes: int
    expires_in_seconds: int


class ReconcileStaleJobsResponse(BaseModel):
    reconciled_count: int
    cutoff: datetime
    job_ids: list[uuid.UUID]


class CompleteUploadRequest(BaseModel):
    upload_id: uuid.UUID
    storage_key: str = Field(min_length=10, max_length=512)
    original_filename: str = Field(min_length=3, max_length=255)
    provider_hint: Literal["auto", "aws", "azure", "gcp", "focus"] = "auto"
    period_status: Literal["open", "closed"] = "open"
    connection_id: uuid.UUID | None = None


class ImportJobOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    connection_id: uuid.UUID | None
    raw_file_id: uuid.UUID | None
    provider_key: str
    detected_schema: str | None = None
    original_filename: str | None = None
    billing_period_start: date
    billing_period_end: date
    period_status: str
    snapshot_version: int
    is_active_snapshot: bool
    status: str
    rows_read: int
    rows_inserted: int
    total_billed_cost: Decimal
    total_effective_cost: Decimal
    reconciliation_delta: Decimal
    data_completeness_flags: dict[str, Any]
    canonical_parquet_uri: str | None
    error_detail: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class ImportJobListResponse(BaseModel):
    items: list[ImportJobOut]
    total_count: int
    limit: int
    offset: int


class ProviderFreshnessItem(BaseModel):
    provider_key: str
    latest_job_id: uuid.UUID | None = None
    latest_period_start: date
    latest_period_end: date
    period_status: str = "open"
    last_completed_at: datetime | None
    active_snapshots_count: int
    rows_inserted: int = 0
    total_billed_cost: Decimal = Decimal("0")
    total_effective_cost: Decimal = Decimal("0")
    reconciliation_delta: Decimal = Decimal("0")
    data_completeness_flags: dict[str, Any] = Field(default_factory=dict)
    amortization_statuses: list[str]
    parity_warnings: list[str]


class FreshnessSummaryResponse(BaseModel):
    providers: list[ProviderFreshnessItem]
    has_any_data: bool
    overall_warnings: list[str]
