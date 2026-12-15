import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.dependencies.auth import TenantContext
from app.modules.audit import service as audit_service
from app.modules.intelligence import repository as intelligence_repo
from app.modules.intelligence.models import OptimizationRecommendation
from app.modules.optimization import repository
from app.modules.optimization.engine import (
    ALL_STAGE7_RULES,
    MONTHS_12,
    ZERO,
    _provenance_label,
    compute_non_overlapping_portfolio,
    evaluate_optimization_opportunities,
    q6,
)
from app.modules.optimization.ledger import (
    VALID_RECOMMENDATION_STATUSES,
    evaluate_counterfactual_savings,
    map_status_to_ledger_stage,
)
from app.modules.optimization.models import SavingsLedgerEntry, SimulationScenario
from app.modules.optimization.schemas import (
    CategorySavingsBucket,
    ConfidenceSavingsBucket,
    LedgerProviderBreakdown,
    LedgerServiceBreakdown,
    LedgerTimeBucket,
    OptimizationDetailResponse,
    OptimizationEvaluateResponse,
    OptimizationListResponse,
    OptimizationOpportunityOut,
    OptimizationPortfolioSummary,
    RecommendationLifecycleRequest,
    SavingsLedgerDetailResponse,
    SavingsLedgerEntryOut,
    SavingsLedgerListResponse,
    SavingsLedgerSummary,
    ScenarioListResponse,
    ScenarioOut,
    SimulateScenarioRequest,
    SimulationResultResponse,
)
from app.modules.optimization.simulator import SelectedRecommendationInput, run_whatif_simulation

HUNDRED = Decimal("100")


def _parse_assumptions(raw: object) -> list[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    return []


def _to_opportunity_out(
    rec: OptimizationRecommendation, overlap_adjusted: Decimal | None = None
) -> OptimizationOpportunityOut:
    est_m = q6(Decimal(rec.estimated_monthly_savings))
    est_a = (
        q6(Decimal(rec.estimated_annual_savings))
        if rec.estimated_annual_savings and rec.estimated_annual_savings > ZERO
        else q6(est_m * MONTHS_12)
    )
    adj_m = q6(overlap_adjusted) if overlap_adjusted is not None else est_m
    return OptimizationOpportunityOut(
        id=rec.id,
        provider_key=rec.provider_key,
        sub_account_id=rec.sub_account_id,
        resource_id=rec.resource_id,
        service_category=rec.service_category or "Other",
        service_name=rec.service_name,
        recommendation_type=rec.recommendation_type,
        optimization_category=rec.optimization_category or "waste_detection",
        title=rec.title,
        explanation=rec.rationale,
        confidence_tier=rec.confidence_tier,
        confidence_score=Decimal(rec.confidence_score),
        evidence_source=rec.evidence_source,
        evidence_provenance_label=_provenance_label(rec.evidence_source),
        impact_calculable=rec.impact_calculable,
        estimated_monthly_savings=est_m,
        estimated_annual_savings=est_a,
        overlap_adjusted_monthly_savings=adj_m,
        overlap_group_key=rec.overlap_group_key,
        currency=rec.currency,
        supporting_evidence=rec.evidence_payload or {},
        calculation_methodology=rec.calculation_methodology or rec.rationale,
        assumptions=_parse_assumptions(rec.assumptions),
        implementation_complexity=rec.implementation_complexity or "medium",
        risk_level=rec.risk_level or "medium",
        operational_impact=rec.operational_impact or rec.limitations,
        data_freshness=rec.data_freshness,
        limitations=rec.limitations,
        next_investigation=rec.next_investigation,
        status=rec.status,
        accepted_at=rec.accepted_at,
        implemented_at=rec.implemented_at,
        rejected_reason=rec.rejected_reason,
        dismissed_reason=rec.dismissed_reason,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def _to_scenario_out(s: SimulationScenario) -> ScenarioOut:
    return ScenarioOut(
        id=s.id,
        name=s.name,
        description=s.description,
        base_period_start=s.base_period_start,
        base_period_end=s.base_period_end,
        cost_metric=s.cost_metric,
        currency=s.currency,
        parameters=s.parameters or {},
        baseline_monthly_billed=q6(Decimal(s.baseline_monthly_billed)),
        baseline_monthly_effective=q6(Decimal(s.baseline_monthly_effective)),
        projected_monthly_billed=q6(Decimal(s.projected_monthly_billed)),
        projected_monthly_effective=q6(Decimal(s.projected_monthly_effective)),
        estimated_monthly_savings=q6(Decimal(s.estimated_monthly_savings)),
        estimated_annual_savings=q6(Decimal(s.estimated_annual_savings)),
        reduction_pct=Decimal(s.reduction_pct),
        breakdown=list(s.breakdown or []),
        assumptions_disclosure=[str(x) for x in (s.assumptions_disclosure or [])],
        operational_tradeoffs=[str(x) for x in (s.operational_tradeoffs or [])],
        reproducibility_hash=s.reproducibility_hash,
        created_at=s.created_at,
    )


def _to_ledger_out(entry: SavingsLedgerEntry) -> SavingsLedgerEntryOut:
    return SavingsLedgerEntryOut(
        id=entry.id,
        recommendation_id=entry.recommendation_id,
        scenario_id=entry.scenario_id,
        record_stage=entry.record_stage,
        verification_status=entry.verification_status,
        provider_key=entry.provider_key,
        service_name=entry.service_name,
        sub_account_id=entry.sub_account_id,
        resource_id=entry.resource_id,
        target_scope_filter=entry.target_scope_filter or {},
        currency=entry.currency,
        baseline_window_start=entry.baseline_window_start,
        baseline_window_end=entry.baseline_window_end,
        baseline_daily_effective=q6(Decimal(entry.baseline_daily_effective)),
        baseline_monthly_effective=q6(Decimal(entry.baseline_monthly_effective)),
        expected_monthly_savings=q6(Decimal(entry.expected_monthly_savings)),
        simulated_monthly_savings=q6(Decimal(entry.simulated_monthly_savings)),
        verification_window_days=entry.verification_window_days,
        verification_start_date=entry.verification_start_date,
        verification_end_date=entry.verification_end_date,
        realized_savings_to_date=q6(Decimal(entry.realized_savings_to_date)),
        observed_monthly_runrate_savings=q6(Decimal(entry.observed_monthly_runrate_savings)),
        realization_rate_pct=entry.realization_rate_pct,
        evidence_source=entry.evidence_source,
        attribution_methodology=entry.attribution_methodology,
        confounding_flags=[str(f) for f in (entry.confounding_flags or [])],
        daily_verification_series=list(entry.daily_verification_series or []),
        overlap_group_key=entry.overlap_group_key,
        is_double_count_protected=entry.is_double_count_protected,
        implemented_at=entry.implemented_at,
        last_evaluated_at=entry.last_evaluated_at,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


def _build_portfolio_summary(
    recs: list[OptimizationRecommendation],
    adjusted_map: dict[uuid.UUID, Decimal],
    currency: str,
) -> OptimizationPortfolioSummary:
    raw_sum = ZERO
    net_sum = ZERO
    calc_count = 0
    freshness = "No billing records available"
    cat_agg: dict[str, dict[str, Any]] = {}
    conf_agg: dict[tuple[str, str], dict[str, Any]] = {}

    for r in recs:
        if r.data_freshness:
            freshness = r.data_freshness
        if r.status in {"rejected", "dismissed"}:
            continue
        raw_val = q6(Decimal(r.estimated_monthly_savings))
        net_val = q6(adjusted_map.get(r.id, ZERO))
        raw_sum += raw_val
        net_sum += net_val
        if r.impact_calculable and raw_val > ZERO:
            calc_count += 1

        c_bkt = cat_agg.setdefault(
            r.optimization_category or "waste_detection",
            {"count": 0, "raw": ZERO, "net": ZERO},
        )
        c_bkt["count"] += 1
        c_bkt["raw"] += raw_val
        c_bkt["net"] += net_val

        cf_key = (r.confidence_tier, r.evidence_source)
        cf_bkt = conf_agg.setdefault(cf_key, {"count": 0, "net": ZERO})
        cf_bkt["count"] += 1
        cf_bkt["net"] += net_val

    by_category = [
        CategorySavingsBucket(
            optimization_category=cat,
            count=b["count"],
            raw_monthly_savings=q6(b["raw"]),
            non_overlapping_monthly_savings=q6(b["net"]),
        )
        for cat, b in sorted(cat_agg.items(), key=lambda x: x[1]["net"], reverse=True)
    ]
    by_confidence = [
        ConfidenceSavingsBucket(
            confidence_tier=k[0],
            evidence_source=k[1],
            count=b["count"],
            non_overlapping_monthly_savings=q6(b["net"]),
        )
        for k, b in sorted(conf_agg.items(), key=lambda x: x[1]["net"], reverse=True)
    ]

    raw_sum = q6(raw_sum)
    net_sum = q6(net_sum)
    return OptimizationPortfolioSummary(
        currency=currency,
        total_opportunities=len(recs),
        calculable_opportunities=calc_count,
        total_raw_monthly_savings=raw_sum,
        total_non_overlapping_monthly_savings=net_sum,
        total_non_overlapping_annual_savings=q6(net_sum * MONTHS_12),
        overlap_deduction_amount=q6(max(ZERO, raw_sum - net_sum)),
        data_freshness=freshness,
        by_category=by_category,
        by_confidence=by_confidence,
    )


async def evaluate_recommendations(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    provider_key: str | None = None,
) -> OptimizationEvaluateResponse:
    await repository.acquire_org_advisory_lock(session, tenant.organization_id, "eval_recs")
    currency = await repository.get_org_reporting_currency(session, tenant.organization_id)
    min_d, max_d = await intelligence_repo.get_available_date_bounds(
        session, organization_id=tenant.organization_id, provider_key=provider_key
    )
    if min_d is None or max_d is None:
        empty_summary = _build_portfolio_summary([], {}, currency)
        return OptimizationEvaluateResponse(
            rules_evaluated=ALL_STAGE7_RULES,
            recommendations_upserted=0,
            summary=empty_summary,
            items=[],
        )

    profiles, compute_floor, compute_keys = await intelligence_repo.build_waste_inputs(
        session,
        organization_id=tenant.organization_id,
        max_date=max_d,
        provider_key=provider_key,
    )
    window_start = max(min_d, max_d - timedelta(days=29))
    drafts = evaluate_optimization_opportunities(
        resource_profiles=profiles,
        daily_ondemand_compute_series=compute_floor,
        compute_service_keys_by_account_region=compute_keys,
        window_start=window_start,
        window_end=max_d,
        currency=currency,
    )
    saved = await repository.upsert_optimization_recommendations(
        session, organization_id=tenant.organization_id, drafts=drafts
    )

    # Ensure identified ledger tracking rows exist idempotently without overriding active states
    all_recs = await repository.list_all_org_recommendations(
        session, organization_id=tenant.organization_id
    )
    adjusted_map, _, _, _ = compute_non_overlapping_portfolio(all_recs)
    for rec in saved:
        adj_expected = adjusted_map.get(rec.id, q6(Decimal(rec.estimated_monthly_savings)))
        if (
            rec.impact_calculable
            and adj_expected > ZERO
            and rec.status not in {"rejected", "dismissed"}
        ):
            (
                b_start,
                b_end,
                b_daily,
                b_monthly,
                _,
            ) = await repository.compute_baseline_snapshot_for_rec(
                session,
                organization_id=tenant.organization_id,
                rec=rec,
                anchor_date=max_d + timedelta(days=1),
            )
            stage = map_status_to_ledger_stage(rec.status, "pending")
            v_stat = "pending" if stage in {"identified", "accepted"} else "measuring"
            await repository.ensure_ledger_for_recommendation(
                session,
                organization_id=tenant.organization_id,
                rec=rec,
                baseline_start=b_start,
                baseline_end=b_end,
                baseline_daily_effective=b_daily,
                baseline_monthly_effective=b_monthly,
                expected_monthly_savings=adj_expected,
                record_stage=stage,
                verification_status=v_stat,
                created_by=tenant.user.id,
            )

    summary = _build_portfolio_summary(all_recs, adjusted_map, currency)
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="optimization.recommendations_evaluated",
        resource_type="optimization_scan",
        resource_id=provider_key or "organization",
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "rules": ALL_STAGE7_RULES,
            "recommendations_upserted": len(saved),
            "non_overlapping_monthly_savings": str(summary.total_non_overlapping_monthly_savings),
        },
    )
    out = OptimizationEvaluateResponse(
        rules_evaluated=ALL_STAGE7_RULES,
        recommendations_upserted=len(saved),
        summary=summary,
        items=[_to_opportunity_out(r, adjusted_map.get(r.id)) for r in all_recs],
    )
    await session.commit()
    return out


async def list_recommendations(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    optimization_category: str | None = None,
    confidence_tier: str | None = None,
    evidence_source: str | None = None,
    provider_key: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> OptimizationListResponse:
    currency = await repository.get_org_reporting_currency(session, tenant.organization_id)
    all_recs = await repository.list_all_org_recommendations(
        session, organization_id=tenant.organization_id
    )
    adjusted_map, _, _, _ = compute_non_overlapping_portfolio(all_recs)
    summary = _build_portfolio_summary(all_recs, adjusted_map, currency)

    filtered = [
        r
        for r in all_recs
        if (not optimization_category or r.optimization_category == optimization_category)
        and (not confidence_tier or r.confidence_tier == confidence_tier)
        and (not evidence_source or r.evidence_source == evidence_source)
        and (not provider_key or r.provider_key == provider_key)
        and (not status or r.status == status)
    ]
    paged = filtered[offset : offset + limit]
    return OptimizationListResponse(
        summary=summary,
        items=[_to_opportunity_out(r, adjusted_map.get(r.id)) for r in paged],
        total_count=len(filtered),
        limit=limit,
        offset=offset,
    )


async def get_recommendation_detail(
    session: AsyncSession, tenant: TenantContext, rec_id: uuid.UUID
) -> OptimizationDetailResponse:
    rec = await intelligence_repo.get_recommendation(
        session, organization_id=tenant.organization_id, rec_id=rec_id
    )
    if rec is None:
        raise NotFoundError("Optimization recommendation not found.")

    all_recs = await repository.list_all_org_recommendations(
        session, organization_id=tenant.organization_id
    )
    adjusted_map, _, _, _ = compute_non_overlapping_portfolio(all_recs)
    history = await intelligence_repo.fetch_recommendation_history(
        session, organization_id=tenant.organization_id, rec=rec
    )
    ledger = await repository.get_ledger_by_recommendation_id(
        session, organization_id=tenant.organization_id, rec_id=rec.id
    )
    return OptimizationDetailResponse(
        recommendation=_to_opportunity_out(rec, adjusted_map.get(rec.id)),
        recent_daily_costs=history,
        ledger_entry=_to_ledger_out(ledger) if ledger else None,
    )


async def transition_recommendation_lifecycle(
    session: AsyncSession,
    tenant: TenantContext,
    rec_id: uuid.UUID,
    payload: RecommendationLifecycleRequest,
) -> OptimizationOpportunityOut:
    if payload.status not in VALID_RECOMMENDATION_STATUSES:
        raise BadRequestError(f"Unsupported status transition '{payload.status}'.")

    await repository.acquire_org_advisory_lock(session, tenant.organization_id, f"rec:{rec_id}")
    rec = await intelligence_repo.get_recommendation(
        session, organization_id=tenant.organization_id, rec_id=rec_id
    )
    if rec is None:
        raise NotFoundError("Optimization recommendation not found.")

    prev_status = rec.status
    now_utc = datetime.now(UTC)
    rec.status = payload.status
    if payload.status == "accepted" and rec.accepted_at is None:
        rec.accepted_at = now_utc
    if payload.status in {"rejected", "dismissed"}:
        reason = payload.rejected_reason or payload.dismissed_reason
        rec.rejected_reason = reason
        rec.dismissed_reason = reason

    if payload.status == "implemented":
        rec.implemented_at = payload.implemented_at or rec.implemented_at or now_utc
        if rec.accepted_at is None:
            rec.accepted_at = rec.implemented_at

    # Sync with Savings Ledger using non-overlapping adjusted expectation & immutable baseline
    all_recs = await repository.list_all_org_recommendations(
        session, organization_id=tenant.organization_id
    )
    adjusted_map, _, _, _ = compute_non_overlapping_portfolio(all_recs)
    adj_expected = adjusted_map.get(rec.id, q6(Decimal(rec.estimated_monthly_savings)))

    existing_ledger = await repository.get_ledger_by_recommendation_id(
        session, organization_id=tenant.organization_id, rec_id=rec.id
    )
    _, max_d = await intelligence_repo.get_available_date_bounds(
        session, organization_id=tenant.organization_id
    )
    action_date = (
        rec.implemented_at.date()
        if rec.implemented_at is not None
        else (max_d + timedelta(days=1) if max_d else now_utc.date())
    )

    if payload.status in {"accepted", "in_progress", "implemented"}:
        entering_implemented = payload.status == "implemented" and prev_status not in {
            "implemented",
            "verified",
        }
        if existing_ledger is None or entering_implemented:
            (
                b_start,
                b_end,
                b_daily,
                b_monthly,
                b_qty,
            ) = await repository.compute_baseline_snapshot_for_rec(
                session,
                organization_id=tenant.organization_id,
                rec=rec,
                anchor_date=action_date,
            )
            entry = await repository.ensure_ledger_for_recommendation(
                session,
                organization_id=tenant.organization_id,
                rec=rec,
                baseline_start=b_start,
                baseline_end=b_end,
                baseline_daily_effective=b_daily,
                baseline_monthly_effective=b_monthly,
                expected_monthly_savings=adj_expected,
                record_stage=map_status_to_ledger_stage(payload.status, "pending"),
                verification_status="measuring" if payload.status == "implemented" else "pending",
                created_by=tenant.user.id,
            )
            # Lock the immutable [T0-14d, T0-1d] baseline snapshot upon entering implemented
            if entering_implemented:
                entry.baseline_window_start = b_start
                entry.baseline_window_end = b_end
                entry.baseline_daily_effective = b_daily
                entry.baseline_monthly_effective = b_monthly
                entry.expected_monthly_savings = adj_expected
                entry.implemented_at = rec.implemented_at
            entry.record_stage = map_status_to_ledger_stage(payload.status, "pending")
            if payload.status == "implemented":
                entry.implemented_at = rec.implemented_at
                await _run_counterfactual_eval(
                    session,
                    organization_id=tenant.organization_id,
                    entry=entry,
                    rec=rec,
                    baseline_daily_qty=b_qty,
                )
        else:
            existing_ledger.record_stage = map_status_to_ledger_stage(
                payload.status, existing_ledger.verification_status
            )
            if payload.status == "implemented":
                existing_ledger.implemented_at = rec.implemented_at
                existing_ledger.verification_status = "measuring"
                await _run_counterfactual_eval(
                    session,
                    organization_id=tenant.organization_id,
                    entry=existing_ledger,
                    rec=rec,
                    baseline_daily_qty=Decimal("0"),
                )
    elif existing_ledger is not None and payload.status in {"rejected", "dismissed"}:
        existing_ledger.record_stage = "rejected"
        existing_ledger.verification_status = "not_applicable"
        existing_ledger.updated_at = now_utc

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="optimization.recommendation_lifecycle",
        resource_type="optimization_recommendation",
        resource_id=str(rec.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "from": prev_status,
            "to": payload.status,
            "implemented_at": rec.implemented_at.isoformat() if rec.implemented_at else None,
        },
    )
    await session.flush()
    await session.refresh(rec)
    out = _to_opportunity_out(rec, adjusted_map.get(rec.id))
    await session.commit()
    return out


async def _run_counterfactual_eval(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    entry: SavingsLedgerEntry,
    rec: OptimizationRecommendation | None,
    baseline_daily_qty: Decimal | None = None,
) -> None:
    action_dt = (
        entry.implemented_at.date()
        if entry.implemented_at
        else entry.baseline_window_end + timedelta(days=1)
    )
    if baseline_daily_qty is None:
        base_rows = await repository.fetch_scope_daily_series(
            session,
            organization_id=organization_id,
            provider_key=entry.provider_key,
            service_name=entry.service_name,
            sub_account_id=entry.sub_account_id,
            resource_id=entry.resource_id,
            start_date=entry.baseline_window_start,
            end_date=entry.baseline_window_end,
        )
        baseline_daily_qty = (
            (sum((r[2] for r in base_rows), ZERO) / Decimal(len(base_rows))).quantize(
                Decimal("0.0001")
            )
            if base_rows
            else ZERO
        )

    post_rows = await repository.fetch_scope_daily_series(
        session,
        organization_id=organization_id,
        provider_key=entry.provider_key,
        service_name=entry.service_name,
        sub_account_id=entry.sub_account_id,
        resource_id=entry.resource_id,
        start_date=action_dt + timedelta(days=1),
        end_date=action_dt + timedelta(days=entry.verification_window_days),
    )

    res = evaluate_counterfactual_savings(
        baseline_daily_effective=Decimal(entry.baseline_daily_effective),
        baseline_daily_quantity=baseline_daily_qty,
        expected_monthly_savings=Decimal(entry.expected_monthly_savings),
        action_date=action_dt,
        post_daily_rows=post_rows,
        has_resource_id=bool(entry.resource_id),
        verification_window_days=entry.verification_window_days,
    )
    now_utc = datetime.now(UTC)
    entry.verification_status = res.verification_status
    entry.record_stage = res.record_stage
    entry.realized_savings_to_date = res.realized_savings_to_date
    entry.observed_monthly_runrate_savings = res.observed_monthly_runrate_savings
    entry.realization_rate_pct = res.realization_rate_pct
    entry.confounding_flags = res.confounding_flags
    entry.daily_verification_series = res.daily_series
    entry.verification_start_date = res.verification_start_date
    entry.verification_end_date = res.verification_end_date
    entry.last_evaluated_at = now_utc
    entry.updated_at = now_utc

    if rec is not None and res.verification_status == "verified":
        rec.status = "verified"


async def _compute_simulation(
    session: AsyncSession,
    tenant: TenantContext,
    payload: SimulateScenarioRequest,
) -> SimulationResultResponse:
    currency = await repository.get_org_reporting_currency(session, tenant.organization_id)
    min_d, max_d = await intelligence_repo.get_available_date_bounds(
        session, organization_id=tenant.organization_id, provider_key=payload.provider_key
    )
    if min_d is None or max_d is None:
        return run_whatif_simulation(
            buckets=[],
            selected_recs=[],
            request=payload,
            base_period_start=None,
            base_period_end=None,
            observed_days=0,
            currency=currency,
        )

    start_d = max(min_d, max_d - timedelta(days=payload.base_period_days - 1))
    buckets, observed_days = await repository.fetch_simulation_baseline(
        session,
        organization_id=tenant.organization_id,
        start_date=start_d,
        end_date=max_d,
        provider_key=payload.provider_key,
    )
    db_recs = await repository.fetch_recommendations_by_ids(
        session, organization_id=tenant.organization_id, rec_ids=payload.selected_rec_ids
    )
    selected_inputs: list[SelectedRecommendationInput] = []
    for r in db_recs:
        proj_spend: Decimal | None = None
        if isinstance(r.evidence_payload, dict) and r.evidence_payload.get("projected_30d_spend"):
            try:
                proj_spend = Decimal(str(r.evidence_payload["projected_30d_spend"]))
            except (InvalidOperation, ValueError, TypeError):
                proj_spend = None
        selected_inputs.append(
            SelectedRecommendationInput(
                rec_id=str(r.id),
                provider_key=r.provider_key,
                service_name=r.service_name,
                service_category=r.service_category or "Other",
                optimization_category=r.optimization_category or "waste_detection",
                overlap_group_key=r.overlap_group_key,
                estimated_monthly_savings=q6(Decimal(r.estimated_monthly_savings)),
                confidence_score=Decimal(r.confidence_score),
                projected_30d_spend=proj_spend,
            )
        )

    return run_whatif_simulation(
        buckets=buckets,
        selected_recs=selected_inputs,
        request=payload,
        base_period_start=start_d,
        base_period_end=max_d,
        observed_days=observed_days,
        currency=currency,
    )


async def simulate_scenario(
    session: AsyncSession,
    tenant: TenantContext,
    payload: SimulateScenarioRequest,
) -> SimulationResultResponse:
    result = await _compute_simulation(session, tenant, payload)
    if tenant.is_demo:
        return result
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="optimization.simulated",
        resource_type="simulation_scenario",
        resource_id=result.reproducibility_hash[:16],
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "base_period_days": payload.base_period_days,
            "estimated_monthly_savings": str(result.estimated_monthly_savings),
            "reduction_pct": str(result.reduction_pct),
        },
    )
    await session.commit()
    return result


async def save_scenario(
    session: AsyncSession,
    tenant: TenantContext,
    payload: SimulateScenarioRequest,
) -> ScenarioOut:
    if not payload.name or not payload.name.strip():
        raise BadRequestError("Scenario name is required to save a simulation snapshot.")

    sim_result = await _compute_simulation(session, tenant, payload)
    if (
        not sim_result.has_baseline_data
        or not sim_result.base_period_start
        or not sim_result.base_period_end
    ):
        raise BadRequestError("Cannot save scenario without baseline billing data.")

    scenario = SimulationScenario(
        organization_id=tenant.organization_id,
        name=payload.name.strip(),
        description=payload.description,
        base_period_start=sim_result.base_period_start,
        base_period_end=sim_result.base_period_end,
        cost_metric=payload.cost_metric,
        currency=sim_result.currency,
        parameters=payload.model_dump(mode="json", exclude={"name", "description"}),
        baseline_monthly_billed=sim_result.baseline_monthly_billed,
        baseline_monthly_effective=sim_result.baseline_monthly_effective,
        projected_monthly_billed=sim_result.projected_monthly_billed,
        projected_monthly_effective=sim_result.projected_monthly_effective,
        estimated_monthly_savings=sim_result.estimated_monthly_savings,
        estimated_annual_savings=sim_result.estimated_annual_savings,
        reduction_pct=sim_result.reduction_pct,
        breakdown=[b.model_dump(mode="json") for b in sim_result.provider_breakdown],
        assumptions_disclosure=sim_result.assumptions_disclosure,
        operational_tradeoffs=sim_result.operational_tradeoffs,
        reproducibility_hash=sim_result.reproducibility_hash,
        created_by=tenant.user.id,
    )
    saved = await repository.insert_simulation_scenario(session, scenario)

    # Take MAX scenario benchmark to never overstate stacking hypothetical simulations.
    if saved.estimated_monthly_savings > ZERO:
        prov = payload.provider_key or (
            sim_result.provider_breakdown[0].key
            if len(sim_result.provider_breakdown) == 1
            else "multi_cloud"
        )
        ledger = SavingsLedgerEntry(
            organization_id=tenant.organization_id,
            recommendation_id=None,
            scenario_id=saved.id,
            record_stage="simulated",
            verification_status="not_applicable",
            provider_key=prov,
            service_name=f"Scenario: {saved.name}",
            sub_account_id=None,
            resource_id=None,
            target_scope_filter={
                "scenario_id": str(saved.id),
                "provider_key": payload.provider_key,
                "base_period_days": payload.base_period_days,
            },
            currency=saved.currency,
            baseline_window_start=saved.base_period_start,
            baseline_window_end=saved.base_period_end,
            baseline_daily_effective=q6(saved.baseline_monthly_effective / Decimal("30")),
            baseline_monthly_effective=saved.baseline_monthly_effective,
            expected_monthly_savings=saved.estimated_monthly_savings,
            simulated_monthly_savings=saved.estimated_monthly_savings,
            verification_window_days=30,
            realized_savings_to_date=ZERO,
            observed_monthly_runrate_savings=ZERO,
            realization_rate_pct=None,
            evidence_source="billing_supported",
            attribution_methodology=(
                f"What-If simulation snapshot ({saved.reproducibility_hash[:12]}); "
                "simulated impact only — not realized until implemented and verified."
            ),
            overlap_group_key=f"scenario:{saved.id}",
            created_by=tenant.user.id,
        )
        session.add(ledger)

    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="optimization.scenario_saved",
        resource_type="simulation_scenario",
        resource_id=str(saved.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "name": saved.name,
            "estimated_monthly_savings": str(saved.estimated_monthly_savings),
            "reproducibility_hash": saved.reproducibility_hash,
        },
    )
    out = _to_scenario_out(saved)
    await session.commit()
    return out


async def list_scenarios(
    session: AsyncSession, tenant: TenantContext, *, limit: int = 30, offset: int = 0
) -> ScenarioListResponse:
    rows, total = await repository.list_simulation_scenarios(
        session, organization_id=tenant.organization_id, limit=limit, offset=offset
    )
    return ScenarioListResponse(
        items=[_to_scenario_out(s) for s in rows],
        total_count=total,
        limit=limit,
        offset=offset,
    )


def _compute_ledger_summary(
    entries: list[SavingsLedgerEntry], currency: str
) -> SavingsLedgerSummary:
    # Enforce overlap_group_key deduplication on identified/accepted pipeline buckets so two
    # recommendations on the same resource do NOT double-count!
    pipeline_seen_groups: dict[str, Decimal] = {}
    accepted_seen_groups: dict[str, Decimal] = {}
    total_simulated = ZERO
    total_impl_expected = ZERO
    total_verified_realized = ZERO
    total_observed_runrate = ZERO

    counts_stage: dict[str, int] = {}
    counts_verif: dict[str, int] = {}
    by_prov: dict[str, dict[str, Any]] = {}
    by_svc: dict[tuple[str, str], dict[str, Any]] = {}
    daily_buckets: dict[date, dict[str, Decimal]] = {}

    # Aggregate verified/implemented realization across time + scopes
    for e in entries:
        counts_stage[e.record_stage] = counts_stage.get(e.record_stage, 0) + 1
        counts_verif[e.verification_status] = counts_verif.get(e.verification_status, 0) + 1

        exp_m = q6(Decimal(e.expected_monthly_savings))
        sim_m = q6(Decimal(e.simulated_monthly_savings))
        real_d = q6(Decimal(e.realized_savings_to_date))
        obs_m = q6(Decimal(e.observed_monthly_runrate_savings))
        grp = e.overlap_group_key or f"entry:{e.id}"

        if e.record_stage in {"identified", "accepted", "implemented", "verified"}:
            pipeline_seen_groups[grp] = max(pipeline_seen_groups.get(grp, ZERO), exp_m)
        if e.record_stage in {"accepted", "implemented", "verified"}:
            accepted_seen_groups[grp] = max(accepted_seen_groups.get(grp, ZERO), exp_m)
        if e.record_stage == "simulated":
            # Take peak scenario benchmark to avoid stacking mutually hypothetical scenarios.
            total_simulated = max(total_simulated, sim_m)
        if e.record_stage in {"implemented", "verified"}:
            total_impl_expected += exp_m
            if e.verification_status in {"verified", "partial"}:
                total_verified_realized += real_d
                total_observed_runrate += obs_m

        # Provider / service breakdown
        verif_real = real_d if e.verification_status in {"verified", "partial"} else ZERO
        p_b = by_prov.setdefault(e.provider_key, {"expected": ZERO, "realized": ZERO, "count": 0})
        p_b["expected"] += exp_m if e.record_stage != "rejected" else ZERO
        p_b["realized"] += verif_real
        p_b["count"] += 1

        s_k = (e.provider_key, e.service_name)
        s_b = by_svc.setdefault(s_k, {"expected": ZERO, "realized": ZERO, "count": 0})
        s_b["expected"] += exp_m if e.record_stage != "rejected" else ZERO
        s_b["realized"] += verif_real
        s_b["count"] += 1

        # Daily savings over time strictly from measured/verified verification points
        if e.record_stage in {"implemented", "verified"} and e.daily_verification_series:
            daily_exp = q6(exp_m / Decimal("30"))
            for pt in e.daily_verification_series:
                try:
                    dt = date.fromisoformat(str(pt["usage_date"]))
                    ds = Decimal(str(pt["daily_savings"]))
                except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
                    logging.getLogger("cloudpulse.optimization").debug(
                        "skipping_malformed_verification_point", exc_info=exc
                    )
                    continue
                dbkt = daily_buckets.setdefault(dt, {"expected": ZERO, "realized": ZERO})
                dbkt["expected"] += daily_exp
                dbkt["realized"] += max(ZERO, ds)

    total_identified = q6(sum(pipeline_seen_groups.values(), ZERO))
    total_accepted = q6(sum(accepted_seen_groups.values(), ZERO))
    total_simulated = q6(total_simulated)
    total_impl_expected = q6(total_impl_expected)
    total_verified_realized = q6(total_verified_realized)
    total_observed_runrate = q6(total_observed_runrate)

    overall_realization: Decimal | None = None
    if total_impl_expected > ZERO:
        overall_realization = ((total_observed_runrate / total_impl_expected) * HUNDRED).quantize(
            Decimal("0.01")
        )

    return SavingsLedgerSummary(
        currency=currency,
        total_identified_monthly_savings=total_identified,
        total_accepted_monthly_savings=total_accepted,
        total_simulated_monthly_savings=total_simulated,
        total_implemented_expected_monthly=total_impl_expected,
        total_verified_realized_to_date=total_verified_realized,
        total_observed_monthly_runrate_savings=total_observed_runrate,
        overall_realization_pct=overall_realization,
        counts_by_stage=counts_stage,
        counts_by_verification_status=counts_verif,
        by_provider=[
            LedgerProviderBreakdown(
                provider_key=k,
                expected_monthly_savings=q6(v["expected"]),
                realized_savings_to_date=q6(v["realized"]),
                entry_count=v["count"],
            )
            for k, v in sorted(by_prov.items(), key=lambda x: x[1]["expected"], reverse=True)
        ],
        by_service=[
            LedgerServiceBreakdown(
                provider_key=k[0],
                service_name=k[1],
                expected_monthly_savings=q6(v["expected"]),
                realized_savings_to_date=q6(v["realized"]),
                entry_count=v["count"],
            )
            for k, v in sorted(by_svc.items(), key=lambda x: x[1]["expected"], reverse=True)[:15]
        ],
        savings_over_time=[
            LedgerTimeBucket(
                usage_date=dt,
                daily_expected_savings=q6(v["expected"]),
                daily_realized_savings=q6(v["realized"]),
            )
            for dt, v in sorted(daily_buckets.items())
        ],
        double_count_protection_note=(
            "Identified/accepted pipeline totals deduplicate shared overlap_group_key groups; "
            "simulated scenarios report peak non-stacking benchmark; verified totals count ONLY "
            "entries with >=7 post-action billing days achieving verified or partial attribution."
        ),
    )


async def list_savings_ledger(
    session: AsyncSession,
    tenant: TenantContext,
    *,
    record_stage: str | None = None,
    verification_status: str | None = None,
    provider_key: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> SavingsLedgerListResponse:
    currency = await repository.get_org_reporting_currency(session, tenant.organization_id)
    all_entries = await repository.list_all_ledger_entries(
        session, organization_id=tenant.organization_id
    )
    summary = _compute_ledger_summary(all_entries, currency)
    filtered = [
        e
        for e in all_entries
        if (not record_stage or e.record_stage == record_stage)
        and (not verification_status or e.verification_status == verification_status)
        and (not provider_key or e.provider_key == provider_key)
    ]
    paged = filtered[offset : offset + limit]
    return SavingsLedgerListResponse(
        summary=summary,
        items=[_to_ledger_out(e) for e in paged],
        total_count=len(filtered),
        limit=limit,
        offset=offset,
    )


async def get_ledger_detail(
    session: AsyncSession, tenant: TenantContext, ledger_id: uuid.UUID
) -> SavingsLedgerDetailResponse:
    entry = await repository.get_ledger_entry(
        session, organization_id=tenant.organization_id, ledger_id=ledger_id
    )
    if entry is None:
        raise NotFoundError("Savings ledger entry not found.")

    rec_out = None
    if entry.recommendation_id:
        rec = await intelligence_repo.get_recommendation(
            session, organization_id=tenant.organization_id, rec_id=entry.recommendation_id
        )
        if rec:
            rec_out = _to_opportunity_out(rec)
    scen_out = None
    if entry.scenario_id:
        scen = await repository.get_simulation_scenario(
            session, organization_id=tenant.organization_id, scenario_id=entry.scenario_id
        )
        if scen:
            scen_out = _to_scenario_out(scen)

    return SavingsLedgerDetailResponse(
        entry=_to_ledger_out(entry),
        recommendation=rec_out,
        scenario=scen_out,
    )


async def reevaluate_ledger_entry(
    session: AsyncSession, tenant: TenantContext, ledger_id: uuid.UUID
) -> SavingsLedgerEntryOut:
    await repository.acquire_org_advisory_lock(
        session, tenant.organization_id, f"ledger:{ledger_id}"
    )
    entry = await repository.get_ledger_entry(
        session, organization_id=tenant.organization_id, ledger_id=ledger_id
    )
    if entry is None:
        raise NotFoundError("Savings ledger entry not found.")

    if entry.record_stage not in {"implemented", "verified"}:
        raise BadRequestError(
            "Counterfactual verification requires the recommendation to be in 'implemented' state."
        )

    rec = None
    if entry.recommendation_id:
        rec = await intelligence_repo.get_recommendation(
            session, organization_id=tenant.organization_id, rec_id=entry.recommendation_id
        )

    await _run_counterfactual_eval(
        session, organization_id=tenant.organization_id, entry=entry, rec=rec
    )
    await audit_service.record_event(
        session,
        organization_id=tenant.organization_id,
        actor_user_id=tenant.user.id,
        action="savings_ledger.reevaluated",
        resource_type="savings_ledger",
        resource_id=str(entry.id),
        ip_address=tenant.ip_address,
        user_agent=tenant.user_agent,
        details={
            "verification_status": entry.verification_status,
            "realized_savings_to_date": str(entry.realized_savings_to_date),
            "confounding_flags": entry.confounding_flags,
        },
    )
    await session.flush()
    await session.refresh(entry)
    out = _to_ledger_out(entry)
    await session.commit()
    return out
