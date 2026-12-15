import json
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import pstdev
from typing import Any

from sqlalchemy import Date, String, bindparam, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.intelligence.anomalies import DailySeriesPoint, DetectedAnomalyCandidate
from app.modules.intelligence.models import CostAnomaly, OptimizationRecommendation
from app.modules.intelligence.pvm import AggregatedCostKeyRow
from app.modules.intelligence.schemas import CostMetric
from app.modules.intelligence.waste import ResourceBillingProfile, WasteFindingDraft

_MIN_MAX_USAGE_DATE_SQL = text(
    """
    SELECT MIN(usage_date) AS min_d, MAX(usage_date) AS max_d
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:provider_key IS NULL OR provider_key = :provider_key)
    """
).bindparams(bindparam("provider_key", type_=String))

_PVM_WINDOW_SQL = text(
    """
    SELECT
        provider_key,
        sub_account_id,
        service_name,
        sku_id,
        resource_id,
        charge_category,
        billing_currency,
        normalized_currency,
        COALESCE(
            SUM(
                CASE WHEN :cost_metric = 'billed'
                     THEN billed_cost_normalized
                     ELSE effective_cost_normalized
                END
            ),
            0
        ) AS total_cost,
        COALESCE(SUM(COALESCE(usage_quantity, 0)), 0) AS total_quantity
    FROM canonical_cost_records
    WHERE organization_id = :org_id
      AND is_active_snapshot = true
      AND (charge_period_start AT TIME ZONE 'UTC')::date BETWEEN :start_d AND :end_d
      AND (:provider_key IS NULL OR provider_key = :provider_key)
      AND (:sub_account_id IS NULL OR sub_account_id = :sub_account_id)
      AND (:region_id IS NULL OR region_id = :region_id)
      AND (:cost_center_id IS NULL OR CAST(cost_center_id AS TEXT) = :cost_center_id)
      AND (:billing_currency IS NULL OR billing_currency = :billing_currency)
    GROUP BY
        provider_key,
        sub_account_id,
        service_name,
        sku_id,
        resource_id,
        charge_category,
        billing_currency,
        normalized_currency
    """
).bindparams(
    bindparam("cost_metric", type_=String),
    bindparam("start_d", type_=Date),
    bindparam("end_d", type_=Date),
    bindparam("provider_key", type_=String),
    bindparam("sub_account_id", type_=String),
    bindparam("region_id", type_=String),
    bindparam("cost_center_id", type_=String),
    bindparam("billing_currency", type_=String),
)

_DAILY_SERIES_SQL = text(
    """
    SELECT
        usage_date,
        COALESCE(
            SUM(
                CASE WHEN :cost_metric = 'billed'
                     THEN billed_cost_normalized
                     ELSE effective_cost_normalized
                END
            ),
            0
        ) AS total_cost
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND (:provider_key IS NULL OR provider_key = :provider_key)
      AND (:service_name IS NULL OR service_name = :service_name)
    GROUP BY usage_date
    ORDER BY usage_date ASC
    """
).bindparams(
    bindparam("cost_metric", type_=String),
    bindparam("provider_key", type_=String),
    bindparam("service_name", type_=String),
)

_TOP_DAILY_DRIVERS_SQL = text(
    """
    SELECT
        c.provider_key,
        c.service_name,
        c.resource_id,
        COALESCE(
            SUM(
                CASE WHEN :cost_metric = 'billed'
                     THEN c.billed_cost_normalized
                     ELSE c.effective_cost_normalized
                END
            ),
            0
        ) AS actual_cost
    FROM canonical_cost_records c
    WHERE c.organization_id = :org_id
      AND c.is_active_snapshot = true
      AND (c.charge_period_start AT TIME ZONE 'UTC')::date = :target_date
      AND (:provider_key IS NULL OR c.provider_key = :provider_key)
    GROUP BY c.provider_key, c.service_name, c.resource_id
    ORDER BY actual_cost DESC
    LIMIT 5
    """
).bindparams(
    bindparam("cost_metric", type_=String),
    bindparam("target_date", type_=Date),
    bindparam("provider_key", type_=String),
)

_RESOURCE_DAILY_PROFILE_SQL = text(
    """
    SELECT
        c.provider_key,
        c.sub_account_id,
        c.service_category,
        c.service_name,
        c.resource_id,
        c.sku_id,
        c.region_id,
        (c.charge_period_start AT TIME ZONE 'UTC')::date AS usage_date,
        MAX(c.amortization_status) AS amortization_status,
        SUM(c.effective_cost_normalized) AS daily_effective_cost,
        SUM(COALESCE(c.usage_quantity, 0)) AS daily_usage_qty,
        (ARRAY_AGG(c.tags ORDER BY c.charge_period_start DESC))[1] AS sample_tags,
        (ARRAY_AGG(c.provider_extensions ORDER BY c.charge_period_start DESC))[1] AS sample_ext
    FROM canonical_cost_records c
    WHERE c.organization_id = :org_id
      AND c.is_active_snapshot = true
      AND (c.charge_period_start AT TIME ZONE 'UTC')::date >= :window_start
      AND (:provider_key IS NULL OR c.provider_key = :provider_key)
    GROUP BY
        c.provider_key,
        c.sub_account_id,
        c.service_category,
        c.service_name,
        c.resource_id,
        c.sku_id,
        c.region_id,
        (c.charge_period_start AT TIME ZONE 'UTC')::date
    ORDER BY usage_date ASC
    """
).bindparams(
    bindparam("window_start", type_=Date),
    bindparam("provider_key", type_=String),
)

_ONDEMAND_COMPUTE_FLOOR_SQL = text(
    """
    SELECT
        usage_date,
        COALESCE(SUM(effective_cost_normalized), 0) AS compute_cost
    FROM cost_daily_rollups
    WHERE organization_id = :org_id
      AND service_category = 'Compute'
      AND charge_category = 'Usage'
      AND usage_date >= :window_start
    GROUP BY usage_date
    ORDER BY usage_date ASC
    """
).bindparams(bindparam("window_start", type_=Date))

_RESOURCE_HISTORY_SQL = text(
    """
    SELECT
        (charge_period_start AT TIME ZONE 'UTC')::date AS usage_date,
        COALESCE(SUM(billed_cost_normalized), 0) AS billed_cost,
        COALESCE(SUM(effective_cost_normalized), 0) AS effective_cost,
        COALESCE(SUM(COALESCE(usage_quantity, 0)), 0) AS usage_quantity
    FROM canonical_cost_records
    WHERE organization_id = :org_id
      AND is_active_snapshot = true
      AND (:provider_key = 'multi_cloud' OR provider_key = :provider_key)
      AND (:service_name = 'Compute (On-Demand Floor)' OR service_name = :service_name)
      AND (:resource_id IS NULL OR resource_id = :resource_id)
    GROUP BY (charge_period_start AT TIME ZONE 'UTC')::date
    ORDER BY usage_date DESC
    LIMIT 30
    """
).bindparams(
    bindparam("provider_key", type_=String),
    bindparam("service_name", type_=String),
    bindparam("resource_id", type_=String),
)


async def get_available_date_bounds(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    provider_key: str | None = None,
) -> tuple[date | None, date | None]:
    row = (
        await session.execute(
            _MIN_MAX_USAGE_DATE_SQL,
            {"org_id": organization_id, "provider_key": provider_key or None},
        )
    ).one()
    return row[0], row[1]


async def fetch_pvm_window_rows(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    start_date: date,
    end_date: date,
    cost_metric: CostMetric = "effective",
    provider_key: str | None = None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
) -> list[AggregatedCostKeyRow]:
    res = await session.execute(
        _PVM_WINDOW_SQL,
        {
            "org_id": organization_id,
            "start_d": start_date,
            "end_d": end_date,
            "cost_metric": cost_metric,
            "provider_key": provider_key or None,
            "sub_account_id": sub_account_id or None,
            "region_id": region_id or None,
            "cost_center_id": cost_center_id or None,
            "billing_currency": billing_currency or None,
        },
    )
    return [
        AggregatedCostKeyRow(
            provider_key=str(r["provider_key"]),
            sub_account_id=r["sub_account_id"],
            service_name=str(r["service_name"]),
            sku_id=r["sku_id"],
            resource_id=r["resource_id"],
            charge_category=str(r["charge_category"]),
            billing_currency=str(r["billing_currency"]).strip(),
            normalized_currency=str(r["normalized_currency"]).strip(),
            total_cost=Decimal(r["total_cost"]),
            total_quantity=Decimal(r["total_quantity"]),
        )
        for r in res.mappings().all()
    ]


async def fetch_daily_cost_series(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    cost_metric: CostMetric = "effective",
    provider_key: str | None = None,
    service_name: str | None = None,
) -> list[DailySeriesPoint]:
    res = await session.execute(
        _DAILY_SERIES_SQL,
        {
            "org_id": organization_id,
            "cost_metric": cost_metric,
            "provider_key": provider_key or None,
            "service_name": service_name or None,
        },
    )
    return [
        DailySeriesPoint(usage_date=r["usage_date"], cost=Decimal(r["total_cost"]))
        for r in res.mappings().all()
    ]


async def fetch_top_daily_contributors(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    target_date: date,
    cost_metric: CostMetric = "effective",
    provider_key: str | None = None,
) -> list[dict[str, Any]]:
    res = await session.execute(
        _TOP_DAILY_DRIVERS_SQL,
        {
            "org_id": organization_id,
            "target_date": target_date,
            "cost_metric": cost_metric,
            "provider_key": provider_key or None,
        },
    )
    return [
        {
            "provider_key": str(r["provider_key"]),
            "service_name": str(r["service_name"]),
            "resource_id": r["resource_id"],
            "actual_cost": str(Decimal(r["actual_cost"])),
        }
        for r in res.mappings().all()
    ]


async def upsert_anomalies(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    candidates: list[tuple[DetectedAnomalyCandidate, list[dict[str, Any]]]],
) -> list[CostAnomaly]:
    if not candidates:
        return []

    stored: list[CostAnomaly] = []
    for cand, contributors in candidates:
        stmt = (
            pg_insert(CostAnomaly)
            .values(
                organization_id=organization_id,
                detected_date=cand.detected_date,
                scope_type=cand.scope_type,
                scope_ref=cand.scope_ref,
                provider_key=cand.provider_key,
                service_name=cand.service_name,
                cost_metric=cand.cost_metric,
                currency=cand.currency,
                actual_cost=cand.actual_cost,
                expected_cost=cand.expected_cost,
                expected_upper_bound=cand.expected_upper_bound,
                deviation_amount=cand.deviation_amount,
                deviation_pct=cand.deviation_pct,
                mad_score=cand.mad_score,
                confidence_score=cand.confidence_score,
                severity=cand.severity,
                detection_mode=cand.detection_mode,
                is_observed=True,
                history_days_used=cand.history_days_used,
                explanation=cand.explanation,
                top_contributors=contributors,
                evidence_payload=cand.evidence_payload,
            )
            .on_conflict_do_update(
                constraint="uq_anomalies_org_date_scope_metric",
                set_={
                    "actual_cost": cand.actual_cost,
                    "expected_cost": cand.expected_cost,
                    "expected_upper_bound": cand.expected_upper_bound,
                    "deviation_amount": cand.deviation_amount,
                    "deviation_pct": cand.deviation_pct,
                    "mad_score": cand.mad_score,
                    "confidence_score": cand.confidence_score,
                    "severity": cand.severity,
                    "detection_mode": cand.detection_mode,
                    "history_days_used": cand.history_days_used,
                    "explanation": cand.explanation,
                    "top_contributors": contributors,
                    "evidence_payload": cand.evidence_payload,
                },
            )
            .returning(CostAnomaly)
        )
        obj = (await session.execute(stmt)).scalar_one()
        stored.append(obj)
    return stored


async def list_anomalies(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    status: str | None = None,
    severity: str | None = None,
    provider_key: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CostAnomaly], int]:
    filters = [CostAnomaly.organization_id == organization_id]
    if status:
        filters.append(CostAnomaly.status == status)
    if severity:
        filters.append(CostAnomaly.severity == severity)
    if provider_key:
        filters.append(CostAnomaly.provider_key == provider_key)
    if start_date:
        filters.append(CostAnomaly.detected_date >= start_date)
    if end_date:
        filters.append(CostAnomaly.detected_date <= end_date)

    rows = list(
        (
            await session.execute(
                select(CostAnomaly)
                .where(*filters)
                .order_by(CostAnomaly.detected_date.desc(), CostAnomaly.deviation_amount.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    all_matching = list(
        (await session.execute(select(CostAnomaly.id).where(*filters))).scalars().all()
    )
    return rows, len(all_matching)


async def get_anomaly(
    session: AsyncSession, *, organization_id: uuid.UUID, anomaly_id: uuid.UUID
) -> CostAnomaly | None:
    return (
        await session.execute(
            select(CostAnomaly).where(
                CostAnomaly.organization_id == organization_id, CostAnomaly.id == anomaly_id
            )
        )
    ).scalar_one_or_none()


async def build_waste_inputs(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    max_date: date,
    provider_key: str | None = None,
) -> tuple[list[ResourceBillingProfile], list[tuple[date, Decimal]], set[tuple[str, str]]]:
    window_start = max_date - timedelta(days=29)
    res = await session.execute(
        _RESOURCE_DAILY_PROFILE_SQL,
        {
            "org_id": organization_id,
            "window_start": window_start,
            "provider_key": provider_key or None,
        },
    )

    GroupKey = tuple[str, str | None, str, str, str | None, str | None, str | None]
    grouped: dict[GroupKey, list[dict[str, Any]]] = {}
    compute_acct_regions: set[tuple[str, str]] = set()

    for row in res.mappings().all():
        r_dict = dict(row)
        gk: GroupKey = (
            str(r_dict["provider_key"]),
            r_dict["sub_account_id"],
            str(r_dict["service_category"]),
            str(r_dict["service_name"]),
            r_dict["resource_id"],
            r_dict["sku_id"],
            r_dict["region_id"],
        )
        grouped.setdefault(gk, []).append(r_dict)
        is_compute = str(r_dict["service_category"]) == "Compute"
        if is_compute and Decimal(r_dict["daily_effective_cost"]) > 0:
            compute_acct_regions.add(
                (str(r_dict["sub_account_id"] or ""), str(r_dict["region_id"] or "global"))
            )

    recent_cutoff = max_date - timedelta(days=6)
    prior_cutoff = max_date - timedelta(days=13)

    profiles: list[ResourceBillingProfile] = []
    for gk, day_rows in grouped.items():
        prov, sub_acct, svc_cat, svc_name, res_id, sku_id, reg_id = gk
        day_costs = [Decimal(d["daily_effective_cost"]) for d in day_rows]
        total_eff = sum(day_costs, Decimal("0"))
        recent_7d = sum(
            (
                Decimal(d["daily_effective_cost"])
                for d in day_rows
                if d["usage_date"] >= recent_cutoff
            ),
            Decimal("0"),
        )
        prior_7d = sum(
            (
                Decimal(d["daily_effective_cost"])
                for d in day_rows
                if prior_cutoff <= d["usage_date"] < recent_cutoff
            ),
            Decimal("0"),
        )
        total_qty = sum((Decimal(d["daily_usage_qty"]) for d in day_rows), Decimal("0"))
        active_days = len(day_rows)
        avg_daily = (total_eff / Decimal(active_days)) if active_days > 0 else Decimal("0")

        cv: Decimal | None = None
        if active_days >= 2 and avg_daily > Decimal("0"):
            std_val = Decimal(str(pstdev([float(c) for c in day_costs])))
            cv = (std_val / avg_daily).quantize(Decimal("0.0001"))

        latest = day_rows[-1]
        tags_val = latest.get("sample_tags")
        if isinstance(tags_val, str):
            tags_val = json.loads(tags_val)
        ext_val = latest.get("sample_ext")
        if isinstance(ext_val, str):
            ext_val = json.loads(ext_val)

        profiles.append(
            ResourceBillingProfile(
                provider_key=prov,
                sub_account_id=sub_acct,
                service_category=svc_cat,
                service_name=svc_name,
                resource_id=res_id,
                sku_id=sku_id,
                region_id=reg_id,
                active_days=active_days,
                first_seen=day_rows[0]["usage_date"],
                last_seen=day_rows[-1]["usage_date"],
                total_effective_cost=total_eff.quantize(Decimal("0.000001")),
                recent_7d_cost=recent_7d.quantize(Decimal("0.000001")),
                prior_7d_cost=prior_7d.quantize(Decimal("0.000001")),
                avg_daily_cost=avg_daily.quantize(Decimal("0.000001")),
                daily_std_cv=cv,
                total_usage_quantity=total_qty,
                tags=tags_val if isinstance(tags_val, dict) else {},
                sample_extensions=ext_val if isinstance(ext_val, dict) else {},
                amortization_statuses={str(d["amortization_status"]) for d in day_rows},
            )
        )

    floor_res = await session.execute(
        _ONDEMAND_COMPUTE_FLOOR_SQL,
        {"org_id": organization_id, "window_start": window_start},
    )
    floor_series = [
        (r["usage_date"], Decimal(r["compute_cost"])) for r in floor_res.mappings().all()
    ]
    return profiles, floor_series, compute_acct_regions


async def upsert_recommendations(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    findings: list[WasteFindingDraft],
) -> list[OptimizationRecommendation]:
    if not findings:
        return []

    saved: list[OptimizationRecommendation] = []
    for f in findings:
        stmt = (
            pg_insert(OptimizationRecommendation)
            .values(
                organization_id=organization_id,
                dedupe_key=f.dedupe_key,
                provider_key=f.provider_key,
                sub_account_id=f.sub_account_id,
                resource_id=f.resource_id,
                service_name=f.service_name,
                recommendation_type=f.recommendation_type,
                title=f.title,
                rationale=f.explanation,
                confidence_tier=f.confidence_tier,
                evidence_source=f.evidence_source,
                impact_calculable=f.impact_calculable,
                estimated_monthly_savings=f.estimated_monthly_savings,
                currency=f.currency,
                evidence_payload=f.evidence_payload,
                data_freshness=f.data_freshness,
                limitations=f.limitations,
                next_investigation=f.next_investigation,
            )
            .on_conflict_do_update(
                constraint="uq_recs_org_dedupe",
                set_={
                    "title": f.title,
                    "rationale": f.explanation,
                    "confidence_tier": f.confidence_tier,
                    "evidence_source": f.evidence_source,
                    "impact_calculable": f.impact_calculable,
                    "estimated_monthly_savings": f.estimated_monthly_savings,
                    "evidence_payload": f.evidence_payload,
                    "data_freshness": f.data_freshness,
                    "limitations": f.limitations,
                    "next_investigation": f.next_investigation,
                    "updated_at": datetime.now(tz=None),
                },
            )
            .returning(OptimizationRecommendation)
        )
        obj = (await session.execute(stmt)).scalar_one()
        saved.append(obj)
    return saved


async def list_recommendations(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    status: str | None = None,
    confidence_tier: str | None = None,
    evidence_source: str | None = None,
    provider_key: str | None = None,
    recommendation_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[OptimizationRecommendation], int, Decimal]:
    filters = [OptimizationRecommendation.organization_id == organization_id]
    if status:
        filters.append(OptimizationRecommendation.status == status)
    if confidence_tier:
        filters.append(OptimizationRecommendation.confidence_tier == confidence_tier)
    if evidence_source:
        filters.append(OptimizationRecommendation.evidence_source == evidence_source)
    if provider_key:
        filters.append(OptimizationRecommendation.provider_key == provider_key)
    if recommendation_type:
        filters.append(OptimizationRecommendation.recommendation_type == recommendation_type)

    rows = list(
        (
            await session.execute(
                select(OptimizationRecommendation)
                .where(*filters)
                .order_by(
                    OptimizationRecommendation.impact_calculable.desc(),
                    OptimizationRecommendation.estimated_monthly_savings.desc(),
                    OptimizationRecommendation.created_at.desc(),
                )
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    all_rows = list(
        (
            await session.execute(
                select(
                    OptimizationRecommendation.impact_calculable,
                    OptimizationRecommendation.estimated_monthly_savings,
                ).where(*filters)
            )
        ).all()
    )
    total_sav = sum(
        (Decimal(r[1]) for r in all_rows if r[0]),
        Decimal("0.000000"),
    )
    return rows, len(all_rows), total_sav


async def get_recommendation(
    session: AsyncSession, *, organization_id: uuid.UUID, rec_id: uuid.UUID
) -> OptimizationRecommendation | None:
    return (
        await session.execute(
            select(OptimizationRecommendation).where(
                OptimizationRecommendation.organization_id == organization_id,
                OptimizationRecommendation.id == rec_id,
            )
        )
    ).scalar_one_or_none()


async def fetch_recommendation_history(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    rec: OptimizationRecommendation,
) -> list[dict[str, Any]]:
    res = await session.execute(
        _RESOURCE_HISTORY_SQL,
        {
            "org_id": organization_id,
            "provider_key": rec.provider_key,
            "service_name": rec.service_name,
            "resource_id": rec.resource_id,
        },
    )
    return [
        {
            "usage_date": r["usage_date"].isoformat(),
            "billed_cost": str(Decimal(r["billed_cost"])),
            "effective_cost": str(Decimal(r["effective_cost"])),
            "usage_quantity": str(Decimal(r["usage_quantity"])),
        }
        for r in res.mappings().all()
    ]
