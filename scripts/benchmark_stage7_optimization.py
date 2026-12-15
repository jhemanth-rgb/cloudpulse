"""Reproducible Stage 7 benchmark for optimization evaluation & scenario simulation."""

import json
import resource
import time
import tracemalloc
from datetime import date, datetime, timezone
from decimal import Decimal

from app.modules.intelligence.waste import ResourceBillingProfile
from app.modules.optimization.engine import evaluate_optimization_opportunities
from app.modules.optimization.schemas import SimulateScenarioRequest
from app.modules.optimization.simulator import BaselineCostBucket, run_whatif_simulation


def _generate_profiles(count: int) -> list[ResourceBillingProfile]:
    profiles: list[ResourceBillingProfile] = []
    for i in range(count):
        prov = ("aws", "azure", "gcp")[i % 3]
        svc_cat = "Compute" if i % 4 != 3 else "Storage"
        svc = "AmazonEC2" if svc_cat == "Compute" else "AmazonEBS"
        sku = "EBS:VolumeUsage.gp2" if (svc_cat == "Storage" and i % 8 == 3) else "BoxUsage:m4.large"
        ext = {"telemetry_cpu_p95_pct": float(2 + (i % 30))} if svc_cat == "Compute" and i % 3 == 0 else {}
        tags = {"env": "dev"} if i % 2 == 0 else {"env": "prod"}
        avg_d = Decimal("8.50") + Decimal(i % 25)
        profiles.append(
            ResourceBillingProfile(
                provider_key=prov,
                sub_account_id=f"acct-{i % 10}",
                service_category=svc_cat,
                service_name=svc,
                resource_id=f"res-{i}",
                sku_id=sku,
                region_id="us-east-1",
                active_days=30,
                first_seen=date(2026, 1, 1),
                last_seen=date(2026, 1, 30),
                total_effective_cost=avg_d * Decimal("30"),
                recent_7d_cost=avg_d * Decimal("7"),
                prior_7d_cost=avg_d * Decimal("7"),
                avg_daily_cost=avg_d,
                daily_std_cv=Decimal("0.04"),
                total_usage_quantity=Decimal("720"),
                tags=tags,
                sample_extensions=ext,
                amortization_statuses={"OnDemand"},
            )
        )
    return profiles


def _generate_buckets(count: int) -> list[BaselineCostBucket]:
    buckets: list[BaselineCostBucket] = []
    for i in range(count):
        buckets.append(
            BaselineCostBucket(
                provider_key=("aws", "azure", "gcp")[i % 3],
                service_category="Compute" if i % 2 == 0 else "Storage",
                service_name=f"Service-{i % 25}",
                charge_category="Usage",
                is_nonprod=(i % 2 == 0),
                billed_cost=Decimal("1200.00") + Decimal(i),
                effective_cost=Decimal("1050.00") + Decimal(i),
            )
        )
    return buckets


def main() -> None:
    sizes = [500, 2500, 10000]  # resource profiles (~30d each => 15k, 75k, 300k resource-day points)
    results = []
    floor_series = [(date(2026, 1, 1), Decimal("500.00")) for _ in range(30)]
    sim_req = SimulateScenarioRequest(
        base_period_days=30,
        rightsizing_adoption_pct=Decimal("30"),
        nonprod_schedule_reduction_pct=Decimal("50"),
        storage_tier_shift_pct=Decimal("60"),
        commitment_coverage_pct=Decimal("40"),
        commitment_term="1yr_no_upfront",
    )

    for n_profiles in sizes:
        profiles = _generate_profiles(n_profiles)
        buckets = _generate_buckets(n_profiles // 2)

        tracemalloc.start()
        t0 = time.perf_counter()
        drafts = evaluate_optimization_opportunities(
            resource_profiles=profiles,
            daily_ondemand_compute_series=floor_series,
            compute_service_keys_by_account_region={("acct-0", "us-east-1")},
            window_start=date(2026, 1, 1),
            window_end=date(2026, 1, 30),
            currency="USD",
        )
        eval_ms = round((time.perf_counter() - t0) * 1000, 2)

        t1 = time.perf_counter()
        sim = run_whatif_simulation(
            buckets=buckets,
            selected_recs=[],
            request=sim_req,
            base_period_start=date(2026, 1, 1),
            base_period_end=date(2026, 1, 30),
            observed_days=30,
            currency="USD",
        )
        sim_ms = round((time.perf_counter() - t1) * 1000, 2)

        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)

        results.append(
            {
                "resource_profiles": n_profiles,
                "implied_billing_days_rows": n_profiles * 30,
                "recommendations_generated": len(drafts),
                "eval_duration_ms": eval_ms,
                "sim_buckets": len(buckets),
                "sim_duration_ms": sim_ms,
                "sim_reduction_pct": str(sim.reduction_pct),
                "peak_heap_mb": round(peak_bytes / (1024 * 1024), 2),
                "process_peak_rss_mb": rss_mb,
            }
        )

    print(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
