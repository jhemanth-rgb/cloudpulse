"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  Bell,
  CalendarClock,
  CheckCircle2,
  Info,
  Plus,
  RefreshCw,
  Trash2,
  TrendingUp,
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
  BudgetAlertListResponse,
  BudgetAlertOut,
  BudgetListResponse,
  BudgetPerformanceItem,
  ForecastDetailResponse,
  ForecastHistoryListResponse,
  ForecastRunOut,
  ForecastScopesResponse,
  ForecastVsBudgetResponse,
} from "@/lib/types";

function fmtUsd(val: string | number | null | undefined, currency = "USD"): string {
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

const BUDGET_STATUS_BADGE: Record<string, string> = {
  on_track: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  at_risk: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  projected_breach: "border-orange-500/30 bg-orange-500/10 text-orange-300",
  exceeded: "border-rose-500/30 bg-rose-500/10 text-rose-300",
};

export default function CostForecastingPage() {
  const { accessToken, activeOrgId, costBasis, hasPermission, isDemo } = useAuth();

  const [activeTab, setActiveTab] = useState<"forecast" | "budgets">("forecast");
  const [scopeType, setScopeType] = useState<"organization" | "provider" | "service" | "cost_center">(
    "organization"
  );
  const [scopeRef, setScopeRef] = useState("all");
  const [granularity, setGranularity] = useState<"daily" | "monthly">("daily");
  const [horizonDays, setHorizonDays] = useState<number>(30);
  const [asOfDate, setAsOfDate] = useState<string>("");

  const [scopes, setScopes] = useState<ForecastScopesResponse | null>(null);
  const [detail, setDetail] = useState<ForecastDetailResponse | null>(null);
  const [history, setHistory] = useState<ForecastRunOut[]>([]);
  const [budgets, setBudgets] = useState<BudgetPerformanceItem[]>([]);
  const [alerts, setAlerts] = useState<BudgetAlertOut[]>([]);
  const [vsBudget, setVsBudget] = useState<ForecastVsBudgetResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create budget form
  const [showBudgetForm, setShowBudgetForm] = useState(false);
  const [budgetName, setBudgetName] = useState("");
  const [budgetScopeType, setBudgetScopeType] = useState<
    "organization" | "provider" | "service" | "cost_center"
  >("organization");
  const [budgetScopeRef, setBudgetScopeRef] = useState("all");
  const [budgetPeriodType, setBudgetPeriodType] = useState<"monthly" | "quarterly">("monthly");
  const [budgetLimit, setBudgetLimit] = useState("1000");
  const [budgetThresholdsText, setBudgetThresholdsText] = useState("80, 100");

  const canWriteBudgets = hasPermission("budgets:write");
  const canTriageAlerts = hasPermission("waste:triage");

  const loadAll = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const scopesData = await apiRequest<ForecastScopesResponse>("/api/v1/forecasting/scopes", {
        accessToken,
        organizationId: activeOrgId,
      });
      setScopes(scopesData);
      const effectiveAsOf = asOfDate || scopesData.latest_billing_date || "";

      const fcParams = new URLSearchParams({
        scope_type: scopeType,
        scope_ref: scopeRef,
        cost_metric: costBasis,
        granularity,
        horizon_days: String(horizonDays),
      });
      const asOfQ = effectiveAsOf ? `?as_of_date=${encodeURIComponent(effectiveAsOf)}` : "";

      const [fcRes, histRes, bRes, aRes, vsRes] = await Promise.all([
        apiRequest<ForecastDetailResponse>(`/api/v1/forecasting?${fcParams.toString()}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<ForecastHistoryListResponse>("/api/v1/forecasting/history?limit=12", {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<BudgetListResponse>(`/api/v1/budgets${asOfQ}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<BudgetAlertListResponse>("/api/v1/budgets/alerts?limit=25", {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<ForecastVsBudgetResponse>(`/api/v1/forecasting/vs-budget${asOfQ}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);

      setDetail(fcRes);
      setHistory(histRes.items);
      setBudgets(bRes.items);
      setAlerts(aRes.items);
      setVsBudget(vsRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Cost Forecasting data.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId, asOfDate, costBasis, granularity, horizonDays, scopeRef, scopeType]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleGenerateForecast = async () => {
    if (!accessToken || !activeOrgId) return;
    setGenerating(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<ForecastDetailResponse>("/api/v1/forecasting/generate", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          scope_type: scopeType,
          scope_ref: scopeRef,
          cost_metric: costBasis,
          granularity,
          horizon_days: horizonDays,
        }),
      });
      setDetail(res);
      setNotice(
        `Generated ${res.forecast.model_name} (${res.forecast.granularity}, ${res.forecast.forecast_horizon_days}d horizon) over ${res.forecast.history_days_used} historical days.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate forecast.");
    } finally {
      setGenerating(false);
    }
  };

  const handleCreateBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrgId) return;
    setError(null);
    try {
      const parsedThresholds = budgetThresholdsText
        .split(",")
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isFinite(n) && n > 0 && n <= 500);

      await apiRequest<BudgetPerformanceItem>("/api/v1/budgets", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          name: budgetName.trim(),
          scope_type: budgetScopeType,
          scope_ref: budgetScopeType === "organization" ? "all" : budgetScopeRef,
          period_type: budgetPeriodType,
          cost_metric: costBasis,
          amount_limit: Number(budgetLimit),
          alert_thresholds: parsedThresholds.length > 0 ? parsedThresholds : [80, 100],
        }),
      });
      setBudgetName("");
      setShowBudgetForm(false);
      setNotice("Budget saved and threshold alerts evaluated.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create budget.");
    }
  };

  const handleEvaluateBudgets = async () => {
    if (!accessToken || !activeOrgId) return;
    setError(null);
    try {
      const effectiveAsOf = asOfDate || scopes?.latest_billing_date || "";
      const asOfQ = effectiveAsOf ? `?as_of_date=${encodeURIComponent(effectiveAsOf)}` : "";
      await apiRequest<BudgetListResponse>(`/api/v1/budgets/evaluate${asOfQ}`, {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
      });
      setNotice("Evaluated all active budgets and refreshed threshold alerts.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to evaluate budgets.");
    }
  };

  const handleDeleteBudget = async (id: string) => {
    if (!accessToken || !activeOrgId) return;
    try {
      await apiRequest(`/api/v1/budgets/${id}`, {
        method: "DELETE",
        accessToken,
        organizationId: activeOrgId,
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete budget.");
    }
  };

  const handleTriageAlert = async (alertId: string, status: "acknowledged" | "resolved") => {
    if (!accessToken || !activeOrgId) return;
    try {
      await apiRequest(`/api/v1/budgets/alerts/${alertId}`, {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({ status }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to triage budget alert.");
    }
  };

  const forecastChartOption = useMemo<EChartsCoreOption>(() => {
    if (!detail || detail.forecast.status !== "completed") return {};

    const isMonthly = detail.forecast.granularity === "monthly";
    const obsPoints = detail.observations;
    const histMap = new Map<string, number>();

    for (const h of detail.historical_series) {
      const key = isMonthly ? `${h.usage_date.slice(0, 7)}-01` : h.usage_date;
      histMap.set(key, (histMap.get(key) ?? 0) + Number(h.cost));
    }

    const fcMap = new Map<string, { p10: number; p50: number; p90: number }>();
    for (const o of obsPoints) {
      fcMap.set(o.target_date, {
        p10: Number(o.p10_cost),
        p50: Number(o.p50_cost),
        p90: Number(o.p90_cost),
      });
    }

    const allDates = Array.from(new Set([...histMap.keys(), ...fcMap.keys()])).sort();
    const lastHistKey = Array.from(histMap.keys()).sort().at(-1);

    const actualSeries = allDates.map((d) =>
      histMap.has(d) ? Number((histMap.get(d) ?? 0).toFixed(4)) : null
    );
    const p50Series = allDates.map((d) => {
      if (fcMap.has(d)) return Number((fcMap.get(d)?.p50 ?? 0).toFixed(4));
      if (d === lastHistKey && histMap.has(d)) return Number((histMap.get(d) ?? 0).toFixed(4));
      return null;
    });
    const bandBase = allDates.map((d) =>
      fcMap.has(d) ? Number((fcMap.get(d)?.p10 ?? 0).toFixed(4)) : null
    );
    const bandSpread = allDates.map((d) => {
      const f = fcMap.get(d);
      if (!f) return null;
      return Number(Math.max(0, f.p90 - f.p10).toFixed(4));
    });

    return {
      tooltip: { trigger: "axis" },
      legend: {
        top: 0,
        textStyle: { color: "#94A3B8", fontSize: 11 },
        data: ["Observed Spend", "Projected P50", "P10–P90 Confidence Band"],
      },
      grid: { left: 60, right: 20, top: 38, bottom: 30 },
      xAxis: {
        type: "category",
        data: allDates,
        axisLabel: { color: "#94A3B8", fontSize: 11 },
        axisLine: { lineStyle: { color: "rgba(255,255,255,0.1)" } },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", fontSize: 11, formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(255,255,255,0.06)" } },
      },
      series: [
        {
          name: "Observed Spend",
          type: "line",
          smooth: false,
          symbolSize: 4,
          lineStyle: { width: 2, color: "#38BDF8" },
          itemStyle: { color: "#38BDF8" },
          data: actualSeries,
        },
        {
          name: "P10 Lower Base",
          type: "line",
          stack: "confidence-band",
          symbol: "none",
          lineStyle: { opacity: 0 },
          silent: true,
          tooltip: { show: false },
          data: bandBase,
        },
        {
          name: "P10–P90 Confidence Band",
          type: "line",
          stack: "confidence-band",
          symbol: "none",
          lineStyle: { opacity: 0.4, type: "dotted", color: "#10B981" },
          areaStyle: { color: "rgba(16, 185, 129, 0.16)" },
          data: bandSpread,
        },
        {
          name: "Projected P50",
          type: "line",
          smooth: false,
          symbolSize: 4,
          lineStyle: { width: 2, type: "dashed", color: "#10B981" },
          itemStyle: { color: "#10B981" },
          data: p50Series,
        },
      ],
    };
  }, [detail]);

  const vsBudgetChartOption = useMemo<EChartsCoreOption>(() => {
    const items = vsBudget?.items ?? [];
    if (items.length === 0) return {};
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, textStyle: { color: "#94A3B8", fontSize: 11 } },
      grid: { left: 60, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: "category",
        data: items.map((i) => i.budget_name),
        axisLabel: { color: "#CBD5E1", fontSize: 11 },
        axisLine: { lineStyle: { color: "rgba(255,255,255,0.1)" } },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", fontSize: 11, formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(255,255,255,0.06)" } },
      },
      series: [
        {
          name: "Budget Limit",
          type: "bar",
          itemStyle: { color: "#64748B" },
          data: items.map((i) => Number(i.amount_limit)),
        },
        {
          name: "Actual to Date",
          type: "bar",
          itemStyle: { color: "#38BDF8" },
          data: items.map((i) => Number(i.actual_to_date)),
        },
        {
          name: "Forecast P50 Period Total",
          type: "bar",
          itemStyle: { color: "#10B981" },
          data: items.map((i) =>
            i.forecast_p50_period_total ? Number(i.forecast_p50_period_total) : 0
          ),
        },
      ],
    };
  }, [vsBudget]);

  const scopeOptions = useMemo(() => {
    if (!scopes) return [];
    if (scopeType === "provider") return scopes.providers.map((p) => ({ value: p, label: p.toUpperCase() }));
    if (scopeType === "service") return scopes.services.map((s) => ({ value: s, label: s }));
    if (scopeType === "cost_center") {
      return scopes.cost_centers.map((c) => ({ value: c.id, label: `${c.name} (${c.code})` }));
    }
    return [{ value: "all", label: "Entire Organization" }];
  }, [scopeType, scopes]);

  const budgetScopeOptions = useMemo(() => {
    if (!scopes) return [];
    if (budgetScopeType === "provider") {
      return scopes.providers.map((p) => ({ value: p, label: p.toUpperCase() }));
    }
    if (budgetScopeType === "service") {
      return scopes.services.map((s) => ({ value: s, label: s }));
    }
    if (budgetScopeType === "cost_center") {
      return scopes.cost_centers.map((c) => ({ value: c.id, label: `${c.name} (${c.code})` }));
    }
    return [{ value: "all", label: "Entire Organization" }];
  }, [budgetScopeType, scopes]);

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">
              Cost Forecasting & Budget Intelligence
            </h1>
            <p className="mt-1 text-sm text-slate-400">
              Nixtla StatsForecast P10/P50/P90 projections with rolling-origin backtesting alongside
              budget burn-rate and exhaustion tracking.
            </p>
          </div>

          <div className="flex items-center gap-2 rounded-lg border border-white/[0.08] bg-[#111722] p-1 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("forecast")}
              className={`rounded-md px-3 py-1.5 font-medium transition ${
                activeTab === "forecast"
                  ? "bg-sky-500/20 text-sky-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Spend Forecast & Accuracy
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("budgets")}
              className={`rounded-md px-3 py-1.5 font-medium transition ${
                activeTab === "budgets"
                  ? "bg-sky-500/20 text-sky-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              Budgets & Alerts ({alerts.filter((a) => a.status === "open").length})
            </button>
          </div>
        </div>

        {notice && (
          <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            {notice}
          </div>
        )}
        {error && <ErrorBanner message={error} onRetry={() => void loadAll()} />}

        {activeTab === "forecast" ? (
          <>
            {/* Forecast Controls */}
            <div className="grid grid-cols-1 gap-3 rounded-lg border border-white/[0.08] bg-[#111722] p-4 sm:grid-cols-2 lg:grid-cols-5">
              <div>
                <label className="block text-[11px] text-slate-400">Scope Type</label>
                <select
                  value={scopeType}
                  onChange={(e) => {
                    const nextType = e.target.value as typeof scopeType;
                    setScopeType(nextType);
                    if (nextType === "organization") setScopeRef("all");
                    else if (nextType === "provider") setScopeRef(scopes?.providers[0] ?? "aws");
                    else if (nextType === "service")
                      setScopeRef(scopes?.services[0] ?? "AmazonEC2");
                    else setScopeRef(scopes?.cost_centers[0]?.id ?? "all");
                  }}
                  className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                >
                  <option value="organization">Organization</option>
                  <option value="provider">Cloud Provider</option>
                  <option value="service">Service</option>
                  <option value="cost_center">Cost Center</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-slate-400">Scope Target</label>
                <select
                  value={scopeRef}
                  onChange={(e) => setScopeRef(e.target.value)}
                  className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                >
                  {scopeOptions.length === 0 ? (
                    <option value="all">No targets available</option>
                  ) : (
                    scopeOptions.map((o) => (
                      <option key={o.value} value={o.value}>
                        {o.label}
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-slate-400">Granularity</label>
                <select
                  value={granularity}
                  onChange={(e) => setGranularity(e.target.value as "daily" | "monthly")}
                  className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                >
                  <option value="daily">Daily Projection</option>
                  <option value="monthly">Monthly Projection</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] text-slate-400">Forecast Horizon</label>
                <select
                  value={horizonDays}
                  onChange={(e) => setHorizonDays(Number(e.target.value))}
                  className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                >
                  <option value={30}>30 Days</option>
                  <option value={90}>90 Days</option>
                  <option value={180}>180 Days</option>
                </select>
              </div>

              <div className="flex items-end">
                {isDemo ? (
                  <div className="w-full rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-1.5 text-center text-xs font-medium text-amber-200">
                    Pre-computed (Read-Only Demo)
                  </div>
                ) : (
                  <button
                    type="button"
                    disabled={generating}
                    onClick={() => void handleGenerateForecast()}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-sky-500 px-3 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:opacity-50"
                  >
                    <RefreshCw className={`h-3.5 w-3.5 ${generating ? "animate-spin" : ""}`} />
                    {generating ? "Forecasting..." : "Run Forecast"}
                  </button>
                )}
              </div>
            </div>

            {loading ? (
              <LoadingState label="Running StatsForecast backtesting and loading projections..." />
            ) : !detail || detail.forecast.status === "insufficient_history" ? (
              <EmptyState
                badge={`History Available: ${detail?.forecast.history_days_used ?? 0} Day(s)`}
                icon={<TrendingUp className="h-6 w-6" />}
                title="Insufficient historical data for statistical forecasting"
                description={
                  detail?.forecast.limitations ||
                  "At least 14 consecutive days of billing history are required before generating baseline forecasts, and 28 days for AutoETS seasonal models."
                }
                actionLabel="Upload Billing Exports"
                actionHref="/imports"
              />
            ) : (
              <>
                {/* Forecast Accuracy KPI Strip */}
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
                    <div className="text-xs text-slate-400">Selected Model</div>
                    <div className="mt-1 text-lg font-semibold text-sky-300">
                      {detail.forecast.model_name}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-400">
                      {detail.forecast.model_version} · {detail.forecast.history_days_used}d history
                    </div>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
                    <div className="text-xs text-slate-400">Backtest WAPE / MAE</div>
                    <div className="font-tabular mt-1 text-lg font-semibold text-slate-100">
                      {detail.forecast.backtest_wape_pct !== null
                        ? `${Number(detail.forecast.backtest_wape_pct).toFixed(2)}%`
                        : "—"}
                    </div>
                    <div className="font-tabular mt-0.5 text-[11px] text-slate-400">
                      MAE:{" "}
                      {detail.forecast.backtest_mae !== null
                        ? fmtUsd(detail.forecast.backtest_mae, detail.forecast.currency)
                        : "—"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
                    <div className="text-xs text-slate-400">P10–P90 Interval Coverage</div>
                    <div className="font-tabular mt-1 text-lg font-semibold text-emerald-300">
                      {detail.forecast.interval_coverage_pct !== null
                        ? `${Number(detail.forecast.interval_coverage_pct).toFixed(1)}%`
                        : "—"}
                    </div>
                    <div className="font-tabular mt-0.5 text-[11px] text-slate-400">
                      Bias:{" "}
                      {detail.forecast.backtest_bias !== null
                        ? fmtUsd(detail.forecast.backtest_bias, detail.forecast.currency)
                        : "—"}
                    </div>
                  </div>
                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
                    <div className="text-xs text-slate-400">Training Window & Freshness</div>
                    <div className="font-tabular mt-1 text-sm font-semibold text-slate-100">
                      {detail.forecast.training_window_start} →{" "}
                      {detail.forecast.training_window_end}
                    </div>
                    <div className="mt-1 text-[11px] text-slate-400">
                      {detail.forecast.granularity} · {detail.forecast.cost_metric} cost
                    </div>
                  </div>
                </div>

                {/* Observed vs Forecast Fan Chart */}
                <section className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-100">
                        Observed Expenditure vs. P10/P50/P90 Statistical Forecast (
                        {detail.forecast.currency})
                      </h2>
                      <p className="mt-0.5 text-xs text-slate-400">{detail.forecast.disclaimer}</p>
                    </div>
                  </div>
                  <PulseChart
                    option={forecastChartOption}
                    ariaDescription="Observed expenditure versus P10 P50 P90 statistical forecast confidence fan chart"
                    height={340}
                  />
                </section>

                {/* Monthly Summary & Model Comparison */}
                <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                  <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
                    <div className="border-b border-white/[0.08] px-5 py-3">
                      <h2 className="text-sm font-semibold text-slate-100">
                        Projected Monthly Totals
                      </h2>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-white/[0.08] bg-[#0B0F14]/60 text-slate-400">
                          <tr>
                            <th className="px-4 py-2.5">Month</th>
                            <th className="px-4 py-2.5 text-right">P10 (Optimistic)</th>
                            <th className="px-4 py-2.5 text-right">P50 (Median)</th>
                            <th className="px-4 py-2.5 text-right">P90 (Upper)</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.06] text-slate-200">
                          {detail.monthly_summary.map((m) => (
                            <tr key={m.month_start}>
                              <td className="font-tabular px-4 py-2.5 font-medium">
                                {m.month_start.slice(0, 7)} ({m.days_count}d)
                              </td>
                              <td className="font-tabular px-4 py-2.5 text-right text-slate-400">
                                {fmtUsd(m.p10_total, detail.forecast.currency)}
                              </td>
                              <td className="font-tabular px-4 py-2.5 text-right font-semibold text-emerald-300">
                                {fmtUsd(m.p50_total, detail.forecast.currency)}
                              </td>
                              <td className="font-tabular px-4 py-2.5 text-right text-amber-300">
                                {fmtUsd(m.p90_total, detail.forecast.currency)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  <section className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-4">
                    <div className="flex items-center gap-2">
                      <Info className="h-4 w-4 text-sky-400" />
                      <h2 className="text-sm font-semibold text-slate-100">
                        Rolling-Origin Model Comparison & Limitations
                      </h2>
                    </div>
                    {detail.forecast.model_comparison.length > 0 && (
                      <div className="overflow-x-auto rounded border border-white/[0.06] bg-[#0B0F14]">
                        <table className="w-full text-left text-xs">
                          <thead className="border-b border-white/[0.08] text-slate-400">
                            <tr>
                              <th className="px-3 py-2">Model</th>
                              <th className="px-3 py-2 text-right">WAPE %</th>
                              <th className="px-3 py-2 text-right">MAE</th>
                              <th className="px-3 py-2 text-right">Coverage</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-white/[0.06] text-slate-200">
                            {detail.forecast.model_comparison.map((mc) => (
                              <tr key={mc.model_name}>
                                <td className="px-3 py-2 font-medium">
                                  {mc.model_name}{" "}
                                  {mc.selected && (
                                    <span className="ml-1 rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] text-emerald-300">
                                      selected
                                    </span>
                                  )}
                                </td>
                                <td className="font-tabular px-3 py-2 text-right">
                                  {Number(mc.wape_pct).toFixed(2)}%
                                </td>
                                <td className="font-tabular px-3 py-2 text-right">
                                  {fmtUsd(mc.mae, detail.forecast.currency)}
                                </td>
                                <td className="font-tabular px-3 py-2 text-right">
                                  {Number(mc.interval_coverage_pct).toFixed(1)}%
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    <p className="rounded border border-white/[0.06] bg-[#0B0F14] p-3 text-xs text-slate-300">
                      {detail.forecast.limitations}
                    </p>
                  </section>
                </div>

                {/* Recent Forecast History */}
                {history.length > 0 && (
                  <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
                    <div className="border-b border-white/[0.08] px-5 py-3">
                      <h2 className="text-sm font-semibold text-slate-100">Forecast Run History</h2>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="border-b border-white/[0.08] bg-[#0B0F14]/60 text-slate-400">
                          <tr>
                            <th className="px-4 py-2.5">Scope</th>
                            <th className="px-4 py-2.5">Model & Window</th>
                            <th className="px-4 py-2.5">Horizon</th>
                            <th className="px-4 py-2.5 text-right">WAPE %</th>
                            <th className="px-4 py-2.5 text-right">Generated</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.06] text-slate-200">
                          {history.map((h) => (
                            <tr key={h.id}>
                              <td className="px-4 py-2.5">
                                {h.scope_type}: <span className="text-sky-300">{h.scope_ref}</span>
                              </td>
                              <td className="px-4 py-2.5">
                                {h.model_name} ({h.history_days_used}d)
                              </td>
                              <td className="font-tabular px-4 py-2.5">
                                {h.forecast_horizon_days}d ({h.granularity})
                              </td>
                              <td className="font-tabular px-4 py-2.5 text-right">
                                {h.backtest_wape_pct ? `${Number(h.backtest_wape_pct).toFixed(2)}%` : "—"}
                              </td>
                              <td className="font-tabular px-4 py-2.5 text-right text-slate-400">
                                {new Date(h.generated_at).toLocaleString()}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}
              </>
            )}
          </>
        ) : (
          /* Budgets & Alerts Tab */
          <div className="space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/[0.08] bg-[#111722] p-4">
              <div className="flex flex-wrap items-center gap-3">
                <div>
                  <label className="block text-[11px] text-slate-400">
                    Evaluation As-Of Date (Optional)
                  </label>
                  <input
                    type="date"
                    value={asOfDate}
                    onChange={(e) => setAsOfDate(e.target.value)}
                    className="mt-1 rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
                  />
                </div>
                {!isDemo && canTriageAlerts && (
                  <button
                    type="button"
                    onClick={() => void handleEvaluateBudgets()}
                    className="mt-4 inline-flex items-center gap-1.5 rounded-md border border-sky-500/30 bg-sky-500/10 px-3 py-1.5 text-xs font-medium text-sky-300 hover:bg-sky-500/20"
                  >
                    <Bell className="h-3.5 w-3.5" /> Evaluate Threshold Alerts
                  </button>
                )}
              </div>
              {canWriteBudgets && (
                <button
                  type="button"
                  onClick={() => setShowBudgetForm((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-md bg-sky-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                >
                  <Plus className="h-3.5 w-3.5" /> New Budget
                </button>
              )}
            </div>

            {showBudgetForm && canWriteBudgets && (
              <form
                onSubmit={(e) => void handleCreateBudget(e)}
                className="rounded-lg border border-sky-500/30 bg-[#111722] p-5 space-y-4"
              >
                <h2 className="text-sm font-semibold text-slate-100">Create Cloud Budget</h2>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
                  <div>
                    <label className="block text-xs text-slate-300">Budget Name</label>
                    <input
                      type="text"
                      required
                      placeholder="e.g. Monthly AWS Production"
                      value={budgetName}
                      onChange={(e) => setBudgetName(e.target.value)}
                      className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-3 py-1.5 text-xs text-slate-100"
                    />
                  </div>
                  <div>
                    <label className="block text-xs text-slate-300">Scope Type</label>
                    <select
                      value={budgetScopeType}
                      onChange={(e) => {
                        const t = e.target.value as typeof budgetScopeType;
                        setBudgetScopeType(t);
                        if (t === "organization") setBudgetScopeRef("all");
                        else if (t === "provider") setBudgetScopeRef(scopes?.providers[0] ?? "aws");
                        else if (t === "service")
                          setBudgetScopeRef(scopes?.services[0] ?? "AmazonEC2");
                        else setBudgetScopeRef(scopes?.cost_centers[0]?.id ?? "all");
                      }}
                      className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100"
                    >
                      <option value="organization">Organization</option>
                      <option value="provider">Provider</option>
                      <option value="service">Service</option>
                      <option value="cost_center">Cost Center</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-slate-300">Scope Target</label>
                    <select
                      value={budgetScopeRef}
                      onChange={(e) => setBudgetScopeRef(e.target.value)}
                      className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100"
                    >
                      {budgetScopeOptions.map((o) => (
                        <option key={o.value} value={o.value}>
                          {o.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-slate-300">Period & Limit (USD)</label>
                    <div className="mt-1 flex gap-2">
                      <select
                        value={budgetPeriodType}
                        onChange={(e) =>
                          setBudgetPeriodType(e.target.value as "monthly" | "quarterly")
                        }
                        className="rounded border border-white/[0.1] bg-[#0B0F14] px-2 py-1.5 text-xs text-slate-100"
                      >
                        <option value="monthly">Monthly</option>
                        <option value="quarterly">Quarterly</option>
                      </select>
                      <input
                        type="number"
                        min="1"
                        step="0.01"
                        required
                        value={budgetLimit}
                        onChange={(e) => setBudgetLimit(e.target.value)}
                        className="w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="block text-xs text-slate-300">Alert Thresholds (%)</label>
                    <input
                      type="text"
                      value={budgetThresholdsText}
                      onChange={(e) => setBudgetThresholdsText(e.target.value)}
                      placeholder="50, 80, 100"
                      className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-3 py-1.5 text-xs text-slate-100"
                    />
                  </div>
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowBudgetForm(false)}
                    className="rounded border border-white/[0.1] px-3 py-1.5 text-xs text-slate-300"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    className="rounded bg-sky-500 px-4 py-1.5 text-xs font-semibold text-slate-950"
                  >
                    Save Budget
                  </button>
                </div>
              </form>
            )}

            {budgets.length === 0 ? (
              <EmptyState
                badge="No Budgets Configured"
                icon={<BarChart3 className="h-6 w-6" />}
                title="No cloud budgets defined yet"
                description="Create monthly or quarterly budgets scoped to your entire organization, a cloud provider, a service, or a cost center to track burn rates and threshold alerts."
              />
            ) : (
              <>
                {vsBudget && vsBudget.items.length > 0 && (
                  <section className="rounded-lg border border-white/[0.08] bg-[#111722] p-5">
                    <h2 className="mb-3 text-sm font-semibold text-slate-100">
                      Budget Limit vs. Actual Spend vs. Projected P50 End-of-Period
                    </h2>
                    <PulseChart
                      option={vsBudgetChartOption}
                      ariaDescription="Grouped bar chart comparing budget limits against actual and forecast P50 expenditure"
                      height={260}
                    />
                  </section>
                )}

                <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                  {budgets.map((item) => {
                    const b = item.budget;
                    const util = Number(item.utilization_pct);
                    const badgeCls =
                      BUDGET_STATUS_BADGE[item.status_indicator] || BUDGET_STATUS_BADGE.on_track;
                    return (
                      <div
                        key={b.id}
                        className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-3"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="flex items-center gap-2">
                              <span
                                className={`rounded border px-2 py-0.5 text-[11px] uppercase ${badgeCls}`}
                              >
                                {item.status_indicator.replace("_", " ")}
                              </span>
                              <span className="text-[11px] text-slate-400">
                                {b.period_type} · {b.scope_type}: {b.scope_ref}
                              </span>
                            </div>
                            <h3 className="mt-1 text-sm font-semibold text-slate-100">{b.name}</h3>
                          </div>
                          {canWriteBudgets && (
                            <button
                              type="button"
                              aria-label={`Delete budget ${b.name}`}
                              onClick={() => void handleDeleteBudget(b.id)}
                              className="rounded p-1.5 text-slate-400 hover:bg-rose-500/10 hover:text-rose-300"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          )}
                        </div>

                        <div className="space-y-1">
                          <div className="flex justify-between text-xs">
                            <span className="font-tabular text-slate-200">
                              Actual: {fmtUsd(item.actual_spend, b.currency)} /{" "}
                              {fmtUsd(b.amount_limit, b.currency)}
                            </span>
                            <span className="font-tabular font-semibold text-sky-300">
                              {util.toFixed(1)}%
                            </span>
                          </div>
                          <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                            <div
                              className={`h-full rounded-full ${
                                util >= 100
                                  ? "bg-rose-500"
                                  : util >= 80
                                    ? "bg-amber-400"
                                    : "bg-sky-400"
                              }`}
                              style={{ width: `${Math.min(100, Math.max(2, util))}%` }}
                            />
                          </div>
                        </div>

                        <div className="grid grid-cols-3 gap-2 rounded border border-white/[0.06] bg-[#0B0F14] p-2.5 text-xs">
                          <div>
                            <div className="text-[10px] text-slate-400">Daily Burn Rate</div>
                            <div className="font-tabular font-medium text-slate-200">
                              {fmtUsd(item.daily_burn_rate, b.currency)}/d
                            </div>
                          </div>
                          <div>
                            <div className="text-[10px] text-slate-400">Projected P50</div>
                            <div className="font-tabular font-medium text-emerald-300">
                              {fmtUsd(item.projected_period_p50, b.currency)}
                            </div>
                          </div>
                          <div>
                            <div className="text-[10px] text-slate-400">Est. Exhaustion</div>
                            <div className="font-tabular flex items-center gap-1 font-medium text-amber-300">
                              <CalendarClock className="h-3 w-3" />
                              {item.estimated_exhaustion_date || "Within Limit"}
                            </div>
                          </div>
                        </div>

                        {item.forecast_limitations && (
                          <p className="text-[11px] text-slate-400">{item.forecast_limitations}</p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </>
            )}

            {/* Budget Alerts */}
            {alerts.length > 0 && (
              <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
                <div className="flex items-center gap-2 border-b border-white/[0.08] px-5 py-3">
                  <AlertTriangle className="h-4 w-4 text-amber-400" />
                  <h2 className="text-sm font-semibold text-slate-100">
                    Triggered Budget Threshold Alerts
                  </h2>
                </div>
                <div className="divide-y divide-white/[0.06]">
                  {alerts.map((al) => (
                    <div
                      key={al.id}
                      className="flex flex-wrap items-center justify-between gap-3 p-4 text-xs"
                    >
                      <div className="space-y-1">
                        <div className="flex items-center gap-2">
                          <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] text-amber-300">
                            {al.threshold_pct}% · {al.trigger_type}
                          </span>
                          <span className="rounded bg-white/[0.06] px-2 py-0.5 text-[11px] uppercase text-slate-300">
                            {al.status}
                          </span>
                          <span className="font-tabular text-slate-400">
                            {al.period_start} → {al.period_end}
                          </span>
                        </div>
                        <p className="text-slate-200">{al.message}</p>
                      </div>
                      {canTriageAlerts && al.status === "open" && (
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => void handleTriageAlert(al.id, "acknowledged")}
                            className="rounded border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-[11px] text-sky-300"
                          >
                            Acknowledge
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleTriageAlert(al.id, "resolved")}
                            className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300"
                          >
                            <CheckCircle2 className="h-3 w-3" /> Resolve
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </AppShell>
  );
}
