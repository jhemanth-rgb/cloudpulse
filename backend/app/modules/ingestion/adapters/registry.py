from app.modules.ingestion.adapters.aws_adapter import AwsCur2Adapter
from app.modules.ingestion.adapters.azure_adapter import AzureCostExportAdapter
from app.modules.ingestion.adapters.base import BillingSchemaAdapter
from app.modules.ingestion.adapters.focus_adapter import FocusSchemaAdapter
from app.modules.ingestion.adapters.gcp_adapter import GcpBigQueryAdapter
from app.modules.ingestion.validator import UploadValidationError


def detect_schema_adapter(
    columns: list[str], *, provider_hint: str = "auto"
) -> BillingSchemaAdapter:
    """Detect billing schema from header columns and return the matching adapter."""
    col_set = set(columns)

    # 1. Native FOCUS 1.0 - 1.2 (AWS, Azure, GCP, OCI, CoreWeave, Generic)
    if {"BilledCost", "EffectiveCost", "ChargePeriodStart", "ServiceName"}.issubset(col_set):
        return FocusSchemaAdapter(provider_hint=provider_hint)

    # 2. AWS CUR 2.0
    if {"line_item_unblended_cost", "line_item_usage_start_date"}.issubset(col_set):
        return AwsCur2Adapter()

    # 3. Azure Cost Management Exports (Actual vs Amortized)
    if ({"CostInBillingCurrency", "BillingCurrencyCode"} <= col_set) or (
        {"PreTaxCost", "BillingCurrency"} <= col_set
    ):
        is_amortized = (
            "AmortizedCost" in col_set
            or "BenefitId" in col_set
            or "ReservationId" in col_set
            or "PricingModel" in col_set
        )
        return AzureCostExportAdapter(is_amortized=is_amortized)

    # 4. GCP Cloud Billing BigQuery Export (Detailed vs Standard)
    if {"cost", "usage_start_time", "currency"}.issubset(col_set):
        is_detailed = bool(
            {"resource.global_name", "resource.name", "resource_global_name", "resource_name"}
            & col_set
        )
        return GcpBigQueryAdapter(is_detailed=is_detailed)

    raise UploadValidationError(
        "UNRECOGNIZED_BILLING_SCHEMA",
        "Unable to detect billing export schema. Expected FOCUS 1.x, AWS CUR 2.0, "
        f"Azure Cost Management, or GCP BigQuery columns. Found: {', '.join(columns[:12])}",
    )
