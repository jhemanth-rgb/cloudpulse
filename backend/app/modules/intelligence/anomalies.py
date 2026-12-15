from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from app.modules.intelligence.schemas import CostMetric

DECIMAL_6 = Decimal("0.000001")
DECIMAL_4 = Decimal("0.0001")

MIN_HISTORY_DAYS = 14
MIN_SEASONAL_DAYS = 21
MAD_SCALE_CONSTANT = Decimal("1.4826")
Z_THRESHOLD = Decimal("3.5")
MIN_DOLLAR_EXCESS = Decimal("25.000000")
MIN_REL_EXCESS_PCT = Decimal("0.15")


@dataclass(frozen=True)
class DailySeriesPoint:
    usage_date: date
    cost: Decimal


@dataclass(frozen=True)
class DetectedAnomalyCandidate:
    detected_date: date
    scope_type: str
    scope_ref: str
    provider_key: str | None
    service_name: str | None
    cost_metric: CostMetric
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
    history_days_used: int
    explanation: str
    evidence_payload: dict[str, Any]


@dataclass(frozen=True)
class AnomalyDetectionResult:
    status: str  # "completed" | "insufficient_history"
    history_days_available: int
    detection_mode: str
    seasonal_baseline_used: bool
    guardrail_message: str | None
    anomalies: list[DetectedAnomalyCandidate]


def _q6(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_6, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_4, rounding=ROUND_HALF_UP)


def _fill_continuous_daily_series(points: list[DailySeriesPoint]) -> list[DailySeriesPoint]:
    if not points:
        return []
    ordered = sorted(points, key=lambda p: p.usage_date)
    by_day: dict[date, Decimal] = {}
    for pt in ordered:
        by_day[pt.usage_date] = by_day.get(pt.usage_date, Decimal("0")) + pt.cost

    start_d = ordered[0].usage_date
    end_d = ordered[-1].usage_date
    out: list[DailySeriesPoint] = []
    cur = start_d
    while cur <= end_d:
        out.append(DailySeriesPoint(usage_date=cur, cost=_q6(by_day.get(cur, Decimal("0")))))
        cur += timedelta(days=1)
    return out


def _decimal_median(values: list[Decimal]) -> Decimal:
    if not values:
        return Decimal("0")
    return Decimal(str(median(values)))


def _classify_severity(mad_z: Decimal, excess: Decimal) -> str:
    if mad_z >= Decimal("8.0") or excess >= Decimal("500"):
        return "critical"
    if mad_z >= Decimal("5.5") or excess >= Decimal("200"):
        return "high"
    if mad_z >= Decimal("4.2") or excess >= Decimal("75"):
        return "medium"
    return "low"


def _compute_confidence(*, history_days: int, mad_z: Decimal, seasonal_used: bool) -> Decimal:
    history_factor = min(Decimal("1.0"), Decimal(history_days) / Decimal("28")) * Decimal("0.15")
    z_factor = min(
        Decimal("1.0"), max(Decimal("0"), (mad_z - Z_THRESHOLD) / Decimal("5.0"))
    ) * Decimal("0.25")
    seasonal_bonus = Decimal("0.09") if seasonal_used else Decimal("0.00")
    score = Decimal("0.50") + history_factor + z_factor + seasonal_bonus
    return min(Decimal("0.9900"), max(Decimal("0.5000"), _q4(score)))


def detect_cost_anomalies(
    *,
    points: list[DailySeriesPoint],
    scope_type: str = "organization",
    scope_ref: str = "all",
    provider_key: str | None = None,
    service_name: str | None = None,
    cost_metric: CostMetric = "effective",
    currency: str = "USD",
) -> AnomalyDetectionResult:
    """Detect observed daily cost anomalies using robust MAD & seasonal baselines.

    - < 14 days: explicitly refuses statistical anomaly claims (`insufficient_history`).
    - 14..20 days: uses non-seasonal rolling median + MAD baseline (`non_seasonal_mad`).
    - >= 21 days: uses weekday-seasonal baseline + MAD residuals (`seasonal_mad`).
    """
    series = _fill_continuous_daily_series(points)
    history_days = len(series)

    if history_days < MIN_HISTORY_DAYS:
        return AnomalyDetectionResult(
            status="insufficient_history",
            history_days_available=history_days,
            detection_mode="insufficient_history",
            seasonal_baseline_used=False,
            guardrail_message=(
                f"At least {MIN_HISTORY_DAYS} days of daily history are required before anomaly "
                f"scoring ({history_days} day(s) available). Weekly seasonal baselines require "
                f"{MIN_SEASONAL_DAYS} days."
            ),
            anomalies=[],
        )

    use_seasonal_globally = history_days >= MIN_SEASONAL_DAYS
    global_mode = "seasonal_mad" if use_seasonal_globally else "non_seasonal_mad"
    guardrail_msg: str | None = None
    if not use_seasonal_globally:
        guardrail_msg = (
            f"Evaluated with non-seasonal rolling median + MAD ({history_days} days available; "
            f"at least {MIN_SEASONAL_DAYS} days required for weekday seasonality)."
        )

    detected: list[DetectedAnomalyCandidate] = []

    for idx in range(MIN_HISTORY_DAYS, history_days):
        target = series[idx]
        window_start = max(0, idx - 56)
        history_slice = series[window_start:idx]
        hist_len = len(history_slice)

        seasonal_for_point = hist_len >= MIN_SEASONAL_DAYS
        if seasonal_for_point:
            # Estimate weekday-specific baseline medians cleanly when >= 3 matching weekdays exist.
            weekday_buckets: dict[int, list[Decimal]] = {d: [] for d in range(7)}
            for h in history_slice:
                weekday_buckets[h.usage_date.weekday()].append(h.cost)

            overall_med = _decimal_median([h.cost for h in history_slice])
            weekday_meds: dict[int, Decimal] = {
                wd: (_decimal_median(vals) if len(vals) >= 3 else overall_med)
                for wd, vals in weekday_buckets.items()
            }
            expected = _q6(weekday_meds[target.usage_date.weekday()])
            residuals = [h.cost - weekday_meds[h.usage_date.weekday()] for h in history_slice]
            med_resid = _decimal_median(residuals)
            abs_devs = [abs(r - med_resid) for r in residuals]
            mad = _decimal_median(abs_devs)
            point_mode = "seasonal_mad"
        else:
            vals = [h.cost for h in history_slice]
            expected = _q6(_decimal_median(vals))
            abs_devs = [abs(v - expected) for v in vals]
            mad = _decimal_median(abs_devs)
            med_resid = Decimal("0")
            point_mode = "non_seasonal_mad"

        sigma_floor = max(Decimal("1.000000"), abs(expected) * Decimal("0.01"))
        sigma_robust = max(MAD_SCALE_CONSTANT * mad, sigma_floor)

        residual_target = target.cost - expected - med_resid
        mad_z = _q4(residual_target / sigma_robust)
        excess = _q6(target.cost - expected)
        dollar_gate = max(MIN_DOLLAR_EXCESS, abs(expected) * MIN_REL_EXCESS_PCT)

        if mad_z >= Z_THRESHOLD and excess >= dollar_gate:
            upper_bound = _q6(expected + max(Z_THRESHOLD * sigma_robust, dollar_gate))
            dev_pct = (
                _q4((excess / expected) * Decimal("100"))
                if expected > Decimal("0")
                else Decimal("100.0000")
            )
            severity = _classify_severity(mad_z, excess)
            confidence = _compute_confidence(
                history_days=hist_len,
                mad_z=mad_z,
                seasonal_used=seasonal_for_point,
            )
            explanation = (
                f"Observed {cost_metric} spend of {target.cost:,.2f} {currency} exceeded "
                f"{'weekday-adjusted ' if seasonal_for_point else ''}expected baseline of "
                f"{expected:,.2f} {currency} by +{excess:,.2f} {currency} "
                f"(+{dev_pct:.1f}%, MAD Z={mad_z:.2f})."
            )
            detected.append(
                DetectedAnomalyCandidate(
                    detected_date=target.usage_date,
                    scope_type=scope_type,
                    scope_ref=scope_ref,
                    provider_key=provider_key,
                    service_name=service_name,
                    cost_metric=cost_metric,
                    currency=currency,
                    actual_cost=target.cost,
                    expected_cost=expected,
                    expected_upper_bound=upper_bound,
                    deviation_amount=excess,
                    deviation_pct=dev_pct,
                    mad_score=mad_z,
                    confidence_score=confidence,
                    severity=severity,
                    detection_mode=point_mode,
                    history_days_used=hist_len,
                    explanation=explanation,
                    evidence_payload={
                        "window_days_evaluated": hist_len,
                        "median_absolute_deviation": str(_q6(mad)),
                        "robust_sigma": str(_q6(sigma_robust)),
                        "z_threshold": str(Z_THRESHOLD),
                        "dollar_gate": str(_q6(dollar_gate)),
                        "seasonal_baseline_used": seasonal_for_point,
                        "is_observed_billing_anomaly": True,
                    },
                )
            )

    return AnomalyDetectionResult(
        status="completed",
        history_days_available=history_days,
        detection_mode=global_mode,
        seasonal_baseline_used=use_seasonal_globally,
        guardrail_message=guardrail_msg,
        anomalies=detected,
    )
