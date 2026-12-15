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

FOCUS_CONSUMED_COLS = {
    "BilledCost",
    "EffectiveCost",
    "ListCost",
    "ContractedCost",
    "BillingCurrency",
    "BillingPeriodStart",
    "BillingPeriodEnd",
    "ChargePeriodStart",
    "ChargePeriodEnd",
    "ProviderName",
    "ServiceProviderName",
    "HostProviderName",
    "PublisherName",
    "BillingAccountId",
    "BillingAccountName",
    "SubAccountId",
    "SubAccountName",
    "ServiceCategory",
    "ServiceName",
    "ChargeCategory",
    "ChargeDescription",
    "SkuId",
    "ConsumedQuantity",
    "PricingQuantity",
    "ConsumedUnit",
    "PricingUnit",
    "RegionId",
    "RegionName",
    "ResourceId",
    "ResourceName",
    "ResourceType",
    "Tags",
}

PROVIDER_SLUG_MAP = {
    "amazon web services": "aws",
    "aws": "aws",
    "microsoft": "azure",
    "microsoft azure": "azure",
    "azure": "azure",
    "google": "gcp",
    "google cloud": "gcp",
    "gcp": "gcp",
    "oracle": "oci",
    "oracle cloud infrastructure": "oci",
    "oci": "oci",
    "coreweave": "coreweave",
    "alibaba cloud": "alibaba",
}


class FocusSchemaAdapter:
    """Normalizes native FOCUS 1.0, 1.1, and 1.2 exports into canonical records."""

    def __init__(self, provider_hint: str = "auto") -> None:
        self.provider_hint = provider_hint
        self.schema_name = "focus_1_x"

    def _infer_provider_key(self, raw_provider: str | None) -> str:
        if raw_provider and raw_provider.strip():
            lowered = raw_provider.strip().lower()
            if lowered in PROVIDER_SLUG_MAP:
                return PROVIDER_SLUG_MAP[lowered]
            return lowered.replace(" ", "_")[:32]
        if self.provider_hint != "auto":
            return self.provider_hint
        return "custom"

    def map_row(self, row: dict[str, Any], row_index: int) -> CanonicalRecordDraft:
        raw_provider = (
            row.get("ServiceProviderName") or row.get("HostProviderName") or row.get("ProviderName")
        )
        provider_key = self._infer_provider_key(str(raw_provider) if raw_provider else None)

        charge_start = parse_timestamp_utc(row["ChargePeriodStart"])
        charge_end = (
            parse_timestamp_utc(row["ChargePeriodEnd"])
            if row.get("ChargePeriodEnd")
            else charge_start + timedelta(days=1)
        )
        bill_start = (
            parse_timestamp_utc(row["BillingPeriodStart"])
            if row.get("BillingPeriodStart")
            else charge_start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        )
        if row.get("BillingPeriodEnd"):
            bill_end = parse_timestamp_utc(row["BillingPeriodEnd"])
        else:
            next_month = (
                bill_start.replace(year=bill_start.year + 1, month=1, day=1)
                if bill_start.month == 12
                else bill_start.replace(month=bill_start.month + 1, day=1)
            )
            bill_end = next_month

        billed = to_decimal_6(row.get("BilledCost"), default=Decimal("0")) or Decimal("0")
        effective = to_decimal_6(row.get("EffectiveCost"), default=billed)
        if effective is None:
            effective = billed

        currency = str(row.get("BillingCurrency") or "USD").strip().upper()[:3]
        usage_qty = to_decimal_8(row.get("ConsumedQuantity") or row.get("PricingQuantity"))
        usage_unit = row.get("ConsumedUnit") or row.get("PricingUnit")

        return CanonicalRecordDraft(
            source_row_ref=f"row:{row_index}",
            billing_period_start=bill_start,
            billing_period_end=bill_end,
            charge_period_start=charge_start,
            charge_period_end=charge_end,
            provider_key=provider_key,
            service_provider_name=str(raw_provider) if raw_provider else provider_key.upper(),
            publisher_name=str(row["PublisherName"]) if row.get("PublisherName") else None,
            billing_account_id=str(row.get("BillingAccountId") or "unknown"),
            billing_account_name=(
                str(row["BillingAccountName"]) if row.get("BillingAccountName") else None
            ),
            sub_account_id=str(row["SubAccountId"]) if row.get("SubAccountId") else None,
            sub_account_name=str(row["SubAccountName"]) if row.get("SubAccountName") else None,
            service_category=normalize_service_category(
                str(row["ServiceCategory"]) if row.get("ServiceCategory") else None
            ),
            service_name=str(row.get("ServiceName") or "Unknown Service"),
            charge_category=normalize_charge_category(
                str(row["ChargeCategory"]) if row.get("ChargeCategory") else None
            ),
            charge_description=(
                str(row["ChargeDescription"]) if row.get("ChargeDescription") else None
            ),
            sku_id=str(row["SkuId"]) if row.get("SkuId") else None,
            usage_quantity=usage_qty,
            usage_unit=str(usage_unit) if usage_unit else None,
            region_id=str(row["RegionId"]) if row.get("RegionId") else None,
            region_name=str(row["RegionName"]) if row.get("RegionName") else None,
            resource_id=str(row["ResourceId"]) if row.get("ResourceId") else None,
            resource_name=str(row["ResourceName"]) if row.get("ResourceName") else None,
            resource_type=str(row["ResourceType"]) if row.get("ResourceType") else None,
            billing_currency=currency,
            billed_cost=billed,
            effective_cost=effective,
            list_cost=to_decimal_6(row.get("ListCost"), default=None),
            contracted_cost=to_decimal_6(row.get("ContractedCost"), default=None),
            amortization_status="native_focus",
            tags=parse_tags(row.get("Tags")),
            provider_extensions=pack_provider_extensions(row, FOCUS_CONSUMED_COLS),
        )

    def describe_metadata(
        self, columns: list[str], records: list[CanonicalRecordDraft]
    ) -> AdapterOutputMetadata:
        distinct_providers = sorted({r.provider_key for r in records})
        if len(distinct_providers) > 1:
            primary_provider = "multi_cloud"
        elif distinct_providers:
            primary_provider = distinct_providers[0]
        else:
            primary_provider = "custom"
        has_resources = any(r.resource_id is not None for r in records)
        ext_cols = {c for c in columns if c not in FOCUS_CONSUMED_COLS}
        return AdapterOutputMetadata(
            provider_key=primary_provider,
            detected_schema="focus_1_x",
            amortization_status="native_focus",
            has_resource_ids=has_resources,
            granularity="daily",
            parity_warnings=[],
            extension_columns=ext_cols,
        )
