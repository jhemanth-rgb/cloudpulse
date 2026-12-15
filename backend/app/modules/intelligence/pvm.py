from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.modules.intelligence.schemas import (
    CostExplainResponse,
    CostMetric,
    PvmDriverItem,
    PvmWaterfallComponents,
    ServiceMixShiftItem,
)

DECIMAL_6 = Decimal("0.000001")
DECIMAL_4 = Decimal("0.0001")
DECIMAL_2 = Decimal("0.01")
ZERO = Decimal("0.000000")

NON_QUANTITY_CATEGORIES = {"Credit", "Tax", "Adjustment"}

DriverCategory = Literal[
    "new_resources",
    "volume_change",
    "rate_discount_change",
    "removed_resources",
    "fees_credits",
]


@dataclass(frozen=True)
class AggregatedCostKeyRow:
    provider_key: str
    sub_account_id: str | None
    service_name: str
    sku_id: str | None
    resource_id: str | None
    charge_category: str
    billing_currency: str
    normalized_currency: str
    total_cost: Decimal
    total_quantity: Decimal


def _q6(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_6, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_4, rounding=ROUND_HALF_UP)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(DECIMAL_2, rounding=ROUND_HALF_UP)


def compute_pvm_analysis(
    *,
    baseline_rows: list[AggregatedCostKeyRow],
    comparison_rows: list[AggregatedCostKeyRow],
    baseline_start: date,
    baseline_end: date,
    comparison_start: date,
    comparison_end: date,
    cost_metric: CostMetric = "effective",
    reporting_currency: str = "USD",
    top_n: int = 10,
) -> CostExplainResponse:
    """Compute exact deterministic Price-Volume-Mix (PVM) cost movement decomposition.

    Mathematical identity guaranteed per key and across the portfolio:
        new_resources + volume + rate_discount + removed_resources + fees_credits
        == comparison_total - baseline_total
    """
    raw_currencies = sorted(
        {r.billing_currency.strip().upper() for r in baseline_rows + comparison_rows}
    )
    norm_currencies = {
        r.normalized_currency.strip().upper() for r in baseline_rows + comparison_rows
    }
    currency_consistency_ok = len(norm_currencies) <= 1

    if not baseline_rows and not comparison_rows:
        return CostExplainResponse(
            currency=reporting_currency,
            cost_metric=cost_metric,
            baseline_start=baseline_start,
            baseline_end=baseline_end,
            comparison_start=comparison_start,
            comparison_end=comparison_end,
            has_sufficient_data=False,
            currency_consistency_ok=True,
            raw_billing_currencies=[],
            summary_explanation=(
                "No billing records were found in either the baseline or comparison date window."
            ),
            components=PvmWaterfallComponents(
                baseline_total=ZERO,
                comparison_total=ZERO,
                total_delta=ZERO,
                new_resources_delta=ZERO,
                volume_delta=ZERO,
                rate_discount_delta=ZERO,
                removed_resources_delta=ZERO,
                fees_credits_delta=ZERO,
                reconciliation_diff=ZERO,
            ),
            top_drivers=[],
            service_mix_shifts=[],
        )

    KeyType = tuple[str, str | None, str, str | None, str]
    b_map: dict[KeyType, tuple[Decimal, Decimal, str]] = {}
    c_map: dict[KeyType, tuple[Decimal, Decimal, str]] = {}

    for row in baseline_rows:
        key: KeyType = (
            row.provider_key,
            row.sub_account_id,
            row.service_name,
            row.sku_id,
            row.resource_id or "__account_level__",
        )
        prev_c, prev_q, prev_cat = b_map.get(key, (ZERO, Decimal("0"), row.charge_category))
        b_map[key] = (_q6(prev_c + row.total_cost), prev_q + row.total_quantity, prev_cat)

    for row in comparison_rows:
        key = (
            row.provider_key,
            row.sub_account_id,
            row.service_name,
            row.sku_id,
            row.resource_id or "__account_level__",
        )
        prev_c, prev_q, prev_cat = c_map.get(key, (ZERO, Decimal("0"), row.charge_category))
        c_map[key] = (_q6(prev_c + row.total_cost), prev_q + row.total_quantity, prev_cat)

    all_keys = sorted(set(b_map.keys()) | set(c_map.keys()))

    baseline_total = ZERO
    comparison_total = ZERO
    new_resources_delta = ZERO
    volume_delta = ZERO
    rate_discount_delta = ZERO
    removed_resources_delta = ZERO
    fees_credits_delta = ZERO

    drivers: list[PvmDriverItem] = []

    for key in all_keys:
        prov, sub_acct, svc, sku, res_raw = key
        res_id = None if res_raw == "__account_level__" else res_raw

        cost_b, qty_b, cat_b = b_map.get(key, (ZERO, Decimal("0"), "Usage"))
        cost_c, qty_c, cat_c = c_map.get(key, (ZERO, Decimal("0"), "Usage"))

        baseline_total = _q6(baseline_total + cost_b)
        comparison_total = _q6(comparison_total + cost_c)
        delta_total = _q6(cost_c - cost_b)

        price_b = _q6(cost_b / qty_b) if qty_b > 0 else None
        price_c = _q6(cost_c / qty_c) if qty_c > 0 else None
        delta_pct = _q2((delta_total / cost_b) * Decimal("100")) if cost_b != ZERO else None

        # Case 1: Non-quantity fees, credits, taxes, or negative cost adjustments
        is_non_qty_or_adj = (
            cat_b in NON_QUANTITY_CATEGORIES
            or cat_c in NON_QUANTITY_CATEGORIES
            or cost_b < ZERO
            or cost_c < ZERO
        )

        driver_cat: DriverCategory
        explanation: str

        if is_non_qty_or_adj:
            fees_credits_delta = _q6(fees_credits_delta + delta_total)
            driver_cat = "fees_credits"
            explanation = (
                f"Credits, taxes, or billing adjustment change on {svc} "
                f"({cost_b} -> {cost_c} {reporting_currency}, delta {delta_total:+})."
            )
        elif cost_b == ZERO and cost_c != ZERO:
            new_resources_delta = _q6(new_resources_delta + cost_c)
            driver_cat = "new_resources"
            explanation = (
                f"New spend introduced on {svc}"
                f"{f' ({res_id})' if res_id else ''}: +{cost_c} {reporting_currency}."
            )
        elif cost_b != ZERO and cost_c == ZERO:
            removed_resources_delta = _q6(removed_resources_delta - cost_b)
            driver_cat = "removed_resources"
            explanation = (
                f"Spend eliminated on {svc}"
                f"{f' ({res_id})' if res_id else ''}: -{cost_b} {reporting_currency}."
            )
        elif qty_b > 0 and qty_c > 0:
            # Continuing positive quantity: PVM exact algebraic identity
            # delta = (Qc - Qb)*Pb + (Pc - Pb)*Qc
            raw_price_b = cost_b / qty_b
            item_vol = _q6((qty_c - qty_b) * raw_price_b)
            item_rate = _q6(delta_total - item_vol)

            volume_delta = _q6(volume_delta + item_vol)
            rate_discount_delta = _q6(rate_discount_delta + item_rate)

            if abs(item_vol) >= abs(item_rate):
                driver_cat = "volume_change"
                explanation = (
                    f"Usage volume drove movement on {svc}: quantity {qty_b.normalize()} -> "
                    f"{qty_c.normalize()} (volume impact {item_vol:+}, rate impact {item_rate:+})."
                )
            else:
                driver_cat = "rate_discount_change"
                explanation = (
                    f"Effective unit rate shifted on {svc}: unit price {price_b} -> "
                    f"{price_c} (rate impact {item_rate:+}, volume impact {item_vol:+})."
                )
        else:
            fees_credits_delta = _q6(fees_credits_delta + delta_total)
            driver_cat = "fees_credits"
            explanation = (
                f"Flat/unmetered charge shift on {svc}: {cost_b} -> {cost_c} "
                f"(delta {delta_total:+})."
            )

        if delta_total != ZERO:
            drivers.append(
                PvmDriverItem(
                    provider_key=prov,
                    sub_account_id=sub_acct,
                    service_name=svc,
                    sku_id=sku,
                    resource_id=res_id,
                    driver_category=driver_cat,
                    baseline_cost=cost_b,
                    comparison_cost=cost_c,
                    baseline_quantity=qty_b.quantize(DECIMAL_4, rounding=ROUND_HALF_UP),
                    comparison_quantity=qty_c.quantize(DECIMAL_4, rounding=ROUND_HALF_UP),
                    baseline_unit_price=price_b,
                    comparison_unit_price=price_c,
                    delta_amount=delta_total,
                    delta_pct=delta_pct,
                    explanation=explanation,
                )
            )

    total_delta = _q6(comparison_total - baseline_total)
    component_sum = _q6(
        new_resources_delta
        + volume_delta
        + rate_discount_delta
        + removed_resources_delta
        + fees_credits_delta
    )
    reconciliation_diff = _q6(abs(total_delta - component_sum))

    drivers.sort(key=lambda d: abs(d.delta_amount), reverse=True)
    top_drivers = drivers[:top_n]

    # Service-level Mix Shift decomposition
    svc_b: dict[tuple[str, str], Decimal] = {}
    svc_c: dict[tuple[str, str], Decimal] = {}
    for row in baseline_rows:
        sk = (row.provider_key, row.service_name)
        svc_b[sk] = _q6(svc_b.get(sk, ZERO) + row.total_cost)
    for row in comparison_rows:
        sk = (row.provider_key, row.service_name)
        svc_c[sk] = _q6(svc_c.get(sk, ZERO) + row.total_cost)

    mix_shifts: list[ServiceMixShiftItem] = []
    for sk in sorted(set(svc_b.keys()) | set(svc_c.keys())):
        cb = svc_b.get(sk, ZERO)
        cc = svc_c.get(sk, ZERO)
        share_b = _q2((cb / baseline_total) * Decimal("100")) if baseline_total > ZERO else ZERO
        share_c = _q2((cc / comparison_total) * Decimal("100")) if comparison_total > ZERO else ZERO
        mix_shifts.append(
            ServiceMixShiftItem(
                provider_key=sk[0],
                service_name=sk[1],
                baseline_cost=cb,
                comparison_cost=cc,
                baseline_share_pct=share_b,
                comparison_share_pct=share_c,
                share_shift_pct=_q2(share_c - share_b),
                cost_delta=_q6(cc - cb),
            )
        )
    mix_shifts.sort(key=lambda s: abs(s.cost_delta), reverse=True)

    summary_explanation = _build_summary_explanation(
        baseline_total=baseline_total,
        comparison_total=comparison_total,
        total_delta=total_delta,
        volume_delta=volume_delta,
        rate_discount_delta=rate_discount_delta,
        new_resources_delta=new_resources_delta,
        removed_resources_delta=removed_resources_delta,
        fees_credits_delta=fees_credits_delta,
        currency=reporting_currency,
    )

    return CostExplainResponse(
        currency=reporting_currency,
        cost_metric=cost_metric,
        baseline_start=baseline_start,
        baseline_end=baseline_end,
        comparison_start=comparison_start,
        comparison_end=comparison_end,
        has_sufficient_data=bool(baseline_rows or comparison_rows),
        currency_consistency_ok=currency_consistency_ok,
        raw_billing_currencies=raw_currencies,
        summary_explanation=summary_explanation,
        components=PvmWaterfallComponents(
            baseline_total=baseline_total,
            comparison_total=comparison_total,
            total_delta=total_delta,
            new_resources_delta=new_resources_delta,
            volume_delta=volume_delta,
            rate_discount_delta=rate_discount_delta,
            removed_resources_delta=removed_resources_delta,
            fees_credits_delta=fees_credits_delta,
            reconciliation_diff=reconciliation_diff,
        ),
        top_drivers=top_drivers,
        service_mix_shifts=mix_shifts[:top_n],
    )


def _build_summary_explanation(
    *,
    baseline_total: Decimal,
    comparison_total: Decimal,
    total_delta: Decimal,
    volume_delta: Decimal,
    rate_discount_delta: Decimal,
    new_resources_delta: Decimal,
    removed_resources_delta: Decimal,
    fees_credits_delta: Decimal,
    currency: str,
) -> str:
    if baseline_total == ZERO and comparison_total > ZERO:
        return (
            f"Total spend started at {comparison_total:,.2f} {currency} from a zero baseline "
            f"(driven by newly introduced services/resources)."
        )
    direction = "increased" if total_delta >= ZERO else "decreased"
    pct_str = ""
    if baseline_total > ZERO:
        pct = (abs(total_delta) / baseline_total) * Decimal("100")
        pct_str = f" ({pct:.1f}%)"

    buckets = [
        ("new resources", new_resources_delta),
        ("usage volume", volume_delta),
        ("unit price/rate shifts", rate_discount_delta),
        ("removed resources", removed_resources_delta),
        ("credits/fees/adjustments", fees_credits_delta),
    ]
    top_bucket = max(buckets, key=lambda b: abs(b[1]))
    return (
        f"Spend {direction} by {total_delta:+,.2f} {currency}{pct_str} "
        f"({baseline_total:,.2f} -> {comparison_total:,.2f}). "
        f"Primary driver: {top_bucket[0]} ({top_bucket[1]:+,.2f} {currency})."
    )
