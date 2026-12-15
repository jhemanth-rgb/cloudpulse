from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.modules.optimization.engine import DAYS_30, ZERO, q6

HUNDRED = Decimal("100")

VALID_RECOMMENDATION_STATUSES = {
    "open",
    "triaged",
    "accepted",
    "in_progress",
    "implemented",
    "verified",
    "rejected",
    "dismissed",
}


def map_status_to_ledger_stage(status: str, verification_status: str) -> str:
    if status in {"rejected", "dismissed"}:
        return "rejected"
    if status == "verified" or verification_status == "verified":
        return "verified"
    if status == "implemented":
        return "implemented"
    if status in {"accepted", "in_progress"}:
        return "accepted"
    return "identified"


@dataclass(frozen=True)
class CounterfactualEvaluationResult:
    verification_status: str
    record_stage: str
    realized_savings_to_date: Decimal
    observed_monthly_runrate_savings: Decimal
    realization_rate_pct: Decimal | None
    confounding_flags: list[str]
    daily_series: list[dict[str, Any]]
    verification_start_date: date
    verification_end_date: date


def evaluate_counterfactual_savings(
    *,
    baseline_daily_effective: Decimal,
    baseline_daily_quantity: Decimal,
    expected_monthly_savings: Decimal,
    action_date: date,
    post_daily_rows: list[tuple[date, Decimal, Decimal]],
    has_resource_id: bool,
    verification_window_days: int = 30,
) -> CounterfactualEvaluationResult:
    """Measure realized savings conservatively against an immutable pre-action baseline.

    Safeguards:
    - Requires >= 7 post-action days before assigning verified/partial/reverted verdicts.
    - Tracks net daily delta sum so rebound costs offset temporary drops (no cherry-picking).
    - Detects usage quantity growth > 20% (`volume_increased_gt_20pct`) and cost reversion
      (`reverted_to_baseline`) honestly.
    """
    v_start = action_date + timedelta(days=1)
    v_end = action_date + timedelta(days=verification_window_days)

    ordered = sorted((r for r in post_daily_rows if v_start <= r[0] <= v_end), key=lambda x: x[0])
    flags: list[str] = []
    series: list[dict[str, Any]] = []

    if len(ordered) < 7:
        flags.append("insufficient_post_data")
        net_delta = ZERO
        for d, actual_cost, qty in ordered:
            daily_delta = q6(baseline_daily_effective - actual_cost)
            net_delta += daily_delta
            series.append(
                {
                    "usage_date": d.isoformat(),
                    "baseline_daily_effective": str(q6(baseline_daily_effective)),
                    "actual_daily_effective": str(q6(actual_cost)),
                    "daily_savings": str(daily_delta),
                    "usage_quantity": str(qty),
                }
            )
        realized = q6(max(ZERO, net_delta))
        avg_daily_sav = q6(realized / Decimal(len(ordered))) if ordered else ZERO
        runrate = q6(avg_daily_sav * DAYS_30)
        return CounterfactualEvaluationResult(
            verification_status="measuring",
            record_stage="implemented",
            realized_savings_to_date=realized,
            observed_monthly_runrate_savings=runrate,
            realization_rate_pct=None,
            confounding_flags=flags,
            daily_series=series,
            verification_start_date=v_start,
            verification_end_date=v_end,
        )

    net_delta = ZERO
    total_qty = ZERO
    for d, actual_cost, qty in ordered:
        daily_delta = q6(baseline_daily_effective - actual_cost)
        net_delta += daily_delta
        total_qty += qty
        series.append(
            {
                "usage_date": d.isoformat(),
                "baseline_daily_effective": str(q6(baseline_daily_effective)),
                "actual_daily_effective": str(q6(actual_cost)),
                "daily_savings": str(daily_delta),
                "usage_quantity": str(qty),
            }
        )

    n_days = Decimal(len(ordered))
    realized = q6(max(ZERO, net_delta))
    avg_daily_savings = q6(realized / n_days)
    observed_monthly = q6(avg_daily_savings * DAYS_30)

    realization_pct = (
        ((observed_monthly / expected_monthly_savings) * HUNDRED).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if expected_monthly_savings > ZERO
        else ZERO
    )

    # Check resource termination ($0 across tail 3+ days)
    if has_resource_id and len(ordered) >= 3 and all(r[1] == ZERO for r in ordered[-3:]):
        flags.append("resource_terminated")

    # Check volume confounding (>20% increase in mean usage quantity)
    mean_post_qty = total_qty / n_days
    if baseline_daily_quantity > ZERO and mean_post_qty > (
        baseline_daily_quantity * Decimal("1.20")
    ):
        flags.append("volume_increased_gt_20pct")

    # Reversion signature: >=3 early days saved >=15%, then final >=3 days >=90% of baseline
    reverted = False
    if baseline_daily_effective > ZERO and len(ordered) >= 6:
        early_saved = sum(
            1 for _, cost, _ in ordered[:-3] if cost <= baseline_daily_effective * Decimal("0.85")
        )
        tail_rebound = all(
            cost >= baseline_daily_effective * Decimal("0.90") for _, cost, _ in ordered[-3:]
        )
        if early_saved >= 3 and tail_rebound:
            reverted = True
            flags.append("reverted_to_baseline")

    # Assign honest verification verdict
    if reverted:
        v_status = "reverted"
    elif "volume_increased_gt_20pct" in flags and realization_pct < Decimal("25.00"):
        v_status = "inconclusive"
    elif realization_pct >= Decimal("80.00"):
        v_status = "verified"
    elif realization_pct >= Decimal("25.00"):
        v_status = "partial"
    else:
        v_status = "inconclusive"

    stage = "verified" if v_status == "verified" else "implemented"
    return CounterfactualEvaluationResult(
        verification_status=v_status,
        record_stage=stage,
        realized_savings_to_date=realized,
        observed_monthly_runrate_savings=observed_monthly,
        realization_rate_pct=realization_pct,
        confounding_flags=flags,
        daily_series=series,
        verification_start_date=v_start,
        verification_end_date=v_end,
    )
