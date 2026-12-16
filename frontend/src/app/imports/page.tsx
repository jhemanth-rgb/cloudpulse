"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileSpreadsheet,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/states/EmptyState";
import { ErrorBanner } from "@/components/states/ErrorBanner";
import { LoadingState } from "@/components/states/LoadingState";
import { put as putVercelBlob } from "@vercel/blob/client";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  BlobClientTokenResponse,
  FreshnessSummaryResponse,
  ImportJobListResponse,
  ImportJobOut,
  PresignUploadResponse,
} from "@/lib/types";

const PROVIDER_OPTIONS = [
  { value: "auto", label: "Auto-Detect (FOCUS 1.2 / AWS / Azure / GCP)" },
  { value: "aws", label: "Amazon Web Services (CUR 2.0 / FOCUS)" },
  { value: "azure", label: "Microsoft Azure (Cost Management Export / FOCUS)" },
  { value: "gcp", label: "Google Cloud Platform (BigQuery Export / FOCUS)" },
];

function formatCurrency(val: string | number): string {
  const num = typeof val === "string" ? Number(val) : val;
  if (Number.isNaN(num)) return "$0.00";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(num);
}

function guessContentType(filename: string): string {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".csv.gz")) return "application/gzip";
  if (lower.endsWith(".parquet")) return "application/octet-stream";
  return "text/csv";
}

export default function BillingImportsPage() {
  const { accessToken, activeOrgId, hasPermission } = useAuth();
  const [jobs, setJobs] = useState<ImportJobOut[]>([]);
  const [freshness, setFreshness] = useState<FreshnessSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [providerHint, setProviderHint] = useState("auto");
  const [periodStatus, setPeriodStatus] = useState<"open" | "closed">("open");
  const [uploading, setUploading] = useState(false);
  const [retryingJobId, setRetryingJobId] = useState<string | null>(null);
  const [uploadNotice, setUploadNotice] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const canUpload = hasPermission("uploads:create");

  const loadData = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setError(null);
    try {
      const [jobsRes, freshRes] = await Promise.all([
        apiRequest<ImportJobListResponse>("/api/v1/ingestion/jobs?limit=50", {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<FreshnessSummaryResponse>("/api/v1/ingestion/freshness", {
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);
      setJobs(jobsRes.items);
      setFreshness(freshRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load billing import status.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, activeOrgId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Poll automatically while any job is queued or running.
  const hasActiveJobs = jobs.some((j) =>
    ["queued", "validating", "parsing", "normalizing", "storing", "aggregating"].includes(j.status)
  );

  useEffect(() => {
    if (!hasActiveJobs) return;
    const timer = setInterval(() => {
      void loadData();
    }, 2000);
    return () => clearInterval(timer);
  }, [hasActiveJobs, loadData]);

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || !activeOrgId || !selectedFile) return;

    setUploading(true);
    setUploadError(null);
    setUploadNotice(null);

    try {
      const contentType = selectedFile.type || guessContentType(selectedFile.name);
      let uploadId: string;
      let storageKey: string;

      try {
        const presign = await apiRequest<PresignUploadResponse>("/api/v1/ingestion/uploads/presign", {
          method: "POST",
          accessToken,
          organizationId: activeOrgId,
          body: JSON.stringify({
            filename: selectedFile.name,
            file_size_bytes: selectedFile.size,
            content_type: contentType,
            provider_hint: providerHint,
          }),
        });

        const putResponse = await fetch(presign.upload_url, {
          method: "PUT",
          headers: { "Content-Type": contentType },
          body: selectedFile,
        });

        if (!putResponse.ok) {
          throw new Error(`Object storage upload failed with status ${putResponse.status}`);
        }
        uploadId = presign.upload_id;
        storageKey = presign.storage_key;
      } catch (presignErr) {
        if (
          !(presignErr instanceof ApiError) ||
          presignErr.status !== 501 ||
          presignErr.code !== "PRESIGNED_URL_UNSUPPORTED"
        ) {
          throw presignErr;
        }
        const blobAuth = await apiRequest<BlobClientTokenResponse>(
          "/api/bff/v1/ingestion/blob-upload",
          {
            method: "POST",
            accessToken,
            organizationId: activeOrgId,
            body: JSON.stringify({
              filename: selectedFile.name,
              file_size_bytes: selectedFile.size,
              content_type: contentType,
              provider_hint: providerHint,
            }),
          }
        );
        await putVercelBlob(blobAuth.storage_key, selectedFile, {
          access: "private",
          token: blobAuth.client_token,
          contentType,
          multipart: selectedFile.size > 4 * 1024 * 1024,
        });
        uploadId = blobAuth.upload_id;
        storageKey = blobAuth.storage_key;
      }

      const job = await apiRequest<ImportJobOut>("/api/v1/ingestion/uploads/complete", {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          upload_id: uploadId,
          storage_key: storageKey,
          original_filename: selectedFile.name,
          provider_hint: providerHint,
          period_status: periodStatus,
        }),
      });

      setUploadNotice(
        job.status === "completed"
          ? `Completed import job ${job.id.slice(0, 8)} for ${selectedFile.name} (${(job.rows_inserted ?? 0).toLocaleString()} rows ingested).`
          : job.status === "duplicate_skipped"
            ? `Import job ${job.id.slice(0, 8)} matched an existing verified file checksum and skipped duplicate writes.`
            : job.status === "failed"
              ? `Import job ${job.id.slice(0, 8)} failed validation (${job.error_detail ?? "see job history"}).`
              : `Queued import job ${job.id.slice(0, 8)} for ${selectedFile.name}. Background ingestion is running.`
      );
      setSelectedFile(null);
      await loadData();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Failed to upload billing export.");
    } finally {
      setUploading(false);
    }
  };

  const handleRetryJob = async (jobId: string) => {
    if (!accessToken || !activeOrgId) return;
    setRetryingJobId(jobId);
    setUploadError(null);
    setUploadNotice(null);
    try {
      const retried = await apiRequest<ImportJobOut>(`/api/v1/ingestion/jobs/${jobId}/retry`, {
        method: "POST",
        accessToken,
        organizationId: activeOrgId,
      });
      setUploadNotice(
        retried.status === "completed"
          ? `Retry succeeded for job ${jobId.slice(0, 8)} (${(retried.rows_inserted ?? 0).toLocaleString()} rows ingested).`
          : `Re-dispatched import job ${jobId.slice(0, 8)} (status: ${retried.status}).`
      );
      await loadData();
    } catch (err) {
      setUploadError(err instanceof ApiError ? err.message : "Failed to retry import job.");
    } finally {
      setRetryingJobId(null);
    }
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-100">Billing Ingestion & Freshness</h1>
            <p className="mt-1 text-sm text-slate-400">
              Upload AWS CUR 2.0, Azure Cost Management, GCP BigQuery, or FOCUS 1.2 exports (.csv,
              .csv.gz, .parquet). Files are validated, normalized with Decimal precision, reconciled,
              and written to PostgreSQL + Parquet.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadData()}
            className="inline-flex items-center gap-2 rounded-md border border-white/[0.1] bg-[#161E2E] px-3 py-2 text-xs font-medium text-slate-200 hover:bg-[#1E293B]"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${hasActiveJobs ? "animate-spin text-sky-400" : ""}`} />
            Refresh Status
          </button>
        </div>

        {error && <ErrorBanner message={error} onRetry={() => void loadData()} />}

        {/* Upload card */}
        <section className="rounded-lg border border-white/[0.08] bg-[#111722] p-6">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Upload className="h-4 w-4 text-sky-400" />
              <h2 className="text-sm font-semibold text-slate-100">Upload Billing Export</h2>
            </div>
            <span className="inline-flex items-center gap-1 rounded border border-emerald-500/20 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300">
              <ShieldCheck className="h-3 w-3" /> Tenant-Scoped Encrypted Upload
            </span>
          </div>

          {!canUpload ? (
            <p className="mt-3 text-sm text-amber-300">
              Your active role does not have `uploads:create` permission. Contact an organization
              owner or admin to ingest billing exports.
            </p>
          ) : (
            <form onSubmit={(e) => void handleUploadSubmit(e)} className="mt-4 space-y-4">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                <div className="md:col-span-1">
                  <label className="block text-xs font-medium text-slate-300">
                    Billing Provider Format
                  </label>
                  <select
                    value={providerHint}
                    onChange={(e) => setProviderHint(e.target.value)}
                    className="mt-1.5 w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
                  >
                    {PROVIDER_OPTIONS.map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300">
                    Billing Month Status
                  </label>
                  <select
                    value={periodStatus}
                    onChange={(e) => setPeriodStatus(e.target.value as "open" | "closed")}
                    className="mt-1.5 w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none"
                  >
                    <option value="open">Open Month (Replaces prior open snapshot)</option>
                    <option value="closed">Closed / Finalized Invoice Month</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-medium text-slate-300">
                    Billing Export File (.csv, .csv.gz, .parquet)
                  </label>
                  <input
                    type="file"
                    accept=".csv,.gz,.parquet"
                    onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                    className="mt-1.5 block w-full text-xs text-slate-300 file:mr-3 file:rounded-md file:border file:border-white/[0.12] file:bg-[#161E2E] file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-100 hover:file:bg-[#1E293B]"
                  />
                </div>
              </div>

              {selectedFile && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-white/[0.06] bg-[#0B0F14] px-3 py-2 text-xs text-slate-300">
                  <span className="flex items-center gap-2">
                    <FileSpreadsheet className="h-4 w-4 text-sky-400" />
                    <strong className="text-slate-100">{selectedFile.name}</strong>
                  </span>
                  <span className="font-tabular text-slate-400">
                    {(selectedFile.size / 1024).toFixed(1)} KB
                  </span>
                </div>
              )}

              {uploadError && (
                <div className="rounded-md border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                  {uploadError}
                </div>
              )}

              {uploadNotice && (
                <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-300">
                  {uploadNotice}
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={!selectedFile || uploading}
                  className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <Upload className="h-3.5 w-3.5" />
                  {uploading ? "Uploading & Dispatching Worker..." : "Upload & Ingest Export"}
                </button>
              </div>
            </form>
          )}
        </section>

        {/* Data freshness & provider parity */}
        {freshness && freshness.has_any_data && (
          <section className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-200">Provider Freshness & Cost Parity</h2>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {freshness.providers.map((p) => {
                const isProxy = Boolean(p.data_completeness_flags?.effective_cost_is_proxy);
                const missingRes = Boolean(p.data_completeness_flags?.missing_resource_ids);
                return (
                  <div
                    key={p.provider_key}
                    className="rounded-lg border border-white/[0.08] bg-[#111722] p-4 space-y-2"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold uppercase tracking-wider text-sky-400">
                        {p.provider_key}
                      </span>
                      <span className="rounded bg-white/[0.06] px-2 py-0.5 text-[11px] text-slate-300">
                        {p.period_status} snapshot
                      </span>
                    </div>
                    <div className="font-tabular text-lg font-semibold text-slate-100">
                      {formatCurrency(p.total_effective_cost)}
                      <span className="ml-1.5 text-xs font-normal text-slate-400">Effective</span>
                    </div>
                    <div className="font-tabular text-xs text-slate-400">
                      Billed: {formatCurrency(p.total_billed_cost)} · Rows:{" "}
                      {(p.rows_inserted ?? 0).toLocaleString()}
                    </div>
                    <div className="font-tabular text-xs text-slate-400">
                      Period: {p.latest_period_start} · Reconciliation delta:{" "}
                      <span className="text-emerald-300">{p.reconciliation_delta}</span>
                    </div>
                    {(isProxy || missingRes) && (
                      <div className="mt-2 rounded border border-amber-500/20 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-300">
                        {isProxy && <div>• EffectiveCost inferred from BilledCost (proxy)</div>}
                        {missingRes && <div>• Some rows omit ResourceId (standard export)</div>}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* Import jobs table */}
        <section className="rounded-lg border border-white/[0.08] bg-[#111722]">
          <div className="border-b border-white/[0.08] px-5 py-3.5">
            <h2 className="text-sm font-semibold text-slate-100">Import Job History</h2>
          </div>

          {loading ? (
            <div className="p-6">
              <LoadingState label="Loading import history..." />
            </div>
          ) : jobs.length === 0 ? (
            <div className="p-6">
              <EmptyState
                badge="Ready for Ingestion"
                icon={<Upload className="h-6 w-6" />}
                title="No billing exports imported yet"
                description="Upload an AWS CUR 2.0, Azure Cost Management, GCP BigQuery, or FOCUS 1.2 file above to populate canonical cost records and daily rollups."
              />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/[0.08] bg-[#0B0F14]/60 text-slate-400">
                  <tr>
                    <th className="px-4 py-3 font-medium">File / Schema</th>
                    <th className="px-4 py-3 font-medium">Provider & Period</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium text-right">Rows</th>
                    <th className="px-4 py-3 font-medium text-right">Billed Cost</th>
                    <th className="px-4 py-3 font-medium text-right">Effective Cost</th>
                    <th className="px-4 py-3 font-medium text-right">Recon Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06] text-slate-200">
                  {jobs.map((job) => (
                    <tr key={job.id} className="hover:bg-white/[0.02]">
                      <td className="px-4 py-3">
                        <div className="font-medium text-slate-100">
                          {job.original_filename || job.id.slice(0, 8)}
                        </div>
                        <div className="text-[11px] text-slate-400">
                          {job.detected_schema || "pending detection"} · v{job.snapshot_version}
                          {job.is_active_snapshot ? " (active)" : " (superseded)"}
                        </div>
                        {job.error_detail && (
                          <div className="mt-1 max-w-xs text-[11px] text-rose-400">
                            {job.error_detail}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className="uppercase font-semibold text-sky-400">
                          {job.provider_key}
                        </span>
                        <div className="font-tabular text-[11px] text-slate-400">
                          {job.billing_period_start} → {job.billing_period_end}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <StatusBadge status={job.status} />
                          {canUpload && job.status === "failed" && (
                            <button
                              type="button"
                              disabled={retryingJobId === job.id}
                              onClick={() => void handleRetryJob(job.id)}
                              className="inline-flex items-center gap-1 rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-300 hover:bg-sky-500/20 disabled:opacity-50"
                            >
                              <RotateCcw className="h-3 w-3" />
                              {retryingJobId === job.id ? "Retrying..." : "Retry"}
                            </button>
                          )}
                        </div>
                      </td>
                      <td className="font-tabular px-4 py-3 text-right">
                        {(job.rows_inserted ?? 0).toLocaleString()} /{" "}
                        {(job.rows_read ?? 0).toLocaleString()}
                      </td>
                      <td className="font-tabular px-4 py-3 text-right">
                        {formatCurrency(job.total_billed_cost)}
                      </td>
                      <td className="font-tabular px-4 py-3 text-right font-medium text-slate-100">
                        {formatCurrency(job.total_effective_cost)}
                      </td>
                      <td className="font-tabular px-4 py-3 text-right text-slate-400">
                        {job.reconciliation_delta}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
}

function StatusBadge({ status }: { status: string }) {
  if (status === "completed") {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-300">
        <CheckCircle2 className="h-3 w-3" /> completed
      </span>
    );
  }
  if (status === "duplicate_skipped") {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-300">
        duplicate_skipped
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span className="inline-flex items-center gap-1 rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-[11px] font-medium text-rose-300">
        <AlertTriangle className="h-3 w-3" /> failed
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 text-[11px] font-medium text-sky-300">
      <Clock className="h-3 w-3" /> {status}
    </span>
  );
}
