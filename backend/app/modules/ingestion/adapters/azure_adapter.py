from datetime import timedelta
from decimal import Decimal
from typing import Any

from app.modules.ingestion.adapters.base import (
    AdapterOutputMetadata,
    CanonicalRecordDraft,
    normalize_charge_category,
    normalize_service_category,
    pack_provider_extensions,
    parse_tags,
    parse_timestamp_utc,
    to_decimal_6,
    to_decimal_8,
)

AZURE_CONSUMED_COLS = {
    "BillingAccountId",
    "BillingAccountName",
    "BillingPeriodStartDate",
    "BillingPeriodEndDate",
    "SubscriptionId",
    "SubscriptionGuid",
    "SubscriptionName",
    "Date",
    "UsageDateTime",
    "MeterCategory",
    "MeterSubCategory",
    "MeterId",
    "ConsumedService",
    "ServiceName",
    "ChargeType",
    "PricingModel",
    "ResourceId",
    "ResourceName",
    "ResourceType",
    "ResourceLocation",
    "Quantity",
    "UnitOfMeasure",
    "BillingCurrencyCode",
    "BillingCurrency",
    "CostInBillingCurrency",
    "PreTaxCost",
    "AmortizedCost",
    "Tags",
}


class AzureCostExportAdapter:
    """Normalizes Azure Cost Management ActualCost and AmortizedCost CSV/Parquet exports."""

    def __init__(self, is_amortized: bool = False) -> None:
        self.is_amortized = is_amortized
        self.schema_name = "azure_amortized_csv" if is_amortized else "azure_actual_csv"

    def map_row(self, row: dict[str, Any], row_index: int) -> CanonicalRecordDraft:
        raw_date = row.get("Date") or row.get("UsageDateTime")
        charge_start = parse_timestamp_utc(raw_date)
        charge_end = charge_start + timedelta(days=1)

        bill_start = (
            parse_timestamp_utc(row["BillingPeriodStartDate"])
            if row.get("BillingPeriodStartDate")
            else charge_start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        )
        if row.get("BillingPeriodEndDate"):
            bill_end = parse_timestamp_utc(row["BillingPeriodEndDate"])
        else:
            bill_end = (
                bill_start.replace(year=bill_start.year + 1, month=1, day=1)
                if bill_start.month == 12
                else bill_start.replace(month=bill_start.month + 1, day=1)
            )

        raw_cost = to_decimal_6(
            row.get("CostInBillingCurrency") or row.get("PreTaxCost"), default=Decimal("0")
        ) or Decimal("0")
        amortized_col = to_decimal_6(row.get("AmortizedCost"), default=None)

        if self.is_amortized:
            # In Azure AmortizedCost exports, CostInBillingCurrency reflects amortized cost
            effective = amortized_col if amortized_col is not None else raw_cost
            billed = raw_cost
            amort_status = "derived"
        else:
            billed = raw_cost
            effective = raw_cost
            amort_status = "unamortized_billed_only"

        sub_id = row.get("SubscriptionId") or row.get("SubscriptionGuid")
        service_name = str(
            row.get("MeterCategory")
            or row.get("ServiceName")
            or row.get("ConsumedService")
            or "Azure Service"
        )
        currency = (
            str(row.get("BillingCurrencyCode") or row.get("BillingCurrency") or "USD")
            .strip()
            .upper()[:3]
        )

        return CanonicalRecordDraft(
            source_row_ref=f"row:{row_index}",
            billing_period_start=bill_start,
            billing_period_end=bill_end,
            charge_period_start=charge_start,
            charge_period_end=charge_end,
            provider_key="azure",
            service_provider_name="Microsoft Azure",
            publisher_name="Microsoft",
            billing_account_id=str(row.get("BillingAccountId") or sub_id or "unknown"),
            billing_account_name=(
                str(row["BillingAccountName"]) if row.get("BillingAccountName") else None
            ),
            sub_account_id=str(sub_id) if sub_id else None,
            sub_account_name=str(row["SubscriptionName"]) if row.get("SubscriptionName") else None,
            service_category=normalize_service_category(service_name),
            service_name=service_name,
            charge_category=normalize_charge_category(
                str(row["ChargeType"]) if row.get("ChargeType") else None
            ),
            charge_description=(
                str(row["MeterSubCategory"]) if row.get("MeterSubCategory") else None
            ),
            sku_id=str(row["MeterId"]) if row.get("MeterId") else None,
            usage_quantity=to_decimal_8(row.get("Quantity")),
            usage_unit=str(row["UnitOfMeasure"]) if row.get("UnitOfMeasure") else None,
            region_id=str(row["ResourceLocation"]) if row.get("ResourceLocation") else None,
            region_name=str(row["ResourceLocation"]) if row.get("ResourceLocation") else None,
            resource_id=str(row["ResourceId"]) if row.get("ResourceId") else None,
            resource_name=str(row["ResourceName"]) if row.get("ResourceName") else None,
            resource_type=str(row["ResourceType"]) if row.get("ResourceType") else None,
            billing_currency=currency,
            billed_cost=billed,
            effective_cost=effective,
            list_cost=None,
            contracted_cost=None,
            amortization_status=amort_status,
            tags=parse_tags(row.get("Tags")),
            provider_extensions=pack_provider_extensions(row, AZURE_CONSUMED_COLS),
        )

    def describe_metadata(
        self, columns: list[str], records: list[CanonicalRecordDraft]
    ) -> AdapterOutputMetadata:
        has_resources = any(r.resource_id is not None for r in records)
        warnings: list[str] = []
        if not self.is_amortized:
            warnings.append(
                "Azure ActualCost export lacks commitment amortization; "
                "EffectiveCost equals BilledCost."
            )
        ext_cols = {c for c in columns if c not in AZURE_CONSUMED_COLS}
        return AdapterOutputMetadata(
            provider_key="azure",
            detected_schema=self.schema_name,
            amortization_status="derived" if self.is_amortized else "unamortized_billed_only",
            has_resource_ids=has_resources,
            granularity="daily",
            parity_warnings=warnings,
            extension_columns=ext_cols,
        )
