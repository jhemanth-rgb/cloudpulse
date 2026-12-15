"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  Filter,
  Info,
  RefreshCw,
  ShieldCheck,
  X,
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
  SavingsLedgerDetailResponse,
  SavingsLedgerEntryOut,
  SavingsLedgerListResponse,
  SavingsLedgerSummary,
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

const STAGE_BADGE: Record<string, string> = {
  identified: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  accepted: "border-indigo-500/30 bg-indigo-500/10 text-indigo-300",
  simulated: "border-violet-500/30 bg-violet-500/10 text-violet-300",
  implemented: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  verified: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  rejected: "border-rose-500/30 bg-rose-500/10 text-rose-300",
};

const VERIFICATION_BADGE: Record<string, string> = {
  pending: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  measuring: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  verified: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  partial: "border-teal-500/30 bg-teal-500/10 text-teal-300",
  reverted: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  inconclusive: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  not_applicable: "border-slate-600/30 bg-slate-700/20 text-slate-400",
};

export default function SavingsLedgerPage() {
  const { accessToken, activeOrgId, hasPermission } = useAuth();
  const canTriage = hasPermission("waste:triage");

  const [summary, setSummary] = useState<SavingsLedgerSummary | null>(null);
  const [entries, setEntries] = useState<SavingsLedgerEntryOut[]>([]);
  const [detail, setDetail] = useState<SavingsLedgerDetailResponse | null>(null);

  const [stageFilter, setStageFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [reevaluatingId, setReevaluatingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadLedger = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "100" });
      if (stageFilter) qs.set("record_stage", stageFilter);
      if (statusFilter) qs.set("verification_status", statusFilter);
      if (providerFilter) qs.set("provider_key", providerFilter);

      const res = await apiRequest<SavingsLedgerListResponse>(`/api/v1/savings-ledger?${qs.toString()}`, {
        accessToken,
        organizationId: activeOrgId,
      });
      setSummary(res.summary);
      setEntries(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Savings Ledger.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId, providerFilter, stageFilter, statusFilter]);

  useEffect(() => {
    void loadLedger();
  }, [loadLedger]);

  const handleInspect = async (id: string) => {
    if (!accessToken || !activeOrgId) return;
    try {
      const d = await apiRequest<SavingsLedgerDetailResponse>(`/api/v1/savings-ledger/${id}`, {
        accessToken,
        organizationId: activeOrgId,
      });
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load ledger inspection record.");
    }
  };

  const handleReevaluate = async (id: string) => {
    if (!accessToken || !activeOrgId) return;
    setReevaluatingId(id);
    setError(null);
    setNotice(null);
    try {
      const updated = await apiRequest<SavingsLedgerEntryOut>(`/api/v1/savings-ledger/${id}/reevaluate`, {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
      });
      setNotice(
        `Counterfactual verification updated: status='${updated.verification_status}', realized=${fmtMoney(
          updated.realized_savings_to_date,
          updated.currency
        )}.`
      );
      await loadLedger();
      if (detail?.entry.id === id) {
        await handleInspect(id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to re-evaluate savings.");
    } finally {
      setReevaluatingId(null);
    }
  };

  const timeChartOption = useMemo<EChartsCoreOption | null>(() => {
    if (!summary || summary.savings_over_time.length === 0) return null;
    return {
      tooltip: { trigger: "axis" },
      legend: { data: ["Daily Expected Savings", "Daily Realized Savings"], textStyle: { color: "#CBD5E1" } },
      grid: { left: 56, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: "category",
        data: summary.savings_over_time.map((p) => p.usage_date),
        axisLabel: { color: "#94A3B8", fontSize: 10 },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(148,163,184,0.12)" } },
      },
      series: [
        {
          name: "Daily Expected Savings",
          type: "line",
          smooth: true,
          lineStyle: { type: "dashed", color: "#94A3B8" },
          itemStyle: { color: "#94A3B8" },
          data: summary.savings_over_time.map((p) => Number(p.daily_expected_savings)),
        },
        {
          name: "Daily Realized Savings",
          type: "bar",
          itemStyle: { color: "#34D399", borderRadius: [3, 3, 0, 0] },
          data: summary.savings_over_time.map((p) => Number(p.daily_realized_savings)),
        },
      ],
    };
  }, [summary]);

  const providerChartOption = useMemo<EChartsCoreOption | null>(() => {
    if (!summary || summary.by_provider.length === 0) return null;
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      legend: { data: ["Expected Monthly", "Verified Realized To Date"], textStyle: { color: "#CBD5E1" } },
      grid: { left: 56, right: 20, top: 36, bottom: 28 },
      xAxis: {
        type: "category",
        data: summary.by_provider.map((p) => p.provider_key.toUpperCase()),
        axisLabel: { color: "#94A3B8" },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(148,163,184,0.12)" } },
      },
      series: [
        {
          name: "Expected Monthly",
          type: "bar",
          itemStyle: { color: "#6366F1", borderRadius: [4, 4, 0, 0] },
          data: summary.by_provider.map((p) => Number(p.expected_monthly_savings)),
        },
        {
          name: "Verified Realized To Date",
          type: "bar",
          itemStyle: { color: "#34D399", borderRadius: [4, 4, 0, 0] },
          data: summary.by_provider.map((p) => Number(p.realized_savings_to_date)),
        },
      ],
    };
  }, [summary]);

  const detailVerificationChart = useMemo<EChartsCoreOption | null>(() => {
    if (!detail || detail.entry.daily_verification_series.length === 0) return null;
    const pts = detail.entry.daily_verification_series;
    return {
      tooltip: { trigger: "axis" },
      legend: { data: ["Immutable Pre-Action Baseline", "Post-Action Observed"], textStyle: { color: "#CBD5E1" } },
      grid: { left: 54, right: 16, top: 32, bottom: 26 },
      xAxis: {
        type: "category",
        data: pts.map((p) => p.usage_date),
        axisLabel: { color: "#94A3B8", fontSize: 10 },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#94A3B8", formatter: "${value}" },
        splitLine: { lineStyle: { color: "rgba(148,163,184,0.12)" } },
      },
      series: [
        {
          name: "Immutable Pre-Action Baseline",
          type: "line",
          lineStyle: { type: "dashed", color: "#94A3B8" },
          itemStyle: { color: "#94A3B8" },
          data: pts.map((p) => Number(p.baseline_daily_effective)),
        },
        {
          name: "Post-Action Observed",
          type: "line",
          smooth: true,
          itemStyle: { color: "#38BDF8" },
          areaStyle: { color: "rgba(56,189,248,0.12)" },
          data: pts.map((p) => Number(p.actual_daily_effective)),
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
            <h1 className="text-xl font-semibold text-slate-100">Savings Ledger</h1>
            <p className="text-sm text-slate-400">
              Counterfactual post-action verification separating identified, simulated, implemented, and verified savings.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadLedger()}
            className="flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#111722] px-3 py-1.5 text-xs text-slate-200 hover:bg-white/[0.05]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Ledger
          </button>
        </div>

        {error && <ErrorBanner message={error} onRetry={() => void loadLedger()} />}
        {notice && (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
            <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
            <span>{notice}</span>
          </div>
        )}

        {loading ? (
          <LoadingState label="Loading Savings Ledger..." />
        ) : (
          <>
            {summary && (
              <>
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                    <p className="text-xs text-slate-400">Identified Pipeline (Overlap-Safe)</p>
                    <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-slate-100">
                      {fmtMoney(summary.total_identified_monthly_savings, currency)}/mo
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Accepted: <span className="font-mono text-indigo-300">{fmtMoney(summary.total_accepted_monthly_savings, currency)}/mo</span>
                    </p>
                  </div>
                  <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                    <p className="text-xs text-slate-400">Simulated Scenario Benchmark</p>
                    <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-violet-300">
                      {fmtMoney(summary.total_simulated_monthly_savings, currency)}/mo
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Hypothetical model only (not realized)
                    </p>
                  </div>
                  <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                    <p className="text-xs text-slate-400">Implemented Expected Monthly</p>
                    <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-amber-300">
                      {fmtMoney(summary.total_implemented_expected_monthly, currency)}/mo
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Observed run-rate: <span className="font-mono">{fmtMoney(summary.total_observed_monthly_runrate_savings, currency)}/mo</span>
                    </p>
                  </div>
                  <div className="rounded-xl border border-emerald-500/25 bg-[#111722] p-4">
                    <p className="text-xs text-slate-400">Verified Realized To Date</p>
                    <p className="mt-1 font-mono text-2xl font-semibold tabular-nums text-emerald-400">
                      {fmtMoney(summary.total_verified_realized_to_date, currency)}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Realization rate:{" "}
                      <span className="font-mono text-emerald-300">
                        {summary.overall_realization_pct !== null
                          ? `${summary.overall_realization_pct}%`
                          : "Awaiting >=7d post-data"}
                      </span>
                    </p>
                  </div>
                </div>

                <div className="flex items-start gap-2 rounded-lg border border-sky-500/20 bg-sky-500/5 px-4 py-2.5 text-xs text-sky-200/90">
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
                  <span>{summary.double_count_protection_note}</span>
                </div>

                {(timeChartOption || providerChartOption) && (
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                    <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Realized vs. Expected Savings Over Time
                      </h2>
                      {timeChartOption ? (
                        <PulseChart
                          option={timeChartOption}
                          ariaDescription="Daily expected versus realized counterfactual savings over time"
                          height={240}
                        />
                      ) : (
                        <div className="flex h-[240px] items-center justify-center text-xs text-slate-500">
                          Post-implementation billing days will appear here once recommendations are marked implemented.
                        </div>
                      )}
                    </div>

                    <div className="rounded-xl border border-white/[0.08] bg-[#111722] p-4">
                      <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
                        Ledger Expectations vs. Verified Realized by Provider
                      </h2>
                      {providerChartOption ? (
                        <PulseChart
                          option={providerChartOption}
                          ariaDescription="Expected monthly savings versus verified realized savings by provider"
                          height={240}
                        />
                      ) : (
                        <div className="flex h-[240px] items-center justify-center text-xs text-slate-500">
                          No provider breakdown records yet.
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}

            {/* Filters */}
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-white/[0.08] bg-[#111722] p-3">
              <div className="flex items-center gap-1.5 text-xs text-slate-400">
                <Filter className="h-3.5 w-3.5" />
                <span>Filter Ledger</span>
              </div>
              <select
                aria-label="Filter by ledger stage"
                value={stageFilter}
                onChange={(e) => setStageFilter(e.target.value)}
                className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
              >
                <option value="">All Stages</option>
                <option value="identified">Identified</option>
                <option value="accepted">Accepted</option>
                <option value="simulated">Simulated</option>
                <option value="implemented">Implemented</option>
                <option value="verified">Verified</option>
                <option value="rejected">Rejected</option>
              </select>
              <select
                aria-label="Filter by verification status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
              >
                <option value="">All Verification Verdicts</option>
                <option value="pending">Pending</option>
                <option value="measuring">Measuring (&lt;7d post-data)</option>
                <option value="verified">Verified (&gt;=80% realized)</option>
                <option value="partial">Partial (25%–79%)</option>
                <option value="reverted">Reverted</option>
                <option value="inconclusive">Inconclusive / Confounded</option>
              </select>
              <select
                aria-label="Filter by provider"
                value={providerFilter}
                onChange={(e) => setProviderFilter(e.target.value)}
                className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-200"
              >
                <option value="">All Providers</option>
                <option value="aws">AWS</option>
                <option value="azure">Azure</option>
                <option value="gcp">GCP</option>
                <option value="multi_cloud">Multi-Cloud</option>
              </select>
            </div>

            {entries.length === 0 ? (
              <EmptyState
                icon={<ShieldCheck className="h-6 w-6" />}
                title="No Savings Ledger records yet"
                description="Run an optimization scan or save a scenario in Optimization Studio to start tracking identified, simulated, implemented, and verified savings."
                actionLabel="Open Optimization Studio"
                actionHref="/optimization"
              />
            ) : (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                <div
                  className={`${
                    detail ? "lg:col-span-7" : "lg:col-span-12"
                  } overflow-x-auto rounded-xl border border-white/[0.08] bg-[#111722] p-4`}
                >
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-white/[0.08] text-slate-400">
                      <tr>
                        <th className="pb-2">Scope & Service</th>
                        <th className="pb-2">Stage</th>
                        <th className="pb-2">Verification</th>
                        <th className="pb-2 text-right">Baseline / mo</th>
                        <th className="pb-2 text-right">Expected / mo</th>
                        <th className="pb-2 text-right">Realized To Date</th>
                        <th className="pb-2 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.05] text-slate-200">
                      {entries.map((entry) => {
                        const stgCls = STAGE_BADGE[entry.record_stage] ?? STAGE_BADGE.identified;
                        const verCls =
                          VERIFICATION_BADGE[entry.verification_status] ?? VERIFICATION_BADGE.pending;
                        return (
                          <tr key={entry.id} className="hover:bg-white/[0.02]">
                            <td className="py-2.5 pr-3">
                              <div className="font-medium text-slate-100">
                                {entry.provider_key.toUpperCase()} · {entry.service_name}
                              </div>
                              <div className="text-[11px] text-slate-400">
                                {entry.resource_id || "Portfolio / Service Scope"}
                              </div>
                              {entry.confounding_flags.length > 0 && (
                                <div className="mt-1 flex flex-wrap gap-1">
                                  {entry.confounding_flags.map((flg) => (
                                    <span
                                      key={flg}
                                      className="rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-200"
                                    >
                                      {flg}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </td>
                            <td className="py-2.5 pr-2">
                              <span className={`rounded border px-2 py-0.5 text-[11px] capitalize ${stgCls}`}>
                                {entry.record_stage}
                              </span>
                            </td>
                            <td className="py-2.5 pr-2">
                              <span className={`rounded border px-2 py-0.5 text-[11px] capitalize ${verCls}`}>
                                {entry.verification_status}
                              </span>
                            </td>
                            <td className="py-2.5 pr-2 text-right font-mono tabular-nums text-slate-300">
                              {fmtMoney(entry.baseline_monthly_effective, entry.currency)}
                            </td>
                            <td className="py-2.5 pr-2 text-right font-mono tabular-nums text-sky-300">
                              {fmtMoney(entry.expected_monthly_savings, entry.currency)}
                            </td>
                            <td className="py-2.5 pr-2 text-right font-mono tabular-nums">
                              <span className="text-emerald-400">
                                {fmtMoney(entry.realized_savings_to_date, entry.currency)}
                              </span>
                              {entry.realization_rate_pct !== null && (
                                <div className="text-[10px] text-slate-400">
                                  {entry.realization_rate_pct}% realization
                                </div>
                              )}
                            </td>
                            <td className="py-2.5 text-right">
                              <div className="flex justify-end gap-1.5">
                                <button
                                  type="button"
                                  onClick={() => void handleInspect(entry.id)}
                                  className="rounded border border-white/[0.08] bg-[#0B0F14] px-2 py-1 text-[11px] text-slate-200 hover:bg-white/[0.05]"
                                >
                                  <Eye className="inline h-3 w-3 mr-1 text-sky-400" />
                                  Inspect
                                </button>
                                {canTriage &&
                                  (entry.record_stage === "implemented" ||
                                    entry.record_stage === "verified") && (
                                    <button
                                      type="button"
                                      disabled={reevaluatingId === entry.id}
                                      onClick={() => void handleReevaluate(entry.id)}
                                      className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 text-[11px] text-emerald-200 hover:bg-emerald-500/20 disabled:opacity-50"
                                    >
                                      {reevaluatingId === entry.id ? "..." : "Re-evaluate"}
                                    </button>
                                  )}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {detail && (
                  <div className="lg:col-span-5">
                    <div className="sticky top-4 space-y-4 rounded-xl border border-emerald-400/20 bg-[#111722] p-5">
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <span className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                            Counterfactual Verification Audit
                          </span>
                          <h3 className="text-sm font-semibold text-slate-100">
                            {detail.entry.provider_key.toUpperCase()} · {detail.entry.service_name}
                          </h3>
                        </div>
                        <button
                          type="button"
                          onClick={() => setDetail(null)}
                          aria-label="Close verification audit"
                          className="rounded p-1 text-slate-400 hover:bg-white/[0.06] hover:text-slate-100"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </div>

                      <div className="space-y-2 rounded-lg border border-white/[0.06] bg-[#0B0F14] p-3 text-xs">
                        <div className="flex justify-between">
                          <span className="text-slate-400">Immutable Baseline Window</span>
                          <span className="font-mono text-slate-200">
                            {detail.entry.baseline_window_start} → {detail.entry.baseline_window_end}
                          </span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">Baseline Daily Effective</span>
                          <span className="font-mono text-slate-200">
                            {fmtMoney(detail.entry.baseline_daily_effective, detail.entry.currency)}/day
                          </span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">Observed Monthly Savings Run-Rate</span>
                          <span className="font-mono text-emerald-300">
                            {fmtMoney(detail.entry.observed_monthly_runrate_savings, detail.entry.currency)}/mo
                          </span>
                        </div>
                        <div className="pt-1 text-slate-400">
                          <span className="font-medium text-slate-200">Methodology: </span>
                          {detail.entry.attribution_methodology}
                        </div>
                      </div>

                      {detail.entry.verification_status === "measuring" && (
                        <div className="flex items-start gap-2 rounded-lg border border-sky-500/25 bg-sky-500/10 p-3 text-xs text-sky-200">
                          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-400" />
                          <span>
                            Insufficient post-action billing data (&lt;7 days ingested). CLOUDPULSE refuses to claim verified savings until at least 7 post-implementation days are measured.
                          </span>
                        </div>
                      )}

                      {detail.entry.confounding_flags.some((f) => f !== "insufficient_post_data") && (
                        <div className="flex items-start gap-2 rounded-lg border border-amber-500/25 bg-amber-500/10 p-3 text-xs text-amber-200">
                          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                          <span>
                            Confounding factors detected: {detail.entry.confounding_flags.join(", ")}.
                          </span>
                        </div>
                      )}

                      {detailVerificationChart && (
                        <div className="rounded-lg border border-white/[0.06] bg-[#0B0F14] p-3">
                          <p className="mb-1 text-xs font-medium text-slate-300">
                            Immutable Pre-Action Baseline vs. Post-Action Spend
                          </p>
                          <PulseChart
                            option={detailVerificationChart}
                            ariaDescription="Immutable pre-action daily baseline versus observed post-action daily spend"
                            height={210}
                          />
                        </div>
                      )}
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
