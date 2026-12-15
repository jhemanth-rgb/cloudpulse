import hashlib
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from app.modules.intelligence.waste import (
    LEGACY_GP2_HINTS,
    NONPROD_TAG_VALUES,
    STORAGE_ORPHAN_HINTS,
    ResourceBillingProfile,
    _extract_real_telemetry,
)
from app.modules.optimization.schemas import (
    ComplexityLevel,
    ConfidenceTier,
    EvidenceSource,
    OptimizationCategory,
    RiskLevel,
)

DECIMAL_6 = Decimal("0.000001")
ZERO = Decimal("0.000000")
DAYS_30 = Decimal("30")
MONTHS_12 = Decimal("12")

LEGACY_VM_HINTS = ("m4.", "c4.", "r4.", "t2.", "standard_d2_v2", "standard_f", "n1-standard")
PREMIUM_STORAGE_HINTS = ("io1", "io2", "premium_ssd", "p30", "p40", "pd-ssd")

ALL_STAGE7_RULES = [
    "IDLE_COMPUTE_TELEMETRY",
    "COMPUTE_RIGHTSIZING_TELEMETRY",
    "STORAGE_TIER_UPGRADE",
    "STALE_OR_UNEXPECTED_RESOURCE",
    "NONPROD_24X7",
    "SERVICE_ALTERNATIVE_LEGACY_GEN",
    "UNUSUAL_RECURRING_PATTERN",
    "UNUSUAL_SERVICE_SPEND",
    "COMMITMENT_COVERAGE_GAP",
]


@dataclass(frozen=True)
class OptimizationDraft:
    dedupe_key: str
    provider_key: str
    sub_account_id: str | None
    resource_id: str | None
    service_category: str
    service_name: str
    recommendation_type: str
    optimization_category: OptimizationCategory
    title: str
    explanation: str
    confidence_tier: ConfidenceTier
    confidence_score: Decimal
    evidence_source: EvidenceSource
    impact_calculable: bool
    estimated_monthly_savings: Decimal
    estimated_annual_savings: Decimal
    currency: str
    evidence_payload: dict[str, Any]
    calculation_methodology: str
    assumptions: list[str]
    implementation_complexity: ComplexityLevel
    risk_level: RiskLevel
    operational_impact: str
    overlap_group_key: str
    data_freshness: str
    limitations: str
    next_investigation: str


def q6(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_6, rounding=ROUND_HALF_UP)


def _dedupe(rule: str, provider: str, service: str, sub: str | None, res: str | None) -> str:
    raw = f"{rule}|{provider}|{service}|{sub or ''}|{res or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:64]


def _overlap_group(provider: str, sub: str | None, resource: str | None, fallback: str) -> str:
    if resource:
        return f"resource:{provider}:{sub or ''}:{resource}"[:158]
    return f"scope:{provider}:{sub or ''}:{fallback}"[:158]


def _provenance_label(evidence_source: str) -> str:
    mapping = {
        "telemetry_supported": "Telemetry-Supported Estimate",
        "provider_verified": "Provider-Verified Savings",
        "provider_metadata": "Provider Metadata Supported",
        "billing_supported": "Billing-Supported Estimate",
        "billing_only": "Billing Evidence Only",
    }
    return mapping.get(evidence_source, "Billing Evidence Only")


def evaluate_optimization_opportunities(
    *,
    resource_profiles: list[ResourceBillingProfile],
    daily_ondemand_compute_series: list[tuple[date, Decimal]],
    compute_service_keys_by_account_region: set[tuple[str, str]],
    window_start: date | None,
    window_end: date | None,
    currency: str = "USD",
) -> list[OptimizationDraft]:
    """Generate evidence-driven Stage 7 optimization recommendations without double-counting."""
    if not resource_profiles:
        return []

    freshness = (
        f"Billing window {window_start.isoformat()} to {window_end.isoformat()}"
        if window_start and window_end
        else "Active ingested billing snapshot"
    )
    drafts: list[OptimizationDraft] = []

    # Track per-service 7d jump aggregates cleanly for service-level spending anomalies
    service_windows: dict[tuple[str, str], dict[str, Decimal]] = {}

    for prof in resource_profiles:
        telemetry = _extract_real_telemetry(prof.sample_extensions)
        has_telemetry = bool(telemetry)
        sku_lower = (prof.sku_id or "").lower()
        svc_lower = prof.service_name.lower()
        res_lower = (prof.resource_id or "").lower()
        ext_blob = str(prof.sample_extensions).lower()
        monthly_run_rate = q6(prof.avg_daily_cost * DAYS_30)
        res_group = _overlap_group(
            prof.provider_key, prof.sub_account_id, prof.resource_id, prof.service_name
        )

        svc_key = (prof.provider_key, prof.service_name)
        bucket = service_windows.setdefault(svc_key, {"recent": ZERO, "prior": ZERO, "total": ZERO})
        bucket["recent"] += prof.recent_7d_cost
        bucket["prior"] += prof.prior_7d_cost
        bucket["total"] += prof.total_effective_cost

        # 1. Idle Compute (STRICTLY telemetry-backed — never infer idle compute from billing alone)
        cpu_p95 = telemetry.get("telemetry_cpu_p95_pct")
        if cpu_p95 is None:
            cpu_p95 = telemetry.get("cpu_p95_pct")

        if (
            prof.service_category == "Compute"
            and has_telemetry
            and cpu_p95 is not None
            and cpu_p95 < 5.0
            and prof.total_effective_cost >= Decimal("10.00")
        ):
            est_m = q6(monthly_run_rate * Decimal("0.50"))
            drafts.append(
                OptimizationDraft(
                    dedupe_key=_dedupe(
                        "IDLE_COMPUTE_TELEMETRY",
                        prof.provider_key,
                        prof.service_name,
                        prof.sub_account_id,
                        prof.resource_id,
                    ),
                    provider_key=prof.provider_key,
                    sub_account_id=prof.sub_account_id,
                    resource_id=prof.resource_id,
                    service_category=prof.service_category,
                    service_name=prof.service_name,
                    recommendation_type="IDLE_COMPUTE_TELEMETRY",
                    optimization_category="idle_resource",
                    title=f"Idle compute candidate ({cpu_p95:.1f}% P95 CPU) on {prof.service_name}",
                    explanation=(
                        f"Attached compute telemetry reports P95 CPU utilization of {cpu_p95:.1f}% "
                        f"(<5%) across {prof.active_days} days at a {monthly_run_rate:,.2f} "
                        f"{currency}/30d normalized run rate."
                    ),
                    confidence_tier="high_telemetry",
                    confidence_score=Decimal("0.9200"),
                    evidence_source="telemetry_supported",
                    impact_calculable=True,
                    estimated_monthly_savings=est_m,
                    estimated_annual_savings=q6(est_m * MONTHS_12),
                    currency=currency,
                    evidence_payload={
                        "rule": "IDLE_COMPUTE_TELEMETRY",
                        "telemetry_attached": True,
                        "telemetry_metrics": telemetry,
                        "active_days": prof.active_days,
                        "observed_effective_cost": str(prof.total_effective_cost),
                        "projected_30d_spend": str(monthly_run_rate),
                        "assumed_reduction_pct": 50,
                    },
                    calculation_methodology=(
                        "30-day effective run-rate (avg_daily_cost * 30) multiplied by a "
                        "conservative 50% one-tier downsize factor when P95 CPU < 5%."
                    ),
                    assumptions=[
                        "Memory and disk I/O headroom fits one smaller instance tier.",
                        "Downsizing applies evenly across observed instance hours.",
                    ],
                    implementation_complexity="medium",
                    risk_level="medium",
                    operational_impact=(
                        "Requires brief instance restart or rolling replacement in maintenance."
                    ),
                    overlap_group_key=res_group,
                    data_freshness=freshness,
                    limitations=(
                        "Memory telemetry was not supplied alongside CPU; verify peak RAM "
                        "usage before resizing."
                    ),
                    next_investigation=(
                        "Inspect workload memory P99 and confirm with service owner before "
                        "downsizing or terminating."
                    ),
                )
            )

        # 2. Compute Rightsizing (STRICTLY telemetry-backed: 5% <= CPU < 25%)
        elif (
            prof.service_category == "Compute"
            and has_telemetry
            and cpu_p95 is not None
            and 5.0 <= cpu_p95 < 25.0
            and prof.active_days >= 7
            and prof.total_effective_cost >= Decimal("15.00")
        ):
            est_m = q6(monthly_run_rate * Decimal("0.30"))
            drafts.append(
                OptimizationDraft(
                    dedupe_key=_dedupe(
                        "COMPUTE_RIGHTSIZING_TELEMETRY",
                        prof.provider_key,
                        prof.service_name,
                        prof.sub_account_id,
                        prof.resource_id,
                    ),
                    provider_key=prof.provider_key,
                    sub_account_id=prof.sub_account_id,
                    resource_id=prof.resource_id,
                    service_category=prof.service_category,
                    service_name=prof.service_name,
                    recommendation_type="COMPUTE_RIGHTSIZING_TELEMETRY",
                    optimization_category="compute_rightsizing",
                    title=f"Rightsize moderately underutilized compute ({cpu_p95:.1f}% P95 CPU)",
                    explanation=(
                        f"Telemetry indicates low-to-moderate P95 CPU ({cpu_p95:.1f}% < 25%) "
                        f"over {prof.active_days} days (~{monthly_run_rate:,.2f} {currency}/30d)."
                    ),
                    confidence_tier="high_telemetry",
                    confidence_score=Decimal("0.8600"),
                    evidence_source="telemetry_supported",
                    impact_calculable=True,
                    estimated_monthly_savings=est_m,
                    estimated_annual_savings=q6(est_m * MONTHS_12),
                    currency=currency,
                    evidence_payload={
                        "rule": "COMPUTE_RIGHTSIZING_TELEMETRY",
                        "telemetry_attached": True,
                        "telemetry_metrics": telemetry,
                        "active_days": prof.active_days,
                        "observed_effective_cost": str(prof.total_effective_cost),
                        "projected_30d_spend": str(monthly_run_rate),
                        "assumed_reduction_pct": 30,
                    },
                    calculation_methodology=(
                        "Extrapolated 30d run rate * conservative 30% rightsizing factor "
                        "(instance step-down while preserving 50%+ burst margin)."
                    ),
                    assumptions=[
                        "Target smaller vCPU tier retains network and EBS bandwidth headroom.",
                        "P95 CPU window covers representative weekly business traffic.",
                    ],
                    implementation_complexity="medium",
                    risk_level="medium",
                    operational_impact=(
                        "Requires ASG launch template update or managed node-pool resize."
                    ),
                    overlap_group_key=res_group,
                    data_freshness=freshness,
                    limitations=(
                        "Does not capture memory-bound workloads unless memory metrics exist."
                    ),
                    next_investigation=(
                        "Simulate this rightsizing candidate alongside commitments to avoid "
                        "double-counting savings."
                    ),
                )
            )

        # 3. Storage Tier Optimization (gp2 -> gp3 / legacy HDD or premium IOPS audit)
        if any(h in sku_lower or h in res_lower or h in ext_blob for h in LEGACY_GP2_HINTS):
            if prof.total_effective_cost >= Decimal("5.00"):
                est_m = q6(monthly_run_rate * Decimal("0.20"))
                iops_val = telemetry.get("iops_p95")
                within_baseline = iops_val is not None and iops_val <= 3000.0
                conf_t: ConfidenceTier = "high_telemetry" if within_baseline else "low_billing_only"
                conf_s = Decimal("0.9000") if within_baseline else Decimal("0.6200")
                src: EvidenceSource = (
                    "telemetry_supported" if within_baseline else "billing_supported"
                )
                drafts.append(
                    OptimizationDraft(
                        dedupe_key=_dedupe(
                            "STORAGE_TIER_UPGRADE",
                            prof.provider_key,
                            prof.service_name,
                            prof.sub_account_id,
                            prof.resource_id or prof.sku_id,
                        ),
                        provider_key=prof.provider_key,
                        sub_account_id=prof.sub_account_id,
                        resource_id=prof.resource_id,
                        service_category=prof.service_category,
                        service_name=prof.service_name,
                        recommendation_type="STORAGE_TIER_UPGRADE",
                        optimization_category="storage_tier",
                        title=f"Upgrade legacy gp2/standard storage tier on {prof.service_name}",
                        explanation=(
                            f"Billing SKU/metadata shows legacy block storage costing "
                            f"~{monthly_run_rate:,.2f} {currency}/30d ({prof.active_days}d). "
                            "Modernizing to baseline gp3 reduces GB-month list cost ~20%."
                        ),
                        confidence_tier=conf_t,
                        confidence_score=conf_s,
                        evidence_source=src,
                        impact_calculable=True,
                        estimated_monthly_savings=est_m,
                        estimated_annual_savings=q6(est_m * MONTHS_12),
                        currency=currency,
                        evidence_payload={
                            "rule": "STORAGE_TIER_UPGRADE",
                            "sku_id": prof.sku_id,
                            "active_days": prof.active_days,
                            "observed_effective_cost": str(prof.total_effective_cost),
                            "projected_30d_spend": str(monthly_run_rate),
                            "assumed_tier_discount_pct": 20,
                            "telemetry_attached": has_telemetry,
                            "telemetry_metrics": telemetry,
                        },
                        calculation_methodology=(
                            "30-day extrapolated volume effective cost * 20% gp2->gp3 base GB "
                            "differential when provisioned within 3,000 free IOPS."
                        ),
                        assumptions=[
                            "Volume workload remains within gp3 baseline 3,000 IOPS / 125 MB/s.",
                            "No additional provisioned throughput charges required.",
                        ],
                        implementation_complexity="low",
                        risk_level="low",
                        operational_impact=(
                            "Online zero-downtime volume type modification; reversible via API."
                        ),
                        overlap_group_key=res_group,
                        data_freshness=freshness,
                        limitations=(
                            "Billing records alone cannot observe peak IOPS above 3,000."
                            if not within_baseline
                            else "Verified against attached P95 IOPS telemetry <= 3,000."
                        ),
                        next_investigation=(
                            "Confirm volume IOPS metrics and run online storage tier upgrade."
                        ),
                    )
                )

        # 4. Non-Production 24/7 Scheduling (ONLY with explicit non-prod tag + flat CV + >=10 days)
        env_tag = str(prof.tags.get("env") or prof.tags.get("environment") or "").strip().lower()
        is_nonprod = env_tag in NONPROD_TAG_VALUES
        if (
            is_nonprod
            and prof.service_category == "Compute"
            and prof.active_days >= 10
            and prof.daily_std_cv is not None
            and prof.daily_std_cv <= Decimal("0.15")
            and prof.total_effective_cost >= Decimal("15.00")
        ):
            est_m = q6(monthly_run_rate * Decimal("0.64"))
            drafts.append(
                OptimizationDraft(
                    dedupe_key=_dedupe(
                        "NONPROD_24X7",
                        prof.provider_key,
                        prof.service_name,
                        prof.sub_account_id,
                        prof.resource_id,
                    ),
                    provider_key=prof.provider_key,
                    sub_account_id=prof.sub_account_id,
                    resource_id=prof.resource_id,
                    service_category=prof.service_category,
                    service_name=prof.service_name,
                    recommendation_type="NONPROD_24X7",
                    optimization_category="nonprod_scheduling",
                    title=(f"Schedule off-hours stop/start for '{env_tag}' ({prof.service_name})"),
                    explanation=(
                        f"Resource tagged env='{env_tag}' ran across {prof.active_days} days "
                        f"with flat daily variance (CV={prof.daily_std_cv}) at "
                        f"~{monthly_run_rate:,.2f} {currency}/30d."
                    ),
                    confidence_tier="high_telemetry" if has_telemetry else "medium_advisor",
                    confidence_score=Decimal("0.8800") if has_telemetry else Decimal("0.7400"),
                    evidence_source="telemetry_supported" if has_telemetry else "provider_metadata",
                    impact_calculable=True,
                    estimated_monthly_savings=est_m,
                    estimated_annual_savings=q6(est_m * MONTHS_12),
                    currency=currency,
                    evidence_payload={
                        "rule": "NONPROD_24X7",
                        "tag_env": env_tag,
                        "active_days": prof.active_days,
                        "daily_cv": str(prof.daily_std_cv),
                        "observed_effective_cost": str(prof.total_effective_cost),
                        "projected_30d_spend": str(monthly_run_rate),
                        "assumed_offhours_reduction_pct": 64,
                        "telemetry_attached": has_telemetry,
                    },
                    calculation_methodology=(
                        "30d compute run-rate * 64% off-hours factor (12h nights + weekends "
                        "= 108 / 168 weekly hours parked)."
                    ),
                    assumptions=[
                        "Standard 60h/week business schedule suffices for non-production.",
                        "Attached storage charges remain unchanged during compute instance stop.",
                    ],
                    implementation_complexity="low",
                    risk_level="low",
                    operational_impact=(
                        "Automated start/stop tags; stateful jobs require grace window before stop."
                    ),
                    overlap_group_key=res_group,
                    data_freshness=freshness,
                    limitations=(
                        "Billing records cannot verify overnight CI runners or batch windows."
                    ),
                    next_investigation=(
                        "Confirm team working hours and apply automated off-hours stop policy."
                    ),
                )
            )

        # 5. Stale / Unattached Storage or Static IP
        acct_reg_key = (prof.sub_account_id or "", prof.region_id or "global")
        explicit_unattached = "unattached" in ext_blob or "available" in ext_blob
        has_orphan_hint = any(
            h in svc_lower or h in sku_lower or h in res_lower for h in STORAGE_ORPHAN_HINTS
        )
        no_compute_in_scope = acct_reg_key not in compute_service_keys_by_account_region
        if (
            prof.service_category in {"Storage", "Networking"}
            and has_orphan_hint
            and prof.active_days >= 7
            and prof.total_effective_cost >= Decimal("5.00")
            and (explicit_unattached or no_compute_in_scope)
        ):
            est_m = monthly_run_rate if explicit_unattached else ZERO
            drafts.append(
                OptimizationDraft(
                    dedupe_key=_dedupe(
                        "STALE_OR_UNEXPECTED_RESOURCE",
                        prof.provider_key,
                        prof.service_name,
                        prof.sub_account_id,
                        prof.resource_id or prof.sku_id,
                    ),
                    provider_key=prof.provider_key,
                    sub_account_id=prof.sub_account_id,
                    resource_id=prof.resource_id,
                    service_category=prof.service_category,
                    service_name=prof.service_name,
                    recommendation_type="STALE_OR_UNEXPECTED_RESOURCE",
                    optimization_category="idle_resource",
                    title=f"Unattached or stale {prof.service_name} resource charges",
                    explanation=(
                        f"Resource in {prof.region_id or 'global'} accrued "
                        f"{prof.total_effective_cost:,.2f} {currency} over {prof.active_days}d "
                        + (
                            "with explicit unattached metadata."
                            if explicit_unattached
                            else "without active compute spend in the same account/region."
                        )
                    ),
                    confidence_tier="medium_advisor" if explicit_unattached else "low_billing_only",
                    confidence_score=(
                        Decimal("0.7600") if explicit_unattached else Decimal("0.4200")
                    ),
                    evidence_source="provider_metadata" if explicit_unattached else "billing_only",
                    impact_calculable=explicit_unattached,
                    estimated_monthly_savings=est_m,
                    estimated_annual_savings=q6(est_m * MONTHS_12),
                    currency=currency,
                    evidence_payload={
                        "rule": "STALE_OR_UNEXPECTED_RESOURCE",
                        "explicit_unattached_metadata": explicit_unattached,
                        "active_compute_in_account_region": not no_compute_in_scope,
                        "active_days": prof.active_days,
                        "projected_30d_spend": str(monthly_run_rate),
                    },
                    calculation_methodology=(
                        "100% monthly run-rate savings ONLY when provider metadata confirms "
                        "unattached/available state; non-calculable otherwise."
                    ),
                    assumptions=[
                        "Volume snapshot archival satisfies compliance retention before deletion."
                    ],
                    implementation_complexity="low",
                    risk_level="medium",
                    operational_impact=(
                        "Destructive if deleted without snapshot; archive snapshot for rollback."
                    ),
                    overlap_group_key=res_group,
                    data_freshness=freshness,
                    limitations=("Billing alone cannot verify DR backup retention requirements."),
                    next_investigation=(
                        "Verify volume attachment and take final snapshot before deprovisioning."
                    ),
                )
            )

        # 6. Expensive / Legacy Generation Resource or Service Alternative
        is_legacy_vm = prof.service_category == "Compute" and any(
            h in sku_lower or h in ext_blob for h in LEGACY_VM_HINTS
        )
        is_nat_heavy = (
            "nat" in svc_lower or "natgateway" in sku_lower
        ) and monthly_run_rate >= Decimal("45.00")
        if (is_legacy_vm or is_nat_heavy) and prof.total_effective_cost >= Decimal("20.00"):
            est_m = q6(monthly_run_rate * Decimal("0.15")) if is_legacy_vm else ZERO
            drafts.append(
                OptimizationDraft(
                    dedupe_key=_dedupe(
                        "SERVICE_ALTERNATIVE_LEGACY_GEN",
                        prof.provider_key,
                        prof.service_name,
                        prof.sub_account_id,
                        prof.resource_id or prof.sku_id,
                    ),
                    provider_key=prof.provider_key,
                    sub_account_id=prof.sub_account_id,
                    resource_id=prof.resource_id,
                    service_category=prof.service_category,
                    service_name=prof.service_name,
                    recommendation_type="SERVICE_ALTERNATIVE_LEGACY_GEN",
                    optimization_category="service_alternative",
                    title=(
                        f"Modernize legacy VM family on {prof.service_name}"
                        if is_legacy_vm
                        else f"Review expensive NAT/data-egress architecture on {prof.service_name}"
                    ),
                    explanation=(
                        (
                            f"SKU '{prof.sku_id}' matches previous-gen compute hardware at "
                            f"~{monthly_run_rate:,.2f} {currency}/30d; newer generations lower "
                            "unit cost by ~15%."
                        )
                        if is_legacy_vm
                        else (
                            f"High recurring NAT spend (~{monthly_run_rate:,.2f} {currency}/30d) "
                            "indicates internal/storage traffic traversing paid NAT gateways "
                            "instead of private VPC endpoints."
                        )
                    ),
                    confidence_tier="low_billing_only",
                    confidence_score=Decimal("0.5800") if is_legacy_vm else Decimal("0.4600"),
                    evidence_source="billing_supported" if is_legacy_vm else "billing_only",
                    impact_calculable=is_legacy_vm,
                    estimated_monthly_savings=est_m,
                    estimated_annual_savings=q6(est_m * MONTHS_12),
                    currency=currency,
                    evidence_payload={
                        "rule": "SERVICE_ALTERNATIVE_LEGACY_GEN",
                        "pattern": "legacy_vm_family" if is_legacy_vm else "nat_gateway_transfer",
                        "sku_id": prof.sku_id,
                        "projected_30d_spend": str(monthly_run_rate),
                    },
                    calculation_methodology=(
                        "Conservative 15% unit-rate delta on matched previous-generation SKU; "
                        "NAT Gateway review stays non-calculable until flow logs measure traffic."
                        if is_legacy_vm
                        else ("Non-calculable without VPC Flow Logs quantifying S3/ECR share.")
                    ),
                    assumptions=[
                        "AMI/kernel drivers and target region support newer instance families."
                        if is_legacy_vm
                        else "Gateway endpoints bypass per-GB NAT data processing fees."
                    ],
                    implementation_complexity="medium",
                    risk_level="medium" if is_legacy_vm else "low",
                    operational_impact=(
                        "Requires staging validation before rolling launch-template update."
                        if is_legacy_vm
                        else "Adding VPC Gateway Endpoint is additive and non-disruptive."
                    ),
                    overlap_group_key=res_group,
                    data_freshness=freshness,
                    limitations=(
                        "Billing does not expose workload CPU architecture (x86 vs ARM) "
                        "or exact flow-log destinations."
                    ),
                    next_investigation=(
                        "Verify target instance family or inspect VPC Flow Logs for internal "
                        "storage traffic through NAT gateways."
                    ),
                )
            )

        # 7. Unusual Recurring Cost Pattern (High CV volatility or persistent unamortized fee lines)
        if (
            prof.active_days >= 14
            and prof.daily_std_cv is not None
            and prof.daily_std_cv >= Decimal("0.60")
            and monthly_run_rate >= Decimal("40.00")
        ):
            drafts.append(
                OptimizationDraft(
                    dedupe_key=_dedupe(
                        "UNUSUAL_RECURRING_PATTERN",
                        prof.provider_key,
                        prof.service_name,
                        prof.sub_account_id,
                        prof.resource_id or prof.sku_id,
                    ),
                    provider_key=prof.provider_key,
                    sub_account_id=prof.sub_account_id,
                    resource_id=prof.resource_id,
                    service_category=prof.service_category,
                    service_name=prof.service_name,
                    recommendation_type="UNUSUAL_RECURRING_PATTERN",
                    optimization_category="unusual_recurring_pattern",
                    title=f"High-volatility recurring spend pattern on {prof.service_name}",
                    explanation=(
                        f"Resource/SKU accrued ~{monthly_run_rate:,.2f} {currency}/30d with "
                        f"elevated daily volatility (CV={prof.daily_std_cv}) across "
                        f"{prof.active_days}d, suggesting bursts or retry loops."
                    ),
                    confidence_tier="low_billing_only",
                    confidence_score=Decimal("0.5200"),
                    evidence_source="billing_only",
                    impact_calculable=False,
                    estimated_monthly_savings=ZERO,
                    estimated_annual_savings=ZERO,
                    currency=currency,
                    evidence_payload={
                        "rule": "UNUSUAL_RECURRING_PATTERN",
                        "active_days": prof.active_days,
                        "daily_cv": str(prof.daily_std_cv),
                        "projected_30d_spend": str(monthly_run_rate),
                    },
                    calculation_methodology=(
                        "Savings marked non-calculable (0.00) because billing variance "
                        "cannot distinguish intentional batch demand from retry storms."
                    ),
                    assumptions=["Requires job/autoscaling correlation before changing capacity."],
                    implementation_complexity="medium",
                    risk_level="low",
                    operational_impact="Investigation-only recommendation; no automated action.",
                    overlap_group_key=res_group,
                    data_freshness=freshness,
                    limitations=(
                        "Billing granularity cannot isolate retry errors vs. business demand peaks."
                    ),
                    next_investigation=(
                        "Correlate daily cost peaks with job scheduler or API retry metrics."
                    ),
                )
            )

    # 8. Unusual Service-Level Spending Pattern (Service-wide 7d acceleration)
    for (prov, svc_name), agg in sorted(service_windows.items()):
        prior = agg["prior"]
        recent = agg["recent"]
        if prior >= Decimal("10.00") and recent > prior:
            jump = q6(recent - prior)
            jump_pct = (jump / prior) * Decimal("100")
            if jump >= Decimal("40.00") and jump_pct >= Decimal("40"):
                drafts.append(
                    OptimizationDraft(
                        dedupe_key=_dedupe("UNUSUAL_SERVICE_SPEND", prov, svc_name, None, None),
                        provider_key=prov,
                        sub_account_id=None,
                        resource_id=None,
                        service_category="ServiceLevel",
                        service_name=svc_name,
                        recommendation_type="UNUSUAL_SERVICE_SPEND",
                        optimization_category="unusual_service_spend",
                        title=(
                            f"Unusual service spend acceleration on {svc_name} (+{jump_pct:.0f}%)"
                        ),
                        explanation=(
                            f"7d aggregate spend on {svc_name} ({prov}) rose "
                            f"+{jump:,.2f} {currency} (+{jump_pct:.1f}%) vs. prior 7d "
                            f"({prior:,.2f} -> {recent:,.2f} {currency})."
                        ),
                        confidence_tier="low_billing_only",
                        confidence_score=Decimal("0.5500"),
                        evidence_source="billing_only",
                        impact_calculable=False,
                        estimated_monthly_savings=ZERO,
                        estimated_annual_savings=ZERO,
                        currency=currency,
                        evidence_payload={
                            "rule": "UNUSUAL_SERVICE_SPEND",
                            "prior_7d_cost": str(q6(prior)),
                            "recent_7d_cost": str(q6(recent)),
                            "delta_amount": str(jump),
                            "delta_pct": str(jump_pct.quantize(Decimal("0.01"))),
                        },
                        calculation_methodology=(
                            "Service-level 7-day rolling window delta; financial savings marked "
                            "non-calculable until PVM driver audit confirms waste vs. growth."
                        ),
                        assumptions=["Requires PVM driver verification against recent launches."],
                        implementation_complexity="low",
                        risk_level="low",
                        operational_impact="Investigation workflow only; zero infrastructure risk.",
                        overlap_group_key=f"service:{prov}:{svc_name}"[:158],
                        data_freshness=freshness,
                        limitations=(
                            "Aggregate service shifts may reflect legitimate customer growth."
                        ),
                        next_investigation=(
                            "Open Cloud Explorer PVM Explain for this service to inspect price vs. "
                            "volume drivers."
                        ),
                    )
                )

    # 9. Commitment Coverage Gap (net of compute resource optimizations to avoid overlap)
    non_overlapping_compute_reduction = ZERO
    # Bound resource-level compute deductions to each resource's 30d run rate first
    by_resource_compute: dict[str, list[OptimizationDraft]] = {}
    compute_cats = {
        "idle_resource",
        "compute_rightsizing",
        "nonprod_scheduling",
        "service_alternative",
    }
    for d in drafts:
        if d.optimization_category in compute_cats and d.service_category == "Compute":
            by_resource_compute.setdefault(d.overlap_group_key, []).append(d)
    for grp_items in by_resource_compute.values():
        grp_cap = Decimal(str(grp_items[0].evidence_payload.get("projected_30d_spend", "0")))
        used = ZERO
        grp_items.sort(
            key=lambda x: (x.confidence_score, x.estimated_monthly_savings), reverse=True
        )
        for item in grp_items:
            avail = max(ZERO, grp_cap - used)
            take = min(item.estimated_monthly_savings, avail)
            used += take
        non_overlapping_compute_reduction += used

    if len(daily_ondemand_compute_series) >= 14:
        costs = [c for _, c in daily_ondemand_compute_series if c > ZERO]
        if len(costs) >= 14:
            daily_floor = min(costs)
            gross_monthly_floor = q6(daily_floor * DAYS_30)
            net_monthly_floor = max(
                ZERO, q6(gross_monthly_floor - non_overlapping_compute_reduction)
            )
            if net_monthly_floor >= Decimal("150.00"):
                est_m = q6(net_monthly_floor * Decimal("0.28"))
                drafts.append(
                    OptimizationDraft(
                        dedupe_key=_dedupe(
                            "COMMITMENT_COVERAGE_GAP",
                            "multi_cloud",
                            "Compute",
                            None,
                            "steady_ondemand_floor",
                        ),
                        provider_key="multi_cloud",
                        sub_account_id=None,
                        resource_id=None,
                        service_category="Compute",
                        service_name="Compute (On-Demand Floor)",
                        recommendation_type="COMMITMENT_COVERAGE_GAP",
                        optimization_category="commitment_coverage",
                        title=(
                            "Steady non-committed compute floor eligible for Savings Plans / CUDs"
                        ),
                        explanation=(
                            f"Minimum daily compute floor ({daily_floor:,.2f} {currency}/day, "
                            f"{gross_monthly_floor:,.2f}/30d gross) retains "
                            f"{net_monthly_floor:,.2f} {currency}/30d after deducting "
                            f"{non_overlapping_compute_reduction:,.2f} "
                            f"{currency} of resource-level optimizations."
                        ),
                        confidence_tier="medium_advisor",
                        confidence_score=Decimal("0.7800"),
                        evidence_source="billing_supported",
                        impact_calculable=True,
                        estimated_monthly_savings=est_m,
                        estimated_annual_savings=q6(est_m * MONTHS_12),
                        currency=currency,
                        evidence_payload={
                            "rule": "COMMITMENT_COVERAGE_GAP",
                            "observed_days": len(costs),
                            "daily_ondemand_floor": str(q6(daily_floor)),
                            "gross_monthly_ondemand_floor": str(gross_monthly_floor),
                            "overlap_deduction_applied": str(q6(non_overlapping_compute_reduction)),
                            "net_eligible_monthly_floor": str(net_monthly_floor),
                            "projected_30d_spend": str(net_monthly_floor),
                            "assumed_1yr_discount_pct": 28,
                        },
                        calculation_methodology=(
                            "MIN(daily on-demand compute >=14d) * 30 minus resource-level "
                            "rightsizing/scheduling reductions (overlap-safe), then * 28% "
                            "1-yr No-Upfront commitment discount."
                        ),
                        assumptions=[
                            "Resource-level rightsizing executes prior to sizing commitments.",
                            "Compute baseline remains active across a 12-month commitment term.",
                        ],
                        implementation_complexity="high",
                        risk_level="medium",
                        operational_impact=(
                            "1-year financial commitment lock-in; zero workload disruption."
                        ),
                        overlap_group_key="portfolio:compute_commitment",
                        data_freshness=freshness,
                        limitations=(
                            "Requires executive review of 12-month migration roadmap; CLOUDPULSE "
                            "is read-only and never purchases commitments."
                        ),
                        next_investigation=(
                            "Model 50%-80% commitment coverage scenarios in Optimization Studio."
                        ),
                    )
                )

    drafts.sort(
        key=lambda f: (f.impact_calculable, f.confidence_score, f.estimated_monthly_savings),
        reverse=True,
    )
    return drafts


def compute_non_overlapping_portfolio(
    recs: list[Any],
) -> tuple[dict[uuid.UUID, Decimal], Decimal, Decimal, Decimal]:
    """Compute overlap-safe savings per recommendation ID without double-counting shared resources.

    Returns:
      (adjusted_by_rec_id, total_raw_monthly, total_non_overlapping_monthly, overlap_deduction)
    """
    adjusted: dict[Any, Decimal] = {}
    total_raw = ZERO
    total_net = ZERO

    # Group by overlap_group_key (or unique recommendation id when absent)
    groups: dict[str, list[Any]] = {}
    for rec in recs:
        if getattr(rec, "status", "open") in {"rejected", "dismissed"}:
            adjusted[rec.id] = ZERO
            continue
        raw_val = Decimal(str(getattr(rec, "estimated_monthly_savings", ZERO) or ZERO))
        total_raw += raw_val
        key = getattr(rec, "overlap_group_key", None) or f"rec:{rec.id}"
        groups.setdefault(key, []).append(rec)

    for grp in groups.values():
        # Highest priority goes to highest confidence_score, then highest raw savings
        ordered = sorted(
            grp,
            key=lambda r: (
                Decimal(str(getattr(r, "confidence_score", Decimal("0.5")) or Decimal("0.5"))),
                Decimal(str(getattr(r, "estimated_monthly_savings", ZERO) or ZERO)),
            ),
            reverse=True,
        )
        # Bound by observed 30d run rate if present, otherwise first item establishes cap
        cap_candidates = []
        for r in ordered:
            payload = getattr(r, "evidence_payload", None) or {}
            if isinstance(payload, dict) and payload.get("projected_30d_spend"):
                try:
                    cap_candidates.append(Decimal(str(payload["projected_30d_spend"])))
                except (InvalidOperation, ValueError, TypeError):
                    continue
        group_cap = (
            max(cap_candidates)
            if cap_candidates
            else max(
                (
                    Decimal(str(getattr(r, "estimated_monthly_savings", ZERO) or ZERO))
                    for r in ordered
                ),
                default=ZERO,
            )
        )
        remaining = group_cap
        for idx, r in enumerate(ordered):
            raw_val = Decimal(str(getattr(r, "estimated_monthly_savings", ZERO) or ZERO))
            if raw_val <= ZERO or not getattr(r, "impact_calculable", True):
                adjusted[r.id] = ZERO
                continue
            if idx == 0:
                take = min(raw_val, group_cap) if group_cap > ZERO else raw_val
            else:
                take = min(raw_val, remaining)
            take = q6(max(ZERO, take))
            adjusted[r.id] = take
            remaining = max(ZERO, remaining - take)
            total_net += take

    total_raw = q6(total_raw)
    total_net = q6(total_net)
    overlap_deduction = q6(max(ZERO, total_raw - total_net))
    return adjusted, total_raw, total_net, overlap_deduction
