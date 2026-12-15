"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Eye,
  Info,
  RefreshCw,
  ShieldAlert,
  X,
} from "lucide-react";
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
  RecommendationDetailResponse,
  RecommendationEvaluationResponse,
  RecommendationListResponse,
  RecommendationOut,
} from "@/lib/types";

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

const EVIDENCE_SOURCE_BADGE: Record<string, { label: string; cls: string }> = {
  telemetry_supported: {
    label: "Telemetry Supported",
    cls: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  },
  provider_verified: {
    label: "Provider Verified",
    cls: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  },
  provider_metadata: {
    label: "Provider Metadata Supported",
    cls: "border-sky-500/30 bg-sky-500/10 text-sky-300",
  },
  billing_supported: {
    label: "Billing Supported",
    cls: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  },
  billing_only: {
    label: "Billing Evidence Only",
    cls: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  },
};

const CONFIDENCE_LABEL: Record<string, { label: string; cls: string }> = {
  high_telemetry: { label: "High (Telemetry Verified)", cls: "text-emerald-300" },
  medium_advisor: { label: "Medium (Metadata / Advisor)", cls: "text-sky-300" },
  low_billing_only: { label: "Low (Billing Signal Only)", cls: "text-amber-300" },
};

export default function WasteIntelligencePage() {
  const { accessToken, activeOrgId, costBasis, hasPermission, isDemo } = useAuth();
  const [recs, setRecs] = useState<RecommendationOut[]>([]);
  const [totalCalculable, setTotalCalculable] = useState("0");
  const [anomalies, setAnomalies] = useState<AnomalyOut[]>([]);
  const [detail, setDetail] = useState<RecommendationDetailResponse | null>(null);

  const [evidenceFilter, setEvidenceFilter] = useState("");
  const [confidenceFilter, setConfidenceFilter] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [scanMessage, setScanMessage] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canTriage = hasPermission("waste:triage");

  const loadIntelligence = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams({ limit: "50" });
      if (evidenceFilter) qs.set("evidence_source", evidenceFilter);
      if (confidenceFilter) qs.set("confidence_tier", confidenceFilter);
      if (providerFilter) qs.set("provider_key", providerFilter);
      if (statusFilter) qs.set("status", statusFilter);

      const anomQs = new URLSearchParams({ limit: "25" });
      if (providerFilter) anomQs.set("provider_key", providerFilter);

      const [recRes, anomRes] = await Promise.all([
        apiRequest<RecommendationListResponse>(`/api/v1/waste/recommendations?${qs.toString()}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<AnomalyListResponse>(`/api/v1/anomalies?${anomQs.toString()}`, {
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);
      setRecs(recRes.items);
      setTotalCalculable(recRes.total_calculable_monthly_savings);
      setAnomalies(anomRes.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Waste Intelligence.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId, confidenceFilter, evidenceFilter, providerFilter, statusFilter]);

  useEffect(() => {
    void loadIntelligence();
  }, [loadIntelligence]);

  const handleRunScan = async () => {
    if (!accessToken || !activeOrgId) return;
    setScanning(true);
    setError(null);
    setScanMessage(null);
    try {
      const provQ = providerFilter ? `?provider_key=${encodeURIComponent(providerFilter)}` : "";
      const anomQ = providerFilter
        ? `?cost_metric=${costBasis}&provider_key=${encodeURIComponent(providerFilter)}`
        : `?cost_metric=${costBasis}`;
      const [wasteRes, anomRes] = await Promise.all([
        apiRequest<RecommendationEvaluationResponse>(`/api/v1/waste/evaluate${provQ}`, {
          method: "POST",
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<AnomalyEvaluationResponse>(`/api/v1/anomalies/evaluate${anomQ}`, {
          method: "POST",
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);
      setScanMessage(
        `Evaluated ${wasteRes.rules_evaluated.length} waste rules (${wasteRes.findings_upserted} findings) & MAD anomaly detector (${anomRes.anomalies_detected} anomalies, mode: ${anomRes.detection_mode}). ${anomRes.guardrail_message || ""}`
      );
      await loadIntelligence();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Detection scan failed.");
    } finally {
      setScanning(false);
    }
  };

  const handleInspectRec = async (id: string) => {
    if (!accessToken || !activeOrgId) return;
    try {
      const res = await apiRequest<RecommendationDetailResponse>(
        `/api/v1/waste/recommendations/${id}`,
        { accessToken, organizationId: activeOrgId }
      );
      setDetail(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load recommendation details.");
    }
  };

  const handleTriageRec = async (
    id: string,
    status: "triaged" | "in_progress" | "dismissed" | "open"
  ) => {
    if (!accessToken || !activeOrgId) return;
    try {
      await apiRequest(`/api/v1/waste/recommendations/${id}`, {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          status,
          dismissed_reason:
            status === "dismissed" ? "Reviewed in Waste Intelligence workbench" : null,
        }),
      });
      await loadIntelligence();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update recommendation status.");
    }
  };

  const handleTriageAnomaly = async (
    id: string,
    status: "acknowledged" | "resolved" | "false_positive"
  ) => {
    if (!accessToken || !activeOrgId) return;
    try {
      await apiRequest(`/api/v1/anomalies/${id}`, {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({ status }),
      });
      await loadIntelligence();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to triage anomaly.");
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">Waste Intelligence</h1>
            <p className="mt-1 text-sm text-slate-400">
              Evidence-backed cost optimization findings and observed MAD billing anomalies.
              Recommendations explicitly disclose evidence provenance and never fabricate missing
              utilization telemetry.
            </p>
          </div>
          {!isDemo && (
            <button
              type="button"
              disabled={scanning}
              onClick={() => void handleRunScan()}
              className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${scanning ? "animate-spin" : ""}`} />
              {scanning ? "Evaluating Rules..." : "Run Detection Scan"}
            </button>
          )}
        </div>

        {/* Summary Strip */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
            <div className="text-xs text-slate-400">Active Evidence Cards</div>
            <div className="font-tabular mt-1 text-xl font-semibold text-slate-100">
              {recs.length}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              Across billing-only, metadata, and telemetry sources
            </div>
          </div>
          <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
            <div className="text-xs text-slate-400">
              Estimated Potential Impact (Calculable Rules)
            </div>
            <div className="font-tabular mt-1 text-xl font-semibold text-emerald-300">
              {fmtUsd(totalCalculable)}
              <span className="ml-1 text-xs font-normal text-slate-400">/ month</span>
            </div>
            <div className="mt-0.5 text-[11px] text-amber-300/90">
              Estimated potential only — not verified realized savings
            </div>
          </div>
          <div className="rounded-lg border border-white/[0.08] bg-[#111722] p-4">
            <div className="text-xs text-slate-400">Observed MAD Anomalies</div>
            <div className="font-tabular mt-1 text-xl font-semibold text-slate-100">
              {anomalies.length}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              Observed historical deviations (distinct from forecasts)
            </div>
          </div>
        </div>

        {scanMessage && (
          <div className="rounded-md border border-sky-500/30 bg-sky-500/10 px-4 py-2.5 text-xs text-sky-200">
            {scanMessage}
          </div>
        )}

        {error && <ErrorBanner message={error} onRetry={() => void loadIntelligence()} />}

        {/* Filters */}
        <div className="grid grid-cols-2 gap-3 rounded-lg border border-white/[0.08] bg-[#111722] p-4 sm:grid-cols-4">
          <select
            value={evidenceFilter}
            onChange={(e) => setEvidenceFilter(e.target.value)}
            className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All Evidence Sources</option>
            <option value="billing_supported">Billing Supported</option>
            <option value="billing_only">Billing Evidence Only</option>
            <option value="provider_metadata">Provider Metadata Supported</option>
            <option value="telemetry_supported">Telemetry Supported</option>
            <option value="provider_verified">Provider Verified</option>
          </select>
          <select
            value={confidenceFilter}
            onChange={(e) => setConfidenceFilter(e.target.value)}
            className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All Confidence Tiers</option>
            <option value="high_telemetry">High Confidence</option>
            <option value="medium_advisor">Medium Confidence</option>
            <option value="low_billing_only">Low Confidence (Billing Only)</option>
          </select>
          <select
            value={providerFilter}
            onChange={(e) => setProviderFilter(e.target.value)}
            className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All Providers</option>
            <option value="aws">AWS</option>
            <option value="azure">Azure</option>
            <option value="gcp">GCP</option>
            <option value="multi_cloud">Multi-Cloud</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100 focus:border-sky-500 focus:outline-none"
          >
            <option value="">All Statuses</option>
            <option value="open">Open</option>
            <option value="triaged">Triaged</option>
            <option value="in_progress">In Progress</option>
            <option value="dismissed">Dismissed</option>
          </select>
        </div>

        {loading ? (
          <LoadingState label="Loading Evidence Cards and observed anomalies..." />
        ) : recs.length === 0 && anomalies.length === 0 ? (
          <EmptyState
            badge="No Findings Yet"
            icon={<BarChart3 className="h-6 w-6" />}
            title="No waste recommendations or anomalies stored yet"
            description="Ingest billing exports on Billing Imports, then click Run Detection Scan above to evaluate deterministic waste rules and MAD anomaly detection."
            actionLabel="Go to Billing Imports"
            actionHref="/imports"
          />
        ) : (
          <div className="space-y-6">
            {/* Evidence Cards */}
            {recs.length > 0 && (
              <section className="space-y-4">
                <h2 className="text-sm font-semibold text-slate-200">
                  Optimization Evidence Cards
                </h2>
                <div className="grid grid-cols-1 gap-4">
                  {recs.map((rec) => {
                    const evBadge =
                      EVIDENCE_SOURCE_BADGE[rec.evidence_source] ||
                      EVIDENCE_SOURCE_BADGE.billing_only;
                    const confInfo =
                      CONFIDENCE_LABEL[rec.confidence_tier] || CONFIDENCE_LABEL.low_billing_only;
                    return (
                      <article
                        key={rec.id}
                        className="rounded-lg border border-white/[0.08] bg-[#111722] p-5 space-y-4"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="space-y-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-medium ${evBadge.cls}`}
                              >
                                {evBadge.label}
                              </span>
                              <span className="rounded border border-white/[0.1] bg-[#0B0F14] px-2 py-0.5 text-[11px] text-slate-300">
                                {rec.recommendation_type}
                              </span>
                              <span className={`text-[11px] font-medium ${confInfo.cls}`}>
                                {confInfo.label}
                              </span>
                              <span className="rounded bg-white/[0.06] px-2 py-0.5 text-[11px] uppercase text-slate-300">
                                {rec.status}
                              </span>
                            </div>
                            <h3 className="text-base font-semibold text-slate-100">{rec.title}</h3>
                            <p className="text-xs text-slate-400">
                              <span className="uppercase font-semibold text-sky-400">
                                {rec.provider_key}
                              </span>{" "}
                              · {rec.service_name}
                              {rec.resource_id ? ` · ${rec.resource_id}` : ""}
                              {rec.sub_account_id ? ` · Account: ${rec.sub_account_id}` : ""}
                            </p>
                          </div>

                          <div className="text-right">
                            {rec.impact_calculable ? (
                              <>
                                <div className="font-tabular text-lg font-semibold text-emerald-300">
                                  {fmtUsd(rec.estimated_monthly_savings)}
                                  <span className="text-xs font-normal text-slate-400">/mo</span>
                                </div>
                                <div className="text-[11px] text-slate-400">
                                  Estimated impact (unverified)
                                </div>
                              </>
                            ) : (
                              <span className="inline-block rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1 text-[11px] text-slate-300">
                                Impact Not Defensibly Calculable
                              </span>
                            )}
                          </div>
                        </div>

                        <p className="text-xs leading-relaxed text-slate-200">{rec.explanation}</p>

                        <div className="grid grid-cols-1 gap-3 text-xs md:grid-cols-3">
                          <div className="rounded border border-white/[0.06] bg-[#0B0F14] p-3">
                            <div className="font-semibold text-slate-300">Supporting Evidence</div>
                            <pre className="mt-1.5 overflow-x-auto text-[11px] text-slate-400">
                              {JSON.stringify(rec.supporting_evidence, null, 2)}
                            </pre>
                          </div>
                          <div className="rounded border border-white/[0.06] bg-[#0B0F14] p-3 space-y-1.5">
                            <div className="flex items-center gap-1 font-semibold text-amber-300">
                              <ShieldAlert className="h-3.5 w-3.5" /> Limitations & Freshness
                            </div>
                            <p className="text-[11px] text-slate-300">{rec.limitations}</p>
                            <p className="text-[11px] text-slate-400">
                              Freshness: {rec.data_freshness}
                            </p>
                          </div>
                          <div className="rounded border border-white/[0.06] bg-[#0B0F14] p-3 space-y-1.5">
                            <div className="flex items-center gap-1 font-semibold text-sky-300">
                              <Info className="h-3.5 w-3.5" /> Recommended Next Investigation
                            </div>
                            <p className="text-[11px] text-slate-300">{rec.next_investigation}</p>
                            <p className="text-[10px] text-slate-500">
                              {rec.savings_verification_note}
                            </p>
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.06] pt-3">
                          <button
                            type="button"
                            onClick={() => void handleInspectRec(rec.id)}
                            className="inline-flex items-center gap-1.5 rounded border border-white/[0.1] px-2.5 py-1 text-xs text-sky-300 hover:bg-white/[0.04]"
                          >
                            <Eye className="h-3.5 w-3.5" /> View 30d Billing Evidence
                          </button>
                          {canTriage && (
                            <div className="flex flex-wrap items-center gap-2">
                              <button
                                type="button"
                                onClick={() => void handleTriageRec(rec.id, "triaged")}
                                className="rounded border border-sky-500/30 bg-sky-500/10 px-2.5 py-1 text-xs text-sky-300 hover:bg-sky-500/20"
                              >
                                Mark Triaged
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleTriageRec(rec.id, "in_progress")}
                                className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 text-xs text-emerald-300 hover:bg-emerald-500/20"
                              >
                                In Progress
                              </button>
                              <button
                                type="button"
                                onClick={() => void handleTriageRec(rec.id, "dismissed")}
                                className="rounded border border-white/[0.1] px-2.5 py-1 text-xs text-slate-400 hover:bg-white/[0.04]"
                              >
                                Dismiss
                              </button>
                            </div>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              </section>
            )}

            {/* Observed Anomalies */}
            {anomalies.length > 0 && (
              <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
                <div className="flex items-center justify-between border-b border-white/[0.08] px-5 py-3">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-amber-400" />
                    <h2 className="text-sm font-semibold text-slate-100">
                      Observed Daily Cost Anomalies (MAD Detector)
                    </h2>
                  </div>
                  <span className="text-[11px] text-slate-400">
                    Observed historical spikes only (separate from forecasts)
                  </span>
                </div>
                <div className="divide-y divide-white/[0.06]">
                  {anomalies.map((a) => (
                    <div key={a.id} className="p-4 space-y-2 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-tabular font-semibold text-slate-100">
                            {a.detected_date}
                          </span>
                          <span className="rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[11px] uppercase text-rose-300">
                            {a.severity}
                          </span>
                          <span className="rounded bg-white/[0.06] px-2 py-0.5 text-[11px] text-slate-300">
                            {a.detection_mode} ({a.history_days_used}d baseline)
                          </span>
                          <span className="rounded bg-white/[0.06] px-2 py-0.5 text-[11px] uppercase text-slate-300">
                            {a.status}
                          </span>
                        </div>
                        <div className="font-tabular text-slate-200">
                          Actual <strong className="text-rose-400">{fmtUsd(a.actual_cost)}</strong> vs.
                          Expected {fmtUsd(a.expected_cost)} (Z={Number(a.mad_score).toFixed(2)}, Conf{" "}
                          {Math.round(Number(a.confidence_score) * 100)}%)
                        </div>
                      </div>
                      <p className="text-slate-300">{a.explanation}</p>
                      {canTriage && a.status === "open" && (
                        <div className="flex items-center gap-2 pt-1">
                          <button
                            type="button"
                            onClick={() => void handleTriageAnomaly(a.id, "acknowledged")}
                            className="rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] text-sky-300"
                          >
                            Acknowledge
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleTriageAnomaly(a.id, "resolved")}
                            className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300"
                          >
                            <CheckCircle2 className="h-3 w-3" /> Resolve
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleTriageAnomaly(a.id, "false_positive")}
                            className="rounded border border-white/[0.1] px-2 py-0.5 text-[11px] text-slate-400"
                          >
                            False Positive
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

        {/* Recommendation Daily Cost Drawer */}
        {detail && (
          <div className="fixed inset-0 z-50 flex justify-end bg-black/60">
            <div className="h-full w-full max-w-lg overflow-y-auto border-l border-white/[0.1] bg-[#0B0F14] p-6 space-y-4">
              <div className="flex items-center justify-between border-b border-white/[0.08] pb-3">
                <div>
                  <h3 className="text-sm font-semibold text-slate-100">
                    {detail.recommendation.title}
                  </h3>
                  <p className="text-xs text-slate-400">
                    30-Day Observed Daily Cost Trace
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setDetail(null)}
                  className="rounded p-1 text-slate-400 hover:bg-white/[0.08]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="overflow-x-auto rounded border border-white/[0.08] bg-[#111722]">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-white/[0.08] text-slate-400">
                    <tr>
                      <th className="px-3 py-2">Date</th>
                      <th className="px-3 py-2 text-right">Billed</th>
                      <th className="px-3 py-2 text-right">Effective</th>
                      <th className="px-3 py-2 text-right">Usage Qty</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06] text-slate-200">
                    {detail.recent_daily_costs.map((row) => (
                      <tr key={row.usage_date}>
                        <td className="font-tabular px-3 py-2">{row.usage_date}</td>
                        <td className="font-tabular px-3 py-2 text-right">{row.billed_cost}</td>
                        <td className="font-tabular px-3 py-2 text-right text-sky-300">
                          {row.effective_cost}
                        </td>
                        <td className="font-tabular px-3 py-2 text-right text-slate-400">
                          {row.usage_quantity}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </div>
    </AppShell>
  );
}
