export interface MembershipSummary {
  organization_id: string;
  organization_name: string;
  organization_slug: string;
  reporting_currency: string;
  scale_tier: string;
  role_name: string;
  membership_status: string;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_demo_user?: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: UserProfile;
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  memberships: MembershipSummary[];
  active_organization_id: string | null;
  is_demo?: boolean;
}

export interface MeResponse {
  user: UserProfile;
  memberships: MembershipSummary[];
  active_organization_id: string | null;
  active_role: string | null;
  permissions: string[];
  is_demo?: boolean;
  demo_profile_key?: string | null;
}

export type DemoWorkspaceKey = "startup-aws" | "enterprise-multicloud" | "ai-gpu-infra";

export interface DemoWorkspaceProfileOut {
  profile_key: DemoWorkspaceKey;
  organization_id: string;
  organization_name: string;
  scale_tier: string;
  reporting_currency: string;
  providers: string[];
  headline: string;
  description: string;
  highlights: string[];
  disclaimer: string;
}

export interface DemoWorkspaceListResponse {
  workspaces: DemoWorkspaceProfileOut[];
  synthetic_notice: string;
}

export interface DemoSessionResponse extends AuthResponse {
  is_demo: boolean;
  demo_profile_key: DemoWorkspaceKey;
  workspace_name: string;
  disclaimer: string;
}

export interface OrganizationOut {
  id: string;
  name: string;
  slug: string;
  reporting_currency: string;
  scale_tier: string;
  retention_months: number;
  created_at: string;
}

export interface MemberOut {
  user_id: string;
  email: string;
  full_name: string;
  role_name: string;
  status: string;
  joined_at: string;
}

export interface ConnectionOut {
  id: string;
  organization_id: string;
  provider_key: string;
  display_name: string;
  auth_mode: string;
  external_id: string | null;
  config_metadata: Record<string, unknown>;
  capabilities: Record<string, unknown>;
  status: string;
  last_synced_at: string | null;
  last_error_message: string | null;
  created_at: string;
}

export interface AuditLogItem {
  id: string;
  organization_id: string;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogItem[];
  total_count: number;
  limit: number;
  offset: number;
}

export type CostBasis = "effective" | "billed";

export interface PresignUploadResponse {
  upload_id: string;
  storage_key: string;
  upload_url: string;
  method: string;
  expires_in_seconds: number;
  max_upload_bytes: number;
}

export interface BlobClientTokenResponse {
  upload_id: string;
  storage_key: string;
  content_type: string;
  max_upload_bytes: number;
  expires_in_seconds: number;
  client_token: string;
}

export interface ImportJobOut {
  id: string;
  organization_id: string;
  connection_id: string | null;
  raw_file_id: string | null;
  provider_key: string;
  detected_schema: string | null;
  original_filename: string | null;
  billing_period_start: string;
  billing_period_end: string;
  period_status: string;
  snapshot_version: number;
  is_active_snapshot: boolean;
  status: string;
  rows_read: number;
  rows_inserted: number;
  total_billed_cost: string;
  total_effective_cost: string;
  reconciliation_delta: string;
  data_completeness_flags: Record<string, unknown>;
  canonical_parquet_uri: string | null;
  error_detail: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ImportJobListResponse {
  items: ImportJobOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface ProviderFreshnessItem {
  provider_key: string;
  latest_job_id: string;
  latest_period_start: string;
  period_status: string;
  last_completed_at: string | null;
  rows_inserted: number;
  total_billed_cost: string;
  total_effective_cost: string;
  reconciliation_delta: string;
  data_completeness_flags: Record<string, unknown>;
}

export interface FreshnessSummaryResponse {
  has_any_data: boolean;
  providers: ProviderFreshnessItem[];
}

export interface ProviderCostItem {
  provider_key: string;
  billed_cost: string;
  effective_cost: string;
  record_count: number;
  share_percent: number;
}

export interface BillingPeriodCostItem {
  billing_period_start: string;
  billed_cost: string;
  effective_cost: string;
  record_count: number;
}

export interface CostSummaryResponse {
  has_any_data: boolean;
  period_start: string | null;
  period_end: string | null;
  currency: string;
  total_billed_cost: string;
  total_effective_cost: string;
  billed_vs_effective_delta: string;
  record_count: number;
  active_providers: string[];
  provider_totals: ProviderCostItem[];
  billing_periods: BillingPeriodCostItem[];
}

export interface TimeseriesPoint {
  usage_date: string;
  provider_key: string;
  billed_cost: string;
  effective_cost: string;
  record_count: number;
}

export interface CostTimeseriesResponse {
  currency: string;
  period_start: string | null;
  period_end: string | null;
  points: TimeseriesPoint[];
}

export interface BreakdownItem {
  key: string;
  billed_cost: string;
  effective_cost: string;
  record_count: number;
  share_percent: number;
}

export interface CostBreakdownResponse {
  dimension: string;
  currency: string;
  total_billed_cost: string;
  total_effective_cost: string;
  total_count: number;
  limit: number;
  offset: number;
  items: BreakdownItem[];
}

export interface CanonicalRecordOut {
  id: string;
  import_job_id: string;
  raw_file_id: string | null;
  original_filename: string | null;
  source_row_ref: string;
  billing_period_start: string;
  charge_period_start: string;
  provider_key: string;
  billing_account_id: string;
  sub_account_id: string | null;
  sub_account_name: string | null;
  service_category: string;
  service_name: string;
  charge_category: string;
  charge_description: string | null;
  sku_id: string | null;
  usage_quantity: string | null;
  usage_unit: string | null;
  region_id: string | null;
  resource_id: string | null;
  resource_name: string | null;
  billing_currency: string;
  billed_cost: string;
  effective_cost: string;
  billed_cost_normalized: string;
  effective_cost_normalized: string;
  amortization_status: string;
  tags: Record<string, unknown>;
  provider_extensions: Record<string, unknown>;
}

export interface CanonicalRecordsResponse {
  items: CanonicalRecordOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface ParquetAnalyticsResponse {
  engine: string;
  files_scanned: number;
  total_rows: number;
  total_billed_cost: string;
  total_effective_cost: string;
  by_provider: ProviderCostItem[];
  top_services: {
    provider_key: string;
    service_name: string;
    billed_cost: string;
    effective_cost: string;
    record_count: number;
  }[];
  query_duration_ms: number;
}

export interface PvmWaterfallComponents {
  baseline_total: string;
  comparison_total: string;
  total_delta: string;
  new_resources_delta: string;
  volume_delta: string;
  rate_discount_delta: string;
  removed_resources_delta: string;
  fees_credits_delta: string;
  reconciliation_diff: string;
}

export interface PvmDriverItem {
  provider_key: string;
  sub_account_id: string | null;
  service_name: string;
  sku_id: string | null;
  resource_id: string | null;
  driver_category:
    | "new_resources"
    | "volume_change"
    | "rate_discount_change"
    | "removed_resources"
    | "fees_credits";
  baseline_cost: string;
  comparison_cost: string;
  baseline_quantity: string;
  comparison_quantity: string;
  baseline_unit_price: string | null;
  comparison_unit_price: string | null;
  delta_amount: string;
  delta_pct: string | null;
  explanation: string;
}

export interface ServiceMixShiftItem {
  provider_key: string;
  service_name: string;
  baseline_cost: string;
  comparison_cost: string;
  baseline_share_pct: string;
  comparison_share_pct: string;
  share_shift_pct: string;
  cost_delta: string;
}

export interface CostExplainResponse {
  currency: string;
  cost_metric: "effective" | "billed";
  baseline_start: string;
  baseline_end: string;
  comparison_start: string;
  comparison_end: string;
  has_sufficient_data: boolean;
  currency_consistency_ok: boolean;
  raw_billing_currencies: string[];
  summary_explanation: string;
  components: PvmWaterfallComponents;
  top_drivers: PvmDriverItem[];
  service_mix_shifts: ServiceMixShiftItem[];
}

export interface AnomalyOut {
  id: string;
  detected_date: string;
  scope_type: string;
  scope_ref: string;
  provider_key: string | null;
  service_name: string | null;
  cost_metric: string;
  currency: string;
  actual_cost: string;
  expected_cost: string;
  expected_upper_bound: string;
  deviation_amount: string;
  deviation_pct: string;
  mad_score: string;
  confidence_score: string;
  severity: string;
  detection_mode: string;
  is_observed: boolean;
  history_days_used: number;
  explanation: string;
  top_contributors: {
    provider_key: string;
    service_name: string;
    resource_id: string | null;
    actual_cost: string;
  }[];
  evidence_payload: Record<string, unknown>;
  status: string;
  created_at: string;
}

export interface AnomalyEvaluationResponse {
  status: "completed" | "insufficient_history";
  cost_metric: "effective" | "billed";
  history_days_available: number;
  detection_mode: string;
  seasonal_baseline_used: boolean;
  guardrail_message: string | null;
  anomalies_detected: number;
  anomalies: AnomalyOut[];
}

export interface AnomalyListResponse {
  items: AnomalyOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface RecommendationOut {
  id: string;
  provider_key: string;
  sub_account_id: string | null;
  resource_id: string | null;
  service_name: string;
  recommendation_type: string;
  title: string;
  explanation: string;
  confidence_tier: "high_telemetry" | "medium_advisor" | "low_billing_only";
  evidence_source:
    | "billing_only"
    | "billing_supported"
    | "telemetry_supported"
    | "provider_metadata"
    | "provider_verified";
  impact_calculable: boolean;
  estimated_monthly_savings: string;
  currency: string;
  supporting_evidence: Record<string, unknown>;
  data_freshness: string;
  limitations: string;
  next_investigation: string;
  status: string;
  dismissed_reason: string | null;
  created_at: string;
  updated_at: string;
  savings_verification_note: string;
}

export interface RecommendationListResponse {
  items: RecommendationOut[];
  total_count: number;
  total_calculable_monthly_savings: string;
  limit: number;
  offset: number;
}

export interface RecommendationEvaluationResponse {
  rules_evaluated: string[];
  findings_upserted: number;
  data_freshness: string;
  recommendations: RecommendationOut[];
}

export interface RecommendationDetailResponse {
  recommendation: RecommendationOut;
  recent_daily_costs: {
    usage_date: string;
    billed_cost: string;
    effective_cost: string;
    usage_quantity: string;
  }[];
}

export interface ForecastPointOut {
  target_date: string;
  p10_cost: string;
  p50_cost: string;
  p90_cost: string;
}

export interface MonthlyForecastBucket {
  month_start: string;
  days_count: number;
  p10_total: string;
  p50_total: string;
  p90_total: string;
}

export interface HistoricalDailyPoint {
  usage_date: string;
  cost: string;
}

export interface ModelBacktestComparison {
  model_name: string;
  mae: string;
  wape_pct: string;
  bias: string;
  interval_coverage_pct: string;
  selected: boolean;
}

export interface ForecastRunOut {
  id: string;
  scope_type: string;
  scope_ref: string;
  cost_metric: string;
  granularity: string;
  currency: string;
  status: string;
  model_name: string;
  model_version: string;
  training_window_start: string | null;
  training_window_end: string | null;
  history_days_used: number;
  forecast_horizon_days: number;
  backtest_mae: string | null;
  backtest_wape_pct: string | null;
  backtest_bias: string | null;
  interval_coverage_pct: string | null;
  model_comparison: ModelBacktestComparison[];
  limitations: string;
  data_freshness: string;
  generated_at: string;
  disclaimer: string;
}

export interface ForecastDetailResponse {
  forecast: ForecastRunOut;
  historical_series: HistoricalDailyPoint[];
  observations: ForecastPointOut[];
  monthly_summary: MonthlyForecastBucket[];
}

export interface ForecastHistoryListResponse {
  items: ForecastRunOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface ForecastScopesResponse {
  latest_billing_date: string | null;
  providers: string[];
  services: string[];
  cost_centers: { id: string; name: string; code: string }[];
}

export interface BudgetOut {
  id: string;
  name: string;
  scope_type: string;
  scope_ref: string;
  period_type: string;
  cost_metric: string;
  amount_limit: string;
  currency: string;
  alert_thresholds: number[];
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface BudgetPerformanceItem {
  budget: BudgetOut;
  period_start: string;
  period_end: string;
  actual_spend: string;
  remaining_budget: string;
  utilization_pct: string;
  daily_burn_rate: string;
  projected_period_p50: string | null;
  projected_period_p90: string | null;
  forecast_vs_budget_delta_p50: string | null;
  estimated_exhaustion_date: string | null;
  status_indicator: "on_track" | "at_risk" | "projected_breach" | "exceeded";
  forecast_limitations: string | null;
}

export interface BudgetListResponse {
  items: BudgetPerformanceItem[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface BudgetAlertOut {
  id: string;
  budget_id: string;
  period_start: string;
  period_end: string;
  threshold_pct: number;
  trigger_type: string;
  actual_spend: string;
  projected_spend: string;
  utilization_pct: string;
  status: string;
  message: string;
  created_at: string;
}

export interface BudgetAlertListResponse {
  items: BudgetAlertOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface ForecastVsBudgetComparisonItem {
  budget_id: string;
  budget_name: string;
  scope_type: string;
  scope_ref: string;
  period_start: string;
  period_end: string;
  amount_limit: string;
  actual_to_date: string;
  forecast_p10_period_total: string | null;
  forecast_p50_period_total: string | null;
  forecast_p90_period_total: string | null;
  p50_variance_amount: string | null;
  p50_variance_pct: string | null;
  forecast_available: boolean;
  note: string;
}

export interface ForecastVsBudgetResponse {
  currency: string;
  items: ForecastVsBudgetComparisonItem[];
}

export interface OptimizationOpportunityOut {
  id: string;
  provider_key: string;
  sub_account_id: string | null;
  resource_id: string | null;
  service_category: string;
  service_name: string;
  recommendation_type: string;
  optimization_category: string;
  title: string;
  explanation: string;
  confidence_tier: string;
  confidence_score: string;
  evidence_source: string;
  evidence_provenance_label: string;
  impact_calculable: boolean;
  estimated_monthly_savings: string;
  estimated_annual_savings: string;
  overlap_adjusted_monthly_savings: string;
  overlap_group_key: string | null;
  currency: string;
  supporting_evidence: Record<string, unknown>;
  calculation_methodology: string;
  assumptions: string[];
  implementation_complexity: string;
  risk_level: string;
  operational_impact: string;
  data_freshness: string;
  limitations: string;
  next_investigation: string;
  status: string;
  accepted_at: string | null;
  implemented_at: string | null;
  rejected_reason: string | null;
  dismissed_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface CategorySavingsBucket {
  optimization_category: string;
  count: number;
  raw_monthly_savings: string;
  non_overlapping_monthly_savings: string;
}

export interface ConfidenceSavingsBucket {
  confidence_tier: string;
  evidence_source: string;
  count: number;
  non_overlapping_monthly_savings: string;
}

export interface OptimizationPortfolioSummary {
  currency: string;
  total_opportunities: number;
  calculable_opportunities: number;
  total_raw_monthly_savings: string;
  total_non_overlapping_monthly_savings: string;
  total_non_overlapping_annual_savings: string;
  overlap_deduction_amount: string;
  data_freshness: string;
  by_category: CategorySavingsBucket[];
  by_confidence: ConfidenceSavingsBucket[];
  savings_disclosure: string;
}

export interface OptimizationListResponse {
  summary: OptimizationPortfolioSummary;
  items: OptimizationOpportunityOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface OptimizationEvaluateResponse {
  rules_evaluated: string[];
  recommendations_upserted: number;
  summary: OptimizationPortfolioSummary;
  items: OptimizationOpportunityOut[];
}

export interface SimulationLeverImpact {
  lever: string;
  description: string;
  monthly_effective_delta: string;
  monthly_billed_delta: string;
}

export interface SimulationScopeBreakdown {
  key: string;
  baseline_effective: string;
  projected_effective: string;
  monthly_savings: string;
  reduction_pct: string;
}

export interface SimulationResultResponse {
  has_baseline_data: boolean;
  currency: string;
  cost_metric: "effective" | "billed";
  base_period_start: string | null;
  base_period_end: string | null;
  observed_days: number;
  baseline_monthly_billed: string;
  baseline_monthly_effective: string;
  projected_monthly_billed: string;
  projected_monthly_effective: string;
  estimated_monthly_savings: string;
  estimated_annual_savings: string;
  reduction_pct: string;
  overlap_deduction_applied: string;
  lever_impacts: SimulationLeverImpact[];
  provider_breakdown: SimulationScopeBreakdown[];
  service_breakdown: SimulationScopeBreakdown[];
  assumptions_disclosure: string[];
  operational_tradeoffs: string[];
  reproducibility_hash: string;
}

export interface ScenarioOut {
  id: string;
  name: string;
  description: string | null;
  base_period_start: string;
  base_period_end: string;
  cost_metric: string;
  currency: string;
  parameters: Record<string, unknown>;
  baseline_monthly_billed: string;
  baseline_monthly_effective: string;
  projected_monthly_billed: string;
  projected_monthly_effective: string;
  estimated_monthly_savings: string;
  estimated_annual_savings: string;
  reduction_pct: string;
  breakdown: Record<string, unknown>[];
  assumptions_disclosure: string[];
  operational_tradeoffs: string[];
  reproducibility_hash: string;
  created_at: string;
}

export interface ScenarioListResponse {
  items: ScenarioOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface SavingsLedgerEntryOut {
  id: string;
  recommendation_id: string | null;
  scenario_id: string | null;
  record_stage: string;
  verification_status: string;
  provider_key: string;
  service_name: string;
  sub_account_id: string | null;
  resource_id: string | null;
  target_scope_filter: Record<string, unknown>;
  currency: string;
  baseline_window_start: string;
  baseline_window_end: string;
  baseline_daily_effective: string;
  baseline_monthly_effective: string;
  expected_monthly_savings: string;
  simulated_monthly_savings: string;
  verification_window_days: number;
  verification_start_date: string | null;
  verification_end_date: string | null;
  realized_savings_to_date: string;
  observed_monthly_runrate_savings: string;
  realization_rate_pct: string | null;
  evidence_source: string;
  attribution_methodology: string;
  confounding_flags: string[];
  daily_verification_series: {
    usage_date: string;
    baseline_daily_effective: string;
    actual_daily_effective: string;
    daily_savings: string;
    usage_quantity: string;
  }[];
  overlap_group_key: string | null;
  is_double_count_protected: boolean;
  implemented_at: string | null;
  last_evaluated_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface SavingsLedgerSummary {
  currency: string;
  total_identified_monthly_savings: string;
  total_accepted_monthly_savings: string;
  total_simulated_monthly_savings: string;
  total_implemented_expected_monthly: string;
  total_verified_realized_to_date: string;
  total_observed_monthly_runrate_savings: string;
  overall_realization_pct: string | null;
  counts_by_stage: Record<string, number>;
  counts_by_verification_status: Record<string, number>;
  by_provider: {
    provider_key: string;
    expected_monthly_savings: string;
    realized_savings_to_date: string;
    entry_count: number;
  }[];
  by_service: {
    service_name: string;
    provider_key: string;
    expected_monthly_savings: string;
    realized_savings_to_date: string;
    entry_count: number;
  }[];
  savings_over_time: {
    usage_date: string;
    daily_expected_savings: string;
    daily_realized_savings: string;
  }[];
  double_count_protection_note: string;
}

export interface SavingsLedgerListResponse {
  summary: SavingsLedgerSummary;
  items: SavingsLedgerEntryOut[];
  total_count: number;
  limit: number;
  offset: number;
}

export interface SavingsLedgerDetailResponse {
  entry: SavingsLedgerEntryOut;
  recommendation: OptimizationOpportunityOut | null;
  scenario: ScenarioOut | null;
}

export interface OptimizationDetailResponse {
  recommendation: OptimizationOpportunityOut;
  recent_daily_costs: {
    usage_date: string;
    billed_cost: string;
    effective_cost: string;
    usage_quantity: string;
  }[];
  ledger_entry: SavingsLedgerEntryOut | null;
}
