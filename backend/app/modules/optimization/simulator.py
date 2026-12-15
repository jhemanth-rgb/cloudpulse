import hashlib
import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from app.modules.optimization.engine import MONTHS_12, ZERO, q6
from app.modules.optimization.schemas import (
    SimulateScenarioRequest,
    SimulationLeverImpact,
    SimulationResultResponse,
    SimulationScopeBreakdown,
)

HUNDRED = Decimal("100")
DAYS_30 = Decimal("30")
TERM_DISCOUNTS = {
    "1yr_no_upfront": Decimal("0.28"),
    "1yr_all_upfront": Decimal("0.38"),
}
STORAGE_TIER_DISCOUNT = Decimal("0.20")


@dataclass(frozen=True)
class BaselineCostBucket:
    provider_key: str
    service_category: str
    service_name: str
    charge_category: str
    is_nonprod: bool
    billed_cost: Decimal
    effective_cost: Decimal


@dataclass(frozen=True)
class SelectedRecommendationInput:
    rec_id: str
    provider_key: str
    service_name: str
    service_category: str
    optimization_category: str
    overlap_group_key: str | None
    estimated_monthly_savings: Decimal
    confidence_score: Decimal
    projected_30d_spend: Decimal | None


def _stable_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_whatif_simulation(
    *,
    buckets: list[BaselineCostBucket],
    selected_recs: list[SelectedRecommendationInput],
    request: SimulateScenarioRequest,
    base_period_start: date | None,
    base_period_end: date | None,
    observed_days: int,
    currency: str = "USD",
) -> SimulationResultResponse:
    """Deterministically simulate optimization levers without mutating the historical baseline."""
    if not buckets or observed_days <= 0:
        empty_hash = _stable_hash({"empty": True, "params": request.model_dump(mode="json")})
        return SimulationResultResponse(
            has_baseline_data=False,
            currency=currency,
            cost_metric=request.cost_metric,
            base_period_start=base_period_start,
            base_period_end=base_period_end,
            observed_days=0,
            baseline_monthly_billed=ZERO,
            baseline_monthly_effective=ZERO,
            projected_monthly_billed=ZERO,
            projected_monthly_effective=ZERO,
            estimated_monthly_savings=ZERO,
            estimated_annual_savings=ZERO,
            reduction_pct=ZERO,
            overlap_deduction_applied=ZERO,
            lever_impacts=[],
            provider_breakdown=[],
            service_breakdown=[],
            assumptions_disclosure=[
                "No active billing data available for the selected organization/provider scope."
            ],
            operational_tradeoffs=[],
            reproducibility_hash=empty_hash,
        )

    scale_to_30d = DAYS_30 / Decimal(observed_days)

    # Immutable historical monthly run-rate baseline per bucket
    bucket_rows: list[dict[str, Any]] = []
    baseline_billed = ZERO
    baseline_effective = ZERO
    for b in buckets:
        m_billed = q6(b.billed_cost * scale_to_30d)
        m_eff = q6(b.effective_cost * scale_to_30d)
        baseline_billed += m_billed
        baseline_effective += m_eff
        bucket_rows.append(
            {
                "provider_key": b.provider_key,
                "service_category": b.service_category,
                "service_name": b.service_name,
                "charge_category": b.charge_category,
                "is_nonprod": b.is_nonprod,
                "base_billed": m_billed,
                "base_eff": m_eff,
                "sim_billed": m_billed,
                "sim_eff": m_eff,
            }
        )

    baseline_billed = q6(baseline_billed)
    baseline_effective = q6(baseline_effective)
    lever_impacts: list[SimulationLeverImpact] = []
    assumptions: list[str] = [
        f"Baseline anchored to {observed_days} observed day(s) scaled to a 30-day monthly run rate "
        f"({base_period_start.isoformat() if base_period_start else ''} to "
        f"{base_period_end.isoformat() if base_period_end else ''}); original baseline records "
        "are preserved immutably."
    ]
    tradeoffs: list[str] = []

    # 1. Workload growth multiplier (adjusts demand baseline before savings levers)
    growth_factor = Decimal("1") + (request.workload_growth_pct / HUNDRED)
    if request.workload_growth_pct != Decimal("0"):
        eff_before = sum((r["sim_eff"] for r in bucket_rows), ZERO)
        bill_before = sum((r["sim_billed"] for r in bucket_rows), ZERO)
        for r in bucket_rows:
            r["sim_eff"] = q6(r["sim_eff"] * growth_factor)
            r["sim_billed"] = q6(r["sim_billed"] * growth_factor)
        eff_after = sum((r["sim_eff"] for r in bucket_rows), ZERO)
        bill_after = sum((r["sim_billed"] for r in bucket_rows), ZERO)
        lever_impacts.append(
            SimulationLeverImpact(
                lever="workload_growth",
                description=f"Demand growth multiplier ({request.workload_growth_pct:+.1f}%)",
                monthly_effective_delta=q6(eff_after - eff_before),
                monthly_billed_delta=q6(bill_after - bill_before),
            )
        )
        assumptions.append(
            f"Projected workload demand scaled uniformly by {request.workload_growth_pct:+.1f}% "
            "before efficiency & commitment discounts."
        )

    # 2. Apply selected recommendations (overlap-protected by overlap_group_key AND bucket cost cap)
    overlap_deduction_applied = ZERO
    selected_rec_eff_savings = ZERO
    selected_rec_bill_savings = ZERO
    compute_rec_deducted = ZERO
    nonprod_rec_deducted = ZERO
    storage_rec_deducted = ZERO

    if selected_recs:
        # Group selected recommendations by overlap_group_key
        rec_groups: dict[str, list[SelectedRecommendationInput]] = {}
        for sr in selected_recs:
            grp_k = sr.overlap_group_key or f"rec:{sr.rec_id}"
            rec_groups.setdefault(grp_k, []).append(sr)

        for grp_items in rec_groups.values():
            grp_items.sort(
                key=lambda x: (x.confidence_score, x.estimated_monthly_savings), reverse=True
            )
            group_cap = max(
                (i.projected_30d_spend or i.estimated_monthly_savings for i in grp_items),
                default=ZERO,
            )
            remaining_grp_cap = group_cap
            for item in grp_items:
                # Find matching cost buckets
                matching = [
                    r
                    for r in bucket_rows
                    if (
                        item.provider_key == "multi_cloud" or r["provider_key"] == item.provider_key
                    )
                    and (
                        item.service_name == "Compute (On-Demand Floor)"
                        and r["service_category"] == "Compute"
                        or r["service_name"] == item.service_name
                    )
                    and r["sim_eff"] > ZERO
                ]
                matching_total_eff = sum((r["sim_eff"] for r in matching), ZERO)
                desired = item.estimated_monthly_savings
                capped_by_group = min(desired, remaining_grp_cap) if group_cap > ZERO else desired
                applied = min(capped_by_group, matching_total_eff)
                if desired > applied:
                    overlap_deduction_applied += desired - applied
                remaining_grp_cap = max(ZERO, remaining_grp_cap - applied)

                if applied > ZERO and matching_total_eff > ZERO:
                    for r in matching:
                        share = r["sim_eff"] / matching_total_eff
                        d_eff = q6(min(r["sim_eff"], applied * share))
                        ratio = (
                            (r["sim_billed"] / r["sim_eff"])
                            if r["sim_eff"] > ZERO
                            else Decimal("1")
                        )
                        d_bill = q6(min(r["sim_billed"], d_eff * ratio))
                        r["sim_eff"] = max(ZERO, q6(r["sim_eff"] - d_eff))
                        r["sim_billed"] = max(ZERO, q6(r["sim_billed"] - d_bill))
                        selected_rec_eff_savings += d_eff
                        selected_rec_bill_savings += d_bill
                        if r["service_category"] == "Compute":
                            compute_rec_deducted += d_eff
                            if r["is_nonprod"]:
                                nonprod_rec_deducted += d_eff
                        elif r["service_category"] == "Storage":
                            storage_rec_deducted += d_eff

        lever_impacts.append(
            SimulationLeverImpact(
                lever="selected_recommendations",
                description=(
                    f"Apply {len(selected_recs)} selected recommendation(s) (overlap-capped)"
                ),
                monthly_effective_delta=-q6(selected_rec_eff_savings),
                monthly_billed_delta=-q6(selected_rec_bill_savings),
            )
        )
        if overlap_deduction_applied > ZERO:
            assumptions.append(
                f"Overlap guard prevented {overlap_deduction_applied:,.2f} {currency}/mo of "
                "double-counted savings across shared resources."
            )

    # 3. Non-production scheduling lever (applied strictly to remaining Compute non-prod rows)
    if request.nonprod_schedule_reduction_pct > ZERO:
        sched_rate = request.nonprod_schedule_reduction_pct / HUNDRED
        sched_eff = ZERO
        sched_bill = ZERO
        for r in bucket_rows:
            if r["service_category"] == "Compute" and r["is_nonprod"] and r["sim_eff"] > ZERO:
                d_eff = q6(r["sim_eff"] * sched_rate)
                d_bill = q6(r["sim_billed"] * sched_rate)
                r["sim_eff"] = max(ZERO, q6(r["sim_eff"] - d_eff))
                r["sim_billed"] = max(ZERO, q6(r["sim_billed"] - d_bill))
                sched_eff += d_eff
                sched_bill += d_bill
        lever_impacts.append(
            SimulationLeverImpact(
                lever="nonprod_scheduling",
                description=(
                    f"Non-production off-hours compute parking "
                    f"({request.nonprod_schedule_reduction_pct:.0f}%)"
                ),
                monthly_effective_delta=-q6(sched_eff),
                monthly_billed_delta=-q6(sched_bill),
            )
        )
        assumptions.append(
            "Off-hours schedule reduction applies strictly to billing records tagged "
            "env=dev|staging|test|qa|sandbox (Compute), net of selected recommendations."
        )
        tradeoffs.append(
            "Non-prod parking: engineering teams outside core hours must trigger auto-wake or CI "
            "runner provisioning."
        )

    # 4. Compute Rightsizing lever (net of remaining Compute spend)
    if request.rightsizing_adoption_pct > ZERO:
        rs_factor = (request.rightsizing_adoption_pct / HUNDRED) * (
            request.rightsizing_discount_pct / HUNDRED
        )
        rs_eff = ZERO
        rs_bill = ZERO
        for r in bucket_rows:
            if r["service_category"] == "Compute" and r["sim_eff"] > ZERO:
                d_eff = q6(r["sim_eff"] * rs_factor)
                d_bill = q6(r["sim_billed"] * rs_factor)
                r["sim_eff"] = max(ZERO, q6(r["sim_eff"] - d_eff))
                r["sim_billed"] = max(ZERO, q6(r["sim_billed"] - d_bill))
                rs_eff += d_eff
                rs_bill += d_bill
        lever_impacts.append(
            SimulationLeverImpact(
                lever="compute_rightsizing",
                description=(
                    f"Compute rightsizing ({request.rightsizing_adoption_pct:.0f}% fleet adoption "
                    f"x {request.rightsizing_discount_pct:.0f}% avg unit reduction)"
                ),
                monthly_effective_delta=-q6(rs_eff),
                monthly_billed_delta=-q6(rs_bill),
            )
        )
        assumptions.append(
            f"Assumes {request.rightsizing_adoption_pct:.0f}% of remaining Compute can downsize "
            f"by {request.rightsizing_discount_pct:.0f}% after telemetry & memory verification."
        )
        tradeoffs.append(
            "Compute rightsizing reduces burst buffers; monitor P99 latency and OOM events."
        )

    # 5. Storage tier shift lever (net of remaining Storage spend)
    if request.storage_tier_shift_pct > ZERO:
        st_factor = (request.storage_tier_shift_pct / HUNDRED) * STORAGE_TIER_DISCOUNT
        st_eff = ZERO
        st_bill = ZERO
        for r in bucket_rows:
            if r["service_category"] == "Storage" and r["sim_eff"] > ZERO:
                d_eff = q6(r["sim_eff"] * st_factor)
                d_bill = q6(r["sim_billed"] * st_factor)
                r["sim_eff"] = max(ZERO, q6(r["sim_eff"] - d_eff))
                r["sim_billed"] = max(ZERO, q6(r["sim_billed"] - d_bill))
                st_eff += d_eff
                st_bill += d_bill
        lever_impacts.append(
            SimulationLeverImpact(
                lever="storage_tier_shift",
                description=(
                    f"Storage tier optimization ({request.storage_tier_shift_pct:.0f}% coverage x "
                    "20% tier differential)"
                ),
                monthly_effective_delta=-q6(st_eff),
                monthly_billed_delta=-q6(st_bill),
            )
        )
        assumptions.append(
            "Storage tier simulation assumes gp2->gp3 / infrequent-access tier shift yields ~20% "
            "savings where throughput stays within base tier."
        )
        tradeoffs.append(
            "Storage tiering: cold object tiers carry retrieval latency and minimum retention fees."
        )

    # 6. Service-level custom reduction overrides
    if request.service_overrides:
        override_map = {
            s.service_name: s.reduction_pct / HUNDRED for s in request.service_overrides
        }
        ov_eff = ZERO
        ov_bill = ZERO
        for r in bucket_rows:
            rate = override_map.get(r["service_name"])
            if rate and rate > ZERO and r["sim_eff"] > ZERO:
                d_eff = q6(r["sim_eff"] * rate)
                d_bill = q6(r["sim_billed"] * rate)
                r["sim_eff"] = max(ZERO, q6(r["sim_eff"] - d_eff))
                r["sim_billed"] = max(ZERO, q6(r["sim_billed"] - d_bill))
                ov_eff += d_eff
                ov_bill += d_bill
        lever_impacts.append(
            SimulationLeverImpact(
                lever="service_overrides",
                description=f"Targeted reductions on {len(override_map)} specific service(s)",
                monthly_effective_delta=-q6(ov_eff),
                monthly_billed_delta=-q6(ov_bill),
            )
        )

    # 7. Commitment Coverage Lever (applied strictly AFTER all usage efficiency levers!)
    # Explicitly diverges BilledCost vs EffectiveCost for 1yr_all_upfront prepayment cashflow!
    if request.commitment_coverage_pct > ZERO:
        cov_ratio = request.commitment_coverage_pct / HUNDRED
        disc_rate = TERM_DISCOUNTS[request.commitment_term]
        comm_eff_delta = ZERO
        comm_bill_delta = ZERO
        for r in bucket_rows:
            if (
                r["service_category"] == "Compute"
                and r["charge_category"].lower() in {"usage", "ondemand", "on-demand", "compute"}
                and r["sim_eff"] > ZERO
            ):
                covered_base_eff = q6(r["sim_eff"] * cov_ratio)
                eff_discount = q6(covered_base_eff * disc_rate)
                r["sim_eff"] = max(ZERO, q6(r["sim_eff"] - eff_discount))
                comm_eff_delta -= eff_discount

                covered_base_bill = q6(r["sim_billed"] * cov_ratio)
                net_committed_monthly = q6(covered_base_bill * (Decimal("1") - disc_rate))
                if request.commitment_term == "1yr_all_upfront":
                    # Month-1 cash BilledCost absorbs 12-month prepayment less monthly on-demand
                    month1_upfront_cash = q6(net_committed_monthly * MONTHS_12)
                    new_sim_bill = max(
                        ZERO, q6(r["sim_billed"] - covered_base_bill + month1_upfront_cash)
                    )
                    comm_bill_delta += q6(new_sim_bill - r["sim_billed"])
                    r["sim_billed"] = new_sim_bill
                else:
                    bill_discount = q6(covered_base_bill * disc_rate)
                    r["sim_billed"] = max(ZERO, q6(r["sim_billed"] - bill_discount))
                    comm_bill_delta -= bill_discount

        lever_impacts.append(
            SimulationLeverImpact(
                lever="commitment_coverage",
                description=(
                    f"{request.commitment_coverage_pct:.0f}% Compute commitment "
                    f"({request.commitment_term}, {disc_rate * HUNDRED:.0f}% effective discount)"
                ),
                monthly_effective_delta=q6(comm_eff_delta),
                monthly_billed_delta=q6(comm_bill_delta),
            )
        )
        assumptions.append(
            f"Commitment coverage ({request.commitment_term}) is modeled sequentially AFTER "
            "scheduling & rightsizing so commitments are never oversized on removable waste."
        )
        if request.commitment_term == "1yr_all_upfront":
            tradeoffs.append(
                "1-Yr All-Upfront raises Month-1 BilledCost due to 12-month cash prepayment "
                "while minimizing amortized EffectiveCost (~38% compute discount)."
            )
        else:
            tradeoffs.append(
                "1-Yr No-Upfront commitment preserves cash flexibility while locking Compute "
                "volume for 12 months (~28% discount)."
            )

    projected_billed = q6(sum((r["sim_billed"] for r in bucket_rows), ZERO))
    projected_effective = q6(sum((r["sim_eff"] for r in bucket_rows), ZERO))
    est_monthly_savings = q6(baseline_effective - projected_effective)
    est_annual_savings = q6(est_monthly_savings * MONTHS_12)
    reduction_pct = (
        ((est_monthly_savings / baseline_effective) * HUNDRED).quantize(Decimal("0.0001"))
        if baseline_effective > ZERO
        else ZERO
    )

    # Provider and Service breakdowns
    by_prov: dict[str, dict[str, Decimal]] = {}
    by_svc: dict[str, dict[str, Decimal]] = {}
    for r in bucket_rows:
        p = by_prov.setdefault(r["provider_key"], {"base": ZERO, "proj": ZERO})
        p["base"] += r["base_eff"]
        p["proj"] += r["sim_eff"]

        s_key = f"{r['provider_key']} / {r['service_name']}"
        s = by_svc.setdefault(s_key, {"base": ZERO, "proj": ZERO})
        s["base"] += r["base_eff"]
        s["proj"] += r["sim_eff"]

    def _to_scope_list(data_map: dict[str, dict[str, Decimal]]) -> list[SimulationScopeBreakdown]:
        out = []
        for k, vals in data_map.items():
            b_val = q6(vals["base"])
            p_val = q6(vals["proj"])
            sav = q6(b_val - p_val)
            pct = ((sav / b_val) * HUNDRED).quantize(Decimal("0.0001")) if b_val > ZERO else ZERO
            out.append(
                SimulationScopeBreakdown(
                    key=k,
                    baseline_effective=b_val,
                    projected_effective=p_val,
                    monthly_savings=sav,
                    reduction_pct=pct,
                )
            )
        out.sort(key=lambda x: x.baseline_effective, reverse=True)
        return out

    repro_hash = _stable_hash(
        {
            "currency": currency,
            "base_period_start": base_period_start,
            "base_period_end": base_period_end,
            "observed_days": observed_days,
            "baseline_effective": str(baseline_effective),
            "baseline_billed": str(baseline_billed),
            "params": request.model_dump(mode="json", exclude={"name", "description"}),
            "selected_rec_ids": sorted(r.rec_id for r in selected_recs),
        }
    )

    return SimulationResultResponse(
        has_baseline_data=True,
        currency=currency,
        cost_metric=request.cost_metric,
        base_period_start=base_period_start,
        base_period_end=base_period_end,
        observed_days=observed_days,
        baseline_monthly_billed=baseline_billed,
        baseline_monthly_effective=baseline_effective,
        projected_monthly_billed=projected_billed,
        projected_monthly_effective=projected_effective,
        estimated_monthly_savings=est_monthly_savings,
        estimated_annual_savings=est_annual_savings,
        reduction_pct=reduction_pct,
        overlap_deduction_applied=q6(overlap_deduction_applied),
        lever_impacts=lever_impacts,
        provider_breakdown=_to_scope_list(by_prov),
        service_breakdown=_to_scope_list(by_svc)[:12],
        assumptions_disclosure=assumptions,
        operational_tradeoffs=tradeoffs,
        reproducibility_hash=repro_hash,
    )
