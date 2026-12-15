import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel

BreakdownDimension = Literal[
    "provider_key",
    "service_name",
    "service_category",
    "sub_account_id",
    "region_id",
    "resource_id",
    "cost_center_id",
    "charge_category",
    "billing_period",
    "billing_currency",
]


class ProviderCostItem(BaseModel):
    provider_key: str
    billed_cost: Decimal
    effective_cost: Decimal
    record_count: int
    share_percent: float


class BillingPeriodCostItem(BaseModel):
    billing_period_start: date
    billed_cost: Decimal
    effective_cost: Decimal
    record_count: int


class CostSummaryResponse(BaseModel):
    has_any_data: bool
    period_start: date | None
    period_end: date | None
    currency: str = "USD"
    total_billed_cost: Decimal
    total_effective_cost: Decimal
    billed_vs_effective_delta: Decimal
    record_count: int
    active_providers: list[str]
    provider_totals: list[ProviderCostItem]
    billing_periods: list[BillingPeriodCostItem]


class TimeseriesPoint(BaseModel):
    usage_date: date
    provider_key: str
    billed_cost: Decimal
    effective_cost: Decimal
    record_count: int


class CostTimeseriesResponse(BaseModel):
    currency: str = "USD"
    period_start: date | None
    period_end: date | None
    points: list[TimeseriesPoint]


class BreakdownItem(BaseModel):
    key: str
    billed_cost: Decimal
    effective_cost: Decimal
    record_count: int
    share_percent: float


class CostBreakdownResponse(BaseModel):
    dimension: BreakdownDimension
    currency: str = "USD"
    total_billed_cost: Decimal = Decimal("0")
    total_effective_cost: Decimal
    total_count: int = 0
    limit: int = 20
    offset: int = 0
    items: list[BreakdownItem]


class CanonicalRecordOut(BaseModel):
    id: uuid.UUID
    import_job_id: uuid.UUID
    raw_file_id: uuid.UUID | None
    original_filename: str | None
    source_row_ref: str
    billing_period_start: datetime
    charge_period_start: datetime
    provider_key: str
    billing_account_id: str
    sub_account_id: str | None
    sub_account_name: str | None
    service_category: str
    service_name: str
    charge_category: str
    charge_description: str | None
    sku_id: str | None
    usage_quantity: Decimal | None
    usage_unit: str | None
    region_id: str | None
    resource_id: str | None
    resource_name: str | None
    billing_currency: str
    billed_cost: Decimal
    effective_cost: Decimal
    billed_cost_normalized: Decimal
    effective_cost_normalized: Decimal
    amortization_status: str
    tags: dict[str, Any]
    provider_extensions: dict[str, Any]


class CanonicalRecordsResponse(BaseModel):
    items: list[CanonicalRecordOut]
    total: int
    limit: int
    offset: int


class ParquetServiceItem(BaseModel):
    provider_key: str
    service_name: str
    billed_cost: Decimal
    effective_cost: Decimal
    record_count: int


class ParquetAnalyticsResponse(BaseModel):
    engine: str = "duckdb"
    files_scanned: int
    total_rows: int
    total_billed_cost: Decimal
    total_effective_cost: Decimal
    by_provider: list[ProviderCostItem]
    top_services: list[ParquetServiceItem]
    query_duration_ms: float
