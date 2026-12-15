import math
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import pandas as pd
import statsforecast as sf_pkg
from statsforecast import StatsForecast
from statsforecast.models import AutoETS, SeasonalNaive

from app.core.logging import get_logger
from app.modules.forecasting.schemas import ForecastGranularity, ModelBacktestComparison

logger = get_logger("cloudpulse.forecasting.engine")

DECIMAL_6 = Decimal("0.000001")
DECIMAL_4 = Decimal("0.0001")
ZERO = Decimal("0.000000")

MIN_HISTORY_DAYS = 14
MIN_AUTOETS_DAYS = 28


@dataclass(frozen=True)
class ForecastPoint:
    target_date: date
    p10: Decimal
    p50: Decimal
    p90: Decimal


@dataclass(frozen=True)
class BacktestMetrics:
    model_name: str
    mae: Decimal
    wape_pct: Decimal
    bias: Decimal
    interval_coverage_pct: Decimal


@dataclass(frozen=True)
class ForecastEngineResult:
    status: str  # "completed" | "insufficient_history"
    model_name: str
    model_version: str
    training_window_start: date | None
    training_window_end: date | None
    history_days_used: int
    forecast_horizon_days: int
    backtest_mae: Decimal | None
    backtest_wape_pct: Decimal | None
    backtest_bias: Decimal | None
    interval_coverage_pct: Decimal | None
    model_comparison: list[ModelBacktestComparison]
    limitations: str
    points: list[ForecastPoint]
    filled_history: list[tuple[date, Decimal]]


def _q6(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_6, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_4, rounding=ROUND_HALF_UP)


def _to_dec(val: float, *, clamp_non_neg: bool) -> Decimal:
    if not math.isfinite(val):
        return ZERO
    dec = Decimal(str(val))
    if clamp_non_neg and dec < ZERO:
        dec = ZERO
    return _q6(dec)


def fill_daily_history(raw_points: list[tuple[date, Decimal]]) -> list[tuple[date, Decimal]]:
    """Fill missing calendar days between first and last billing dates with 0.000000."""
    if not raw_points:
        return []
    agg: dict[date, Decimal] = {}
    for d, cost in raw_points:
        agg[d] = agg.get(d, ZERO) + cost

    start_d = min(agg.keys())
    end_d = max(agg.keys())
    out: list[tuple[date, Decimal]] = []
    cur = start_d
    while cur <= end_d:
        out.append((cur, _q6(agg.get(cur, ZERO))))
        cur += timedelta(days=1)
    return out


def _fit_and_predict_single_model(
    train_series: list[tuple[date, Decimal]],
    *,
    horizon: int,
    model_name: str,
    clamp_non_neg: bool,
) -> list[ForecastPoint]:
    """Run StatsForecast AutoETS or SeasonalNaive strictly on `train_series`."""
    vals = [float(c) for _, c in train_series]
    last_date = train_series[-1][0]

    # Constant or all-zero series guard (avoids ETS degenerate optimization warnings)
    if len(set(vals)) <= 1:
        const_dec = _to_dec(vals[-1], clamp_non_neg=clamp_non_neg)
        return [
            ForecastPoint(
                target_date=last_date + timedelta(days=step + 1),
                p10=const_dec,
                p50=const_dec,
                p90=const_dec,
            )
            for step in range(horizon)
        ]

    df = pd.DataFrame(
        {
            "unique_id": ["series"] * len(train_series),
            "ds": pd.to_datetime([d.isoformat() for d, _ in train_series]),
            "y": vals,
        }
    )

    model = AutoETS(season_length=7) if model_name == "AutoETS" else SeasonalNaive(season_length=7)
    sf = StatsForecast(models=[model], freq="D", n_jobs=1)
    fc_raw: Any = sf.forecast(df=df, h=horizon, level=[80])

    lo_col = f"{model_name}-lo-80"
    hi_col = f"{model_name}-hi-80"
    cols = set(fc_raw.columns)

    points: list[ForecastPoint] = []
    for row in fc_raw.to_dict(orient="records"):
        t_date = pd.Timestamp(row["ds"]).date()
        raw_p50 = float(row[model_name])
        raw_lo = float(row[lo_col]) if lo_col in cols else raw_p50
        raw_hi = float(row[hi_col]) if hi_col in cols else raw_p50

        p10 = _to_dec(raw_lo, clamp_non_neg=clamp_non_neg)
        p50 = _to_dec(raw_p50, clamp_non_neg=clamp_non_neg)
        p90 = _to_dec(raw_hi, clamp_non_neg=clamp_non_neg)

        # Guarantee strict quantile ordering: p10 <= p50 <= p90
        ordered = sorted([p10, p50, p90])
        points.append(
            ForecastPoint(
                target_date=t_date,
                p10=ordered[0],
                p50=ordered[1],
                p90=ordered[2],
            )
        )
    return points


def _evaluate_rolling_origin_backtest(
    series: list[tuple[date, Decimal]],
    *,
    model_name: str,
    clamp_non_neg: bool,
) -> BacktestMetrics | None:
    """Expanding-window rolling-origin backtesting preventing future data leakage."""
    n = len(series)
    if n < MIN_HISTORY_DAYS:
        return None

    # Determine expanding-window cutoffs keeping >= 10 training days (or >= 21 for AutoETS)
    min_train = 21 if model_name == "AutoETS" else 10
    step_h = min(7, max(3, (n - min_train) // 3))
    if n - min_train < 3:
        return None

    cutoffs: list[int] = []
    if n - min_train >= step_h * 2 + 1:
        cutoffs = [n - step_h * 2, n - step_h]
    else:
        cutoffs = [n - min(step_h, n - min_train)]

    abs_errors: list[Decimal] = []
    signed_errors: list[Decimal] = []
    actuals_sum = ZERO
    inside_interval = 0
    total_evals = 0

    for cutoff in cutoffs:
        train_slice = series[:cutoff]
        test_slice = series[cutoff : min(n, cutoff + step_h)]
        if not test_slice:
            continue
        preds = _fit_and_predict_single_model(
            train_slice,
            horizon=len(test_slice),
            model_name=model_name,
            clamp_non_neg=clamp_non_neg,
        )
        for (_, actual), pred in zip(test_slice, preds, strict=True):
            err = pred.p50 - actual
            abs_errors.append(abs(err))
            signed_errors.append(err)
            actuals_sum += abs(actual)
            if pred.p10 <= actual <= pred.p90:
                inside_interval += 1
            total_evals += 1

    if total_evals == 0:
        return None

    mae = _q6(sum(abs_errors, ZERO) / Decimal(total_evals))
    bias = _q6(sum(signed_errors, ZERO) / Decimal(total_evals))
    wape_pct = (
        _q4((sum(abs_errors, ZERO) / actuals_sum) * Decimal("100")) if actuals_sum > ZERO else ZERO
    )
    coverage_pct = _q4((Decimal(inside_interval) / Decimal(total_evals)) * Decimal("100"))
    return BacktestMetrics(
        model_name=model_name,
        mae=mae,
        wape_pct=wape_pct,
        bias=bias,
        interval_coverage_pct=coverage_pct,
    )


def _aggregate_monthly_points(points: list[ForecastPoint]) -> list[ForecastPoint]:
    buckets: dict[date, list[Decimal]] = {}
    for pt in points:
        m_start = pt.target_date.replace(day=1)
        prev = buckets.get(m_start, [ZERO, ZERO, ZERO])
        buckets[m_start] = [
            _q6(prev[0] + pt.p10),
            _q6(prev[1] + pt.p50),
            _q6(prev[2] + pt.p90),
        ]
    return [
        ForecastPoint(target_date=m, p10=vals[0], p50=vals[1], p90=vals[2])
        for m, vals in sorted(buckets.items())
    ]


def generate_cost_forecast(
    *,
    raw_history: list[tuple[date, Decimal]],
    horizon_days: int = 30,
    granularity: ForecastGranularity = "daily",
) -> ForecastEngineResult:
    """Produce P10/P50/P90 expenditure projections with rolling-origin backtest evaluation."""
    series = fill_daily_history(raw_history)
    n_days = len(series)
    model_version = f"statsforecast-{getattr(sf_pkg, '__version__', '2.x')}"

    if n_days < MIN_HISTORY_DAYS:
        return ForecastEngineResult(
            status="insufficient_history",
            model_name="InsufficientHistory",
            model_version=model_version,
            training_window_start=series[0][0] if series else None,
            training_window_end=series[-1][0] if series else None,
            history_days_used=n_days,
            forecast_horizon_days=horizon_days,
            backtest_mae=None,
            backtest_wape_pct=None,
            backtest_bias=None,
            interval_coverage_pct=None,
            model_comparison=[],
            limitations=(
                f"Insufficient billing history: {n_days} day(s) observed; at least "
                f"{MIN_HISTORY_DAYS} days are required for baseline forecasting and "
                f"{MIN_AUTOETS_DAYS} days for AutoETS seasonal modeling."
            ),
            points=[],
            filled_history=series,
        )

    clamp_non_neg = all(c >= ZERO for _, c in series)
    candidate_models = (
        ["AutoETS", "SeasonalNaive"] if n_days >= MIN_AUTOETS_DAYS else ["SeasonalNaive"]
    )

    evals: list[BacktestMetrics] = []
    for m_name in candidate_models:
        try:
            bt = _evaluate_rolling_origin_backtest(
                series, model_name=m_name, clamp_non_neg=clamp_non_neg
            )
            if bt is not None:
                evals.append(bt)
        except Exception as exc:
            logger.warning("forecast_backtest_candidate_failed", model=m_name, error=str(exc))

    selected_model = "SeasonalNaive"
    selected_bt: BacktestMetrics | None = None
    if evals:
        selected_bt = min(evals, key=lambda b: (b.wape_pct, b.mae))
        selected_model = selected_bt.model_name
    elif "AutoETS" in candidate_models:
        selected_model = "AutoETS"

    try:
        daily_preds = _fit_and_predict_single_model(
            series,
            horizon=horizon_days,
            model_name=selected_model,
            clamp_non_neg=clamp_non_neg,
        )
    except Exception:
        selected_model = "SeasonalNaive"
        daily_preds = _fit_and_predict_single_model(
            series,
            horizon=horizon_days,
            model_name="SeasonalNaive",
            clamp_non_neg=clamp_non_neg,
        )

    final_points = (
        _aggregate_monthly_points(daily_preds) if granularity == "monthly" else daily_preds
    )

    comparisons = [
        ModelBacktestComparison(
            model_name=b.model_name,
            mae=b.mae,
            wape_pct=b.wape_pct,
            bias=b.bias,
            interval_coverage_pct=b.interval_coverage_pct,
            selected=(b.model_name == selected_model),
        )
        for b in evals
    ]

    notes: list[str] = []
    if n_days < MIN_AUTOETS_DAYS:
        notes.append(
            f"Limited history ({n_days} days < {MIN_AUTOETS_DAYS} days): used SeasonalNaive(7) "
            "instead of AutoETS; prediction intervals reflect short-window uncertainty."
        )
    if len({c for _, c in series}) <= 1 and series[0][1] == ZERO:
        notes.append("All observed days had zero spend; projection carries zero forward cleanly.")
    if not clamp_non_neg:
        notes.append("Negative historical adjustments/credits present; negative bounds permitted.")
    if not notes:
        notes.append(
            f"Selected {selected_model} via rolling-origin WAPE comparison; assumes historical "
            "patterns persist without unmodeled architectural migrations."
        )

    return ForecastEngineResult(
        status="completed",
        model_name=selected_model,
        model_version=model_version,
        training_window_start=series[0][0],
        training_window_end=series[-1][0],
        history_days_used=n_days,
        forecast_horizon_days=horizon_days,
        backtest_mae=selected_bt.mae if selected_bt else None,
        backtest_wape_pct=selected_bt.wape_pct if selected_bt else None,
        backtest_bias=selected_bt.bias if selected_bt else None,
        interval_coverage_pct=selected_bt.interval_coverage_pct if selected_bt else None,
        model_comparison=comparisons,
        limitations=" ".join(notes),
        points=final_points,
        filled_history=series,
    )
