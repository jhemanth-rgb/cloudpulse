"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  Database,
  Layers,
  Lock,
  RefreshCw,
  Upload,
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
  AnomalyEvaluationResponse,
  AnomalyListResponse,
  AnomalyOut,
  ConnectionOut,
  CostBreakdownResponse,
  CostExplainResponse,
  CostSummaryResponse,
  CostTimeseriesResponse,
  FreshnessSummaryResponse,
  OrganizationOut,
  RecommendationEvaluationResponse,
} from "@/lib/types";

const PROVIDER_COLORS: Record<string, string> = {
  aws: "#38BDF8",
  azure: "#818CF8",
  gcp: "#34D399",
  oci: "#FBBF24",
  multi_cloud: "#A78BFA",
};

function fmtUsd(val: string | number): string {
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return "$0.00";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

export default function OverviewPage() {
  const { accessToken, activeOrgId, activeRole, costBasis, hasPermission, isDemo } = useAuth();
  const [org, setOrg] = useState<OrganizationOut | null>(null);
  const [connections, setConnections] = useState<ConnectionOut[]>([]);
  const [summary, setSummary] = useState<CostSummaryResponse | null>(null);
  const [timeseries, setTimeseries] = useState<CostTimeseriesResponse | null>(null);
  const [serviceBreakdown, setServiceBreakdown] = useState<CostBreakdownResponse | null>(null);
  const [explain, setExplain] = useState<CostExplainResponse | null>(null);
  const [anomalies, setAnomalies] = useState<AnomalyOut[]>([]);
  const [anomalyScanNote, setAnomalyScanNote] = useState<string | null>(null);
  const [freshness, setFreshness] = useState<FreshnessSummaryResponse | null>(null);

  const [providerFilter, setProviderFilter] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [scanning, setScanning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (providerFilter) qs.set("provider_key", providerFilter);
      if (startDate) qs.set("start_date", startDate);
      if (endDate) qs.set("end_date", endDate);
      const qStr = qs.toString() ? `?${qs.toString()}` : "";

      const explainQs = new URLSearchParams({ cost_metric: costBasis });
      if (providerFilter) explainQs.set("provider_key", providerFilter);

      const [orgData, summaryData, tsData, svcData, freshData, explainData, anomData] =
        await Promise.all([
          apiRequest<OrganizationOut>("/api/v1/organizations/current", {
            accessToken,
            organizationId: activeOrgId,
          }),
          apiRequest<CostSummaryResponse>(`/api/v1/analytics/summary${qStr}`, {
            accessToken,
            organizationId: activeOrgId,
          }),
          apiRequest<CostTimeseriesResponse>(`/api/v1/analytics/timeseries${qStr}`, {
            accessToken,
            organizationId: activeOrgId,
          }),
          apiRequest<CostBreakdownResponse>(
            `/api/v1/analytics/breakdown?dimension=service_name&limit=8${
              providerFilter ? `&provider_key=${encodeURIComponent(providerFilter)}` : ""
            }${startDate ? `&start_date=${startDate}` : ""}${endDate ? `&end_date=${endDate}` : ""}`,
            {
              accessToken,
              organizationId: activeOrgId,
            }
          ),
          apiRequest<FreshnessSummaryResponse>("/api/v1/ingestion/freshness", {
            accessToken,
            organizationId: activeOrgId,
          }),
          apiRequest<CostExplainResponse>(`/api/v1/analytics/explain?${explainQs.toString()}`, {
            accessToken,
            organizationId: activeOrgId,
          }),
          apiRequest<AnomalyListResponse>(
            `/api/v1/anomalies?limit=10${
              providerFilter ? `&provider_key=${encodeURIComponent(providerFilter)}` : ""
            }`,
            {
              accessToken,
              organizationId: activeOrgId,
            }
          ),
        ]);

      setOrg(orgData);
      setSummary(summaryData);
      setTimeseries(tsData);
      setServiceBreakdown(svcData);
      setFreshness(freshData);
      setExplain(explainData);
      setAnomalies(anomData.items);

      if (hasPermission("connectors:read")) {
        const connData = await apiRequest<ConnectionOut[]>("/api/v1/connections", {
          accessToken,
          organizationId: activeOrgId,
        });
        setConnections(connData);
      } else {
        setConnections([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load organization overview.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId, costBasis, endDate, hasPermission, providerFilter, startDate]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const handleRunIntelligenceScan = async () => {
    if (!accessToken || !activeOrgId) return;
    setScanning(true);
    setError(null);
    setAnomalyScanNote(null);
    try {
      const provQ = providerFilter ? `&provider_key=${encodeURIComponent(providerFilter)}` : "";
      const [anomEval] = await Promise.all([
        apiRequest<AnomalyEvaluationResponse>(
          `/api/v1/anomalies/evaluate?cost_metric=${costBasis}${provQ}`,
          {
            method: "POST",
            accessToken,
            organizationId: activeOrgId,
          }
        ),
        apiRequest<RecommendationEvaluationResponse>(
          `/api/v1/waste/evaluate${providerFilter ? `?provider_key=${encodeURIComponent(providerFilter)}` : ""}`,
          {
            method: "POST",
            accessToken,
            organizationId: activeOrgId,
          }
        ),
      ]);
      setAnomalyScanNote(
        anomEval.guardrail_message ||
          `Evaluated ${anomEval.history_days_available} days (${anomEval.detection_mode}): ${anomEval.anomalies_detected} observed anomalies detected.`
      );
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Intelligence scan failed.");
    } finally {
      setScanning(false);
    }
  };

  const dailyChartOption = useMemo<EChartsCoreOption>(() => {
    const points = timeseries?.points ?? [];
    const dates = Array.from(new Set(points.map((p) => p.usage_date))).sort();
    const providers = Array.from(new Set(points.map((p) => p.provider_key))).sort();

    const series = providers.map((prov) => {
      const byDate = new Map<string, number>();
      for (const pt of points) {
        if (pt.provider_key === prov) {
          const val = costBasis === "effective" ? Number(pt.effective_cost) : Number(pt.billed_cost);
          byDate.set(pt.usage_date, val);
        }
      }
      return {
        name: prov.toUpperCase(),
        type: "bar",
        stack: "cost",
        emphasis: { focus: "series" },
        itemStyle: { color: PROVIDER_COLORS[prov] || "#60A5FA" },
        data: dates.map((d) => Number((byDate.get(d) ?? 0).toFixed(4))),
      };
    });

    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { top: 0, textStyle: { color: "#94A3B8", fontSize: 11 } },
      grid: { left: 56, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: "category",
        data: dates,
        axisLabel: { color: "#94A3B8", fontSize: 11 },
        axisLine: { lineStyle: { color: "rgba(255,255,255,0.1)" } },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", fontSize: 11, formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(255,255,255,0.06)" } },
      },
      series,
    };
  }, [timeseries, costBasis]);

  const waterfallOption = useMemo<EChartsCoreOption>(() => {
    const c = explain?.components;
    if (!c) return {};

    const bTotal = Number(c.baseline_total);
    const vNew = Number(c.new_resources_delta);
    const vVol = Number(c.volume_delta);
    const vRate = Number(c.rate_discount_delta);
    const vRem = Number(c.removed_resources_delta);
    const vFee = Number(c.fees_credits_delta);
    const cTotal = Number(c.comparison_total);

    const steps = [vNew, vVol, vRate, vRem, vFee];
    const placeholders: number[] = [0];
    const positives: (number | string)[] = ["-"];
    const negatives: (number | string)[] = ["-"];
    let running = bTotal;

    for (const val of steps) {
      if (val >= 0) {
        placeholders.push(Number(running.toFixed(4)));
        positives.push(Number(val.toFixed(4)));
        negatives.push("-");
        running += val;
      } else {
        running += val;
        placeholders.push(Number(Math.max(0, running).toFixed(4)));
        positives.push("-");
        negatives.push(Number(Math.abs(val).toFixed(4)));
      }
    }
    placeholders.push(0);
    positives.push("-");
    negatives.push("-");

    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 58, right: 20, top: 24, bottom: 32 },
      xAxis: {
        type: "category",
        data: [
          "Baseline",
          "New",
          "Volume",
          "Unit Rate",
          "Removed",
          "Credits/Fees",
          "Comparison",
        ],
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
          name: "Offset",
          type: "bar",
          stack: "Total",
          silent: true,
          itemStyle: { borderColor: "transparent", color: "transparent" },
          data: placeholders,
        },
        {
          name: "Baseline / Comparison",
          type: "bar",
          stack: "Total",
          itemStyle: { color: "#38BDF8" },
          data: [
            Number(bTotal.toFixed(4)),
            "-",
            "-",
            "-",
            "-",
            "-",
            Number(cTotal.toFixed(4)),
          ],
        },
        {
          name: "Cost Increase",
          type: "bar",
          stack: "Total",
          itemStyle: { color: "#F43F5E" },
          data: positives,
        },
        {
          name: "Cost Reduction",
          type: "bar",
          stack: "Total",
          itemStyle: { color: "#10B981" },
          data: negatives,
        },
      ],
    };
  }, [explain]);

  const topServicesOption = useMemo<EChartsCoreOption>(() => {
    const items = [...(serviceBreakdown?.items ?? [])].reverse();
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 150, right: 24, top: 12, bottom: 28 },
      xAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", fontSize: 11, formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(255,255,255,0.06)" } },
      },
      yAxis: {
        type: "category",
        data: items.map((i) => i.key),
        axisLabel: { color: "#CBD5E1", fontSize: 11, width: 135, overflow: "truncate" },
        axisLine: { lineStyle: { color: "rgba(255,255,255,0.1)" } },
      },
      series: [
        {
          name: costBasis === "effective" ? "EffectiveCost" : "BilledCost",
          type: "bar",
          itemStyle: { color: "#38BDF8", borderRadius: [0, 4, 4, 0] },
          data: items.map((i) =>
            Number(costBasis === "effective" ? i.effective_cost : i.billed_cost)
          ),
        },
      ],
    };
  }, [serviceBreakdown, costBasis]);

  const primarySpend =
    costBasis === "effective"
      ? summary?.total_effective_cost ?? "0"
      : summary?.total_billed_cost ?? "0";
  const secondarySpend =
    costBasis === "effective"
      ? summary?.total_billed_cost ?? "0"
      : summary?.total_effective_cost ?? "0";

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">Pulse Overview</h1>
            <p className="mt-1 text-sm text-slate-400">
              Active Cost Basis:{" "}
              <span className="font-tabular font-medium text-sky-300">
                {costBasis === "effective" ? "EffectiveCost (Amortized)" : "BilledCost (Invoice)"}
              </span>
              {summary?.has_any_data && summary.period_start && summary.period_end && (
                <span className="ml-3 text-slate-400">
                  · Window:{" "}
                  <span className="font-tabular text-slate-300">
                    {summary.period_start} → {summary.period_end}
                  </span>
                </span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="date"
              aria-label="Filter start date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="rounded-md border border-white/[0.1] bg-[#111722] px-2.5 py-1.5 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
            />
            <input
              type="date"
              aria-label="Filter end date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="rounded-md border border-white/[0.1] bg-[#111722] px-2.5 py-1.5 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
            />
            <select
              value={providerFilter}
              onChange={(e) => setProviderFilter(e.target.value)}
              className="rounded-md border border-white/[0.1] bg-[#111722] px-2.5 py-1.5 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
            >
              <option value="">All Providers</option>
              <option value="aws">AWS</option>
              <option value="azure">Azure</option>
              <option value="gcp">GCP</option>
            </select>
            {!isDemo && (
              <>
                <button
                  type="button"
                  disabled={scanning || !summary?.has_any_data}
                  onClick={() => void handleRunIntelligenceScan()}
                  className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-300 hover:bg-emerald-500/20 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
                  {scanning ? "Scanning..." : "Run Intelligence Scan"}
                </button>
                <Link
                  href="/imports"
                  className="inline-flex items-center gap-1.5 rounded-md border border-sky-500/30 bg-sky-500/10 px-3 py-1.5 text-xs font-medium text-sky-300 hover:bg-sky-500/20"
                >
                  <Upload className="h-3.5 w-3.5" />
                  Import Billing Export
                </Link>
              </>
            )}
          </div>
        </div>

        {anomalyScanNote && (
          <div className="rounded-md border border-sky-500/25 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-200">
            {anomalyScanNote}
          </div>
        )}

        {error && <ErrorBanner message={error} onRetry={() => void loadWorkspace()} />}

        {loading ? (
          <LoadingState label="Loading workspace overview..." />
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5">
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>Total {costBasis === "effective" ? "EffectiveCost" : "BilledCost"}</span>
                  <Activity className="h-4 w-4 text-sky-400" />
                </div>
                <div className="font-tabular mt-2 text-xl font-semibold text-slate-100">
                  {summary?.has_any_data ? fmtUsd(primarySpend) : "$0.00"}
                </div>
                <div className="font-tabular mt-1 text-xs text-slate-400">
                  {costBasis === "effective" ? "BilledCost" : "EffectiveCost"}:{" "}
                  {fmtUsd(secondarySpend)}
                </div>
              </div>

              <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5">
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>Observed Anomalies</span>
                  <AlertTriangle className="h-4 w-4 text-amber-400" />
                </div>
                <div className="font-tabular mt-2 text-xl font-semibold text-slate-100">
                  {anomalies.filter((a) => a.status === "open").length}
                </div>
                <div className="mt-1 text-xs text-slate-400">
                  Open of {anomalies.length} observed MAD anomalies
                </div>
              </div>

              <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5">
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>Normalized Records</span>
                  <Layers className="h-4 w-4 text-sky-400" />
                </div>
                <div className="font-tabular mt-2 text-xl font-semibold text-slate-100">
                  {(summary?.record_count ?? 0).toLocaleString()}
                </div>
                <div className="mt-1 truncate text-xs text-slate-400">
                  {org?.name} · {org?.reporting_currency}
                </div>
              </div>

              <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5">
                <div className="flex items-center justify-between text-xs text-slate-400">
                  <span>Security & Connectors</span>
                  <Lock className="h-4 w-4 text-sky-400" />
                </div>
                <div className="mt-2 text-lg font-semibold uppercase tracking-wide text-slate-100">
                  {activeRole || "—"}
                </div>
                <div className="mt-1 flex items-center gap-1.5 text-xs text-slate-400">
                  <Database className="h-3 w-3 text-emerald-400" />
                  RLS Active ·{" "}
                  {hasPermission("connectors:read")
                    ? `${connections.length} connectors`
                    : "Read-only"}
                </div>
              </div>
            </div>

            {!summary?.has_any_data ? (
              <EmptyState
                badge="Ready for Ingestion"
                icon={<Upload className="h-6 w-6" />}
                title="No billing data ingested for this organization yet"
                description="Upload an AWS CUR 2.0, Azure Cost Management, GCP BigQuery, or FOCUS 1.2 export to populate multi-cloud cost intelligence, PVM cost movement waterfalls, anomaly detection, and Waste Evidence Cards."
                actionLabel="Go to Billing Imports"
                actionHref="/imports"
              />
            ) : (
              <>
                {/* PVM Cost Movement Waterfall & Explanation */}
                {explain && explain.has_sufficient_data && (
                  <section className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h2 className="text-sm font-semibold text-slate-100">
                          Price–Volume–Mix (PVM) Cost Movement Waterfall
                        </h2>
                        <p className="mt-0.5 text-xs text-slate-400">
                          Baseline ({explain.baseline_start} → {explain.baseline_end}) vs.
                          Comparison ({explain.comparison_start} → {explain.comparison_end})
                        </p>
                      </div>
                      <span className="font-tabular rounded border border-emerald-500/25 bg-emerald-500/10 px-2.5 py-1 text-[11px] text-emerald-300">
                        Reconciled Diff: {explain.components.reconciliation_diff}{" "}
                        {explain.currency}
                      </span>
                    </div>

                    <p className="rounded border border-white/[0.06] bg-[#0B0F14] px-3.5 py-2.5 text-xs text-slate-200">
                      {explain.summary_explanation}
                    </p>

                    <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
                      <div className="lg:col-span-2">
                        <PulseChart
                          option={waterfallOption}
                          ariaDescription="PVM waterfall chart decomposing baseline to comparison cost movement"
                          height={280}
                        />
                      </div>
                      <div className="space-y-2 text-xs">
                        <div className="font-semibold text-slate-300">Top Movement Drivers</div>
                        {explain.top_drivers.slice(0, 5).map((d, idx) => (
                          <div
                            key={`${d.provider_key}-${d.service_name}-${idx}`}
                            className="rounded border border-white/[0.06] bg-[#0B0F14] p-2.5"
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-medium text-slate-100">
                                {d.provider_key.toUpperCase()} · {d.service_name}
                              </span>
                              <span
                                className={`font-tabular font-semibold ${
                                  Number(d.delta_amount) >= 0
                                    ? "text-rose-400"
                                    : "text-emerald-400"
                                }`}
                              >
                                {Number(d.delta_amount) >= 0 ? "+" : ""}
                                {fmtUsd(d.delta_amount)}
                              </span>
                            </div>
                            <div className="mt-1 text-[11px] text-slate-400">{d.explanation}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </section>
                )}

                <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 lg:col-span-2">
                    <div className="mb-3 flex items-center justify-between">
                      <h2 className="text-sm font-semibold text-slate-100">
                        Daily Cloud Expenditure by Provider (USD)
                      </h2>
                      <Link href="/explorer" className="text-xs text-sky-400 hover:text-sky-300">
                        Explore attribution →
                      </Link>
                    </div>
                    <PulseChart
                      option={dailyChartOption}
                      ariaDescription="Stacked daily cloud cost chart grouped by provider"
                      height={290}
                    />
                  </div>

                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-4">
                    <h2 className="text-sm font-semibold text-slate-100">Provider Distribution</h2>
                    <div className="space-y-3">
                      {summary.provider_totals.map((p) => {
                        const val = costBasis === "effective" ? p.effective_cost : p.billed_cost;
                        return (
                          <div key={p.provider_key} className="space-y-1">
                            <div className="flex items-center justify-between text-xs">
                              <span className="font-semibold uppercase text-slate-200">
                                {p.provider_key}
                              </span>
                              <span className="font-tabular text-slate-300">
                                {fmtUsd(val)} ({p.share_percent}%)
                              </span>
                            </div>
                            <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                              <div
                                className="h-full rounded-full"
                                style={{
                                  width: `${Math.min(100, Math.max(2, p.share_percent))}%`,
                                  backgroundColor: PROVIDER_COLORS[p.provider_key] || "#38BDF8",
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {freshness && freshness.providers.length > 0 && (
                      <div className="border-t border-white/[0.08] pt-3 text-xs text-slate-400">
                        <div className="font-medium text-slate-300">Snapshot Freshness</div>
                        {freshness.providers.map((fp) => (
                          <div
                            key={fp.provider_key}
                            className="mt-1 flex items-center justify-between text-[11px]"
                          >
                            <span className="uppercase">{fp.provider_key}</span>
                            <span className="font-tabular">
                              {fp.latest_period_start} ({fp.period_status})
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5">
                    <h2 className="mb-3 text-sm font-semibold text-slate-100">
                      Top Cloud Services ({costBasis === "effective" ? "EffectiveCost" : "BilledCost"})
                    </h2>
                    <PulseChart
                      option={topServicesOption}
                      ariaDescription="Horizontal bar chart of top cloud services by spend"
                      height={260}
                    />
                  </div>

                  <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-3">
                    <div className="flex items-center justify-between">
                      <h2 className="text-sm font-semibold text-slate-100">
                        Observed Billing Anomalies (MAD)
                      </h2>
                      <Link href="/waste" className="text-xs text-sky-400 hover:text-sky-300">
                        Open Waste & Anomalies →
                      </Link>
                    </div>
                    {anomalies.length === 0 ? (
                      <p className="rounded border border-white/[0.06] bg-[#0B0F14] p-4 text-xs text-slate-400">
                        No observed billing anomalies recorded yet. Click &ldquo;Run Intelligence
                        Scan&rdquo; above once at least 14 days of billing history are ingested.
                      </p>
                    ) : (
                      <div className="space-y-2.5">
                        {anomalies.slice(0, 4).map((a) => (
                          <div
                            key={a.id}
                            className="rounded border border-white/[0.06] bg-[#0B0F14] p-3 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-tabular font-semibold text-slate-100">
                                {a.detected_date} ·{" "}
                                <span className="uppercase text-amber-300">{a.severity}</span>
                              </span>
                              <span className="font-tabular text-rose-400">
                                +{fmtUsd(a.deviation_amount)} (Z={Number(a.mad_score).toFixed(1)})
                              </span>
                            </div>
                            <p className="mt-1 text-[11px] text-slate-400">{a.explanation}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}
