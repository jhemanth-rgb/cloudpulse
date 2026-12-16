"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Download, FileSearch, Layers, Search, X } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/states/EmptyState";
import { ErrorBanner } from "@/components/states/ErrorBanner";
import { LoadingState } from "@/components/states/LoadingState";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  CanonicalRecordOut,
  CanonicalRecordsResponse,
  CostBreakdownResponse,
  ParquetAnalyticsResponse,
} from "@/lib/types";

const DIMENSIONS = [
  { value: "service_name", label: "Service Name" },
  { value: "provider_key", label: "Cloud Provider" },
  { value: "sub_account_id", label: "Account / Subscription / Project" },
  { value: "region_id", label: "Region" },
  { value: "resource_id", label: "Resource ID" },
  { value: "cost_center_id", label: "Cost Center" },
  { value: "billing_period", label: "Billing Period" },
  { value: "billing_currency", label: "Billing Currency" },
  { value: "service_category", label: "Service Category" },
  { value: "charge_category", label: "Charge Category" },
];

function fmtUsd(val: string | number): string {
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return "$0.00";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(num);
}

export default function ExplorerPage() {
  const { accessToken, activeOrgId, costBasis } = useAuth();
  const [dimension, setDimension] = useState("service_name");
  const [providerFilter, setProviderFilter] = useState("");
  const [regionFilter, setRegionFilter] = useState("");
  const [currencyFilter, setCurrencyFilter] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [breakdownOffset, setBreakdownOffset] = useState(0);
  const [recordsOffset, setRecordsOffset] = useState(0);

  const [breakdown, setBreakdown] = useState<CostBreakdownResponse | null>(null);
  const [records, setRecords] = useState<CanonicalRecordsResponse | null>(null);
  const [parquetStats, setParquetStats] = useState<ParquetAnalyticsResponse | null>(null);
  const [selectedRecord, setSelectedRecord] = useState<CanonicalRecordOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadExplorer = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const common = new URLSearchParams();
      if (providerFilter) common.set("provider_key", providerFilter);
      if (regionFilter.trim()) common.set("region_id", regionFilter.trim());
      if (currencyFilter.trim()) common.set("billing_currency", currencyFilter.trim().toUpperCase());
      if (startDate) common.set("start_date", startDate);
      if (endDate) common.set("end_date", endDate);

      const bdParams = new URLSearchParams(common);
      bdParams.set("dimension", dimension);
      bdParams.set("limit", "20");
      bdParams.set("offset", String(breakdownOffset));

      const recParams = new URLSearchParams(common);
      recParams.set("limit", "50");
      recParams.set("offset", String(recordsOffset));

      const [bdRes, recRes] = await Promise.all([
        apiRequest<CostBreakdownResponse>(`/api/v1/analytics/breakdown?${bdParams.toString()}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<CanonicalRecordsResponse>(`/api/v1/analytics/records?${recParams.toString()}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);
      setBreakdown(bdRes);
      setRecords(recRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to query Cloud Explorer analytics.");
    } finally {
      setLoading(false);
    }
  }, [
    accessToken,
    activeOrgId,
    breakdownOffset,
    currencyFilter,
    dimension,
    endDate,
    providerFilter,
    recordsOffset,
    regionFilter,
    startDate,
  ]);

  // Keep DuckDB/Blob Parquet scan independent of table pagination and sub-filters
  useEffect(() => {
    if (!accessToken || !activeOrgId) return;
    let cancelled = false;
    void apiRequest<ParquetAnalyticsResponse>(
      `/api/v1/analytics/parquet-summary${
        providerFilter ? `?provider_key=${encodeURIComponent(providerFilter)}` : ""
      }`,
      { accessToken, organizationId: activeOrgId }
    )
      .then((pqRes) => {
        if (!cancelled) setParquetStats(pqRes);
      })
      .catch(() => {
        if (!cancelled) setParquetStats(null);
      });
    return () => {
      cancelled = true;
    };
  }, [accessToken, activeOrgId, providerFilter]);

  useEffect(() => {
    void loadExplorer();
  }, [loadExplorer]);

  const handleExportCsv = async () => {
    if (!accessToken || !activeOrgId) return;
    setExporting(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (providerFilter) qs.set("provider_key", providerFilter);
      if (startDate) qs.set("start_date", startDate);
      if (endDate) qs.set("end_date", endDate);
      const qStr = qs.toString() ? `?${qs.toString()}` : "";
      const resp = await fetch(`/api/bff/v1/analytics/export.csv${qStr}`, {
        credentials: "same-origin",
        headers: {
          "X-Organization-Id": activeOrgId,
        },
      });
      if (!resp.ok) {
        throw new Error(`CSV export failed with status ${resp.status}`);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "cloudpulse-canonical-costs.csv";
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to export canonical CSV.");
    } finally {
      setExporting(false);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">Cloud Explorer</h1>
            <p className="mt-1 text-sm text-slate-400">
              Multi-dimensional FOCUS 1.2 cost attribution across providers, services, accounts,
              regions, resources, cost centers, billing periods, and currencies.
            </p>
          </div>
          <button
            type="button"
            disabled={exporting}
            onClick={() => void handleExportCsv()}
            className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.12] bg-[#161E2E] px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-[#1E293B] disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" /> {exporting ? "Exporting..." : "Export Sanitized CSV"}
          </button>
        </div>

        {/* Attribution Filter Bar */}
        <div className="grid grid-cols-2 gap-3 rounded-lg border border-white/[0.08] bg-[#111722] p-4 sm:grid-cols-3 lg:grid-cols-6">
          <div>
            <label className="block text-[11px] text-slate-400">Group By</label>
            <select
              value={dimension}
              onChange={(e) => {
                setBreakdownOffset(0);
                setDimension(e.target.value);
              }}
              className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            >
              {DIMENSIONS.map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-400">Provider</label>
            <select
              value={providerFilter}
              onChange={(e) => {
                setBreakdownOffset(0);
                setRecordsOffset(0);
                setProviderFilter(e.target.value);
              }}
              className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            >
              <option value="">All Providers</option>
              <option value="aws">AWS</option>
              <option value="azure">Azure</option>
              <option value="gcp">GCP</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-slate-400">Region ID</label>
            <input
              type="text"
              placeholder="e.g. us-east-1"
              value={regionFilter}
              onChange={(e) => {
                setBreakdownOffset(0);
                setRecordsOffset(0);
                setRegionFilter(e.target.value);
              }}
              className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400">Billing Currency</label>
            <input
              type="text"
              placeholder="e.g. USD, EUR"
              maxLength={3}
              value={currencyFilter}
              onChange={(e) => {
                setBreakdownOffset(0);
                setRecordsOffset(0);
                setCurrencyFilter(e.target.value);
              }}
              className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs uppercase text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400">Start Date</label>
            <input
              type="date"
              value={startDate}
              onChange={(e) => {
                setBreakdownOffset(0);
                setRecordsOffset(0);
                setStartDate(e.target.value);
              }}
              className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[11px] text-slate-400">End Date</label>
            <input
              type="date"
              value={endDate}
              onChange={(e) => {
                setBreakdownOffset(0);
                setRecordsOffset(0);
                setEndDate(e.target.value);
              }}
              className="mt-1 w-full rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
            />
          </div>
        </div>

        {error && <ErrorBanner message={error} onRetry={() => void loadExplorer()} />}

        {loading ? (
          <LoadingState label="Querying cost attribution & DuckDB Parquet..." />
        ) : !records || records.total === 0 ? (
          <EmptyState
            badge="No Active Records"
            icon={<Search className="h-6 w-6" />}
            title="No canonical cost records match your filter"
            description="Upload a billing file from AWS, Azure, GCP, or FOCUS format—or widen your attribution filters above."
            actionLabel="Go to Billing Imports"
            actionHref="/imports"
          />
        ) : (
          <>
            {parquetStats && parquetStats.files_scanned > 0 && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-sky-500/20 bg-sky-500/5 px-4 py-3 text-xs text-slate-300">
                <div className="flex items-center gap-2">
                  <Layers className="h-4 w-4 text-sky-400" />
                  <span>
                    <strong className="text-slate-100">DuckDB Parquet Engine:</strong> Scanned{" "}
                    <span className="font-tabular text-sky-300">{parquetStats.files_scanned}</span>{" "}
                    file(s),{" "}
                    <span className="font-tabular text-sky-300">
                      {parquetStats.total_rows.toLocaleString()}
                    </span>{" "}
                    canonical rows in{" "}
                    <span className="font-tabular text-emerald-300">
                      {parquetStats.query_duration_ms} ms
                    </span>
                  </span>
                </div>
                <div className="font-tabular text-slate-300">
                  Parquet Effective: {fmtUsd(parquetStats.total_effective_cost)} · Billed:{" "}
                  {fmtUsd(parquetStats.total_billed_cost)}
                </div>
              </div>
            )}

            <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] px-5 py-3">
                <h2 className="text-sm font-semibold text-slate-100">
                  Attribution by {DIMENSIONS.find((d) => d.value === dimension)?.label} (
                  {breakdown?.total_count ?? 0} groups)
                </h2>
                {breakdown && breakdown.total_count > breakdown.limit && (
                  <div className="flex items-center gap-2 text-xs">
                    <button
                      type="button"
                      disabled={breakdownOffset === 0}
                      onClick={() => setBreakdownOffset((o) => Math.max(0, o - 20))}
                      className="rounded border border-white/[0.1] px-2 py-1 text-slate-300 disabled:opacity-40"
                    >
                      Prev
                    </button>
                    <span className="font-tabular text-slate-400">
                      {breakdownOffset + 1}–
                      {Math.min(breakdownOffset + breakdown.items.length, breakdown.total_count)} /{" "}
                      {breakdown.total_count}
                    </span>
                    <button
                      type="button"
                      disabled={breakdownOffset + breakdown.limit >= breakdown.total_count}
                      onClick={() => setBreakdownOffset((o) => o + 20)}
                      className="rounded border border-white/[0.1] px-2 py-1 text-slate-300 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-white/[0.08] bg-[#0B0F14]/60 text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Dimension Key</th>
                      <th className="px-4 py-2.5 font-medium text-right">Records</th>
                      <th className="px-4 py-2.5 font-medium text-right">BilledCost (USD)</th>
                      <th className="px-4 py-2.5 font-medium text-right">EffectiveCost (USD)</th>
                      <th className="px-4 py-2.5 font-medium text-right">Share</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06] text-slate-200">
                    {(breakdown?.items ?? []).map((item) => (
                      <tr key={item.key} className="hover:bg-white/[0.02]">
                        <td className="max-w-sm truncate px-4 py-2.5 font-medium text-slate-100">
                          {item.key}
                        </td>
                        <td className="font-tabular px-4 py-2.5 text-right text-slate-400">
                          {item.record_count.toLocaleString()}
                        </td>
                        <td className="font-tabular px-4 py-2.5 text-right">
                          {fmtUsd(item.billed_cost)}
                        </td>
                        <td className="font-tabular px-4 py-2.5 text-right font-semibold text-sky-300">
                          {fmtUsd(item.effective_cost)}
                        </td>
                        <td className="font-tabular px-4 py-2.5 text-right text-slate-400">
                          {item.share_percent}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] px-5 py-3">
                <h2 className="text-sm font-semibold text-slate-100">
                  Canonical Line Items & Provenance ({records.total.toLocaleString()} rows)
                </h2>
                {records.total > records.limit && (
                  <div className="flex items-center gap-2 text-xs">
                    <button
                      type="button"
                      disabled={recordsOffset === 0}
                      onClick={() => setRecordsOffset((o) => Math.max(0, o - 50))}
                      className="rounded border border-white/[0.1] px-2 py-1 text-slate-300 disabled:opacity-40"
                    >
                      Prev
                    </button>
                    <button
                      type="button"
                      disabled={recordsOffset + records.limit >= records.total}
                      onClick={() => setRecordsOffset((o) => o + 50)}
                      className="rounded border border-white/[0.1] px-2 py-1 text-slate-300 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-white/[0.08] bg-[#0B0F14]/60 text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Provider</th>
                      <th className="px-4 py-2.5 font-medium">Service / Charge</th>
                      <th className="px-4 py-2.5 font-medium">Resource / Region</th>
                      <th className="px-4 py-2.5 font-medium">Provenance</th>
                      <th className="px-4 py-2.5 font-medium text-right">
                        {costBasis === "effective" ? "EffectiveCost" : "BilledCost"}
                      </th>
                      <th className="px-4 py-2.5 font-medium text-right">Inspect</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06] text-slate-200">
                    {records.items.map((rec) => (
                      <tr
                        key={rec.id}
                        onClick={() => setSelectedRecord(rec)}
                        className="cursor-pointer hover:bg-white/[0.03]"
                      >
                        <td className="px-4 py-2.5 uppercase font-semibold text-sky-400">
                          {rec.provider_key}
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="font-medium text-slate-100">{rec.service_name}</div>
                          <div className="text-[11px] text-slate-400">
                            {rec.service_category} · {rec.charge_category}
                          </div>
                        </td>
                        <td className="px-4 py-2.5">
                          <div className="max-w-xs truncate text-slate-200">
                            {rec.resource_id || rec.sub_account_id || "—"}
                          </div>
                          <div className="text-[11px] text-slate-400">
                            {rec.region_id || "global"} · {rec.billing_currency}
                          </div>
                        </td>
                        <td className="font-tabular px-4 py-2.5 text-[11px] text-slate-400">
                          {rec.original_filename || "import"} · {rec.source_row_ref}
                        </td>
                        <td className="font-tabular px-4 py-2.5 text-right font-medium text-slate-100">
                          {fmtUsd(
                            costBasis === "effective"
                              ? rec.effective_cost_normalized
                              : rec.billed_cost_normalized
                          )}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setSelectedRecord(rec);
                            }}
                            className="inline-flex items-center gap-1 rounded border border-white/[0.1] px-2 py-1 text-[11px] text-sky-300 hover:bg-white/[0.05]"
                          >
                            <FileSearch className="h-3 w-3" /> Lineage
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {selectedRecord && (
          <div className="fixed inset-0 z-50 flex justify-end bg-black/60">
            <div className="h-full w-full max-w-lg overflow-y-auto border-l border-white/[0.1] bg-[#0B0F14] p-6 space-y-5">
              <div className="flex items-center justify-between border-b border-white/[0.08] pb-3">
                <div>
                  <h3 className="text-sm font-semibold text-slate-100">
                    Canonical Source Provenance
                  </h3>
                  <p className="text-xs text-slate-400">
                    {selectedRecord.provider_key.toUpperCase()} · {selectedRecord.source_row_ref}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedRecord(null)}
                  className="rounded p-1 text-slate-400 hover:bg-white/[0.08] hover:text-slate-100"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded border border-white/[0.08] bg-[#111722] p-3">
                  <div className="text-slate-400">
                    Billed Cost ({selectedRecord.billing_currency})
                  </div>
                  <div className="font-tabular mt-1 text-sm font-semibold text-slate-100">
                    {selectedRecord.billed_cost} (USD {selectedRecord.billed_cost_normalized})
                  </div>
                </div>
                <div className="rounded border border-white/[0.08] bg-[#111722] p-3">
                  <div className="text-slate-400">
                    Effective Cost ({selectedRecord.billing_currency})
                  </div>
                  <div className="font-tabular mt-1 text-sm font-semibold text-sky-300">
                    {selectedRecord.effective_cost} (USD {selectedRecord.effective_cost_normalized})
                  </div>
                </div>
              </div>

              <div className="space-y-2 text-xs">
                <div className="font-medium text-slate-300">Normalized Allocation Tags</div>
                <pre className="overflow-x-auto rounded border border-white/[0.08] bg-[#111722] p-3 text-[11px] text-slate-300">
                  {JSON.stringify(selectedRecord.tags, null, 2)}
                </pre>
              </div>

              <div className="space-y-2 text-xs">
                <div className="font-medium text-slate-300">
                  Preserved Provider-Specific Extensions
                </div>
                <pre className="overflow-x-auto rounded border border-white/[0.08] bg-[#111722] p-3 text-[11px] text-emerald-300">
                  {JSON.stringify(selectedRecord.provider_extensions, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
