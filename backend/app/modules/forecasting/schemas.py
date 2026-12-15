import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

ForecastScopeType = Literal["organization", "provider", "service", "cost_center"]
ForecastGranularity = Literal["daily", "monthly"]
CostMetric = Literal["effective", "billed"]
BudgetPeriodType = Literal["monthly", "quarterly"]
AlertStatus = Literal["open", "acknowledged", "resolved"]


class GenerateForecastRequest(BaseModel):
    scope_type: ForecastScopeType = "organization"
    scope_ref: str = Field(default="all", min_length=1, max_length=160)
    cost_metric: CostMetric = "effective"
    granularity: ForecastGranularity = "daily"
    horizon_days: int = Field(default=30, ge=7, le=365)


class ForecastPointOut(BaseModel):
    target_date: date
    p10_cost: Decimal
    p50_cost: Decimal
    p90_cost: Decimal


class MonthlyForecastBucket(BaseModel):
    month_start: date
    days_count: int
    p10_total: Decimal
    p50_total: Decimal
    p90_total: Decimal


class HistoricalDailyPoint(BaseModel):
    usage_date: date
    cost: Decimal


class ModelBacktestComparison(BaseModel):
    model_name: str
    mae: Decimal
    wape_pct: Decimal
    bias: Decimal
    interval_coverage_pct: Decimal
    selected: bool


class ForecastRunOut(BaseModel):
    id: uuid.UUID
    scope_type: str
    scope_ref: str
    cost_metric: str
    granularity: str
    currency: str
    status: str
    model_name: str
    model_version: str
    training_window_start: date | None
    training_window_end: date | None
    history_days_used: int
    forecast_horizon_days: int
    backtest_mae: Decimal | None
    backtest_wape_pct: Decimal | None
    backtest_bias: Decimal | None
    interval_coverage_pct: Decimal | None
    model_comparison: list[ModelBacktestComparison]
    limitations: str
    data_freshness: str
    generated_at: datetime
    disclaimer: str = (
        "Statistical projection intervals (P10/P50/P90) reflect historical patterns and are not "
        "guaranteed future expenditure."
    )


class ForecastDetailResponse(BaseModel):
    forecast: ForecastRunOut
    historical_series: list[HistoricalDailyPoint]
    observations: list[ForecastPointOut]
    monthly_summary: list[MonthlyForecastBucket]


class ForecastHistoryListResponse(BaseModel):
    items: list[ForecastRunOut]
    total_count: int
    limit: int
    offset: int


class ForecastAccuracyResponse(BaseModel):
    forecast_id: uuid.UUID
    model_name: str
    model_version: str
    training_window_start: date | None
    training_window_end: date | None
    history_days_used: int
    mae: Decimal | None
    wape_pct: Decimal | None
    bias: Decimal | None
    interval_coverage_pct: Decimal | None
    model_comparison: list[ModelBacktestComparison]
    limitations: str


class CreateBudgetRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    scope_type: ForecastScopeType = "organization"
    scope_ref: str = Field(default="all", min_length=1, max_length=160)
    period_type: BudgetPeriodType = "monthly"
    cost_metric: CostMetric = "effective"
    amount_limit: Decimal = Field(gt=Decimal("0"))
    alert_thresholds: list[int] = Field(default_factory=lambda: [80, 100])


class UpdateBudgetRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    amount_limit: Decimal | None = Field(default=None, gt=Decimal("0"))
    alert_thresholds: list[int] | None = None
    is_active: bool | None = None


class BudgetOut(BaseModel):
    id: uuid.UUID
    name: str
    scope_type: str
    scope_ref: str
    period_type: str
    cost_metric: str
    amount_limit: Decimal
    currency: str
    alert_thresholds: list[int]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BudgetPerformanceItem(BaseModel):
    budget: BudgetOut
    period_start: date
    period_end: date
    actual_spend: Decimal
    remaining_budget: Decimal
    utilization_pct: Decimal
    daily_burn_rate: Decimal
    projected_period_p50: Decimal | None
    projected_period_p90: Decimal | None
    forecast_vs_budget_delta_p50: Decimal | None
    estimated_exhaustion_date: date | None
    status_indicator: Literal["on_track", "at_risk", "projected_breach", "exceeded"]
    forecast_limitations: str | None


class BudgetListResponse(BaseModel):
    items: list[BudgetPerformanceItem]
    total_count: int
    limit: int
    offset: int


class BudgetAlertOut(BaseModel):
    id: uuid.UUID
    budget_id: uuid.UUID
    period_start: date
    period_end: date
    threshold_pct: int
    trigger_type: str
    actual_spend: Decimal
    projected_spend: Decimal
    utilization_pct: Decimal
    status: str
    message: str
    created_at: datetime


class BudgetAlertListResponse(BaseModel):
    items: list[BudgetAlertOut]
    total_count: int
    limit: int
    offset: int


class AlertTriageRequest(BaseModel):
    status: AlertStatus


class ForecastVsBudgetComparisonItem(BaseModel):
    budget_id: uuid.UUID
    budget_name: str
    scope_type: str
    scope_ref: str
    period_start: date
    period_end: date
    amount_limit: Decimal
    actual_to_date: Decimal
    forecast_p10_period_total: Decimal | None
    forecast_p50_period_total: Decimal | None
    forecast_p90_period_total: Decimal | None
    p50_variance_amount: Decimal | None
    p50_variance_pct: Decimal | None
    forecast_available: bool
    note: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ForecastVsBudgetResponse(BaseModel):
    currency: str
    items: list[ForecastVsBudgetComparisonItem]
