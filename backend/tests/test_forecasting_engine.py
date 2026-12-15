import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.modules.forecasting.budgets import compute_budget_period, evaluate_budget_performance
from app.modules.forecasting.engine import (
    _evaluate_rolling_origin_backtest,
    fill_daily_history,
    generate_cost_forecast,
)
from app.modules.forecasting.models import Budget


def test_forecast_insufficient_history_zero_spend_and_missing_dates() -> None:
    start = date(2026, 1, 1)

    # 1. < 14 days must return insufficient_history honestly
    short = [(start + timedelta(days=i), Decimal("50.00")) for i in range(10)]
    res_short = generate_cost_forecast(raw_history=short, horizon_days=30)
    assert res_short.status == "insufficient_history"
    assert res_short.points == []

    # 2. All-zero 30-day series carries zero cleanly with strict quantile ordering
    zeros = [(start + timedelta(days=i), Decimal("0.00")) for i in range(30)]
    res_zero = generate_cost_forecast(raw_history=zeros, horizon_days=30)
    assert res_zero.status == "completed"
    assert len(res_zero.points) == 30
    for pt in res_zero.points:
        assert pt.p10 == Decimal("0.000000")
        assert pt.p10 <= pt.p50 <= pt.p90

    # 3. Missing dates filled with 0.000000 across calendar span
    sparse = [
        (start, Decimal("100.00")),
        (start + timedelta(days=10), Decimal("110.00")),
        (start + timedelta(days=20), Decimal("120.00")),
    ]
    filled = fill_daily_history(sparse)
    assert len(filled) == 21
    assert filled[5] == (start + timedelta(days=5), Decimal("0.000000"))

    res_sparse = generate_cost_forecast(raw_history=sparse, horizon_days=14)
    assert res_sparse.status == "completed"
    assert res_sparse.history_days_used == 21
    assert res_sparse.model_name == "SeasonalNaive"


def test_forecast_seasonal_pattern_outliers_negative_credits_and_monthly() -> None:
    start = date(2026, 1, 1)
    # 45 days strong weekly pattern + planted extreme outlier spike + negative credit adjustment
    series: list[tuple[date, Decimal]] = []
    for i in range(45):
        d = start + timedelta(days=i)
        base = Decimal("60.00") if d.weekday() >= 5 else Decimal("140.00")
        if i == 20:
            base = Decimal("1200.00")  # Outlier
        series.append((d, base))

    res_daily = generate_cost_forecast(raw_history=series, horizon_days=60, granularity="daily")
    assert res_daily.status == "completed"
    assert res_daily.history_days_used == 45
    assert len(res_daily.points) == 60
    assert res_daily.backtest_mae is not None
    assert res_daily.backtest_wape_pct is not None
    assert res_daily.interval_coverage_pct is not None
    assert len(res_daily.model_comparison) >= 1

    for pt in res_daily.points:
        assert Decimal("0") <= pt.p10 <= pt.p50 <= pt.p90

    # Monthly aggregation check
    res_monthly = generate_cost_forecast(raw_history=series, horizon_days=60, granularity="monthly")
    assert res_monthly.status == "completed"
    assert sum(p.p50 for p in res_monthly.points) == sum(p.p50 for p in res_daily.points)

    # Negative adjustments series must permit negative intervals cleanly without error
    neg_series = [
        (start + timedelta(days=i), Decimal("-20.00") if i % 7 == 0 else Decimal("15.00"))
        for i in range(30)
    ]
    res_neg = generate_cost_forecast(raw_history=neg_series, horizon_days=14)
    assert res_neg.status == "completed"
    for pt in res_neg.points:
        assert pt.p10 <= pt.p50 <= pt.p90


def test_rolling_origin_backtest_prevents_future_data_leakage() -> None:
    start = date(2026, 1, 1)
    base_series = [
        (start + timedelta(days=i), Decimal("100.00") + Decimal(i % 7) * Decimal("5"))
        for i in range(40)
    ]
    mutated_future = list(base_series)
    # Heavily corrupt ONLY the final 4 days; earlier cutoff predictions must NOT change
    for idx in range(36, 40):
        d, _ = mutated_future[idx]
        mutated_future[idx] = (d, Decimal("99999.00"))

    bt_prefix = _evaluate_rolling_origin_backtest(
        base_series[:35], model_name="SeasonalNaive", clamp_non_neg=True
    )
    bt_mutated_prefix = _evaluate_rolling_origin_backtest(
        mutated_future[:35], model_name="SeasonalNaive", clamp_non_neg=True
    )
    assert bt_prefix == bt_mutated_prefix


def test_budget_evaluation_burn_rate_exhaustion_and_threshold_alerts() -> None:
    budget = Budget(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        name="Monthly AWS Cap",
        scope_type="provider",
        scope_ref="aws",
        period_type="monthly",
        cost_metric="effective",
        amount_limit=Decimal("1000.000000"),
        currency="USD",
        alert_thresholds=[50, 80, 100],
        is_active=True,
    )

    p_start, p_end = compute_budget_period(date(2026, 1, 15), "monthly")
    assert p_start == date(2026, 1, 1)
    assert p_end == date(2026, 1, 31)

    q_start, q_end = compute_budget_period(date(2026, 5, 10), "quarterly")
    assert q_start == date(2026, 4, 1)
    assert q_end == date(2026, 6, 30)

    # 15 days at $60/day = $900 actual (90% util -> 50% & 80% actual, P50 -> 100%)
    actuals = [(date(2026, 1, 1) + timedelta(days=i), Decimal("60.00")) for i in range(15)]
    forecasts = [
        (
            date(2026, 1, 16) + timedelta(days=i),
            Decimal("55.00"),
            Decimal("60.00"),
            Decimal("70.00"),
        )
        for i in range(16)
    ]

    ev = evaluate_budget_performance(
        budget=budget,
        as_of_date=date(2026, 1, 15),
        actual_daily_rows=actuals,
        forecast_daily_points=forecasts,
    )
    assert ev.actual_spend == Decimal("900.000000")
    assert ev.utilization_pct == Decimal("90.0000")
    assert ev.daily_burn_rate == Decimal("60.000000")
    assert ev.projected_period_p50 == Decimal("1860.000000")
    assert ev.estimated_exhaustion_date == date(2026, 1, 17)
    assert ev.status_indicator == "projected_breach"

    triggers = {(thr, trig) for thr, trig, _, _ in ev.triggered_alerts}
    assert (50, "actual") in triggers
    assert (80, "actual") in triggers
    assert (100, "forecast_p50") in triggers
