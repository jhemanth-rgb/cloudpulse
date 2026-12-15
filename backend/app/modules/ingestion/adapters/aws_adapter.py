import json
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

AWS_CUR2_CONSUMED_COLS = {
    "bill_payer_account_id",
    "bill_payer_account_name",
    "bill_billing_period_start_date",
    "bill_billing_period_end_date",
    "line_item_usage_account_id",
    "line_item_usage_account_name",
    "line_item_usage_start_date",
    "line_item_usage_end_date",
    "line_item_product_code",
    "line_item_line_item_type",
    "line_item_line_item_description",
    "line_item_resource_id",
    "line_item_usage_amount",
    "line_item_currency_code",
    "line_item_unblended_cost",
    "line_item_net_unblended_cost",
    "savings_plan_savings_plan_effective_cost",
    "reservation_effective_cost",
    "pricing_unit",
    "pricing_public_on_demand_cost",
    "product_sku",
    "product_servicecode",
    "product_region_code",
    "product_product_family",
    "resource_tags",
}


class AwsCur2Adapter:
    """Normalizes AWS Data Exports (CUR 2.0) into canonical FOCUS-aligned records."""

    schema_name = "aws_cur_2_0"

    def map_row(self, row: dict[str, Any], row_index: int) -> CanonicalRecordDraft:
        charge_start = parse_timestamp_utc(row["line_item_usage_start_date"])
        charge_end = (
            parse_timestamp_utc(row["line_item_usage_end_date"])
            if row.get("line_item_usage_end_date")
            else charge_start + timedelta(hours=1)
        )
        bill_start = (
            parse_timestamp_utc(row["bill_billing_period_start_date"])
            if row.get("bill_billing_period_start_date")
            else charge_start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        )
        if row.get("bill_billing_period_end_date"):
            bill_end = parse_timestamp_utc(row["bill_billing_period_end_date"])
        else:
            bill_end = (
                bill_start.replace(year=bill_start.year + 1, month=1, day=1)
                if bill_start.month == 12
                else bill_start.replace(month=bill_start.month + 1, day=1)
            )

        billed = to_decimal_6(row.get("line_item_unblended_cost"), default=Decimal("0")) or Decimal(
            "0"
        )
        sp_eff = to_decimal_6(row.get("savings_plan_savings_plan_effective_cost"), default=None)
        ri_eff = to_decimal_6(row.get("reservation_effective_cost"), default=None)
        net_unblended = to_decimal_6(row.get("line_item_net_unblended_cost"), default=None)

        if sp_eff is not None:
            effective = sp_eff
        elif ri_eff is not None:
            effective = ri_eff
        elif net_unblended is not None:
            effective = net_unblended
        else:
            effective = billed

        # Parse CUR 2.0 `product` map if present for region/family enrichment
        product_map: dict[str, Any] = {}
        raw_product = row.get("product")
        if isinstance(raw_product, dict):
            product_map = raw_product
        elif isinstance(raw_product, str) and raw_product.strip().startswith("{"):
            try:
                product_map = json.loads(raw_product)
            except json.JSONDecodeError:
                product_map = {}

        tags = parse_tags(row.get("resource_tags"))
        consumed = set(AWS_CUR2_CONSUMED_COLS)
        for col, val in row.items():
            if col.startswith("resource_tags_user_") and val not in (None, ""):
                tags[col.removeprefix("resource_tags_user_").lower()] = str(val).strip()
                consumed.add(col)

        service_code = str(
            row.get("line_item_product_code")
            or row.get("product_servicecode")
            or product_map.get("servicecode")
            or "AWS Service"
        )
        product_family = row.get("product_product_family") or product_map.get("product_family")
        region = (
            row.get("product_region_code")
            or product_map.get("region_code")
            or product_map.get("region")
        )

        return CanonicalRecordDraft(
            source_row_ref=f"row:{row_index}",
            billing_period_start=bill_start,
            billing_period_end=bill_end,
            charge_period_start=charge_start,
            charge_period_end=charge_end,
            provider_key="aws",
            service_provider_name="Amazon Web Services",
            publisher_name="AWS",
            billing_account_id=str(row.get("bill_payer_account_id") or "unknown"),
            billing_account_name=(
                str(row["bill_payer_account_name"]) if row.get("bill_payer_account_name") else None
            ),
            sub_account_id=(
                str(row["line_item_usage_account_id"])
                if row.get("line_item_usage_account_id")
                else None
            ),
            sub_account_name=(
                str(row["line_item_usage_account_name"])
                if row.get("line_item_usage_account_name")
                else None
            ),
            service_category=normalize_service_category(
                str(product_family) if product_family else service_code
            ),
            service_name=service_code,
            charge_category=normalize_charge_category(
                str(row["line_item_line_item_type"])
                if row.get("line_item_line_item_type")
                else None
            ),
            charge_description=(
                str(row["line_item_line_item_description"])
                if row.get("line_item_line_item_description")
                else None
            ),
            sku_id=str(row["product_sku"]) if row.get("product_sku") else None,
            usage_quantity=to_decimal_8(row.get("line_item_usage_amount")),
            usage_unit=str(row["pricing_unit"]) if row.get("pricing_unit") else None,
            region_id=str(region) if region else None,
            region_name=str(region) if region else None,
            resource_id=(
                str(row["line_item_resource_id"]) if row.get("line_item_resource_id") else None
            ),
            resource_name=None,
            resource_type=str(product_family) if product_family else None,
            billing_currency=str(row.get("line_item_currency_code") or "USD").strip().upper()[:3],
            billed_cost=billed,
            effective_cost=effective,
            list_cost=to_decimal_6(row.get("pricing_public_on_demand_cost"), default=None),
            contracted_cost=net_unblended,
            amortization_status="derived",
            tags=tags,
            provider_extensions=pack_provider_extensions(row, consumed),
        )

    def describe_metadata(
        self, columns: list[str], records: list[CanonicalRecordDraft]
    ) -> AdapterOutputMetadata:
        has_resources = any(r.resource_id is not None for r in records)
        ext_cols = {
            c
            for c in columns
            if c not in AWS_CUR2_CONSUMED_COLS and not c.startswith("resource_tags_user_")
        }
        return AdapterOutputMetadata(
            provider_key="aws",
            detected_schema="aws_cur_2_0",
            amortization_status="derived",
            has_resource_ids=has_resources,
            granularity="hourly",
            parity_warnings=[],
            extension_columns=ext_cols,
        )
