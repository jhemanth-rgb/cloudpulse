import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

CostMetric = Literal["effective", "billed"]
AnomalyStatus = Literal["open", "acknowledged", "resolved", "false_positive"]
RecommendationStatus = Literal["open", "triaged", "in_progress", "dismissed"]
ConfidenceTier = Literal["high_telemetry", "medium_advisor", "low_billing_only"]
EvidenceSource = Literal[
    "billing_only",
    "billing_supported",
    "telemetry_supported",
    "provider_metadata",
    "provider_verified",
]


class PvmWaterfallComponents(BaseModel):
    baseline_total: Decimal
    comparison_total: Decimal
    total_delta: Decimal
    new_resources_delta: Decimal
    volume_delta: Decimal
    rate_discount_delta: Decimal
    removed_resources_delta: Decimal
    fees_credits_delta: Decimal
    reconciliation_diff: Decimal


class PvmDriverItem(BaseModel):
    provider_key: str
    sub_account_id: str | None
    service_name: str
    sku_id: str | None
    resource_id: str | None
    driver_category: Literal[
        "new_resources",
        "volume_change",
        "rate_discount_change",
        "removed_resources",
        "fees_credits",
    ]
    baseline_cost: Decimal
    comparison_cost: Decimal
    baseline_quantity: Decimal
    comparison_quantity: Decimal
    baseline_unit_price: Decimal | None
    comparison_unit_price: Decimal | None
    delta_amount: Decimal
    delta_pct: Decimal | None
    explanation: str


class ServiceMixShiftItem(BaseModel):
    provider_key: str
    service_name: str
    baseline_cost: Decimal
    comparison_cost: Decimal
    baseline_share_pct: Decimal
    comparison_share_pct: Decimal
    share_shift_pct: Decimal
    cost_delta: Decimal


class CostExplainResponse(BaseModel):
    currency: str
    cost_metric: CostMetric
    baseline_start: date
    baseline_end: date
    comparison_start: date
    comparison_end: date
    has_sufficient_data: bool
    currency_consistency_ok: bool
    raw_billing_currencies: list[str]
    summary_explanation: str
    components: PvmWaterfallComponents
    top_drivers: list[PvmDriverItem]
    service_mix_shifts: list[ServiceMixShiftItem]


class AnomalyOut(BaseModel):
    id: uuid.UUID
    detected_date: date
    scope_type: str
    scope_ref: str
    provider_key: str | None
    service_name: str | None
    cost_metric: str
    currency: str
    actual_cost: Decimal
    expected_cost: Decimal
    expected_upper_bound: Decimal
    deviation_amount: Decimal
    deviation_pct: Decimal
    mad_score: Decimal
    confidence_score: Decimal
    severity: str
    detection_mode: str
    is_observed: bool
    history_days_used: int
    explanation: str
    top_contributors: list[dict[str, Any]]
    evidence_payload: dict[str, Any]
    status: str
    created_at: datetime


class AnomalyEvaluationResponse(BaseModel):
    status: Literal["completed", "insufficient_history"]
    cost_metric: CostMetric
    history_days_available: int
    detection_mode: str
    seasonal_baseline_used: bool
    guardrail_message: str | None
    anomalies_detected: int
    anomalies: list[AnomalyOut]


class AnomalyListResponse(BaseModel):
    items: list[AnomalyOut]
    total_count: int
    limit: int
    offset: int


class AnomalyTriageRequest(BaseModel):
    status: AnomalyStatus


class RecommendationOut(BaseModel):
    id: uuid.UUID
    provider_key: str
    sub_account_id: str | None
    resource_id: str | None
    service_name: str
    recommendation_type: str
    title: str
    explanation: str
    confidence_tier: ConfidenceTier
    evidence_source: EvidenceSource
    impact_calculable: bool
    estimated_monthly_savings: Decimal
    currency: str
    supporting_evidence: dict[str, Any]
    data_freshness: str
    limitations: str
    next_investigation: str
    status: str
    dismissed_reason: str | None
    created_at: datetime
    updated_at: datetime
    savings_verification_note: str = (
        "Estimated potential impact only; realized savings are verified post-action "
        "in Stage 6 Savings Ledger."
    )


class RecommendationListResponse(BaseModel):
    items: list[RecommendationOut]
    total_count: int
    total_calculable_monthly_savings: Decimal
    limit: int
    offset: int


class RecommendationEvaluationResponse(BaseModel):
    rules_evaluated: list[str]
    findings_upserted: int
    data_freshness: str
    recommendations: list[RecommendationOut]


class RecommendationDetailResponse(BaseModel):
    recommendation: RecommendationOut
    recent_daily_costs: list[dict[str, Any]]


class RecommendationTriageRequest(BaseModel):
    status: RecommendationStatus
    dismissed_reason: str | None = Field(default=None, max_length=500)
