from datetime import date, timedelta
from decimal import Decimal

from app.modules.intelligence.anomalies import DailySeriesPoint, detect_cost_anomalies
from app.modules.intelligence.pvm import AggregatedCostKeyRow, compute_pvm_analysis
from app.modules.intelligence.waste import ResourceBillingProfile, evaluate_waste_rules


def test_pvm_exact_reconciliation_volume_rate_new_removed_and_credits() -> None:
    baseline = [
        # Continuing usage: volume doubles (100 -> 200) and unit price rises ($1.00 -> $1.20)
        # Cost_B = 100, Cost_C = 240 => Vol = +100, Rate = +40, Total = +140
        AggregatedCostKeyRow(
            provider_key="aws",
            sub_account_id="acct-1",
            service_name="AmazonEC2",
            sku_id="sku-ec2",
            resource_id="i-1",
            charge_category="Usage",
            billing_currency="USD",
            normalized_currency="USD",
            total_cost=Decimal("100.000000"),
            total_quantity=Decimal("100.0"),
        ),
        # Removed resource (-35)
        AggregatedCostKeyRow(
            provider_key="azure",
            sub_account_id="sub-1",
            service_name="Storage",
            sku_id="sku-old",
            resource_id="vol-old",
            charge_category="Usage",
            billing_currency="USD",
            normalized_currency="USD",
            total_cost=Decimal("35.000000"),
            total_quantity=Decimal("50.0"),
        ),
        # Credit / negative adjustment (-10 -> -25 => delta -15)
        AggregatedCostKeyRow(
            provider_key="gcp",
            sub_account_id="proj-1",
            service_name="BigQuery",
            sku_id="sku-credit",
            resource_id=None,
            charge_category="Credit",
            billing_currency="EUR",
            normalized_currency="USD",
            total_cost=Decimal("-10.000000"),
            total_quantity=Decimal("0.0"),
        ),
    ]
    comparison = [
        AggregatedCostKeyRow(
            provider_key="aws",
            sub_account_id="acct-1",
            service_name="AmazonEC2",
            sku_id="sku-ec2",
            resource_id="i-1",
            charge_category="Usage",
            billing_currency="USD",
            normalized_currency="USD",
            total_cost=Decimal("240.000000"),
            total_quantity=Decimal("200.0"),
        ),
        # New resource (+60)
        AggregatedCostKeyRow(
            provider_key="gcp",
            sub_account_id="proj-1",
            service_name="Cloud Run",
            sku_id="sku-cr",
            resource_id="svc-run-1",
            charge_category="Usage",
            billing_currency="USD",
            normalized_currency="USD",
            total_cost=Decimal("60.000000"),
            total_quantity=Decimal("1000.0"),
        ),
        AggregatedCostKeyRow(
            provider_key="gcp",
            sub_account_id="proj-1",
            service_name="BigQuery",
            sku_id="sku-credit",
            resource_id=None,
            charge_category="Credit",
            billing_currency="EUR",
            normalized_currency="USD",
            total_cost=Decimal("-25.000000"),
            total_quantity=Decimal("0.0"),
        ),
    ]

    res = compute_pvm_analysis(
        baseline_rows=baseline,
        comparison_rows=comparison,
        baseline_start=date(2026, 1, 1),
        baseline_end=date(2026, 1, 7),
        comparison_start=date(2026, 1, 8),
        comparison_end=date(2026, 1, 14),
    )

    c = res.components
    assert c.baseline_total == Decimal("125.000000")
    assert c.comparison_total == Decimal("275.000000")
    assert c.total_delta == Decimal("150.000000")
    assert c.volume_delta == Decimal("100.000000")
    assert c.rate_discount_delta == Decimal("40.000000")
    assert c.new_resources_delta == Decimal("60.000000")
    assert c.removed_resources_delta == Decimal("-35.000000")
    assert c.fees_credits_delta == Decimal("-15.000000")
    assert c.reconciliation_diff == Decimal("0.000000")
    assert res.currency_consistency_ok is True
    assert res.raw_billing_currencies == ["EUR", "USD"]
    assert len(res.service_mix_shifts) >= 3


def test_pvm_zero_baseline_and_currency_inconsistency_guard() -> None:
    comp = [
        AggregatedCostKeyRow(
            provider_key="aws",
            sub_account_id="acct-1",
            service_name="AmazonS3",
            sku_id="s3-std",
            resource_id="b-1",
            charge_category="Usage",
            billing_currency="USD",
            normalized_currency="USD",
            total_cost=Decimal("45.123456"),
            total_quantity=Decimal("100"),
        ),
        AggregatedCostKeyRow(
            provider_key="azure",
            sub_account_id="sub-1",
            service_name="VM",
            sku_id="vm-1",
            resource_id="vm-a",
            charge_category="Usage",
            billing_currency="EUR",
            normalized_currency="EUR",
            total_cost=Decimal("10.000000"),
            total_quantity=Decimal("5"),
        ),
    ]
    res = compute_pvm_analysis(
        baseline_rows=[],
        comparison_rows=comp,
        baseline_start=date(2026, 1, 1),
        baseline_end=date(2026, 1, 7),
        comparison_start=date(2026, 1, 8),
        comparison_end=date(2026, 1, 14),
    )
    assert res.components.baseline_total == Decimal("0.000000")
    assert res.components.new_resources_delta == Decimal("55.123456")
    assert res.components.reconciliation_diff == Decimal("0.000000")
    assert res.currency_consistency_ok is False


def test_anomaly_history_guardrails_and_seasonal_mad_detection() -> None:
    start = date(2026, 1, 1)

    # 1. < 14 days must refuse detection honestly
    short_pts = [
        DailySeriesPoint(usage_date=start + timedelta(days=i), cost=Decimal("100.00"))
        for i in range(10)
    ]
    res_short = detect_cost_anomalies(points=short_pts)
    assert res_short.status == "insufficient_history"
    assert res_short.seasonal_baseline_used is False
    assert res_short.anomalies == []

    # 2. 14..20 days must run non-seasonal MAD only and flag major outlier
    med_pts = [
        DailySeriesPoint(
            usage_date=start + timedelta(days=i),
            cost=Decimal("500.00") if i == 17 else Decimal("100.00") + Decimal(i % 3),
        )
        for i in range(18)
    ]
    res_med = detect_cost_anomalies(points=med_pts)
    assert res_med.status == "completed"
    assert res_med.detection_mode == "non_seasonal_mad"
    assert res_med.seasonal_baseline_used is False
    assert len(res_med.anomalies) == 1
    assert res_med.anomalies[0].detected_date == start + timedelta(days=17)
    assert Decimal("0.5000") <= res_med.anomalies[0].confidence_score <= Decimal("0.9900")

    # 3. >= 21 days with strong weekday pattern (weekends $40, weekdays $120) must NOT trigger
    # false anomalies on normal weekday jumps, while catching true outlier on day 30!
    seasonal_pts: list[DailySeriesPoint] = []
    for i in range(32):
        d = start + timedelta(days=i)
        is_weekend = d.weekday() >= 5
        base = Decimal("40.00") if is_weekend else Decimal("120.00")
        if i == 30:
            base = Decimal("680.00")
        seasonal_pts.append(DailySeriesPoint(usage_date=d, cost=base))

    res_seasonal = detect_cost_anomalies(points=seasonal_pts)
    assert res_seasonal.status == "completed"
    assert res_seasonal.detection_mode == "seasonal_mad"
    assert res_seasonal.seasonal_baseline_used is True
    assert len(res_seasonal.anomalies) == 1
    assert res_seasonal.anomalies[0].detected_date == start + timedelta(days=30)
    assert res_seasonal.anomalies[0].severity in {"high", "critical"}


def test_waste_rules_honest_evidence_and_no_fabricated_telemetry() -> None:
    d_start = date(2026, 1, 1)
    d_end = date(2026, 1, 30)

    profiles = [
        # gp2 billing only -> billing_only, low_billing_only, NO fake CPU/IOPS!
        ResourceBillingProfile(
            provider_key="aws",
            sub_account_id="acct-1",
            service_category="Storage",
            service_name="AmazonEBS",
            resource_id="vol-0gp2old",
            sku_id="EBS:VolumeUsage.gp2",
            region_id="us-east-1",
            active_days=20,
            first_seen=d_start,
            last_seen=d_end,
            total_effective_cost=Decimal("60.00"),
            recent_7d_cost=Decimal("21.00"),
            prior_7d_cost=Decimal("21.00"),
            avg_daily_cost=Decimal("3.00"),
            daily_std_cv=Decimal("0.0100"),
            total_usage_quantity=Decimal("600"),
            tags={},
            sample_extensions={"volume_type": "gp2"},
            amortization_statuses={"native_focus"},
        ),
        # Compute without telemetry must NOT emit IDLE_COMPUTE_TELEMETRY
        ResourceBillingProfile(
            provider_key="aws",
            sub_account_id="acct-1",
            service_category="Compute",
            service_name="AmazonEC2",
            resource_id="i-dev-24x7",
            sku_id="BoxUsage:m5.large",
            region_id="us-east-1",
            active_days=20,
            first_seen=d_start,
            last_seen=d_end,
            total_effective_cost=Decimal("100.00"),
            recent_7d_cost=Decimal("85.00"),
            prior_7d_cost=Decimal("20.00"),
            avg_daily_cost=Decimal("5.00"),
            daily_std_cv=Decimal("0.0500"),
            total_usage_quantity=Decimal("480"),
            tags={"env": "dev"},
            sample_extensions={},
            amortization_statuses={"native_focus"},
        ),
    ]

    floor_series = [(d_start + timedelta(days=i), Decimal("10.00")) for i in range(20)]
    findings = evaluate_waste_rules(
        resource_profiles=profiles,
        daily_ondemand_compute_series=floor_series,
        compute_service_keys_by_account_region={("acct-1", "us-east-1")},
        window_start=d_start,
        window_end=d_end,
        currency="USD",
    )

    types = {f.recommendation_type for f in findings}
    assert "STORAGE_TIER_UPGRADE" in types
    assert "NONPROD_24X7" in types
    assert "UNUSUAL_COST_INCREASE" in types
    assert "COMMITMENT_COVERAGE_GAP" in types
    assert "IDLE_COMPUTE_TELEMETRY" not in types

    for f in findings:
        assert f.evidence_payload.get("telemetry_attached") is False
        assert f.limitations
        assert f.next_investigation
        if f.recommendation_type == "UNUSUAL_COST_INCREASE":
            assert f.impact_calculable is False
            assert f.estimated_monthly_savings == Decimal("0.000000")
