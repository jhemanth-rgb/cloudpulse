import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.dependencies.auth import TenantContext
from app.modules.audit import service as audit_service
from app.modules.intelligence import repository
from app.modules.intelligence.anomalies import detect_cost_anomalies
from app.modules.intelligence.models import CostAnomaly, OptimizationRecommendation
from app.modules.intelligence.pvm import compute_pvm_analysis
from app.modules.intelligence.schemas import (
    AnomalyEvaluationResponse,
    AnomalyListResponse,
    AnomalyOut,
    AnomalyTriageRequest,
    ConfidenceTier,
    CostExplainResponse,
    CostMetric,
    EvidenceSource,
    RecommendationDetailResponse,
    RecommendationEvaluationResponse,
    RecommendationListResponse,
    RecommendationOut,
    RecommendationTriageRequest,
)
from app.modules.intelligence.waste import ALL_WASTE_RULES, evaluate_waste_rules
from app.modules.organizations import repository as org_repository


def _to_anomaly_out(a: CostAnomaly) -> AnomalyOut:
    return AnomalyOut(
        id=a.id,
        detected_date=a.detected_date,
        scope_type=a.scope_type,
        scope_ref=a.scope_ref,
        provider_key=a.provider_key,
        service_name=a.service_name,
        cost_metric=a.cost_metric,
        currency=str(a.currency).strip(),
        actual_cost=a.actual_cost,
        expected_cost=a.expected_cost,
        expected_upper_bound=a.expected_upper_bound,
        deviation_amount=a.deviation_amount,
        deviation_pct=a.deviation_pct,
        mad_score=a.mad_score,
        confidence_score=a.confidence_score,
        severity=a.severity,
        detection_mode=a.detection_mode,
        is_observed=a.is_observed,
        history_days_used=a.history_days_used,
        explanation=a.explanation,
        top_contributors=a.top_contributors,
        evidence_payload=a.evidence_payload,
        status=a.status,
        created_at=a.created_at,
    )


def _to_rec_out(r: OptimizationRecommendation) -> RecommendationOut:
    conf_tier: ConfidenceTier = r.confidence_tier  # type: ignore[assignment]
    ev_src: EvidenceSource = r.evidence_source  # type: ignore[assignment]
    return RecommendationOut(
        id=r.id,
        provider_key=r.provider_key,
        sub_account_id=r.sub_account_id,
        resource_id=r.resource_id,
        service_name=r.service_name,
        recommendation_type=r.recommendation_type,
        title=r.title,
        explanation=r.rationale,
        confidence_tier=conf_tier,
        evidence_source=ev_src,
        impact_calculable=r.impact_calculable,
        estimated_monthly_savings=r.estimated_monthly_savings,
        currency=str(r.currency).strip(),
        supporting_evidence=r.evidence_payload,
        data_freshness=r.data_freshness,
        limitations=r.limitations,
        next_investigation=r.next_investigation,
        status=r.status,
        dismissed_reason=r.dismissed_reason,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


async def _get_org_currency(session: AsyncSession, org_id: uuid.UUID) -> str:
    org = await org_repository.get_organization_by_id(session, org_id)
    return str(org.reporting_currency).strip().upper() if org else "USD"


async def explain_cost_movement(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    baseline_start: date | None,
    baseline_end: date | None,
    comparison_start: date | None,
    comparison_end: date | None,
    cost_metric: CostMetric = "effective",
    provider_key: str | None = None,
    sub_account_id: str | None = None,
    region_id: str | None = None,
    cost_center_id: str | None = None,
    billing_currency: str | None = None,
) -> CostExplainResponse:
    currency = await _get_org_currency(session, tenant.organization_id)
    min_d, max_d = await repository.get_available_date_bounds(
        session, organization_id=tenant.organization_id, provider_key=provider_key
    )

    if min_d is None or max_d is None:
        today = date.today()
        return compute_pvm_analysis(
            baseline_rows=[],
            comparison_rows=[],
            baseline_start=baseline_start or (today - timedelta(days=13)),
            baseline_end=baseline_end or (today - timedelta(days=7)),
            comparison_start=comparison_start or (today - timedelta(days=6)),
            comparison_end=comparison_end or today,
            cost_metric=cost_metric,
            reporting_currency=currency,
        )

    if (
        baseline_start is None
        or baseline_end is None
        or comparison_start is None
        or comparison_end is None
    ):
        total_span_days = (max_d - min_d).days + 1
        half = max(1, total_span_days // 2)
        if total_span_days >= 14:
            comp_end = max_d
            comp_start = max_d - timedelta(days=6)
            base_end = comp_start - timedelta(days=1)
            base_start = base_end - timedelta(days=6)
        elif total_span_days >= 2:
            comp_end = max_d
            comp_start = max_d - timedelta(days=half - 1)
            base_end = comp_start - timedelta(days=1)
            base_start = min_d
        else:
            comp_start = comp_end = max_d
            base_start = base_end = min_d - timedelta(days=1)
    else:
        base_start, base_end = baseline_start, baseline_end
        comp_start, comp_end = comparison_start, comparison_end

    if base_end < base_start or comp_end < comp_start:
        raise BadRequestError("End date must be on or after start date.")

    base_rows = await repository.fetch_pvm_window_rows(
        session,
        organization_id=tenant.organization_id,
        start_date=base_start,
        end_date=base_end,
        cost_metric=cost_metric,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )
    comp_rows = await repository.fetch_pvm_window_rows(
        session,
        organization_id=tenant.organization_id,
        start_date=comp_start,
        end_date=comp_end,
        cost_metric=cost_metric,
        provider_key=provider_key,
        sub_account_id=sub_account_id,
        region_id=region_id,
        cost_center_id=cost_center_id,
        billing_currency=billing_currency,
    )

    return compute_pvm_analysis(
        baseline_rows=base_rows,
        comparison_rows=comp_rows,
        baseline_start=base_start,
        baseline_end=base_end,
        comparison_start=comp_start,
        comparison_end=comp_end,
        cost_metric=cost_metric,
        reporting_currency=currency,
    )


async def evaluate_anomalies(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    cost_metric: CostMetric = "effective",
    provider_key: str | None = None,
) -> AnomalyEvaluationResponse:
    currency = await _get_org_currency(session, tenant.organization_id)
    series = await repository.fetch_daily_cost_series(
        session,
        organization_id=tenant.organization_id,
        cost_metric=cost_metric,
        provider_key=provider_key,
    )

    result = detect_cost_anomalies(
        points=series,
        scope_type="provider" if provider_key else "organization",
        scope_ref=provider_key or "all",
        provider_key=provider_key,
        service_name=None,
        cost_metric=cost_metric,
        currency=currency,
    )

    enriched: list[tuple] = []
    for cand in result.anomalies:
        contributors = await repository.fetch_top_daily_contributors(
            session,
            organization_id=tenant.organization_id,
            target_date=cand.detected_date,
            cost_metric=cost_metric,
            provider_key=provider_key,
        )
        enriched.append((cand, contributors))

    stored = await repository.upsert_anomalies(
        session, organization_id=tenant.organization_id, candidates=enriched
    )
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="intelligence.anomalies_evaluated",
        resource_type="anomaly_scan",
        resource_id=provider_key or "organization",
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "status": result.status,
            "history_days_available": result.history_days_available,
            "detection_mode": result.detection_mode,
            "anomalies_detected": len(stored),
        },
    )
    out = AnomalyEvaluationResponse(
        status="completed" if result.status == "completed" else "insufficient_history",
        cost_metric=cost_metric,
        history_days_available=result.history_days_available,
        detection_mode=result.detection_mode,
        seasonal_baseline_used=result.seasonal_baseline_used,
        guardrail_message=result.guardrail_message,
        anomalies_detected=len(stored),
        anomalies=[_to_anomaly_out(a) for a in stored],
    )
    await session.commit()
    return out


async def list_anomalies(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    status: str | None,
    severity: str | None,
    provider_key: str | None,
    start_date: date | None,
    end_date: date | None,
    limit: int,
    offset: int,
) -> AnomalyListResponse:
    rows, total = await repository.list_anomalies(
        session,
        organization_id=tenant.organization_id,
        status=status,
        severity=severity,
        provider_key=provider_key,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )
    return AnomalyListResponse(
        items=[_to_anomaly_out(r) for r in rows],
        total_count=total,
        limit=limit,
        offset=offset,
    )


async def get_anomaly_detail(
    session: AsyncSession, tenant: TenantContext, anomaly_id: uuid.UUID
) -> AnomalyOut:
    row = await repository.get_anomaly(
        session, organization_id=tenant.organization_id, anomaly_id=anomaly_id
    )
    if row is None:
        raise NotFoundError("Anomaly not found.")
    return _to_anomaly_out(row)


async def triage_anomaly(
    session: AsyncSession,
    tenant: TenantContext,
    anomaly_id: uuid.UUID,
    payload: AnomalyTriageRequest,
) -> AnomalyOut:
    row = await repository.get_anomaly(
        session, organization_id=tenant.organization_id, anomaly_id=anomaly_id
    )
    if row is None:
        raise NotFoundError("Anomaly not found.")

    prev_status = row.status
    row.status = payload.status
    if payload.status in {"resolved", "false_positive"}:
        row.resolved_by = tenant.user.id

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="anomaly.triaged",
        resource_type="anomaly",
        resource_id=str(row.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"from": prev_status, "to": payload.status},
    )
    await session.flush()
    out = _to_anomaly_out(row)
    await session.commit()
    return out


async def evaluate_waste(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    provider_key: str | None = None,
) -> RecommendationEvaluationResponse:
    currency = await _get_org_currency(session, tenant.organization_id)
    min_d, max_d = await repository.get_available_date_bounds(
        session, organization_id=tenant.organization_id, provider_key=provider_key
    )
    if min_d is None or max_d is None:
        return RecommendationEvaluationResponse(
            rules_evaluated=ALL_WASTE_RULES,
            findings_upserted=0,
            data_freshness="No billing records available",
            recommendations=[],
        )

    window_start = max(min_d, max_d - timedelta(days=29))
    profiles, compute_floor, compute_keys = await repository.build_waste_inputs(
        session,
        organization_id=tenant.organization_id,
        max_date=max_d,
        provider_key=provider_key,
    )
    drafts = evaluate_waste_rules(
        resource_profiles=profiles,
        daily_ondemand_compute_series=compute_floor,
        compute_service_keys_by_account_region=compute_keys,
        window_start=window_start,
        window_end=max_d,
        currency=currency,
    )
    saved = await repository.upsert_recommendations(
        session, organization_id=tenant.organization_id, findings=drafts
    )
    freshness = f"Billing window {window_start.isoformat()} to {max_d.isoformat()}"

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="intelligence.waste_evaluated",
        resource_type="waste_scan",
        resource_id=provider_key or "organization",
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={"rules": ALL_WASTE_RULES, "findings_upserted": len(saved)},
    )
    out = RecommendationEvaluationResponse(
        rules_evaluated=ALL_WASTE_RULES,
        findings_upserted=len(saved),
        data_freshness=freshness,
        recommendations=[_to_rec_out(r) for r in saved],
    )
    await session.commit()
    return out


async def list_recommendations(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    status: str | None,
    confidence_tier: str | None,
    evidence_source: str | None,
    provider_key: str | None,
    recommendation_type: str | None,
    limit: int,
    offset: int,
) -> RecommendationListResponse:
    rows, total, total_sav = await repository.list_recommendations(
        session,
        organization_id=tenant.organization_id,
        status=status,
        confidence_tier=confidence_tier,
        evidence_source=evidence_source,
        provider_key=provider_key,
        recommendation_type=recommendation_type,
        limit=limit,
        offset=offset,
    )
    return RecommendationListResponse(
        items=[_to_rec_out(r) for r in rows],
        total_count=total,
        total_calculable_monthly_savings=total_sav.quantize(Decimal("0.000001")),
        limit=limit,
        offset=offset,
    )


async def get_recommendation_detail(
    session: AsyncSession, tenant: TenantContext, rec_id: uuid.UUID
) -> RecommendationDetailResponse:
    rec = await repository.get_recommendation(
        session, organization_id=tenant.organization_id, rec_id=rec_id
    )
    if rec is None:
        raise NotFoundError("Recommendation not found.")

    history = await repository.fetch_recommendation_history(
        session, organization_id=tenant.organization_id, rec=rec
    )
    return RecommendationDetailResponse(
        recommendation=_to_rec_out(rec),
        recent_daily_costs=history,
    )


async def triage_recommendation(
    session: AsyncSession,
    tenant: TenantContext,
    rec_id: uuid.UUID,
    payload: RecommendationTriageRequest,
) -> RecommendationOut:
    rec = await repository.get_recommendation(
        session, organization_id=tenant.organization_id, rec_id=rec_id
    )
    if rec is None:
        raise NotFoundError("Recommendation not found.")

    prev_status = rec.status
    rec.status = payload.status
    if payload.status == "dismissed":
        rec.dismissed_reason = payload.dismissed_reason

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="waste.recommendation_triaged",
        resource_type="optimization_recommendation",
        resource_id=str(rec.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "from": prev_status,
            "to": payload.status,
            "dismissed_reason": payload.dismissed_reason,
        },
    )
    await session.flush()
    await session.refresh(rec)
    out = _to_rec_out(rec)
    await session.commit()
    return out
