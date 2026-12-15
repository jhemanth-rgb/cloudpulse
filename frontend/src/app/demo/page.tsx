"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Cpu,
  FlaskConical,
  Layers,
  Lock,
  Rocket,
  ShieldCheck,
} from "lucide-react";
import { ErrorBanner } from "@/components/states/ErrorBanner";
import { LoadingState } from "@/components/states/LoadingState";
import { apiRequest } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  DemoWorkspaceKey,
  DemoWorkspaceListResponse,
  DemoWorkspaceProfileOut,
} from "@/lib/types";

const WORKSPACE_ICONS: Record<DemoWorkspaceKey, React.ReactNode> = {
  "startup-aws": <Rocket className="h-5 w-5 text-sky-400" />,
  "enterprise-multicloud": <Layers className="h-5 w-5 text-emerald-400" />,
  "ai-gpu-infra": <Cpu className="h-5 w-5 text-violet-400" />,
};

function DemoCatalogContent() {
  const { launchDemoWorkspace } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const preferredKey = searchParams.get("workspace");

  const [workspaces, setWorkspaces] = useState<DemoWorkspaceProfileOut[]>([]);
  const [notice, setNotice] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [launchingKey, setLaunchingKey] = useState<DemoWorkspaceKey | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadCatalog = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiRequest<DemoWorkspaceListResponse>("/api/v1/demo/workspaces");
      setWorkspaces(res.workspaces);
      setNotice(res.synthetic_notice);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Explore Demo workspaces.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  const handleLaunch = async (key: DemoWorkspaceKey) => {
    setLaunchingKey(key);
    setError(null);
    try {
      await launchDemoWorkspace(key);
      router.push("/overview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to start demo session.");
      setLaunchingKey(null);
    }
  };

  return (
    <div className="min-h-screen bg-[#0B0F14] px-4 py-10 text-slate-100 sm:px-6 lg:px-8">
      <div className="mx-auto max-w-6xl space-y-8">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-white/[0.08] pb-6">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex items-center gap-1.5 rounded-md border border-white/[0.08] bg-[#111722] px-3 py-1.5 text-xs text-slate-300 hover:bg-[#182130]"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Home
            </Link>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-5 w-5 text-sky-400" />
              <span className="text-sm font-semibold tracking-wide">CLOUDPULSE Explore Demo</span>
            </div>
          </div>

          <div className="flex items-center gap-3 text-xs">
            <Link href="/login" className="text-slate-400 hover:text-slate-100">
              Sign In
            </Link>
            <Link
              href="/register"
              className="rounded-md bg-sky-500 px-3 py-1.5 font-semibold text-slate-950 hover:bg-sky-400"
            >
              Create Account
            </Link>
          </div>
        </div>

        <div className="space-y-3">
          <div className="inline-flex items-center gap-2 rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-300">
            <FlaskConical className="h-3.5 w-3.5" />
            <span>Synthetic Demonstration Environment · Read-Only Sandbox · No Sign-Up Required</span>
          </div>
          <h1 className="text-2xl font-semibold text-slate-50 sm:text-3xl">
            Select a Demo Workspace
          </h1>
          <p className="max-w-3xl text-sm text-slate-400">
            {notice ||
              "Each workspace launches an isolated, 30-minute read-only session backed by PostgreSQL Row-Level Security and 45 days of coherent synthetic billing, forecast, optimization, and savings verification data."}
          </p>
        </div>

        {error && <ErrorBanner message={error} onRetry={() => void loadCatalog()} />}

        {loading ? (
          <LoadingState label="Preparing synthetic demo workspaces..." />
        ) : (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
            {workspaces.map((ws) => {
              const highlighted = preferredKey === ws.profile_key;
              const isLaunching = launchingKey === ws.profile_key;
              return (
                <article
                  key={ws.profile_key}
                  data-testid={`demo-card-${ws.profile_key}`}
                  className={`flex flex-col justify-between rounded-2xl border p-6 transition ${
                    highlighted
                      ? "border-sky-400/60 bg-[#131D2C] shadow-xl shadow-sky-500/10"
                      : "border-white/[0.08] bg-[#111722] hover:border-white/[0.16]"
                  }`}
                >
                  <div className="space-y-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-white/[0.08] bg-[#0B0F14]">
                        {WORKSPACE_ICONS[ws.profile_key]}
                      </div>
                      <span className="rounded border border-white/[0.1] bg-[#0B0F14] px-2.5 py-0.5 font-mono text-[11px] uppercase text-slate-300">
                        {ws.scale_tier} · {ws.reporting_currency}
                      </span>
                    </div>

                    <div>
                      <h2 className="text-lg font-semibold text-slate-100">
                        {ws.organization_name}
                      </h2>
                      <p className="mt-1 text-xs font-medium text-sky-300">{ws.headline}</p>
                      <p className="mt-2 text-xs leading-relaxed text-slate-400">
                        {ws.description}
                      </p>
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      {ws.providers.map((p) => (
                        <span
                          key={p}
                          className="rounded border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] uppercase text-sky-200"
                        >
                          {p}
                        </span>
                      ))}
                    </div>

                    <ul className="space-y-2 border-t border-white/[0.06] pt-3 text-xs text-slate-300">
                      {ws.highlights.map((h) => (
                        <li key={h} className="flex items-start gap-2">
                          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
                          <span>{h}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div className="mt-6 space-y-3 border-t border-white/[0.06] pt-4">
                    <button
                      type="button"
                      data-testid={`launch-demo-${ws.profile_key}`}
                      disabled={launchingKey !== null}
                      onClick={() => void handleLaunch(ws.profile_key)}
                      className="flex w-full items-center justify-center gap-2 rounded-lg bg-sky-500 px-4 py-2.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400 disabled:opacity-60"
                    >
                      {isLaunching ? "Launching Read-Only Demo..." : "Launch Workspace"}
                      <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                    <p className="flex items-center gap-1.5 text-[11px] text-slate-500">
                      <Lock className="h-3 w-3 shrink-0" />
                      <span>{ws.disclaimer}</span>
                    </p>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}

export default function DemoPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-[#0B0F14] p-8">
          <LoadingState label="Loading Explore Demo..." />
        </div>
      }
    >
      <DemoCatalogContent />
    </Suspense>
  );
}
