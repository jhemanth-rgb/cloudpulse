"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookmarkPlus,
  CheckCircle2,
  Eye,
  Filter,
  Info,
  Play,
  RefreshCw,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import type { EChartsCoreOption } from "echarts/core";
import { PulseChart } from "@/components/charts/PulseChart";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/states/EmptyState";
import { ErrorBanner } from "@/components/states/ErrorBanner";
import { LoadingState } from "@/components/states/LoadingState";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  OptimizationDetailResponse,
  OptimizationEvaluateResponse,
  OptimizationListResponse,
  OptimizationOpportunityOut,
  OptimizationPortfolioSummary,
  ScenarioListResponse,
  ScenarioOut,
  SimulationResultResponse,
} from "@/lib/types";

function fmtMoney(val: string | number | null | undefined, currency = "USD"): string {
  if (val === null || val === undefined) return "—";
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

const PROVENANCE_BADGE: Record<string, string> = {
  telemetry_supported: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  provider_verified: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  provider_metadata: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  billing_supported: "border-indigo-500/30 bg-indigo-500/10 text-indigo-300",
  billing_only: "border-amber-500/30 bg-amber-500/10 text-amber-300",
};

const CATEGORY_LABELS: Record<string, string> = {
  compute_rightsizing: "Compute Rightsizing",
  idle_resource: "Idle / Orphaned Resource",
  storage_tier: "Storage Tier",
  nonprod_scheduling: "Non-Prod Scheduling",
  commitment_coverage: "Commitment Coverage",
  service_alternative: "Service Alternative",
  unusual_recurring_pattern: "Recurring Pattern",
  unusual_service_spend: "Unusual Service Spend",
};

const STATUS_BADGE: Record<string, string> = {
  open: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  triaged: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  accepted: "border-indigo-500/30 bg-indigo-500/10 text-indigo-300",
  in_progress: "border-cyan-500/30 bg-cyan-500/10 text-cyan-300",
  implemented: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  verified: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  rejected: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  dismissed: "border-rose-500/30 bg-rose-500/10 text-rose-300",
};

export default function OptimizationStudioPage() {
  const { accessToken, activeOrgId, costBasis, hasPermission, isDemo } = useAuth();
  const canTriage = hasPermission("waste:triage");

  const [tab, setTab] = useState<"opportunities" | "simulator">("opportunities");
  const [summary, setSummary] = useState<OptimizationPortfolioSummary | null>(null);
  const [items, setItems] = useState<OptimizationOpportunityOut[]>([]);
  const [scenarios, setScenarios] = useState<ScenarioOut[]>([]);
  const [detail, setDetail] = useState<OptimizationDetailResponse | null>(null);

  // Opportunity filters
  const [categoryFilter, setCategoryFilter] = useState("");
  const [confidenceFilter, setConfidenceFilter] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");

  // Simulator controls
  const [selectedRecIds, setSelectedRecIds] = useState<string[]>([]);
  const [basePeriodDays, setBasePeriodDays] = useState(30);
  const [simProvider, setSimProvider] = useState("");
  const [rightsizingAdoptionPct, setRightsizingAdoptionPct] = useState(25);
  const [rightsizingDiscountPct, setRightsizingDiscountPct] = useState(25);
  const [nonprodSchedulePct, setNonprodSchedulePct] = useState(50);
  const [storageShiftPct, setStorageShiftPct] = useState(50);
  const [commitmentPct, setCommitmentPct] = useState(40);
  const [commitmentTerm, setCommitmentTerm] = useState<"1yr_no_upfront" | "1yr_all_upfront">(
    "1yr_no_upfront"
  );
  const [growthPct, setGrowthPct] = useState(0);
  const [scenarioName, setScenarioName] = useState("");
  const [simResult, setSimResult] = useState<SimulationResultResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [savingScenario, setSavingScenario] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const buildSimBody = useCallback(
    (includeName = false) => ({
      ...(includeName && scenarioName.trim() ? { name: scenarioName.trim() } : {}),
      base_period_days: basePeriodDays,
      cost_metric: costBasis,
      provider_key: simProvider || null,
      selected_rec_ids: selectedRecIds,
      rightsizing_adoption_pct: rightsizingAdoptionPct,
      rightsizing_discount_pct: rightsizingDiscountPct,
      storage_tier_shift_pct: storageShiftPct,
      nonprod_schedule_reduction_pct: nonprodSchedulePct,
      commitment_coverage_pct: commitmentPct,
      commitment_term: commitmentTerm,
      workload_growth_pct: growthPct,
    }),
    [
      basePeriodDays,
      commitmentPct,
      commitmentTerm,
      costBasis,
      growthPct,
      nonprodSchedulePct,
      rightsizingAdoptionPct,
      rightsizingDiscountPct,
      scenarioName,
      selectedRecIds,
      simProvider,
      storageShiftPct,
    ]
  );

  const loadData = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "100" });
      if (categoryFilter) qs.set("optimization_category", categoryFilter);
      if (confidenceFilter) qs.set("confidence_tier", confidenceFilter);
      if (providerFilter) qs.set("provider_key", providerFilter);
      if (statusFilter) qs.set("status", statusFilter);

      const [recRes, scenRes] = await Promise.all([
        apiRequest<OptimizationListResponse>(`/api/v1/optimization/recommendations?${qs.toString()}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<ScenarioListResponse>("/api/v1/optimization/scenarios?limit=20", {
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);
      setSummary(recRes.summary);
      setItems(recRes.items);
      setScenarios(scenRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Optimization Studio.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId, categoryFilter, confidenceFilter, providerFilter, statusFilter]);

  const runSimulation = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setSimulating(true);
    setError(null);
    try {
      const res = await apiRequest<SimulationResultResponse>("/api/v1/optimization/simulate", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify(buildSimBody(false)),
      });
      setSimResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to execute scenario simulation.");
    } finally {
      setSimulating(false);
    }
  }, [accessToken, activeOrgId, buildSimBody]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (tab === "simulator" && !simResult && accessToken && activeOrgId) {
      void runSimulation();
    }
  }, [tab, simResult, accessToken, activeOrgId, runSimulation]);

  const handleEvaluate = async () => {
    if (!accessToken || !activeOrgId) return;
    setScanning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<OptimizationEvaluateResponse>("/api/v1/optimization/evaluate", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({ provider_key: providerFilter || null }),
      });
      setNotice(
        `Evaluated ${res.rules_evaluated.length} optimization rules; upserted ${res.recommendations_upserted} findings.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run optimization evaluation.");
    } finally {
      setScanning(false);
    }
  };

  const handleLifecycle = async (recId: string, nextStatus: string) => {
    if (!accessToken || !activeOrgId) return;
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/optimization/recommendations/${recId}`, {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          status: nextStatus,
          ...(nextStatus === "rejected" ? { rejected_reason: "Rejected during FinOps review" } : {}),
        }),
      });
      setNotice(
        nextStatus === "implemented"
          ? "Recommendation marked implemented and immutable 14-day baseline snapshotted in Savings Ledger."
          : `Recommendation transitioned to '${nextStatus}'.`
      );
      await loadData();
      if (detail?.recommendation.id === recId) {
        const refreshed = await apiRequest<OptimizationDetailResponse>(
          `/api/v1/optimization/recommendations/${recId}`,
          { accessToken, organizationId: activeOrgId }
        );
        setDetail(refreshed);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lifecycle update failed.");
    }
  };

  const handleInspect = async (recId: string) => {
    if (!accessToken || !activeOrgId) return;
    try {
      const d = await apiRequest<OptimizationDetailResponse>(
        `/api/v1/optimization/recommendations/${recId}`,
        { accessToken, organizationId: activeOrgId }
      );
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load evidence details.");
    }
  };

  const handleSaveScenario = async () => {
    if (!accessToken || !activeOrgId || !scenarioName.trim()) {
      setError("Enter a scenario name before saving a baseline comparison.");
      return;
    }
    setSavingScenario(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await apiRequest<ScenarioOut>("/api/v1/optimization/scenarios", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify(buildSimBody(true)),
      });
      setScenarioName("");
      setNotice(
        `Saved scenario '${saved.name}' (hash ${saved.reproducibility_hash.slice(0, 12)}) and recorded simulated benchmark in Savings Ledger.`
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save scenario.");
    } finally {
      setSavingScenario(false);
    }
  };

  const toggleRecForSim = (id: string) => {
    setSelectedRecIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const simulationChartOption = useMemo<EChartsCoreOption | null>(() => {
    if (!simResult || !simResult.has_baseline_data) return null;
    const provLabels = simResult.provider_breakdown.map((p) => p.key.toUpperCase());
    const baseSeries = simResult.provider_breakdown.map((p) => Number(p.baseline_effective));
    const projSeries = simResult.provider_breakdown.map((p) => Number(p.projected_effective));

    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { data: ["Baseline Monthly (Immutable)", "Simulated Optimized"], textStyle: { color: "#CBD5E1" } },
      grid: { left: 60, right: 24, top: 40, bottom: 32 },
      xAxis: {
        type: "category",
        data: provLabels,
        axisLabel: { color: "#94A3B8" },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(148,163,184,0.12)" } },
      },
      series: [
        {
          name: "Baseline Monthly (Immutable)",
          type: "bar",
          data: baseSeries,
          itemStyle: { color: "#475569", borderRadius: [4, 4, 0, 0] },
        },
        {
          name: "Simulated Optimized",
          type: "bar",
          data: projSeries,
          itemStyle: { color: "#38BDF8", borderRadius: [4, 4, 0, 0] },
        },
      ],
    };
  }, [simResult]);

  const detailCostChart = useMemo<EChartsCoreOption | null>(() => {
    if (!detail || detail.recent_daily_costs.length === 0) return null;
    const ordered = [...detail.recent_daily_costs].reverse();
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 52, right: 16, top: 20, bottom: 28 },
      xAxis: {
        type: "category",
        data: ordered.map((d) => d.usage_date),
        axisLabel: { color: "#94A3B8", fontSize: 10 },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(148,163,184,0.12)" } },
      },
      series: [
        {
          name: "Effective Cost",
          type: "line",
          smooth: true,
          data: ordered.map((d) => Number(d.effective_cost)),
          itemStyle: { color: "#38BDF8" },
          areaStyle: { color: "rgba(56,189,248,0.12)" },
        },
      ],
    };
  }, [detail]);

  const currency = summary?.currency ?? "USD";

  return (
    <AppShell>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">Optimization Studio</h1>
            <p className="text-sm text-slate-400">
              Evidence-backed recommendations, overlap protection, and non-destructive What-If simulation.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setTab("opportunities")}
              className={`rounded-md border px-3 py-1.5 text-xs font-medium transition ${
                tab === "opportunities"
                  ? "border-sky-400/50 bg-sky-500/15 text-sky-300"
                  : "border-white/[0.08] bg-[#111722] text-slate-300 hover:bg-white/[0.04]"
              }`}
            >
              Opportunities ({summary?.total_opportunities ?? 0})
            </button>
            <button
              type="button"
              onClick={() => setTab("simulator")}
              className={`flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition ${
                tab === "simulator"
                  ? "border-sky-400/50 bg-sky-500/15 text-sky-300"
                  : "border-white/[0.08] bg-[#111722] text-slate-300 hover:bg-white/[0.04]"
              }`}
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Scenario Simulator
              {selectedRecIds.length > 0 && (
                <span className="rounded bg-sky-500/20 px-1.5 py-0.5 font-mono text-[10px] text-sky-200">
                  {selectedRecIds.length}
                </span>
              )}
            </button>
            {!isDemo && (
              <button
                type="button"
                onClick={handleEvaluate}
                disabled={scanning}
                className="flex items-center gap-1.5 rounded-md bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:opacity-60"
              >
                <Sparkles className={`h-3.5 w-3.5 ${scanning ? "animate-pulse" : ""}`} />
                {scanning ? "Evaluating..." : "Run Optimization Scan"}
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadData()}
              className="rounded-md border border-white/[0.08] bg-[#111722] p-1.5 text-slate-300 hover:bg-white/[0.05]"
              aria-label="Refresh optimization data"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
          </div>
        </div>

        {!canTriage && (
          <div className="flex items-center gap-2 rounded-lg border border-sky-500/20 bg-sky-500/5 px-4 py-2.5 text-xs text-sky-200">
            <Info className="h-4 w-4 shrink-0 text-sky-400" />
            Read-only access active: you can inspect evidence and run ephemeral What-If simulations. Accepting, implementing, or saving scenarios requires Analyst or Admin permissions.
          </div>
        )}

        {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}
        {notice && (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
            <span>{notice}</span>
          </div>
        )}

        {loading ? (
          <LoadingState label="Loading Optimization Studio..." />
        ) : (
          <>
            {/* Portfolio Summary KPIs */}
            {summary && (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
                <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                  <p className="text-xs font-medium text-slate-400">Non-Overlapping Monthly Potential</p>
                  <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-emerald-400">
                    {fmtMoney(summary.total_non_overlapping_monthly_savings, currency)}
                  </p>
                  <p className="mt-1 font-mono text-[11px] tabular-nums text-slate-400">
                    Annualized: {fmtMoney(summary.total_non_overlapping_annual_savings, currency)}/yr
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                  <p className="text-xs font-medium text-slate-400">Overlap Protection Deducted</p>
                  <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-amber-300">
                    {fmtMoney(summary.overlap_deduction_amount, currency)}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-400">
                    Raw unadjusted: <span className="font-mono">{fmtMoney(summary.total_raw_monthly_savings, currency)}</span>
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                  <p className="text-xs font-medium text-slate-400">Active Findings</p>
                  <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-slate-100">
                    {summary.total_opportunities}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-400">
                    {summary.calculable_opportunities} with calculable financial impact
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                  <p className="text-xs font-medium text-slate-400">Data Freshness</p>
                  <p className="mt-1 text-xs font-medium text-slate-200">{summary.data_freshness}</p>
                  <p className="mt-2 text-[11px] text-slate-500">
                    Read-only analysis; zero infrastructure mutations
                  </p>
                </div>
              </div>
            )}

            {summary && (
              <div className="flex items-start gap-2.5 rounded-lg border border-amber-500/20 bg-amber-500/5 px-4 py-2.5 text-xs text-amber-200/90">
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <span>{summary.savings_disclosure}</span>
              </div>
            )}

            {tab === "opportunities" ? (
              <div className="space-y-4">
                {/* Filter bar */}
                <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.08] bg-[#111722] p-3">
                  <div className="flex items-center gap-1.5 text-xs text-slate-400">
                    <Filter className="h-3.5 w-3.5" />
                    <span>Filters</span>
                  </div>
                  <select
                    aria-label="Filter by optimization category"
                    value={categoryFilter}
                    onChange={(e) => setCategoryFilter(e.target.value)}
                    className="rounded-md border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                  >
                    <option value="">All Categories</option>
                    {Object.entries(CATEGORY_LABELS).map(([k, lbl]) => (
                      <option key={k} value={k}>
                        {lbl}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label="Filter by confidence tier"
                    value={confidenceFilter}
                    onChange={(e) => setConfidenceFilter(e.target.value)}
                    className="rounded-md border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                  >
                    <option value="">All Confidence Tiers</option>
                    <option value="high_telemetry">High (Telemetry)</option>
                    <option value="medium_advisor">Medium (Metadata/Advisor)</option>
                    <option value="low_billing_only">Low (Billing Only)</option>
                  </select>
                  <select
                    aria-label="Filter by provider"
                    value={providerFilter}
                    onChange={(e) => setProviderFilter(e.target.value)}
                    className="rounded-md border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                  >
                    <option value="">All Providers</option>
                    <option value="aws">AWS</option>
                    <option value="azure">Azure</option>
                    <option value="gcp">GCP</option>
                    <option value="multi_cloud">Multi-Cloud</option>
                  </select>
                  <select
                    aria-label="Filter by lifecycle status"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="rounded-md border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                  >
                    <option value="">All Statuses</option>
                    <option value="open">Open</option>
                    <option value="accepted">Accepted</option>
                    <option value="in_progress">In Progress</option>
                    <option value="implemented">Implemented</option>
                    <option value="verified">Verified</option>
                    <option value="rejected">Rejected</option>
                  </select>
                </div>

                {items.length === 0 ? (
                  <EmptyState
                    icon={<Sparkles className="h-6 w-6" />}
                    title="No optimization recommendations found"
                    description="Upload normalized cloud billing files and click 'Run Optimization Scan' above to evaluate evidence-backed optimization opportunities."
                  />
                ) : (
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                    <div className={`${detail ? "lg:col-span-7" : "lg:col-span-12"} space-y-3`}>
                      {items.map((rec) => {
                        const provCls =
                          PROVENANCE_BADGE[rec.evidence_source] ??
                          "border-amber-500/30 bg-amber-500/10 text-amber-300";
                        const stCls =
                          STATUS_BADGE[rec.status] ??
                          "border-slate-500/30 bg-slate-500/10 text-slate-300";
                        const checked = selectedRecIds.includes(rec.id);
                        return (
                          <div
                            key={rec.id}
                            className="rounded-xl border border-white/[0.08] bg-[#111722] p-4 transition hover:border-white/[0.16]"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-3">
                              <div className="space-y-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className={`rounded border px-2 py-0.5 text-[11px] font-medium ${provCls}`}>
                                    {rec.evidence_provenance_label}
                                  </span>
                                  <span className="rounded border border-white/[0.1] bg-[#0B0F14] px-2 py-0.5 text-[11px] text-slate-300">
                                    {CATEGORY_LABELS[rec.optimization_category] ?? rec.optimization_category}
                                  </span>
                                  <span className={`rounded border px-2 py-0.5 text-[11px] capitalize ${stCls}`}>
                                    {rec.status}
                                  </span>
                                  <span className="font-mono text-[11px] text-slate-400">
                                    Conf {(Number(rec.confidence_score) * 100).toFixed(0)}% · {rec.implementation_complexity} effort · {rec.risk_level} risk
                                  </span>
                                </div>
                                <h3 className="text-sm font-semibold text-slate-100">{rec.title}</h3>
                                <p className="text-xs text-slate-400">
                                  {rec.provider_key.toUpperCase()} · {rec.service_name}
                                  {rec.resource_id ? ` · ${rec.resource_id}` : ""}
                                </p>
                              </div>

                              <div className="text-right">
                                {rec.impact_calculable ? (
                                  <>
                                    <p className="font-mono text-lg font-semibold tabular-nums text-emerald-400">
                                      {fmtMoney(rec.overlap_adjusted_monthly_savings, rec.currency)}/mo
                                    </p>
                                    <p className="font-mono text-[11px] tabular-nums text-slate-400">
                                      {fmtMoney(rec.estimated_annual_savings, rec.currency)}/yr
                                    </p>
                                    {Number(rec.overlap_adjusted_monthly_savings) <
                                      Number(rec.estimated_monthly_savings) && (
                                      <p className="text-[10px] text-amber-300">
                                        Overlap capped from {fmtMoney(rec.estimated_monthly_savings, rec.currency)}
                                      </p>
                                    )}
                                  </>
                                ) : (
                                  <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-200">
                                    Investigation Only (Non-Calculable)
                                  </span>
                                )}
                              </div>
                            </div>

                            <p className="mt-2.5 text-xs leading-relaxed text-slate-300">
                              {rec.explanation}
                            </p>

                            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-3">
                              <div className="flex flex-wrap items-center gap-2">
                                {rec.impact_calculable && (
                                  <label className="flex cursor-pointer items-center gap-1.5 rounded border border-white/[0.08] bg-[#0B0F14] px-2.5 py-1 text-xs text-slate-300 hover:border-sky-400/40">
                                    <input
                                      type="checkbox"
                                      checked={checked}
                                      onChange={() => toggleRecForSim(rec.id)}
                                      className="accent-sky-400"
                                    />
                                    Include in Simulator
                                  </label>
                                )}
                                <button
                                  type="button"
                                  onClick={() => void handleInspect(rec.id)}
                                  className="flex items-center gap-1 rounded border border-white/[0.08] bg-[#0B0F14] px-2.5 py-1 text-xs text-slate-200 hover:bg-white/[0.05]"
                                >
                                  <Eye className="h-3.5 w-3.5 text-sky-400" />
                                  Inspect Evidence
                                </button>
                              </div>

                              {canTriage && (
                                <div className="flex flex-wrap items-center gap-1.5">
                                  {rec.status === "open" || rec.status === "triaged" ? (
                                    <button
                                      type="button"
                                      onClick={() => void handleLifecycle(rec.id, "accepted")}
                                      className="rounded border border-indigo-500/30 bg-indigo-500/15 px-2.5 py-1 text-xs font-medium text-indigo-200 hover:bg-indigo-500/25"
                                    >
                                      Accept
                                    </button>
                                  ) : null}
                                  {rec.status !== "implemented" &&
                                  rec.status !== "verified" &&
                                  rec.status !== "rejected" ? (
                                    <button
                                      type="button"
                                      onClick={() => void handleLifecycle(rec.id, "implemented")}
                                      className="rounded border border-emerald-500/30 bg-emerald-500/15 px-2.5 py-1 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25"
                                    >
                                      Mark Implemented
                                    </button>
                                  ) : null}
                                  {rec.status !== "rejected" && rec.status !== "verified" ? (
                                    <button
                                      type="button"
                                      onClick={() => void handleLifecycle(rec.id, "rejected")}
                                      className="flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2.5 py-1 text-xs text-rose-200 hover:bg-rose-500/20"
                                    >
                                      <XCircle className="h-3 w-3" />
                                      Reject
                                    </button>
                                  ) : null}
                                </div>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {/* Evidence Inspector Panel */}
                    {detail && (
                      <div className="lg:col-span-5">
                        <div className="sticky top-4 space-y-4 rounded-xl border border-sky-400/20 bg-[#111722] p-5">
                          <div className="flex items-start justify-between gap-2">
                            <div>
                              <span className="text-[11px] font-semibold uppercase tracking-wider text-sky-400">
                                Evidence Inspector
                              </span>
                              <h3 className="text-sm font-semibold text-slate-100">
                                {detail.recommendation.title}
                              </h3>
                            </div>
                            <button
                              type="button"
                              onClick={() => setDetail(null)}
                              aria-label="Close evidence inspector"
                              className="rounded p-1 text-slate-400 hover:bg-white/[0.06] hover:text-slate-100"
                            >
                              <X className="h-4 w-4" />
                            </button>
                          </div>

                          <div className="space-y-2 rounded-lg border border-white/[0.06] bg-[#0B0F14] p-3 text-xs">
                            <p className="font-medium text-slate-200">Calculation Methodology</p>
                            <p className="text-slate-400">{detail.recommendation.calculation_methodology}</p>
                            {detail.recommendation.assumptions.length > 0 && (
                              <>
                                <p className="pt-1 font-medium text-slate-200">Assumptions</p>
                                <ul className="list-disc space-y-1 pl-4 text-slate-400">
                                  {detail.recommendation.assumptions.map((a, idx) => (
                                    <li key={idx}>{a}</li>
                                  ))}
                                </ul>
                              </>
                            )}
                            <p className="pt-1 font-medium text-slate-200">Operational Impact & Limitations</p>
                            <p className="text-slate-400">{detail.recommendation.operational_impact}</p>
                            <p className="text-amber-300/90">{detail.recommendation.limitations}</p>
                            <p className="pt-1 font-medium text-slate-200">Recommended Verification Step</p>
                            <p className="text-sky-300/90">{detail.recommendation.next_investigation}</p>
                          </div>

                          {detailCostChart && (
                            <div className="rounded-lg border border-white/[0.06] bg-[#0B0F14] p-3">
                              <p className="mb-1 text-xs font-medium text-slate-300">
                                Recent Observed Daily Spend
                              </p>
                              <PulseChart
                                option={detailCostChart}
                                ariaDescription="Recent daily effective cost history for selected recommendation"
                                height={170}
                              />
                            </div>
                          )}

                          <div className="rounded-lg border border-white/[0.06] bg-[#0B0F14] p-3">
                            <p className="mb-1.5 text-xs font-medium text-slate-300">
                              Raw Evidence Payload
                            </p>
                            <pre className="max-h-40 overflow-auto font-mono text-[11px] text-slate-400">
                              {JSON.stringify(detail.recommendation.supporting_evidence, null, 2)}
                            </pre>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ) : (
              /* Simulator Workspace */
              <div className="space-y-6">
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
                  {/* Levers Column */}
                  <div className="space-y-4 rounded-xl border border-white/[0.08] bg-[#111722] p-5 lg:col-span-5">
                    <div className="flex items-center justify-between">
                      <h2 className="text-sm font-semibold text-slate-100">Optimization Levers</h2>
                      <span className="font-mono text-[11px] text-slate-400">
                        {selectedRecIds.length} rec(s) attached
                      </span>
                    </div>

                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="mb-1 block text-xs text-slate-400">Baseline Window</label>
                        <select
                          value={basePeriodDays}
                          onChange={(e) => setBasePeriodDays(Number(e.target.value))}
                          className="w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                        >
                          <option value={14}>Last 14 Days</option>
                          <option value={30}>Last 30 Days</option>
                          <option value={60}>Last 60 Days</option>
                          <option value={90}>Last 90 Days</option>
                        </select>
                      </div>
                      <div>
                        <label className="mb-1 block text-xs text-slate-400">Provider Scope</label>
                        <select
                          value={simProvider}
                          onChange={(e) => setSimProvider(e.target.value)}
                          className="w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                        >
                          <option value="">All Providers</option>
                          <option value="aws">AWS</option>
                          <option value="azure">Azure</option>
                          <option value="gcp">GCP</option>
                        </select>
                      </div>
                    </div>

                    <div>
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">Compute Rightsizing Adoption</span>
                        <span className="font-mono text-sky-300">{rightsizingAdoptionPct}% (at {rightsizingDiscountPct}% off)</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        step={5}
                        value={rightsizingAdoptionPct}
                        onChange={(e) => setRightsizingAdoptionPct(Number(e.target.value))}
                        className="mt-1 w-full accent-sky-400"
                      />
                    </div>

                    <div>
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">Rightsizing Target Unit Discount</span>
                        <span className="font-mono text-sky-300">{rightsizingDiscountPct}%</span>
                      </div>
                      <input
                        type="range"
                        min={10}
                        max={50}
                        step={5}
                        value={rightsizingDiscountPct}
                        onChange={(e) => setRightsizingDiscountPct(Number(e.target.value))}
                        className="mt-1 w-full accent-sky-400"
                      />
                    </div>

                    <div>
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">Non-Prod Off-Hours Schedule</span>
                        <span className="font-mono text-sky-300">{nonprodSchedulePct}%</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={75}
                        step={5}
                        value={nonprodSchedulePct}
                        onChange={(e) => setNonprodSchedulePct(Number(e.target.value))}
                        className="mt-1 w-full accent-sky-400"
                      />
                    </div>

                    <div>
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">Storage Tier Shift Coverage</span>
                        <span className="font-mono text-sky-300">{storageShiftPct}%</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        step={5}
                        value={storageShiftPct}
                        onChange={(e) => setStorageShiftPct(Number(e.target.value))}
                        className="mt-1 w-full accent-sky-400"
                      />
                    </div>

                    <div>
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">Commitment Coverage Target</span>
                        <span className="font-mono text-sky-300">{commitmentPct}%</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={90}
                        step={5}
                        value={commitmentPct}
                        onChange={(e) => setCommitmentPct(Number(e.target.value))}
                        className="mt-1 w-full accent-sky-400"
                      />
                      <select
                        aria-label="Commitment term"
                        value={commitmentTerm}
                        onChange={(e) =>
                          setCommitmentTerm(e.target.value as "1yr_no_upfront" | "1yr_all_upfront")
                        }
                        className="mt-2 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
                      >
                        <option value="1yr_no_upfront">1-Yr No-Upfront (~28% Effective & Billed)</option>
                        <option value="1yr_all_upfront">1-Yr All-Upfront (~38% Effective; Month-1 Billed spike)</option>
                      </select>
                    </div>

                    <div>
                      <div className="flex justify-between text-xs">
                        <span className="text-slate-300">Projected Workload Growth</span>
                        <span className="font-mono text-amber-300">{growthPct >= 0 ? `+${growthPct}%` : `${growthPct}%`}</span>
                      </div>
                      <input
                        type="range"
                        min={-30}
                        max={100}
                        step={5}
                        value={growthPct}
                        onChange={(e) => setGrowthPct(Number(e.target.value))}
                        className="mt-1 w-full accent-amber-400"
                      />
                    </div>

                    <button
                      type="button"
                      onClick={() => void runSimulation()}
                      disabled={simulating}
                      className="flex w-full items-center justify-center gap-1.5 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:opacity-60"
                    >
                      <Play className="h-3.5 w-3.5" />
                      {simulating ? "Simulating..." : "Run What-If Simulation"}
                    </button>

                    {canTriage && (
                      <div className="flex gap-2 border-t border-white/[0.06] pt-3">
                        <input
                          type="text"
                          value={scenarioName}
                          onChange={(e) => setScenarioName(e.target.value)}
                          placeholder="Scenario name (e.g., Q1 Commitments + Dev Park)"
                          className="flex-1 rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 placeholder-slate-500"
                        />
                        <button
                          type="button"
                          onClick={handleSaveScenario}
                          disabled={savingScenario}
                          className="flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-60"
                        >
                          <BookmarkPlus className="h-3.5 w-3.5" />
                          Save
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Results Column */}
                  <div className="space-y-4 lg:col-span-7">
                    {!simResult ? (
                      <LoadingState label="Running financial simulation..." />
                    ) : !simResult.has_baseline_data ? (
                      <EmptyState
                        icon={<SlidersHorizontal className="h-6 w-6" />}
                        title="No baseline billing data to simulate"
                        description="Upload billing files first so CLOUDPULSE can anchor What-If scenarios to actual normalized expenditure."
                        actionLabel="Go to Billing Imports"
                        actionHref="/imports"
                      />
                    ) : (
                      <>
                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                            <p className="text-xs text-slate-400">Baseline Run-Rate (Immutable)</p>
                            <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-slate-200">
                              {fmtMoney(simResult.baseline_monthly_effective, simResult.currency)}/mo
                            </p>
                            <p className="font-mono text-[11px] text-slate-500">
                              Billed: {fmtMoney(simResult.baseline_monthly_billed, simResult.currency)}
                            </p>
                          </div>
                          <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                            <p className="text-xs text-slate-400">Projected Effective Run-Rate</p>
                            <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-sky-300">
                              {fmtMoney(simResult.projected_monthly_effective, simResult.currency)}/mo
                            </p>
                            <p className="font-mono text-[11px] text-slate-400">
                              Billed: {fmtMoney(simResult.projected_monthly_billed, simResult.currency)}
                            </p>
                          </div>
                          <div className="rounded-xl border border-emerald-500/25 bg-[#111722] p-4">
                            <p className="text-xs text-slate-400">Simulated Net Impact</p>
                            <p className="mt-1 font-mono text-lg font-semibold tabular-nums text-emerald-400">
                              {fmtMoney(simResult.estimated_monthly_savings, simResult.currency)}/mo
                            </p>
                            <p className="font-mono text-[11px] text-slate-400">
                              {simResult.reduction_pct}% reduction · Hash {simResult.reproducibility_hash.slice(0, 10)}
                            </p>
                          </div>
                        </div>

                        {simulationChartOption && (
                          <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                              Baseline vs. Optimized Effective Spend by Provider
                            </h3>
                            <PulseChart
                              option={simulationChartOption}
                              ariaDescription="Baseline monthly effective spend versus simulated optimized spend by cloud provider"
                              height={250}
                            />
                          </div>
                        )}

                        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                          <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                            <h3 className="mb-2 text-xs font-semibold text-slate-200">
                              Sequential Lever Breakdown
                            </h3>
                            <div className="space-y-2 text-xs">
                              {simResult.lever_impacts.map((lv) => (
                                <div
                                  key={lv.lever}
                                  className="flex items-center justify-between border-b border-white/[0.05] pb-1.5"
                                >
                                  <span className="text-slate-300">{lv.description}</span>
                                  <span className="font-mono tabular-nums text-sky-300">
                                    {fmtMoney(lv.monthly_effective_delta, simResult.currency)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>

                          <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4 text-xs">
                            <h3 className="mb-2 flex items-center gap-1.5 font-semibold text-amber-300">
                              <AlertTriangle className="h-3.5 w-3.5" />
                              Assumptions & Operational Trade-Offs
                            </h3>
                            <ul className="list-disc space-y-1 pl-4 text-slate-400">
                              {simResult.assumptions_disclosure.map((a, idx) => (
                                <li key={`a-${idx}`}>{a}</li>
                              ))}
                              {simResult.operational_tradeoffs.map((t, idx) => (
                                <li key={`t-${idx}`} className="text-amber-200/80">
                                  {t}
                                </li>
                              ))}
                            </ul>
                          </div>
                        </div>
                      </>
                    )}
                  </div>
                </div>

                {/* Saved Scenarios */}
                {scenarios.length > 0 && (
                  <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-5">
                    <h3 className="mb-3 text-sm font-semibold text-slate-100">
                      Saved Scenario Snapshots
                    </h3>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-white/[0.08] text-slate-400">
                          <tr>
                            <th className="pb-2">Name</th>
                            <th className="pb-2">Baseline Window</th>
                            <th className="pb-2 text-right">Baseline Eff</th>
                            <th className="pb-2 text-right">Projected Eff</th>
                            <th className="pb-2 text-right">Est. Monthly Savings</th>
                            <th className="pb-2 text-right">Reduction</th>
                            <th className="pb-2 text-right">Hash</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.05] text-slate-300">
                          {scenarios.map((s) => (
                            <tr key={s.id}>
                              <td className="py-2 font-medium text-slate-100">{s.name}</td>
                              <td className="py-2 font-mono text-[11px] text-slate-400">
                                {s.base_period_start} → {s.base_period_end}
                              </td>
                              <td className="py-2 text-right font-mono tabular-nums">
                                {fmtMoney(s.baseline_monthly_effective, s.currency)}
                              </td>
                              <td className="py-2 text-right font-mono tabular-nums text-sky-300">
                                {fmtMoney(s.projected_monthly_effective, s.currency)}
                              </td>
                              <td className="py-2 text-right font-mono tabular-nums text-emerald-400">
                                {fmtMoney(s.estimated_monthly_savings, s.currency)}
                              </td>
                              <td className="py-2 text-right font-mono tabular-nums">
                                {s.reduction_pct}%
                              </td>
                              <td className="py-2 text-right font-mono text-[11px] text-slate-500">
                                {s.reproducibility_hash.slice(0, 10)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
