import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Protocol

DECIMAL_PLACES_6 = Decimal("0.000001")
DECIMAL_PLACES_8 = Decimal("0.00000001")

SERVICE_CATEGORY_MAP = {
    "compute": "Compute",
    "ec2": "Compute",
    "virtual machines": "Compute",
    "compute engine": "Compute",
    "storage": "Storage",
    "s3": "Storage",
    "cloud storage": "Storage",
    "databases": "Databases",
    "database": "Databases",
    "rds": "Databases",
    "networking": "Networking",
    "network": "Networking",
    "vpc": "Networking",
    "ai": "AI and Machine Learning",
    "ai and machine learning": "AI and Machine Learning",
    "vertex ai": "AI and Machine Learning",
    "sagemaker": "AI and Machine Learning",
    "analytics": "Analytics",
    "bigquery": "Analytics",
    "management and governance": "Management and Governance",
    "security": "Security",
}

CHARGE_CATEGORY_MAP = {
    "usage": "Usage",
    "purchase": "Purchase",
    "fee": "Purchase",
    "rifee": "Purchase",
    "tax": "Tax",
    "credit": "Credit",
    "bundleddiscount": "Credit",
    "edpdiscount": "Credit",
    "sppdiscount": "Credit",
    "adjustment": "Adjustment",
    "refund": "Adjustment",
}


def to_decimal_6(value: Any, *, default: Decimal | None = Decimal("0")) -> Decimal | None:
    """Convert raw numeric/string values cleanly to 6-decimal fixed point."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return default
    try:
        dec = Decimal(str(value).strip())
        return dec.quantize(DECIMAL_PLACES_6, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return default


def to_decimal_8(value: Any) -> Decimal | None:
    """Convert raw usage quantities cleanly to 8-decimal fixed point."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    try:
        dec = Decimal(str(value).strip())
        return dec.quantize(DECIMAL_PLACES_8, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return None


def parse_timestamp_utc(value: Any) -> datetime:
    """Parse ISO/common cloud billing timestamps into UTC datetime."""
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)

    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(raw[:19], fmt).replace(tzinfo=UTC)
            except ValueError:
                continue
    raise ValueError(f"Unparseable billing timestamp: {value!r}")


def parse_tags(raw_tags: Any) -> dict[str, str]:
    """Normalize tags/labels JSON strings, lists, or dicts into lowercase-key maps."""
    if raw_tags is None:
        return {}
    parsed: Any = raw_tags
    if isinstance(raw_tags, str):
        text = raw_tags.strip()
        if not text or text in {"{}", "[]", "null", "None"}:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return {"raw": text}

    if isinstance(parsed, dict):
        return {
            str(k).strip().lower(): str(v).strip()
            for k, v in parsed.items()
            if k is not None and v is not None and str(v).strip() != ""
        }

    if isinstance(parsed, list):
        out: dict[str, str] = {}
        for item in parsed:
            if isinstance(item, dict) and "key" in item and "value" in item:
                k = str(item["key"]).strip().lower()
                v = str(item["value"]).strip()
                if k and v:
                    out[k] = v
        return out
    return {}


def normalize_service_category(raw: str | None) -> str:
    if not raw or not raw.strip():
        return "Other"
    key = raw.strip().lower()
    return SERVICE_CATEGORY_MAP.get(key, raw.strip())


def normalize_charge_category(raw: str | None) -> str:
    if not raw or not raw.strip():
        return "Usage"
    key = raw.strip().lower().replace(" ", "")
    return CHARGE_CATEGORY_MAP.get(key, "Usage")


def build_idempotency_hash(
    *,
    organization_id: uuid.UUID,
    provider_key: str,
    billing_period_start: datetime,
    charge_period_start: datetime,
    sub_account_id: str | None,
    sku_id: str | None,
    resource_id: str | None,
    source_row_ref: str,
) -> str:
    payload = "|".join(
        [
            str(organization_id),
            provider_key,
            billing_period_start.isoformat(),
            charge_period_start.isoformat(),
            sub_account_id or "",
            sku_id or "",
            resource_id or "",
            source_row_ref,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def pack_provider_extensions(row: dict[str, Any], consumed_columns: set[str]) -> dict[str, Any]:
    """Preserve all unmapped provider-specific columns without silent data loss."""
    ext: dict[str, Any] = {}
    for col, val in row.items():
        if col in consumed_columns or val is None:
            continue
        if isinstance(val, str) and val.strip() == "":
            continue
        if isinstance(val, (datetime, date, Decimal)):
            ext[col] = str(val)
        elif isinstance(val, (dict, list, bool, int, float, str)):
            ext[col] = val
        else:
            ext[col] = str(val)
    return ext


@dataclass
class CanonicalRecordDraft:
    source_row_ref: str
    billing_period_start: datetime
    billing_period_end: datetime
    charge_period_start: datetime
    charge_period_end: datetime
    provider_key: str
    service_provider_name: str | None
    publisher_name: str | None
    billing_account_id: str
    billing_account_name: str | None
    sub_account_id: str | None
    sub_account_name: str | None
    service_category: str
    service_name: str
    charge_category: str
    charge_description: str | None
    sku_id: str | None
    usage_quantity: Decimal | None
    usage_unit: str | None
    region_id: str | None
    region_name: str | None
    resource_id: str | None
    resource_name: str | None
    resource_type: str | None
    billing_currency: str
    billed_cost: Decimal
    effective_cost: Decimal
    list_cost: Decimal | None
    contracted_cost: Decimal | None
    amortization_status: str
    tags: dict[str, str]
    provider_extensions: dict[str, Any]


@dataclass
class AdapterOutputMetadata:
    provider_key: str
    detected_schema: str
    amortization_status: str
    has_resource_ids: bool
    granularity: str
    parity_warnings: list[str] = field(default_factory=list)
    extension_columns: set[str] = field(default_factory=set)


class BillingSchemaAdapter(Protocol):
    schema_name: str

    def map_row(self, row: dict[str, Any], row_index: int) -> CanonicalRecordDraft: ...

    def describe_metadata(
        self, columns: list[str], records: list[CanonicalRecordDraft]
    ) -> AdapterOutputMetadata: ...
