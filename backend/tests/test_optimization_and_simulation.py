import uuid
from datetime import date, timedelta
from decimal import Decimal

from app.modules.intelligence.waste import ResourceBillingProfile
from app.modules.optimization.engine import (
    OptimizationDraft,
    compute_non_overlapping_portfolio,
    evaluate_optimization_opportunities,
)
from app.modules.optimization.ledger import evaluate_counterfactual_savings
from app.modules.optimization.schemas import SimulateScenarioRequest
from app.modules.optimization.simulator import (
    BaselineCostBucket,
    SelectedRecommendationInput,
    run_whatif_simulation,
)


def _profile(
    *,
    provider: str = "aws",
    service_category: str = "Compute",
    service_name: str = "AmazonEC2",
    resource_id: str | None = "i-res-01",
    sku_id: str | None = "BoxUsage:m5.large",
    avg_daily: str = "10.000000",
    days: int = 20,
    tags: dict[str, str] | None = None,
    ext: dict[str, object] | None = None,
    cv: str | None = "0.0200",
    recent_7d: str = "70.000000",
    prior_7d: str = "70.000000",
) -> ResourceBillingProfile:
    avg_d = Decimal(avg_daily)
    return ResourceBillingProfile(
        provider_key=provider,
        sub_account_id="acct-01",
        service_category=service_category,
        service_name=service_name,
        resource_id=resource_id,
        sku_id=sku_id,
        region_id="us-east-1",
        active_days=days,
        first_seen=date(2026, 1, 1),
        last_seen=date(2026, 1, days),
        total_effective_cost=avg_d * Decimal(days),
        recent_7d_cost=Decimal(recent_7d),
        prior_7d_cost=Decimal(prior_7d),
        avg_daily_cost=avg_d,
        daily_std_cv=Decimal(cv) if cv is not None else None,
        total_usage_quantity=Decimal(days * 24),
        tags=tags or {},
        sample_extensions=ext or {},
        amortization_statuses={"OnDemand"},
    )


def test_optimization_requires_telemetry_for_idle_and_prevents_double_counting() -> None:
    """Billing-only compute never generates idle claims; overlapping recs cap at 100% baseline."""
    profiles = [
        # Billing-only prod compute -> must NOT emit IDLE_COMPUTE or COMPUTE_RIGHTSIZING
        _profile(resource_id="i-prod-billing-only", tags={"env": "prod"}, ext={}),
        # Dev compute with CPU < 5% triggers both IDLE_COMPUTE_TELEMETRY & NONPROD_24X7
        _profile(
            resource_id="i-dev-overlap",
            avg_daily="10.000000",  # 300/30d run rate
            tags={"env": "dev"},
            ext={"telemetry_cpu_p95_pct": 2.4},
        ),
        # Moderate underutilization -> rightsizing (30%)
        _profile(
            resource_id="i-staging-rightsize",
            avg_daily="8.000000",
            tags={"env": "prod"},
            ext={"cpu_p95_pct": 16.5},
        ),
        # Legacy gp2 storage + older gen compute
        _profile(
            service_category="Storage",
            service_name="AmazonEBS",
            resource_id="vol-gp2-01",
            sku_id="EBS:VolumeUsage.gp2",
            avg_daily="1.000000",
            ext={"iops_p95": 400},
        ),
        _profile(
            resource_id="i-legacy-m4",
            sku_id="BoxUsage:m4.xlarge",
            avg_daily="4.000000",
            tags={"env": "prod"},
        ),
    ]
    floor_series = [(date(2026, 1, 1) + timedelta(days=i), Decimal("30.000000")) for i in range(20)]

    drafts = evaluate_optimization_opportunities(
        resource_profiles=profiles,
        daily_ondemand_compute_series=floor_series,
        compute_service_keys_by_account_region={("acct-01", "us-east-1")},
        window_start=date(2026, 1, 1),
        window_end=date(2026, 1, 20),
        currency="USD",
    )

    by_res_types = {(d.resource_id, d.recommendation_type): d for d in drafts}
    assert ("i-prod-billing-only", "IDLE_COMPUTE_TELEMETRY") not in by_res_types
    assert ("i-prod-billing-only", "COMPUTE_RIGHTSIZING_TELEMETRY") not in by_res_types
    assert ("i-staging-rightsize", "COMPUTE_RIGHTSIZING_TELEMETRY") in by_res_types
    assert ("vol-gp2-01", "STORAGE_TIER_UPGRADE") in by_res_types
    assert ("i-legacy-m4", "SERVICE_ALTERNATIVE_LEGACY_GEN") in by_res_types

    # Simulate persisted ORM objects for overlap allocator test
    class _RecObj:
        def __init__(self, d: OptimizationDraft) -> None:
            self.id = uuid.uuid4()
            self.status = "open"
            self.estimated_monthly_savings = d.estimated_monthly_savings
            self.overlap_group_key = d.overlap_group_key
            self.confidence_score = d.confidence_score
            self.impact_calculable = d.impact_calculable
            self.evidence_payload = d.evidence_payload

    rec_objs = [_RecObj(d) for d in drafts]
    adj_map, raw_total, net_total, deduction = compute_non_overlapping_portfolio(rec_objs)

    # i-dev-overlap has 300/mo baseline; 50% (150) + 64% (192) = 342 raw > 300 baseline!
    overlap_items = [
        adj_map[r.id]
        for r in rec_objs
        if r.overlap_group_key == "resource:aws:acct-01:i-dev-overlap"
    ]
    assert sum(overlap_items, Decimal("0")) <= Decimal("300.000000")
    assert deduction > Decimal("0")
    assert net_total < raw_total


def test_simulation_reproducibility_baseline_immutability_and_billed_vs_effective() -> None:
    """Verify immutable baseline, All-Upfront Billed vs Effective divergence, and hash stability."""
    buckets = [
        BaselineCostBucket(
            provider_key="aws",
            service_category="Compute",
            service_name="AmazonEC2",
            charge_category="Usage",
            is_nonprod=True,
            billed_cost=Decimal("600.000000"),
            effective_cost=Decimal("600.000000"),
        ),
        BaselineCostBucket(
            provider_key="aws",
            service_category="Storage",
            service_name="AmazonEBS",
            charge_category="Usage",
            is_nonprod=False,
            billed_cost=Decimal("300.000000"),
            effective_cost=Decimal("300.000000"),
        ),
    ]
    # Overlapping selected recs capped against EC2 $600/mo bucket
    rec_id_1 = uuid.uuid4()
    rec_id_2 = uuid.uuid4()
    selected = [
        SelectedRecommendationInput(
            rec_id=str(rec_id_1),
            provider_key="aws",
            service_name="AmazonEC2",
            service_category="Compute",
            optimization_category="idle_resource",
            overlap_group_key="resource:aws:acct-01:i-1",
            estimated_monthly_savings=Decimal("400.000000"),
            confidence_score=Decimal("0.9200"),
            projected_30d_spend=Decimal("600.000000"),
        ),
        SelectedRecommendationInput(
            rec_id=str(rec_id_2),
            provider_key="aws",
            service_name="AmazonEC2",
            service_category="Compute",
            optimization_category="nonprod_scheduling",
            overlap_group_key="resource:aws:acct-01:i-1",
            estimated_monthly_savings=Decimal("350.000000"),
            confidence_score=Decimal("0.7400"),
            projected_30d_spend=Decimal("600.000000"),
        ),
    ]

    req_no_upfront = SimulateScenarioRequest(
        base_period_days=30,
        selected_rec_ids=[rec_id_1, rec_id_2],
        commitment_coverage_pct=Decimal("50"),
        commitment_term="1yr_no_upfront",
        storage_tier_shift_pct=Decimal("50"),
    )
    res1 = run_whatif_simulation(
        buckets=buckets,
        selected_recs=selected,
        request=req_no_upfront,
        base_period_start=date(2026, 1, 1),
        base_period_end=date(2026, 1, 30),
        observed_days=30,
        currency="USD",
    )
    res2 = run_whatif_simulation(
        buckets=buckets,
        selected_recs=selected,
        request=req_no_upfront,
        base_period_start=date(2026, 1, 1),
        base_period_end=date(2026, 1, 30),
        observed_days=30,
        currency="USD",
    )
    assert res1.reproducibility_hash == res2.reproducibility_hash
    assert res1.baseline_monthly_effective == Decimal("900.000000")
    assert res1.projected_monthly_effective == res2.projected_monthly_effective
    assert res1.overlap_deduction_applied >= Decimal("150.000000")

    # Test 1yr_all_upfront diverges Month-1 BilledCost upward while lowering EffectiveCost more
    req_all_upfront = SimulateScenarioRequest(
        base_period_days=30,
        commitment_coverage_pct=Decimal("50"),
        commitment_term="1yr_all_upfront",
    )
    res_upfront = run_whatif_simulation(
        buckets=buckets,
        selected_recs=[],
        request=req_all_upfront,
        base_period_start=date(2026, 1, 1),
        base_period_end=date(2026, 1, 30),
        observed_days=30,
        currency="USD",
    )
    assert res_upfront.projected_monthly_effective < res_upfront.baseline_monthly_effective
    assert res_upfront.projected_monthly_billed > res_upfront.baseline_monthly_billed


def test_counterfactual_verification_safeguards() -> None:
    """Verify measuring (<7d), verified (>=80%), reverted, and volume-confounded safeguards."""
    action_date = date(2026, 1, 31)
    baseline_daily = Decimal("20.000000")
    baseline_qty = Decimal("24.0000")
    expected_monthly = Decimal("300.000000")  # $10/day expected drop

    # 1. Insufficient post data (<7d) -> strictly 'measuring', never premature verified
    short_rows = [(date(2026, 2, i), Decimal("10.000000"), Decimal("24")) for i in range(1, 5)]
    r_short = evaluate_counterfactual_savings(
        baseline_daily_effective=baseline_daily,
        baseline_daily_quantity=baseline_qty,
        expected_monthly_savings=expected_monthly,
        action_date=action_date,
        post_daily_rows=short_rows,
        has_resource_id=True,
    )
    assert r_short.verification_status == "measuring"
    assert "insufficient_post_data" in r_short.confounding_flags

    # 2. Sustained optimization (>=7d realizing ~100% expected savings) -> verified
    good_rows = [(date(2026, 2, i), Decimal("10.000000"), Decimal("24")) for i in range(1, 15)]
    r_good = evaluate_counterfactual_savings(
        baseline_daily_effective=baseline_daily,
        baseline_daily_quantity=baseline_qty,
        expected_monthly_savings=expected_monthly,
        action_date=action_date,
        post_daily_rows=good_rows,
        has_resource_id=True,
    )
    assert r_good.verification_status == "verified"
    assert r_good.record_stage == "verified"
    assert r_good.realized_savings_to_date == Decimal("140.000000")
    assert r_good.realization_rate_pct == Decimal("100.00")

    # 3. Reverted to baseline after 4 days of savings
    reverted_rows = [
        (date(2026, 2, i), Decimal("10.000000") if i <= 4 else Decimal("20.000000"), Decimal("24"))
        for i in range(1, 11)
    ]
    r_rev = evaluate_counterfactual_savings(
        baseline_daily_effective=baseline_daily,
        baseline_daily_quantity=baseline_qty,
        expected_monthly_savings=expected_monthly,
        action_date=action_date,
        post_daily_rows=reverted_rows,
        has_resource_id=True,
    )
    assert r_rev.verification_status == "reverted"
    assert "reverted_to_baseline" in r_rev.confounding_flags

    # 4. Volume growth >20% masking optimization savings -> inconclusive + flag
    volume_spike_rows = [
        (date(2026, 2, i), Decimal("21.000000"), Decimal("48")) for i in range(1, 11)
    ]
    r_vol = evaluate_counterfactual_savings(
        baseline_daily_effective=baseline_daily,
        baseline_daily_quantity=baseline_qty,
        expected_monthly_savings=expected_monthly,
        action_date=action_date,
        post_daily_rows=volume_spike_rows,
        has_resource_id=True,
    )
    assert r_vol.verification_status == "inconclusive"
    assert "volume_increased_gt_20pct" in r_vol.confounding_flags
    assert r_vol.realized_savings_to_date == Decimal("0.000000")
