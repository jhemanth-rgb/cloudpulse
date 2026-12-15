#!/usr/bin/env python3
"""Reproducible Stage 6 Forecasting & Budget Benchmark across dataset sizes & horizons.

Run inside backend container:
    docker compose exec -T -e ENVIRONMENT=test backend python - < scripts/benchmark_stage6_forecasting.py
"""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import json
import resource
import sys
import time
import tracemalloc

from app.modules.forecasting.engine import generate_cost_forecast


def _get_peak_rss_mb() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return round(usage / (1024 * 1024), 2)
    return round(usage / 1024, 2)


def _synthetic_daily_series(days: int) -> list[tuple[date, Decimal]]:
    start = date(2026, 1, 1)
    return [
        (
            start + timedelta(days=i),
            Decimal("120.00")
            + Decimal((i % 7) * 8)
            + Decimal((i * 17) % 19)
            + Decimal(i) * Decimal("0.75"),
        )
        for i in range(days)
    ]


async def run_benchmark() -> dict[str, object]:
    matrix = [
        (30, 30),
        (90, 90),
        (180, 180),
        (365, 180),
    ]
    results: list[dict[str, object]] = []

    for hist_days, horizon in matrix:
        series = _synthetic_daily_series(hist_days)
        tracemalloc.start()
        t0 = time.perf_counter()
        fc = generate_cost_forecast(raw_history=series, horizon_days=horizon, granularity="daily")
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        _, peak_heap_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        results.append(
            {
                "history_days": hist_days,
                "horizon_days": horizon,
                "status": fc.status,
                "selected_model": fc.model_name,
                "execution_ms": elapsed_ms,
                "peak_tracemalloc_mb": round(peak_heap_bytes / (1024 * 1024), 2),
                "process_peak_rss_mb": _get_peak_rss_mb(),
                "backtest_wape_pct": (
                    str(fc.backtest_wape_pct) if fc.backtest_wape_pct is not None else None
                ),
                "backtest_mae": str(fc.backtest_mae) if fc.backtest_mae is not None else None,
                "interval_coverage_pct": (
                    str(fc.interval_coverage_pct)
                    if fc.interval_coverage_pct is not None
                    else None
                ),
            }
        )

    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "benchmarks": results,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run_benchmark()), indent=2))
