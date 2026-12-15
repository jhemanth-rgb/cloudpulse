import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

CostMetric = Literal["effective", "billed"]

OptimizationCategory = Literal[
    "compute_rightsizing",
    "idle_resource",
    "storage_tier",
    "nonprod_scheduling",
    "commitment_coverage",
    "unusual_recurring_pattern",
    "service_alternative",
    "unusual_service_spend",
]

OptimizationStatus = Literal[
    "open",
    "triaged",
    "accepted",
    "in_progress",
    "implemented",
    "verified",
    "rejected",
    "dismissed",
]

ComplexityLevel = Literal["low", "medium", "high"]
RiskLevel = Literal["low", "medium", "high"]
ConfidenceTier = Literal["high_telemetry", "medium_advisor", "low_billing_only"]
EvidenceSource = Literal[
    "billing_only",
    "billing_supported",
    "telemetry_supported",
    "provider_metadata",
    "provider_verified",
]

CommitmentTerm = Literal["1yr_no_upfront", "1yr_all_upfront"]
LedgerStage = Literal[
    "identified",
    "accepted",
    "simulated",
    "implemented",
    "verified",
    "rejected",
]
VerificationStatus = Literal[
    "pending",
    "measuring",
    "verified",
    "partial",
    "reverted",
    "inconclusive",
    "not_applicable",
]


class OptimizationOpportunityOut(BaseModel):
    id: uuid.UUID
    provider_key: str
    sub_account_id: str | None
    resource_id: str | None
    service_category: str
    service_name: str
    recommendation_type: str
    optimization_category: str
    title: str
    explanation: str
    confidence_tier: str
    confidence_score: Decimal
    evidence_source: str
    evidence_provenance_label: str
    impact_calculable: bool
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal
    overlap_adjusted_monthly_savings: Decimal
    overlap_group_key: str | None
    currency: str
    supporting_evidence: dict[str, Any]
    calculation_methodology: str
    assumptions: list[str]
    implementation_complexity: str
    risk_level: str
    operational_impact: str
    data_freshness: str
    limitations: str
    next_investigation: str
    status: str
    accepted_at: datetime | None
    implemented_at: datetime | None
    rejected_reason: str | None
    dismissed_reason: str | None
    created_at: datetime
    updated_at: datetime


class CategorySavingsBucket(BaseModel):
    optimization_category: str
    count: int
    raw_monthly_savings: Decimal
    non_overlapping_monthly_savings: Decimal


class ConfidenceSavingsBucket(BaseModel):
    confidence_tier: str
    evidence_source: str
    count: int
    non_overlapping_monthly_savings: Decimal


class OptimizationPortfolioSummary(BaseModel):
    currency: str
    total_opportunities: int
    calculable_opportunities: int
    total_raw_monthly_savings: Decimal
    total_non_overlapping_monthly_savings: Decimal
    total_non_overlapping_annual_savings: Decimal
    overlap_deduction_amount: Decimal
    data_freshness: str
    by_category: list[CategorySavingsBucket]
    by_confidence: list[ConfidenceSavingsBucket]
    savings_disclosure: str = (
        "Estimated optimization savings are non-overlapping theoretical projections bounded by "
        "each resource's baseline spend. They are NOT realized savings until implemented "
        "and verified against post-action billing in the Savings Ledger."
    )


class OptimizationEvaluateRequest(BaseModel):
    provider_key: str | None = None
    currency: str | None = None


class OptimizationEvaluateResponse(BaseModel):
    rules_evaluated: list[str]
    recommendations_upserted: int
    summary: OptimizationPortfolioSummary
    items: list[OptimizationOpportunityOut]


class OptimizationListResponse(BaseModel):
    summary: OptimizationPortfolioSummary
    items: list[OptimizationOpportunityOut]
    total_count: int
    limit: int
    offset: int


class OptimizationDetailResponse(BaseModel):
    recommendation: OptimizationOpportunityOut
    recent_daily_costs: list[dict[str, Any]]
    ledger_entry: "SavingsLedgerEntryOut | None"


class RecommendationLifecycleRequest(BaseModel):
    status: OptimizationStatus
    implemented_at: datetime | None = None
    rejected_reason: str | None = Field(default=None, max_length=500)
    dismissed_reason: str | None = Field(default=None, max_length=500)


class ServiceOverrideInput(BaseModel):
    service_name: str = Field(min_length=1, max_length=160)
    reduction_pct: Decimal = Field(ge=Decimal("0"), le=Decimal("80"))


class SimulateScenarioRequest(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    base_period_days: int = Field(default=30, ge=7, le=90)
    cost_metric: CostMetric = "effective"
    provider_key: str | None = None
    selected_rec_ids: list[uuid.UUID] = Field(default_factory=list)
    rightsizing_adoption_pct: Decimal = Field(
        default=Decimal("0"), ge=Decimal("0"), le=Decimal("100")
    )
    rightsizing_discount_pct: Decimal = Field(
        default=Decimal("25"), ge=Decimal("5"), le=Decimal("50")
    )
    storage_tier_shift_pct: Decimal = Field(
        default=Decimal("0"), ge=Decimal("0"), le=Decimal("100")
    )
    nonprod_schedule_reduction_pct: Decimal = Field(
        default=Decimal("0"), ge=Decimal("0"), le=Decimal("75")
    )
    commitment_coverage_pct: Decimal = Field(
        default=Decimal("0"), ge=Decimal("0"), le=Decimal("90")
    )
    commitment_term: CommitmentTerm = "1yr_no_upfront"
    workload_growth_pct: Decimal = Field(default=Decimal("0"), ge=Decimal("-30"), le=Decimal("150"))
    service_overrides: list[ServiceOverrideInput] = Field(default_factory=list)


class SimulationLeverImpact(BaseModel):
    lever: str
    description: str
    monthly_effective_delta: Decimal
    monthly_billed_delta: Decimal


class SimulationScopeBreakdown(BaseModel):
    key: str
    baseline_effective: Decimal
    projected_effective: Decimal
    monthly_savings: Decimal
    reduction_pct: Decimal


class SimulationResultResponse(BaseModel):
    has_baseline_data: bool
    currency: str
    cost_metric: CostMetric
    base_period_start: date | None
    base_period_end: date | None
    observed_days: int
    baseline_monthly_billed: Decimal
    baseline_monthly_effective: Decimal
    projected_monthly_billed: Decimal
    projected_monthly_effective: Decimal
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal
    reduction_pct: Decimal
    overlap_deduction_applied: Decimal
    lever_impacts: list[SimulationLeverImpact]
    provider_breakdown: list[SimulationScopeBreakdown]
    service_breakdown: list[SimulationScopeBreakdown]
    assumptions_disclosure: list[str]
    operational_tradeoffs: list[str]
    reproducibility_hash: str


class ScenarioOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    base_period_start: date
    base_period_end: date
    cost_metric: str
    currency: str
    parameters: dict[str, Any]
    baseline_monthly_billed: Decimal
    baseline_monthly_effective: Decimal
    projected_monthly_billed: Decimal
    projected_monthly_effective: Decimal
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal
    reduction_pct: Decimal
    breakdown: list[dict[str, Any]]
    assumptions_disclosure: list[str]
    operational_tradeoffs: list[str]
    reproducibility_hash: str
    created_at: datetime


class ScenarioListResponse(BaseModel):
    items: list[ScenarioOut]
    total_count: int
    limit: int
    offset: int


class DailyVerificationPoint(BaseModel):
    usage_date: date
    baseline_daily_effective: Decimal
    actual_daily_effective: Decimal
    daily_savings: Decimal
    usage_quantity: Decimal


class SavingsLedgerEntryOut(BaseModel):
    id: uuid.UUID
    recommendation_id: uuid.UUID | None
    scenario_id: uuid.UUID | None
    record_stage: str
    verification_status: str
    provider_key: str
    service_name: str
    sub_account_id: str | None
    resource_id: str | None
    target_scope_filter: dict[str, Any]
    currency: str
    baseline_window_start: date
    baseline_window_end: date
    baseline_daily_effective: Decimal
    baseline_monthly_effective: Decimal
    expected_monthly_savings: Decimal
    simulated_monthly_savings: Decimal
    verification_window_days: int
    verification_start_date: date | None
    verification_end_date: date | None
    realized_savings_to_date: Decimal
    observed_monthly_runrate_savings: Decimal
    realization_rate_pct: Decimal | None
    evidence_source: str
    attribution_methodology: str
    confounding_flags: list[str]
    daily_verification_series: list[dict[str, Any]]
    overlap_group_key: str | None
    is_double_count_protected: bool
    implemented_at: datetime | None
    last_evaluated_at: datetime | None
    created_at: datetime
    updated_at: datetime


class LedgerProviderBreakdown(BaseModel):
    provider_key: str
    expected_monthly_savings: Decimal
    realized_savings_to_date: Decimal
    entry_count: int


class LedgerServiceBreakdown(BaseModel):
    service_name: str
    provider_key: str
    expected_monthly_savings: Decimal
    realized_savings_to_date: Decimal
    entry_count: int


class LedgerTimeBucket(BaseModel):
    usage_date: date
    daily_expected_savings: Decimal
    daily_realized_savings: Decimal


class SavingsLedgerSummary(BaseModel):
    currency: str
    total_identified_monthly_savings: Decimal
    total_accepted_monthly_savings: Decimal
    total_simulated_monthly_savings: Decimal
    total_implemented_expected_monthly: Decimal
    total_verified_realized_to_date: Decimal
    total_observed_monthly_runrate_savings: Decimal
    overall_realization_pct: Decimal | None
    counts_by_stage: dict[str, int]
    counts_by_verification_status: dict[str, int]
    by_provider: list[LedgerProviderBreakdown]
    by_service: list[LedgerServiceBreakdown]
    savings_over_time: list[LedgerTimeBucket]
    double_count_protection_note: str


class SavingsLedgerListResponse(BaseModel):
    summary: SavingsLedgerSummary
    items: list[SavingsLedgerEntryOut]
    total_count: int
    limit: int
    offset: int


class SavingsLedgerDetailResponse(BaseModel):
    entry: SavingsLedgerEntryOut
    recommendation: OptimizationOpportunityOut | None
    scenario: ScenarioOut | None


OptimizationDetailResponse.model_rebuild()
