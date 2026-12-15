import uuid
from decimal import ROUND_HALF_UP, Decimal

from app.modules.ingestion.adapters.base import build_idempotency_hash
from app.modules.ingestion.adapters.registry import detect_schema_adapter
from app.modules.ingestion.pipeline import _resolve_fx_rate
from app.modules.ingestion.validator import UploadValidationError


def test_focus_adapter_decimal_precision_and_provider_extensions() -> None:
    cols = [
        "BilledCost",
        "EffectiveCost",
        "BillingCurrency",
        "BillingPeriodStart",
        "BillingPeriodEnd",
        "ChargePeriodStart",
        "ChargePeriodEnd",
        "ProviderName",
        "BillingAccountId",
        "SubAccountId",
        "ServiceCategory",
        "ServiceName",
        "ChargeCategory",
        "ResourceId",
        "RegionId",
        "Tags",
        "x_CustomDiscountTier",
        "x_CommitmentPool",
    ]
    adapter = detect_schema_adapter(cols)
    assert adapter.schema_name == "focus_1_x"

    row = {
        "BilledCost": "123.456789",
        "EffectiveCost": "98.765432",
        "BillingCurrency": "USD",
        "BillingPeriodStart": "2026-01-01T00:00:00Z",
        "BillingPeriodEnd": "2026-02-01T00:00:00Z",
        "ChargePeriodStart": "2026-01-15T00:00:00Z",
        "ChargePeriodEnd": "2026-01-16T00:00:00Z",
        "ProviderName": "AWS",
        "BillingAccountId": "001234567890",
        "SubAccountId": "009876543210",
        "ServiceCategory": "Compute",
        "ServiceName": "AmazonEC2",
        "ChargeCategory": "Usage",
        "ResourceId": "i-0abc12345",
        "RegionId": "us-east-1",
        "Tags": '{"env":"prod","team":"core"}',
        "x_CustomDiscountTier": "EDP-Tier-3",
        "x_CommitmentPool": "sp-9981",
    }
    draft = adapter.map_row(row, 0)

    # Preserve exact 6-decimal precision & leading zeros in account IDs
    assert draft.billed_cost == Decimal("123.456789")
    assert draft.effective_cost == Decimal("98.765432")
    assert draft.billed_cost != draft.effective_cost
    assert draft.billing_account_id == "001234567890"
    assert draft.sub_account_id == "009876543210"
    assert draft.provider_key == "aws"
    assert draft.tags == {"env": "prod", "team": "core"}
    # Unmapped extension columns must never be silently discarded
    assert draft.provider_extensions["x_CustomDiscountTier"] == "EDP-Tier-3"
    assert draft.provider_extensions["x_CommitmentPool"] == "sp-9981"


def test_aws_cur2_adapter_mapping_and_savings_plan_effective_cost() -> None:
    cols = [
        "identity_line_item_id",
        "bill_billing_period_start_date",
        "bill_billing_period_end_date",
        "line_item_usage_start_date",
        "line_item_usage_end_date",
        "bill_payer_account_id",
        "line_item_usage_account_id",
        "line_item_product_code",
        "product_servicecode",
        "line_item_line_item_type",
        "line_item_resource_id",
        "product_region_code",
        "line_item_currency_code",
        "line_item_unblended_cost",
        "savings_plan_savings_plan_effective_cost",
        "reservation_effective_cost",
        "resource_tags",
        "bill_invoice_id",
    ]
    adapter = detect_schema_adapter(cols)
    assert adapter.schema_name == "aws_cur_2_0"

    draft = adapter.map_row(
        {
            "identity_line_item_id": "li-aws-001",
            "bill_billing_period_start_date": "2026-01-01T00:00:00Z",
            "bill_billing_period_end_date": "2026-02-01T00:00:00Z",
            "line_item_usage_start_date": "2026-01-10T01:00:00Z",
            "line_item_usage_end_date": "2026-01-10T02:00:00Z",
            "bill_payer_account_id": "001122334455",
            "line_item_usage_account_id": "009988776655",
            "line_item_product_code": "AmazonEC2",
            "product_servicecode": "AmazonEC2",
            "line_item_line_item_type": "SavingsPlanCoveredUsage",
            "line_item_resource_id": "i-0123456789abcdef0",
            "product_region_code": "us-west-2",
            "line_item_currency_code": "USD",
            "line_item_unblended_cost": "0.000000",
            "savings_plan_savings_plan_effective_cost": "14.250000",
            "reservation_effective_cost": "",
            "resource_tags": '{"user:team":"platform"}',
            "bill_invoice_id": "INV-2026-01",
        },
        0,
    )
    assert draft.provider_key == "aws"
    assert draft.billed_cost == Decimal("0.000000")
    assert draft.effective_cost == Decimal("14.250000")
    assert draft.amortization_status == "derived"
    assert draft.provider_extensions["bill_invoice_id"] == "INV-2026-01"


def test_azure_cost_export_actual_vs_amortized_separation() -> None:
    cols = [
        "BillingAccountId",
        "SubscriptionId",
        "SubscriptionName",
        "Date",
        "BillingPeriodStartDate",
        "BillingPeriodEndDate",
        "ServiceFamily",
        "MeterCategory",
        "ChargeType",
        "ResourceId",
        "ResourceLocation",
        "BillingCurrencyCode",
        "CostInBillingCurrency",
        "AmortizedCost",
        "PricingModel",
        "ReservationOrderId",
        "Tags",
    ]
    adapter = detect_schema_adapter(cols)
    assert adapter.schema_name == "azure_amortized_csv"

    draft = adapter.map_row(
        {
            "BillingAccountId": "ba-az-1",
            "SubscriptionId": "sub-1111",
            "SubscriptionName": "Prod Sub",
            "Date": "2026-01-12",
            "BillingPeriodStartDate": "2026-01-01",
            "BillingPeriodEndDate": "2026-02-01",
            "ServiceFamily": "Compute",
            "MeterCategory": "Virtual Machines",
            "ChargeType": "Usage",
            "ResourceId": (
                "/subscriptions/sub-1111/resourceGroups/rg/"
                "providers/Microsoft.Compute/virtualMachines/vm1"
            ),
            "ResourceLocation": "eastus",
            "BillingCurrencyCode": "USD",
            "CostInBillingCurrency": "50.00",
            "AmortizedCost": "32.50",
            "PricingModel": "Reservation",
            "ReservationOrderId": "res-order-998",
            "Tags": '{"costcenter":"eng"}',
        },
        2,
    )
    assert draft.provider_key == "azure"
    assert draft.billed_cost == Decimal("50.000000")
    assert draft.effective_cost == Decimal("32.500000")
    assert draft.amortization_status == "derived"
    assert draft.provider_extensions["ReservationOrderId"] == "res-order-998"


def test_gcp_bigquery_export_with_credits_and_fx_normalization() -> None:
    cols = [
        "billing_account_id",
        "project.id",
        "project.name",
        "service.description",
        "sku.id",
        "usage_start_time",
        "usage_end_time",
        "invoice.month",
        "currency",
        "cost",
        "credits_amount",
        "labels",
        "resource.global_name",
    ]
    adapter = detect_schema_adapter(cols)
    assert adapter.schema_name == "gcp_detailed_bq"

    draft = adapter.map_row(
        {
            "billing_account_id": "012345-ABCDEF-678901",
            "project.id": "cp-prod-01",
            "project.name": "CloudPulse Prod",
            "service.description": "BigQuery",
            "sku.id": "SKU-BQ-1",
            "usage_start_time": "2026-01-14T00:00:00Z",
            "usage_end_time": "2026-01-15T00:00:00Z",
            "invoice.month": "202601",
            "currency": "EUR",
            "cost": "100.00",
            "credits_amount": "-15.00",
            "labels": '{"env":"prod"}',
            "resource.global_name": "",
        },
        5,
    )
    assert draft.provider_key == "gcp"
    assert draft.billed_cost == Decimal("100.000000")
    assert draft.effective_cost == Decimal("85.000000")
    assert draft.amortization_status == "derived"
    assert draft.tags == {"env": "prod"}

    fx = _resolve_fx_rate("EUR", "USD", {("EUR", "USD"): Decimal("1.10000000")})
    billed_usd = (draft.billed_cost * fx).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    eff_usd = (draft.effective_cost * fx).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    assert billed_usd == Decimal("110.000000")
    assert eff_usd == Decimal("93.500000")

    h1 = build_idempotency_hash(
        organization_id=uuid.uuid4(),
        provider_key=draft.provider_key,
        billing_period_start=draft.billing_period_start,
        charge_period_start=draft.charge_period_start,
        sub_account_id=draft.sub_account_id,
        sku_id=draft.sku_id,
        resource_id=draft.resource_id,
        source_row_ref=draft.source_row_ref,
    )
    h2 = build_idempotency_hash(
        organization_id=uuid.uuid4(),
        provider_key=draft.provider_key,
        billing_period_start=draft.billing_period_start,
        charge_period_start=draft.charge_period_start,
        sub_account_id=draft.sub_account_id,
        sku_id=draft.sku_id,
        resource_id=draft.resource_id,
        source_row_ref=draft.source_row_ref,
    )
    assert len(h1) == 64
    assert h1 != h2


def test_unrecognized_schema_rejected() -> None:
    try:
        detect_schema_adapter(["foo", "bar", "baz"])
        raise AssertionError("Expected UploadValidationError")
    except UploadValidationError as exc:
        assert exc.code == "UNRECOGNIZED_BILLING_SCHEMA"
