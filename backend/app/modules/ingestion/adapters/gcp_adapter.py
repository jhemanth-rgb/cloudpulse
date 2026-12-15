import json
from datetime import datetime, timedelta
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

GCP_CONSUMED_COLS = {
    "billing_account_id",
    "usage_start_time",
    "usage_end_time",
    "invoice.month",
    "invoice_month",
    "project.id",
    "project_id",
    "project.name",
    "project_name",
    "service.description",
    "service_description",
    "sku.id",
    "sku_id",
    "sku.description",
    "sku_description",
    "location.region",
    "location_region",
    "resource.global_name",
    "resource.name",
    "resource_global_name",
    "resource_name",
    "usage.amount",
    "usage_amount",
    "usage.unit",
    "usage_unit",
    "cost",
    "credits",
    "credits.amount",
    "credits_amount",
    "currency",
    "labels",
    "cost_type",
}


def _extract_credits_total(raw_credits: Any) -> Decimal:
    """Sum GCP credits (negative amounts reduce effective cost vs gross billed cost)."""
    if raw_credits is None:
        return Decimal("0")
    parsed: Any = raw_credits
    if isinstance(raw_credits, str):
        text = raw_credits.strip()
        if not text or text in {"[]", "null", "None"}:
            return Decimal("0")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return Decimal("0")
    if isinstance(parsed, (int, float, Decimal)):
        return to_decimal_6(parsed, default=Decimal("0")) or Decimal("0")
    if isinstance(parsed, list):
        total = Decimal("0")
        for item in parsed:
            if isinstance(item, dict) and "amount" in item:
                amt = to_decimal_6(item["amount"], default=Decimal("0")) or Decimal("0")
                total += amt
        return total
    return Decimal("0")


class GcpBigQueryAdapter:
    """Normalizes GCP Cloud Billing BigQuery Standard & Detailed exports."""

    def __init__(self, is_detailed: bool = True) -> None:
        self.is_detailed = is_detailed
        self.schema_name = "gcp_detailed_bq" if is_detailed else "gcp_standard_bq"

    def map_row(self, row: dict[str, Any], row_index: int) -> CanonicalRecordDraft:
        charge_start = parse_timestamp_utc(row["usage_start_time"])
        charge_end = (
            parse_timestamp_utc(row["usage_end_time"])
            if row.get("usage_end_time")
            else charge_start + timedelta(hours=1)
        )

        inv_month = row.get("invoice.month") or row.get("invoice_month")
        if inv_month and len(str(inv_month)) == 6 and str(inv_month).isdigit():
            y, m = int(str(inv_month)[:4]), int(str(inv_month)[4:6])
            bill_start = datetime(y, m, 1, tzinfo=charge_start.tzinfo)
        else:
            bill_start = charge_start.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        bill_end = (
            bill_start.replace(year=bill_start.year + 1, month=1, day=1)
            if bill_start.month == 12
            else bill_start.replace(month=bill_start.month + 1, day=1)
        )

        billed = to_decimal_6(row.get("cost"), default=Decimal("0")) or Decimal("0")
        credits_amt = _extract_credits_total(
            row.get("credits") or row.get("credits.amount") or row.get("credits_amount")
        )
        effective = (billed + credits_amt).quantize(Decimal("0.000001"))

        service_name = str(
            row.get("service.description") or row.get("service_description") or "GCP Service"
        )
        project_id = row.get("project.id") or row.get("project_id")
        project_name = row.get("project.name") or row.get("project_name")
        region = row.get("location.region") or row.get("location_region")
        resource_id = (
            row.get("resource.global_name")
            or row.get("resource_global_name")
            or row.get("resource.name")
            or row.get("resource_name")
        )
        sku_id = row.get("sku.id") or row.get("sku_id")
        sku_desc = row.get("sku.description") or row.get("sku_description")

        return CanonicalRecordDraft(
            source_row_ref=f"row:{row_index}",
            billing_period_start=bill_start,
            billing_period_end=bill_end,
            charge_period_start=charge_start,
            charge_period_end=charge_end,
            provider_key="gcp",
            service_provider_name="Google Cloud Platform",
            publisher_name="Google",
            billing_account_id=str(row.get("billing_account_id") or "unknown"),
            billing_account_name=None,
            sub_account_id=str(project_id) if project_id else None,
            sub_account_name=str(project_name) if project_name else None,
            service_category=normalize_service_category(service_name),
            service_name=service_name,
            charge_category=normalize_charge_category(
                str(row["cost_type"]) if row.get("cost_type") else "Usage"
            ),
            charge_description=str(sku_desc) if sku_desc else None,
            sku_id=str(sku_id) if sku_id else None,
            usage_quantity=to_decimal_8(row.get("usage.amount") or row.get("usage_amount")),
            usage_unit=str(row.get("usage.unit") or row.get("usage_unit") or "") or None,
            region_id=str(region) if region else None,
            region_name=str(region) if region else None,
            resource_id=str(resource_id) if resource_id else None,
            resource_name=str(row.get("resource.name") or row.get("resource_name") or "") or None,
            resource_type=None,
            billing_currency=str(row.get("currency") or "USD").strip().upper()[:3],
            billed_cost=billed,
            effective_cost=effective,
            list_cost=None,
            contracted_cost=None,
            amortization_status="derived",
            tags=parse_tags(row.get("labels")),
            provider_extensions=pack_provider_extensions(row, GCP_CONSUMED_COLS),
        )

    def describe_metadata(
        self, columns: list[str], records: list[CanonicalRecordDraft]
    ) -> AdapterOutputMetadata:
        has_resources = any(r.resource_id is not None for r in records)
        warnings: list[str] = []
        if not self.is_detailed and not has_resources:
            warnings.append(
                "GCP Standard usage export lacks resource-level IDs; "
                "enable Detailed usage export for ResourceId granularity."
            )
        ext_cols = {c for c in columns if c not in GCP_CONSUMED_COLS}
        return AdapterOutputMetadata(
            provider_key="gcp",
            detected_schema=self.schema_name,
            amortization_status="derived",
            has_resource_ids=has_resources,
            granularity="hourly",
            parity_warnings=warnings,
            extension_columns=ext_cols,
        )
