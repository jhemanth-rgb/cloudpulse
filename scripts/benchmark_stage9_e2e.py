#!/usr/bin/env python3
"""Reproducible Stage 9 API latency and concurrency benchmark against live Docker backend."""

from __future__ import annotations

import asyncio
import json
import statistics
import time

import httpx


async def _run_benchmark(base_url: str, concurrency: int = 20) -> dict[str, object]:
    async with httpx.AsyncClient(base_url=base_url, timeout=30.0) as client:
        sess_res = await client.post(
            "/api/v1/demo/session",
            json={"workspace_key": "enterprise-multicloud"},
        )
        sess_res.raise_for_status()
        sess = sess_res.json()
        headers = {
            "Authorization": f"Bearer {sess['access_token']}",
            "X-Organization-Id": sess["active_organization_id"],
        }

        single_endpoints = [
            ("GET", "/api/v1/analytics/summary", None),
            ("GET", "/api/v1/analytics/explain", None),
            ("GET", "/api/v1/analytics/breakdown?dimension=service_name", None),
            ("GET", "/api/v1/waste/recommendations", None),
            ("GET", "/api/v1/forecasting", None),
            ("GET", "/api/v1/budgets", None),
            ("GET", "/api/v1/optimization/recommendations", None),
            ("GET", "/api/v1/savings-ledger", None),
            (
                "POST",
                "/api/v1/optimization/simulate",
                {
                    "base_period_days": 30,
                    "cost_metric": "effective",
                    "rightsizing_adoption_pct": 40,
                    "rightsizing_discount_pct": 25,
                    "nonprod_schedule_reduction_pct": 50,
                    "storage_tier_shift_pct": 50,
                    "commitment_coverage_pct": 40,
                    "commitment_term": "1yr_no_upfront",
                    "workload_growth_pct": 5,
                },
            ),
        ]

        single_results: dict[str, float] = {}
        for method, path, body in single_endpoints:
            t0 = time.perf_counter()
            if method == "GET":
                r = await client.get(path, headers=headers)
            else:
                r = await client.post(path, headers=headers, json=body)
            r.raise_for_status()
            single_results[f"{method} {path}"] = round((time.perf_counter() - t0) * 1000.0, 2)

        async def _hit(idx: int) -> tuple[int, float]:
            t0 = time.perf_counter()
            res = await client.get("/api/v1/analytics/summary", headers=headers)
            return res.status_code, (time.perf_counter() - t0) * 1000.0

        t_conc0 = time.perf_counter()
        conc_out = await asyncio.gather(*[_hit(i) for i in range(concurrency)])
        conc_total_ms = round((time.perf_counter() - t_conc0) * 1000.0, 2)
        latencies = [ms for _, ms in conc_out]
        statuses = [code for code, _ in conc_out]

        return {
            "base_url": base_url,
            "single_request_latency_ms": single_results,
            "concurrent_summary_requests": {
                "concurrency": concurrency,
                "all_200_ok": all(c == 200 for c in statuses),
                "total_wall_ms": conc_total_ms,
                "p50_ms": round(statistics.median(latencies), 2),
                "p95_ms": round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 2),
                "max_ms": round(max(latencies), 2),
            },
        }


if __name__ == "__main__":
    import sys

    url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
    print(json.dumps(asyncio.run(_run_benchmark(url)), indent=2))
