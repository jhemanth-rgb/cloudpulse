import calendar
import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.modules.forecasting.models import Budget

DECIMAL_6 = Decimal("0.000001")
DECIMAL_4 = Decimal("0.0001")
ZERO = Decimal("0.000000")


def _q6(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_6, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_4, rounding=ROUND_HALF_UP)


def compute_budget_period(anchor_date: date, period_type: str) -> tuple[date, date]:
    """Return inclusive (period_start, period_end) calendar boundaries for monthly/quarterly."""
    if period_type == "quarterly":
        quarter_idx = (anchor_date.month - 1) // 3
        start_month = quarter_idx * 3 + 1
        end_month = start_month + 2
        p_start = date(anchor_date.year, start_month, 1)
        last_dom = calendar.monthrange(anchor_date.year, end_month)[1]
        p_end = date(anchor_date.year, end_month, last_dom)
        return p_start, p_end

    p_start = date(anchor_date.year, anchor_date.month, 1)
    last_dom = calendar.monthrange(anchor_date.year, anchor_date.month)[1]
    p_end = date(anchor_date.year, anchor_date.month, last_dom)
    return p_start, p_end


@dataclass(frozen=True)
class BudgetEvaluationResult:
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
    # List of (threshold_pct, trigger_type, utilization_pct, message)
    triggered_alerts: list[tuple[int, str, Decimal, str]]


def evaluate_budget_performance(
    *,
    budget: Budget,
    as_of_date: date,
    actual_daily_rows: list[tuple[date, Decimal]],
    forecast_daily_points: list[tuple[date, Decimal, Decimal, Decimal]] | None = None,
) -> BudgetEvaluationResult:
    """Evaluate budget utilization, burn rate, forecast variance, exhaustion, and alerts."""
    p_start, p_end = compute_budget_period(as_of_date, budget.period_type)
    effective_as_of = min(max(as_of_date, p_start), p_end)

    in_period_actual = [
        (d, c)
        for d, c in sorted(actual_daily_rows, key=lambda x: x[0])
        if p_start <= d <= effective_as_of
    ]
    actual_spend = _q6(sum((c for _, c in in_period_actual), ZERO))

    elapsed_days = max(1, (effective_as_of - p_start).days + 1)
    daily_burn_rate = _q6(actual_spend / Decimal(elapsed_days))
    remaining_budget = _q6(budget.amount_limit - actual_spend)
    utilization_pct = _q4((actual_spend / budget.amount_limit) * Decimal("100"))

    # Sum remaining-period forecast points (strictly target_date > effective_as_of and <= p_end)
    projected_p50: Decimal | None = None
    projected_p90: Decimal | None = None
    fc_delta_p50: Decimal | None = None

    remaining_days_needed = (p_end - effective_as_of).days
    fc_map = (
        {
            d: (p10, p50, p90)
            for d, p10, p50, p90 in forecast_daily_points
            if effective_as_of < d <= p_end
        }
        if forecast_daily_points
        else {}
    )

    if remaining_days_needed == 0:
        projected_p50 = actual_spend
        projected_p90 = actual_spend
        fc_delta_p50 = _q6(projected_p50 - budget.amount_limit)
    elif fc_map:
        # Only present full-period projection when forecast covers available future days,
        # or extrapolate remaining days transparently if forecast horizon covers >= remaining days
        rem_p50 = sum((vals[1] for vals in fc_map.values()), ZERO)
        rem_p90 = sum((vals[2] for vals in fc_map.values()), ZERO)
        if len(fc_map) < remaining_days_needed and daily_burn_rate > ZERO:
            uncovered = Decimal(remaining_days_needed - len(fc_map))
            avg_fc_p50 = rem_p50 / Decimal(len(fc_map))
            avg_fc_p90 = rem_p90 / Decimal(len(fc_map))
            rem_p50 += avg_fc_p50 * uncovered
            rem_p90 += avg_fc_p90 * uncovered
        projected_p50 = _q6(actual_spend + rem_p50)
        projected_p90 = _q6(actual_spend + rem_p90)
        fc_delta_p50 = _q6(projected_p50 - budget.amount_limit)

    # Estimate exhaustion date from actual breach, P50 forecast trajectory, or burn rate
    exhaustion_date: date | None = None
    if actual_spend >= budget.amount_limit:
        running = ZERO
        for d, cost in in_period_actual:
            running += cost
            if running >= budget.amount_limit:
                exhaustion_date = d
                break
        if exhaustion_date is None:
            exhaustion_date = effective_as_of
    elif fc_map:
        running = actual_spend
        for d in sorted(fc_map.keys()):
            running += fc_map[d][1]
            if running >= budget.amount_limit:
                exhaustion_date = d
                break

    if exhaustion_date is None and actual_spend < budget.amount_limit and daily_burn_rate > ZERO:
        days_left = int(math.ceil(float(remaining_budget / daily_burn_rate)))
        if 0 < days_left <= 365:
            candidate_date = effective_as_of + timedelta(days=days_left)
            if candidate_date <= p_end:
                exhaustion_date = candidate_date

    thresholds = sorted({int(t) for t in (budget.alert_thresholds or [80, 100]) if int(t) > 0})
    highest_actual_warn = max((t for t in thresholds if t < 100), default=80)

    status_indicator: Literal["on_track", "at_risk", "projected_breach", "exceeded"] = "on_track"
    if utilization_pct >= Decimal("100"):
        status_indicator = "exceeded"
    elif projected_p50 is not None and projected_p50 >= budget.amount_limit:
        status_indicator = "projected_breach"
    elif utilization_pct >= Decimal(highest_actual_warn):
        status_indicator = "at_risk"

    alerts: list[tuple[int, str, Decimal, str]] = []
    for thr in thresholds:
        thr_dec = Decimal(thr)
        if utilization_pct >= thr_dec:
            alerts.append(
                (
                    thr,
                    "actual",
                    utilization_pct,
                    (
                        f"Budget '{budget.name}' reached {utilization_pct:.1f}% actual utilization "
                        f"({actual_spend:,.2f} / {budget.amount_limit:,.2f} {budget.currency}), "
                        f"crossing {thr}% threshold."
                    ),
                )
            )
        elif projected_p50 is not None:
            proj_util = _q4((projected_p50 / budget.amount_limit) * Decimal("100"))
            if proj_util >= thr_dec:
                alerts.append(
                    (
                        thr,
                        "forecast_p50",
                        proj_util,
                        (
                            f"Budget '{budget.name}' P50 projection reaches {proj_util:.1f}% "
                            f"({projected_p50:,.2f} / {budget.amount_limit:,.2f} "
                            f"{budget.currency}), crossing {thr}% projected threshold."
                        ),
                    )
                )

    return BudgetEvaluationResult(
        period_start=p_start,
        period_end=p_end,
        actual_spend=actual_spend,
        remaining_budget=remaining_budget,
        utilization_pct=utilization_pct,
        daily_burn_rate=daily_burn_rate,
        projected_period_p50=projected_p50,
        projected_period_p90=projected_p90,
        forecast_vs_budget_delta_p50=fc_delta_p50,
        estimated_exhaustion_date=exhaustion_date,
        status_indicator=status_indicator,
        triggered_alerts=alerts,
    )
