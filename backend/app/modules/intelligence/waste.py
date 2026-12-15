import hashlib
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.modules.intelligence.schemas import ConfidenceTier, EvidenceSource

DECIMAL_6 = Decimal("0.000001")
ZERO = Decimal("0.000000")

NONPROD_TAG_VALUES = {"dev", "development", "staging", "stage", "test", "qa", "sandbox"}
STORAGE_ORPHAN_HINTS = ("volume", "ebs", "disk", "snapshot", "elasticip", "staticip")
LEGACY_GP2_HINTS = ("gp2", "standard_hdd")

ALL_WASTE_RULES = [
    "STORAGE_TIER_UPGRADE",
    "UNUSUAL_COST_INCREASE",
    "STALE_OR_UNEXPECTED_RESOURCE",
    "NONPROD_24X7",
    "COMMITMENT_COVERAGE_GAP",
    "IDLE_COMPUTE_TELEMETRY",
]


@dataclass(frozen=True)
class ResourceBillingProfile:
    provider_key: str
    sub_account_id: str | None
    service_category: str
    service_name: str
    resource_id: str | None
    sku_id: str | None
    region_id: str | None
    active_days: int
    first_seen: date
    last_seen: date
    total_effective_cost: Decimal
    recent_7d_cost: Decimal
    prior_7d_cost: Decimal
    avg_daily_cost: Decimal
    daily_std_cv: Decimal | None
    total_usage_quantity: Decimal
    tags: dict[str, Any]
    sample_extensions: dict[str, Any]
    amortization_statuses: set[str]


@dataclass(frozen=True)
class WasteFindingDraft:
    dedupe_key: str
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
    evidence_payload: dict[str, Any]
    data_freshness: str
    limitations: str
    next_investigation: str


def _q6(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_6, rounding=ROUND_HALF_UP)


def _dedupe(rule: str, provider: str, service: str, sub: str | None, res: str | None) -> str:
    raw = f"{rule}|{provider}|{service}|{sub or ''}|{res or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:64]


def _extract_real_telemetry(ext: dict[str, Any]) -> dict[str, float]:
    """Extract only real telemetry metrics present inside provider_extensions; never fabricate."""
    out: dict[str, float] = {}
    for k in ("telemetry_cpu_p95_pct", "cpu_p95_pct", "telemetry_network_bytes", "iops_p95"):
        if k in ext and ext[k] is not None:
            try:
                out[k] = float(ext[k])
            except (TypeError, ValueError):
                continue
    return out


def evaluate_waste_rules(
    *,
    resource_profiles: list[ResourceBillingProfile],
    daily_ondemand_compute_series: list[tuple[date, Decimal]],
    compute_service_keys_by_account_region: set[tuple[str, str]],
    window_start: date | None,
    window_end: date | None,
    currency: str = "USD",
) -> list[WasteFindingDraft]:
    """Generate honest, evidence-backed waste findings strictly from observed data."""
    if not resource_profiles:
        return []

    freshness = (
        f"Billing window {window_start.isoformat()} to {window_end.isoformat()}"
        if window_start and window_end
        else "Active ingested billing snapshot"
    )
    findings: list[WasteFindingDraft] = []

    for prof in resource_profiles:
        telemetry = _extract_real_telemetry(prof.sample_extensions)
        has_telemetry = bool(telemetry)
        sku_lower = (prof.sku_id or "").lower()
        svc_lower = prof.service_name.lower()
        res_lower = (prof.resource_id or "").lower()
        ext_blob = str(prof.sample_extensions).lower()

        # Rule 1: Legacy EBS gp2 -> gp3 Storage Tier Upgrade
        if any(
            h in sku_lower or h in res_lower or h in ext_blob for h in LEGACY_GP2_HINTS
        ) and prof.total_effective_cost >= Decimal("5.00"):
            monthly_run_rate = _q6(prof.avg_daily_cost * Decimal("30"))
            est_savings = _q6(monthly_run_rate * Decimal("0.20"))
            iops_val = telemetry.get("iops_p95")
            within_gp3_baseline = iops_val is not None and iops_val <= 3000.0
            conf: ConfidenceTier = "high_telemetry" if within_gp3_baseline else "low_billing_only"
            src: EvidenceSource = "telemetry_supported" if within_gp3_baseline else "billing_only"
            findings.append(
                WasteFindingDraft(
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
                    service_name=prof.service_name,
                    recommendation_type="STORAGE_TIER_UPGRADE",
                    title=f"Migrate legacy gp2/standard volume on {prof.service_name} to gp3",
                    explanation=(
                        f"Billing SKU/metadata indicates gp2/legacy block storage spending "
                        f"~{monthly_run_rate:,.2f} {currency}/30d baseline ({prof.active_days} "
                        f"observed day(s)). Migrating base GB-month tier to gp3 lowers "
                        "storage list pricing by ~20% if throughput fits gp3 baseline (3,000 IOPS)."
                    ),
                    confidence_tier=conf,
                    evidence_source=src,
                    impact_calculable=True,
                    estimated_monthly_savings=est_savings,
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
                    data_freshness=freshness,
                    limitations=(
                        "Billing data alone cannot verify peak volume IOPS/throughput above "
                        "gp3 free baseline (3,000 IOPS / 125 MB/s)."
                        if not within_gp3_baseline
                        else "Verified against attached IOPS telemetry."
                    ),
                    next_investigation=(
                        "Check CloudWatch VolumeReadOps/VolumeWriteOps IOPS and execute online "
                        "ModifyVolume to gp3 without detaching."
                    ),
                )
            )

        # Rule 2: Idle Compute Telemetry (ONLY when telemetry OR explicit zero-usage anomaly exists)
        if prof.service_category == "Compute" and has_telemetry:
            cpu_p95 = telemetry.get("telemetry_cpu_p95_pct") or telemetry.get("cpu_p95_pct")
            if cpu_p95 is not None and cpu_p95 < 5.0 and prof.total_effective_cost >= Decimal("10"):
                monthly_run_rate = _q6(prof.avg_daily_cost * Decimal("30"))
                findings.append(
                    WasteFindingDraft(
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
                        service_name=prof.service_name,
                        recommendation_type="IDLE_COMPUTE_TELEMETRY",
                        title=(
                            f"Sustained low-utilization compute resource ({cpu_p95:.1f}% P95 CPU)"
                        ),
                        explanation=(
                            f"Telemetry confirms P95 CPU of {cpu_p95:.1f}% (<5%) across "
                            f"{prof.active_days} observed days while incurring "
                            f"{monthly_run_rate:,.2f} {currency}/30d run-rate."
                        ),
                        confidence_tier="high_telemetry",
                        evidence_source="telemetry_supported",
                        impact_calculable=True,
                        estimated_monthly_savings=_q6(monthly_run_rate * Decimal("0.50")),
                        currency=currency,
                        evidence_payload={
                            "rule": "IDLE_COMPUTE_TELEMETRY",
                            "telemetry_attached": True,
                            "telemetry_metrics": telemetry,
                            "active_days": prof.active_days,
                            "projected_30d_spend": str(monthly_run_rate),
                            "assumed_rightsizing_pct": 50,
                        },
                        data_freshness=freshness,
                        limitations=(
                            "Assumes downsizing by one instance size tier (~50%) preserves SLA; "
                            "verify memory headroom separately if memory metrics are absent."
                        ),
                        next_investigation=(
                            "Confirm workload owner and downsize instance family or terminate."
                        ),
                    )
                )

        # Rule 3: Unusual Cost Increase (Billing evidence only — savings NOT automatically assumed)
        if prof.prior_7d_cost >= Decimal("5.00") and prof.recent_7d_cost > prof.prior_7d_cost:
            jump = _q6(prof.recent_7d_cost - prof.prior_7d_cost)
            jump_pct = (jump / prof.prior_7d_cost) * Decimal("100")
            if jump >= Decimal("30.00") and jump_pct >= Decimal("50"):
                findings.append(
                    WasteFindingDraft(
                        dedupe_key=_dedupe(
                            "UNUSUAL_COST_INCREASE",
                            prof.provider_key,
                            prof.service_name,
                            prof.sub_account_id,
                            prof.resource_id,
                        ),
                        provider_key=prof.provider_key,
                        sub_account_id=prof.sub_account_id,
                        resource_id=prof.resource_id,
                        service_name=prof.service_name,
                        recommendation_type="UNUSUAL_COST_INCREASE",
                        title=f"Unusual 7-day cost jump on {prof.service_name} (+{jump_pct:.0f}%)",
                        explanation=(
                            f"Recent 7-day spend ({prof.recent_7d_cost:,.2f} {currency}) rose by "
                            f"+{jump:,.2f} {currency} (+{jump_pct:.1f}%) compared to prior window "
                            f"({prof.prior_7d_cost:,.2f} {currency})."
                        ),
                        confidence_tier="low_billing_only",
                        evidence_source="billing_only",
                        impact_calculable=False,
                        estimated_monthly_savings=ZERO,
                        currency=currency,
                        evidence_payload={
                            "rule": "UNUSUAL_COST_INCREASE",
                            "recent_7d_cost": str(prof.recent_7d_cost),
                            "prior_7d_cost": str(prof.prior_7d_cost),
                            "delta_amount": str(jump),
                            "delta_pct": str(jump_pct.quantize(Decimal("0.01"))),
                            "telemetry_attached": has_telemetry,
                        },
                        data_freshness=freshness,
                        limitations=(
                            "Billing increase alone cannot distinguish legitimate traffic growth "
                            "from runaway autoscaling or misconfiguration; financial savings are "
                            "marked non-calculable until root cause is triaged."
                        ),
                        next_investigation=(
                            "Inspect PVM driver breakdown in Cloud Explorer and correlate against "
                            "recent deployments or autoscaling logs."
                        ),
                    )
                )

        # Rule 4: Non-Production 24/7 Flat Compute Spend (Metadata-supported tags, honest limits)
        env_tag = str(prof.tags.get("env") or prof.tags.get("environment") or "").strip().lower()
        is_nonprod = env_tag in NONPROD_TAG_VALUES
        is_flat_continuous = (
            prof.service_category == "Compute"
            and prof.active_days >= 10
            and prof.daily_std_cv is not None
            and prof.daily_std_cv <= Decimal("0.15")
            and prof.total_effective_cost >= Decimal("15.00")
        )
        if is_nonprod and is_flat_continuous:
            monthly_run_rate = _q6(prof.avg_daily_cost * Decimal("30"))
            # 12h weekdays off + weekends = ~64% off-hours; requires schedule review
            est_savings = _q6(monthly_run_rate * Decimal("0.64"))
            findings.append(
                WasteFindingDraft(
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
                    service_name=prof.service_name,
                    recommendation_type="NONPROD_24X7",
                    title=f"Flat 24/7 spend on '{env_tag}' compute ({prof.service_name})",
                    explanation=(
                        f"Resource tagged environment='{env_tag}' shows flat continuous daily "
                        f"charges across {prof.active_days} days (~{monthly_run_rate:,.2f} "
                        f"{currency}/30d) with daily variation CV={prof.daily_std_cv}."
                    ),
                    confidence_tier="medium_advisor" if not has_telemetry else "high_telemetry",
                    evidence_source=(
                        "provider_metadata" if not has_telemetry else "telemetry_supported"
                    ),
                    impact_calculable=True,
                    estimated_monthly_savings=est_savings,
                    currency=currency,
                    evidence_payload={
                        "rule": "NONPROD_24X7",
                        "tag_env": env_tag,
                        "active_days": prof.active_days,
                        "daily_cv": str(prof.daily_std_cv),
                        "projected_30d_spend": str(monthly_run_rate),
                        "assumed_offhours_reduction_pct": 64,
                        "telemetry_attached": has_telemetry,
                    },
                    data_freshness=freshness,
                    limitations=(
                        "Billing records show continuous uptime charges but cannot verify whether "
                        "overnight jobs, CI runners, or background queues require 24/7 uptime."
                    ),
                    next_investigation=(
                        "Verify team working hours and configure automated stop/start schedules "
                        "if overnight runtime is unnecessary."
                    ),
                )
            )

        # Rule 5: Stale or Unexpected Orphan-Pattern Storage/IP Spend
        acct_reg_key = (prof.sub_account_id or "", prof.region_id or "global")
        explicit_unattached = "unattached" in ext_blob or "available" in ext_blob
        has_orphan_hint = any(
            h in svc_lower or h in sku_lower or h in res_lower for h in STORAGE_ORPHAN_HINTS
        )
        is_storage_like = (
            prof.service_category in {"Storage", "Networking"}
            and has_orphan_hint
            and prof.active_days >= 7
            and prof.total_effective_cost >= Decimal("5.00")
        )
        no_compute_in_scope = acct_reg_key not in compute_service_keys_by_account_region
        stale_reason = (
            "with unattached metadata"
            if explicit_unattached
            else "without active compute spend in the same account/region"
        )
        if is_storage_like and (explicit_unattached or no_compute_in_scope):
            monthly_run_rate = _q6(prof.avg_daily_cost * Decimal("30"))
            findings.append(
                WasteFindingDraft(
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
                    service_name=prof.service_name,
                    recommendation_type="STALE_OR_UNEXPECTED_RESOURCE",
                    title=f"Potential stale/unattached resource charges on {prof.service_name}",
                    explanation=(
                        f"Resource/SKU in {prof.region_id or 'global'} accrued "
                        f"{prof.total_effective_cost:,.2f} {currency} over {prof.active_days} "
                        f"days {stale_reason}."
                    ),
                    confidence_tier="medium_advisor" if explicit_unattached else "low_billing_only",
                    evidence_source="provider_metadata" if explicit_unattached else "billing_only",
                    impact_calculable=explicit_unattached,
                    estimated_monthly_savings=monthly_run_rate if explicit_unattached else ZERO,
                    currency=currency,
                    evidence_payload={
                        "rule": "STALE_OR_UNEXPECTED_RESOURCE",
                        "explicit_unattached_metadata": explicit_unattached,
                        "active_compute_in_account_region": not no_compute_in_scope,
                        "active_days": prof.active_days,
                        "observed_cost": str(prof.total_effective_cost),
                        "projected_30d_spend": str(monthly_run_rate),
                        "telemetry_attached": has_telemetry,
                    },
                    data_freshness=freshness,
                    limitations=(
                        "Billing records cannot verify snapshot retention policies, "
                        "disaster-recovery mounts, or cross-account backups."
                    ),
                    next_investigation=(
                        "Inspect volume/IP attachment state in cloud console and archive snapshot "
                        "before any deletion."
                    ),
                )
            )

    # Rule 6: Commitment Coverage Gap (Portfolio-level steady On-Demand Compute Floor)
    if len(daily_ondemand_compute_series) >= 14:
        costs = [c for _, c in daily_ondemand_compute_series if c > ZERO]
        if len(costs) >= 14:
            daily_floor = min(costs)
            monthly_floor = _q6(daily_floor * Decimal("30"))
            if monthly_floor >= Decimal("150.00"):
                est_savings = _q6(monthly_floor * Decimal("0.28"))
                findings.append(
                    WasteFindingDraft(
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
                        service_name="Compute (On-Demand Floor)",
                        recommendation_type="COMMITMENT_COVERAGE_GAP",
                        title=(
                            "Steady non-committed compute floor eligible for Savings Plans / CUDs"
                        ),
                        explanation=(
                            f"Minimum daily unamortized compute floor is {daily_floor:,.2f} "
                            f"{currency}/day across {len(costs)} days ({monthly_floor:,.2f} "
                            f"{currency}/30d baseline)."
                        ),
                        confidence_tier="medium_advisor",
                        evidence_source="billing_only",
                        impact_calculable=True,
                        estimated_monthly_savings=est_savings,
                        currency=currency,
                        evidence_payload={
                            "rule": "COMMITMENT_COVERAGE_GAP",
                            "observed_days": len(costs),
                            "daily_ondemand_floor": str(_q6(daily_floor)),
                            "monthly_ondemand_floor": str(monthly_floor),
                            "assumed_1yr_discount_pct": 28,
                            "telemetry_attached": False,
                        },
                        data_freshness=freshness,
                        limitations=(
                            "Assumes conservative ~28% 1-year No-Upfront discount and stable "
                            "compute architecture; billing exports cannot foresee migrations "
                            "or planned decommissions."
                        ),
                        next_investigation=(
                            "Model commitment coverage in Optimization Studio and confirm "
                            "12-month compute roadmap with infrastructure leads."
                        ),
                    )
                )

    findings.sort(
        key=lambda f: (f.impact_calculable, f.estimated_monthly_savings),
        reverse=True,
    )
    return findings
