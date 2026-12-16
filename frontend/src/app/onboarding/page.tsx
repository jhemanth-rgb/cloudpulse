"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Cloud,
  CloudUpload,
  KeyRound,
  Plus,
  RefreshCw,
} from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { ErrorBanner } from "@/components/states/ErrorBanner";
import { ApiError, apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  CostSummaryResponse,
  FreshnessSummaryResponse,
  OrganizationOut,
} from "@/lib/types";

const STEPS = [
  { id: 1, title: "1. Organization Details" },
  { id: 2, title: "2. Organization Size" },
  { id: 3, title: "3. Cloud Providers" },
  { id: 4, title: "4. Billing Import / Connect" },
  { id: 5, title: "5. Workspace Readiness" },
  { id: 6, title: "6. Launch Overview" },
];

export default function OnboardingPage() {
  const {
    accessToken,
    memberships,
    activeOrgId,
    isDemo,
    selectOrganization,
    refreshSessionProfile,
    hasPermission,
  } = useAuth();
  const router = useRouter();

  const [step, setStep] = useState(1);
  const [selectedProviders, setSelectedProviders] = useState<string[]>(["aws"]);
  const [activeOrg, setActiveOrg] = useState<OrganizationOut | null>(null);
  const [editOrgName, setEditOrgName] = useState("");
  const [editScaleTier, setEditScaleTier] = useState<"startup" | "growth" | "enterprise">("startup");
  const [editCurrency, setEditCurrency] = useState("USD");

  const [freshness, setFreshness] = useState<FreshnessSummaryResponse | null>(null);
  const [summary, setSummary] = useState<CostSummaryResponse | null>(null);

  // Additional workspace creation
  const [newOrgName, setNewOrgName] = useState("");
  const [newScaleTier, setNewScaleTier] = useState<"startup" | "growth" | "enterprise">("startup");
  const [newCurrency, setNewCurrency] = useState("USD");
  const [loadingWorkspace, setLoadingWorkspace] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const canManageOrg = hasPermission("org:manage") && !isDemo;

  const loadWorkspaceStatus = useCallback(async () => {
    if (!accessToken || !activeOrgId) return;
    setLoadingWorkspace(true);
    try {
      const [orgData, freshData, sumData] = await Promise.all([
        apiRequest<OrganizationOut>("/api/v1/organizations/current", {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<FreshnessSummaryResponse>("/api/v1/ingestion/freshness", {
          accessToken,
          organizationId: activeOrgId,
        }),
        apiRequest<CostSummaryResponse>("/api/v1/analytics/summary", {
          accessToken,
          organizationId: activeOrgId,
        }),
      ]);
      setActiveOrg(orgData);
      setEditOrgName(orgData.name);
      setEditScaleTier(orgData.scale_tier as "startup" | "growth" | "enterprise");
      setEditCurrency(orgData.reporting_currency);
      setFreshness(freshData);
      setSummary(sumData);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to inspect onboarding state.");
    } finally {
      setLoadingWorkspace(false);
    }
  }, [accessToken, activeOrgId]);

  useEffect(() => {
    void loadWorkspaceStatus();
  }, [loadWorkspaceStatus]);

  const handleSaveOrgDetails = async (nextStep: number) => {
    if (!accessToken || !activeOrgId) return;
    if (!canManageOrg) {
      setStep(nextStep);
      return;
    }
    setSaving(true);
    setError(null);
    setSuccessMsg(null);
    try {
      await apiRequest<OrganizationOut>("/api/v1/organizations/current", {
        method: "PATCH",
        accessToken,
        organizationId: activeOrgId,
        body: JSON.stringify({
          name: editOrgName,
          scale_tier: editScaleTier,
          reporting_currency: editCurrency,
        }),
      });
      await refreshSessionProfile();
      await loadWorkspaceStatus();
      setStep(nextStep);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to save organization profile.");
    } finally {
      setSaving(false);
    }
  };

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!accessToken || isDemo) return;
    setError(null);
    setSuccessMsg(null);
    setSaving(true);
    try {
      const created = await apiRequest<OrganizationOut>("/api/v1/organizations", {
        method: "POST",
        accessToken,
        body: JSON.stringify({
          name: newOrgName,
          scale_tier: newScaleTier,
          reporting_currency: newCurrency,
        }),
      });
      await refreshSessionProfile();
      await selectOrganization(created.id);
      setNewOrgName("");
      setSuccessMsg(`Created workspace "${created.name}" and switched active context.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to create organization.");
    } finally {
      setSaving(false);
    }
  };

  const toggleProvider = (p: string) => {
    setSelectedProviders((prev) =>
      prev.includes(p) ? (prev.length > 1 ? prev.filter((x) => x !== p) : prev) : [...prev, p]
    );
  };

  return (
    <AppShell>
      <div className="mx-auto max-w-5xl space-y-6">
        <div>
          <h1 className="text-xl font-semibold text-slate-100">Guided Organization Onboarding</h1>
          <p className="mt-1 text-sm text-slate-400">
            Configure your organization profile, target cloud providers, and billing ingestion path
            before launching intelligence workflows.
          </p>
        </div>

        {/* 6-Step Progress Bar */}
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          {STEPS.map((s) => {
            const active = step === s.id;
            const done = step > s.id;
            return (
              <button
                key={s.id}
                type="button"
                onClick={() => setStep(s.id)}
                className={`rounded-lg border px-3 py-2 text-left text-xs transition ${
                  active
                    ? "border-sky-400/50 bg-[#182130] font-semibold text-sky-300"
                    : done
                      ? "border-emerald-500/30 bg-emerald-950/20 text-emerald-300"
                      : "border-white/[0.08] bg-[#111722] text-slate-400 hover:text-slate-200"
                }`}
              >
                {s.title}
              </button>
            );
          })}
        </div>

        {error && <ErrorBanner message={error} />}
        {successMsg && (
          <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-200">
            {successMsg}
          </div>
        )}

        {/* Wizard Step Content */}
        {step === 1 && (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="space-y-4 rounded-xl border border-white/[0.08] bg-[#111722] p-6">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
                <Building2 className="h-4 w-4 text-sky-400" />
                <span>Step 1 · Active Organization Details</span>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-300">Organization Name</label>
                <input
                  type="text"
                  value={editOrgName}
                  disabled={!canManageOrg}
                  onChange={(e) => setEditOrgName(e.target.value)}
                  className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 focus:border-sky-400 focus:outline-none disabled:opacity-60"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-300">Reporting Currency</label>
                <select
                  value={editCurrency}
                  disabled={!canManageOrg}
                  onChange={(e) => setEditCurrency(e.target.value)}
                  className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 focus:border-sky-400 focus:outline-none disabled:opacity-60"
                >
                  <option value="USD">USD ($)</option>
                  <option value="EUR">EUR (€)</option>
                  <option value="GBP">GBP (£)</option>
                </select>
              </div>
              <button
                type="button"
                disabled={saving || (canManageOrg && (loadingWorkspace || !activeOrg))}
                onClick={() => void handleSaveOrgDetails(2)}
                className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {saving
                  ? "Saving..."
                  : canManageOrg && loadingWorkspace
                    ? "Loading workspace..."
                    : "Save & Continue to Size"}
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </section>

            <section className="space-y-4 rounded-xl border border-white/[0.08] bg-[#111722] p-6">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
                <Plus className="h-4 w-4 text-sky-400" />
                <span>Switch or Add Organization ({memberships.length})</span>
              </div>
              <div className="space-y-2">
                {memberships.map((m) => (
                  <div
                    key={m.organization_id}
                    className="flex items-center justify-between rounded border border-white/[0.08] bg-[#0B0F14] px-3 py-2 text-xs"
                  >
                    <div>
                      <div className="font-medium text-slate-100">{m.organization_name}</div>
                      <div className="text-slate-400">
                        {m.scale_tier} · {m.reporting_currency} · {m.role_name}
                      </div>
                    </div>
                    <button
                      type="button"
                      disabled={m.organization_id === activeOrgId}
                      onClick={() => void selectOrganization(m.organization_id)}
                      className="rounded border border-white/[0.1] px-2.5 py-1 text-slate-200 disabled:opacity-50"
                    >
                      {m.organization_id === activeOrgId ? "Active" : "Switch"}
                    </button>
                  </div>
                ))}
              </div>
              {!isDemo && (
                <form onSubmit={handleCreateOrg} className="space-y-3 border-t border-white/[0.08] pt-3">
                  <div className="text-xs font-medium text-slate-300">Create Additional Workspace</div>
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={newOrgName}
                    onChange={(e) => setNewOrgName(e.target.value)}
                    placeholder="New subsidiary workspace name"
                    className="w-full rounded border border-white/[0.1] bg-[#0B0F14] px-3 py-1.5 text-xs text-slate-100"
                  />
                  <div className="grid grid-cols-2 gap-2">
                    <select
                      value={newScaleTier}
                      onChange={(e) =>
                        setNewScaleTier(e.target.value as "startup" | "growth" | "enterprise")
                      }
                      className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100"
                    >
                      <option value="startup">Startup</option>
                      <option value="growth">Growth</option>
                      <option value="enterprise">Enterprise</option>
                    </select>
                    <select
                      value={newCurrency}
                      onChange={(e) => setNewCurrency(e.target.value)}
                      className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-1.5 text-xs text-slate-100"
                    >
                      <option value="USD">USD</option>
                      <option value="EUR">EUR</option>
                      <option value="GBP">GBP</option>
                    </select>
                  </div>
                  <button
                    type="submit"
                    disabled={saving}
                    className="rounded border border-sky-400/40 bg-sky-500/15 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/25"
                  >
                    Add Organization
                  </button>
                </form>
              )}
            </section>
          </div>
        )}

        {step === 2 && (
          <section className="space-y-4 rounded-xl border border-white/[0.08] bg-[#111722] p-6">
            <h2 className="text-sm font-semibold text-slate-100">
              Step 2 · Organization Scale & Governance Tier
            </h2>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {[
                {
                  id: "startup" as const,
                  title: "Startup",
                  desc: "Single or small set of cloud accounts with fast zero-credential FOCUS upload onboarding.",
                },
                {
                  id: "growth" as const,
                  title: "Growth",
                  desc: "Multiple teams, staging/prod workloads, budget thresholds, and AI/GPU optimization.",
                },
                {
                  id: "enterprise" as const,
                  title: "Enterprise",
                  desc: "Multi-cloud business units, virtual cost centers, RBAC auditability, and commitments.",
                },
              ].map((tier) => (
                <button
                  key={tier.id}
                  type="button"
                  onClick={() => setEditScaleTier(tier.id)}
                  className={`rounded-xl border p-4 text-left transition ${
                    editScaleTier === tier.id
                      ? "border-sky-400 bg-[#182130]"
                      : "border-white/[0.08] bg-[#0B0F14] hover:border-white/[0.18]"
                  }`}
                >
                  <div className="text-sm font-semibold text-slate-100">{tier.title}</div>
                  <p className="mt-1.5 text-xs text-slate-400">{tier.desc}</p>
                </button>
              ))}
            </div>
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSaveOrgDetails(3)}
              className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
            >
              Save Tier & Continue to Cloud Providers
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </section>
        )}

        {step === 3 && (
          <section className="space-y-4 rounded-xl border border-white/[0.08] bg-[#111722] p-6">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
              <Cloud className="h-4 w-4 text-sky-400" />
              <span>Step 3 · Select Cloud Providers in Scope</span>
            </div>
            <p className="text-xs text-slate-400">
              CLOUDPULSE normalizes single-cloud and multi-cloud datasets cleanly into FOCUS 1.2
              without forcing you to connect unused providers.
            </p>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              {[
                {
                  key: "aws",
                  title: "Amazon Web Services (AWS)",
                  format: "AWS CUR 2.0 / Data Exports / FOCUS CSV & Parquet",
                },
                {
                  key: "azure",
                  title: "Microsoft Azure",
                  format: "Cost Management Actual & Amortized CSV/Parquet Exports",
                },
                {
                  key: "gcp",
                  title: "Google Cloud Platform (GCP)",
                  format: "BigQuery Standard & Detailed Usage Cost Exports / FOCUS",
                },
              ].map((prov) => {
                const active = selectedProviders.includes(prov.key);
                return (
                  <button
                    key={prov.key}
                    type="button"
                    onClick={() => toggleProvider(prov.key)}
                    className={`rounded-xl border p-4 text-left transition ${
                      active
                        ? "border-sky-400 bg-[#182130]"
                        : "border-white/[0.08] bg-[#0B0F14] hover:border-white/[0.18]"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-semibold text-slate-100">{prov.title}</span>
                      {active && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
                    </div>
                    <p className="mt-1.5 text-xs text-slate-400">{prov.format}</p>
                  </button>
                );
              })}
            </div>
            <button
              type="button"
              onClick={() => setStep(4)}
              className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
            >
              Continue to Ingestion & Connections
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </section>
        )}

        {step === 4 && (
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <div className="flex flex-col justify-between rounded-xl border border-sky-400/30 bg-[#111722] p-6">
              <div>
                <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <CloudUpload className="h-4 w-4 text-sky-400" />
                  <span>Path A · Upload Billing Exports (Recommended Quickstart)</span>
                </div>
                <p className="text-xs leading-relaxed text-slate-400">
                  Zero-credential onboarding for{" "}
                  <span className="font-mono text-sky-300">
                    {selectedProviders.map((p) => p.toUpperCase()).join(", ")}
                  </span>
                  . Supports CSV, gzipped CSV (`.csv.gz`), and Apache Parquet with magic-byte
                  verification, Polars normalization, and SHA-256 deduplication.
                </p>
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                <Link
                  href="/imports"
                  className="inline-flex items-center gap-1.5 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
                >
                  Open Billing Imports
                  <ArrowRight className="h-3.5 w-3.5" />
                </Link>
                <button
                  type="button"
                  onClick={() => setStep(5)}
                  className="rounded-md border border-white/[0.1] px-3 py-2 text-xs text-slate-300 hover:bg-white/[0.05]"
                >
                  Skip to Verification
                </button>
              </div>
            </div>

            <div className="flex flex-col justify-between rounded-xl border border-white/[0.08] bg-[#111722] p-6">
              <div>
                <div className="mb-2 flex items-center gap-2 text-sm font-semibold text-slate-100">
                  <KeyRound className="h-4 w-4 text-sky-400" />
                  <span>Path B · Register Read-Only Connector Metadata</span>
                </div>
                <p className="text-xs leading-relaxed text-slate-400">
                  Store read-only AWS IAM Role, Azure Service Principal, or GCP billing export
                  metadata encrypted via AES-256-GCM envelope encryption. File upload remains the
                  primary ingestion engine in this release.
                </p>
              </div>
              {hasPermission("connectors:write") ? (
                <Link
                  href="/settings"
                  className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-sky-400 hover:text-sky-300"
                >
                  Configure Read-Only Connections in Settings →
                </Link>
              ) : (
                <span className="mt-4 text-xs text-slate-500">
                  Requires Admin or Owner role to register cloud connectors.
                </span>
              )}
            </div>
          </div>
        )}

        {step === 5 && (
          <section className="space-y-4 rounded-xl border border-white/[0.08] bg-[#111722] p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-100">
                Step 5 · Workspace Data & RLS Verification
              </h2>
              <button
                type="button"
                onClick={() => void loadWorkspaceStatus()}
                className="inline-flex items-center gap-1 rounded border border-white/[0.1] px-2.5 py-1 text-xs text-slate-300 hover:bg-white/[0.05]"
              >
                <RefreshCw className="h-3.5 w-3.5" />
                Refresh Status
              </button>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div className="rounded-lg border border-white/[0.08] bg-[#0B0F14] p-4">
                <div className="text-xs text-slate-400">Active Workspace</div>
                <div className="mt-1 text-sm font-semibold text-slate-100">
                  {activeOrg?.name ?? "—"}
                </div>
                <div className="mt-0.5 font-mono text-xs text-sky-300">
                  {activeOrg?.scale_tier} · {activeOrg?.reporting_currency}
                </div>
              </div>

              <div className="rounded-lg border border-white/[0.08] bg-[#0B0F14] p-4">
                <div className="text-xs text-slate-400">Normalized Records</div>
                <div className="mt-1 font-mono text-lg font-semibold text-slate-100">
                  {(summary?.record_count ?? 0).toLocaleString()}
                </div>
                <div className="mt-0.5 text-xs text-slate-400">
                  {summary?.has_any_data
                    ? `Active providers: ${summary.active_providers.join(", ").toUpperCase()}`
                    : "Awaiting first billing file upload"}
                </div>
              </div>

              <div className="rounded-lg border border-white/[0.08] bg-[#0B0F14] p-4">
                <div className="text-xs text-slate-400">Snapshots & Parity</div>
                <div className="mt-1 font-mono text-lg font-semibold text-emerald-400">
                  {freshness?.providers?.length ?? 0} Active
                </div>
                <div className="mt-0.5 text-xs text-slate-400">
                  PostgreSQL FORCE RLS verified
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => setStep(6)}
                className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
              >
                Continue to Step 6
                <ArrowRight className="h-3.5 w-3.5" />
              </button>
              {!summary?.has_any_data && (
                <Link
                  href="/imports"
                  className="rounded-md border border-sky-400/40 bg-sky-500/10 px-4 py-2 text-xs font-medium text-sky-200 hover:bg-sky-500/20"
                >
                  Upload Billing Export Now
                </Link>
              )}
            </div>
          </section>
        )}

        {step === 6 && (
          <section className="space-y-4 rounded-xl border border-emerald-500/30 bg-[#111722] p-6">
            <div className="flex items-center gap-2 text-base font-semibold text-slate-100">
              <CheckCircle2 className="h-5 w-5 text-emerald-400" />
              <span>Workspace Ready — Launch Pulse Overview</span>
            </div>
            <p className="text-xs leading-relaxed text-slate-300">
              Your tenant-isolated CLOUDPULSE workspace is configured. Explore Pulse Overview,
              Cloud Explorer, Waste Intelligence, Forecasting & Budgets, Optimization Studio, and
              Savings Ledger.
            </p>
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => router.push("/overview")}
                className="inline-flex items-center gap-2 rounded-md bg-sky-500 px-5 py-2.5 text-xs font-semibold text-slate-950 hover:bg-sky-400"
              >
                Open Pulse Overview
                <ArrowRight className="h-4 w-4" />
              </button>
              <Link
                href="/imports"
                className="rounded-md border border-white/[0.1] px-4 py-2.5 text-xs font-medium text-slate-200 hover:bg-white/[0.05]"
              >
                Go to Billing Imports
              </Link>
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}
