"use client";

import React from "react";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cloud,
  FlaskConical,
  Lock,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

const JOURNEY_STEPS = [
  {
    step: "01 · OBSERVE",
    title: "Unified FOCUS Cost Visibility",
    desc: "Ingest AWS CUR 2.0, Azure Cost Management, GCP BigQuery, or FOCUS 1.2 exports into a normalized PostgreSQL + DuckDB model separating BilledCost and EffectiveCost.",
  },
  {
    step: "02 · EXPLAIN",
    title: "Deterministic Attribution & PVM",
    desc: "Decompose period-over-period cost changes into exact Price, Volume, Mix, New, and Removed resource drivers plus STL+MAD anomaly detection.",
  },
  {
    step: "03 · DECIDE",
    title: "Evidence-Backed Optimization",
    desc: "Surface compute rightsizing, gp2->gp3 upgrades, non-prod scheduling, and commitment gaps with strict telemetry rules and zero double-counting.",
  },
  {
    step: "04 · SIMULATE",
    title: "What-If Scenario Studio",
    desc: "Model commitments, rightsizing adoption, off-hours parking, and growth multipliers side-by-side without modifying cloud infrastructure.",
  },
  {
    step: "05 · VERIFY",
    title: "Counterfactual Savings Ledger",
    desc: "Lock immutable 14-day pre-action baselines and audit post-action spend over 30 days with confounding-factor detection.",
  },
];

const DEMO_CARDS = [
  {
    key: "startup-aws",
    badge: "Startup Tier · AWS",
    title: "ApexPay Startup Cloud",
    summary:
      "Single-cloud AWS workspace showcasing autoscaling anomaly triage, budget threshold alerts, and verified gp2->gp3 savings.",
  },
  {
    key: "enterprise-multicloud",
    badge: "Enterprise · AWS + Azure + GCP",
    title: "Meridian Global Retail",
    summary:
      "Multi-cloud FinOps organization with virtual cost centers, AutoETS P10/P50/P90 forecasts, commitment floor, and What-If scenarios.",
  },
  {
    key: "ai-gpu-infra",
    badge: "Growth · AI & GPU Compute",
    title: "SynapseAI Training Labs",
    summary:
      "High-compute GPU training clusters on AWS p4d/g5 & GCP Vertex AI with idle standby detection and inference pool rightsizing.",
  },
];

export default function LandingPage() {
  const { user, isDemo } = useAuth();

  return (
    <div className="min-h-screen overflow-x-hidden bg-[#0B0F14] text-slate-100">
      {/* Top Navigation */}
      <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-[#0B0F14]/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6 lg:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500/10 text-sky-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-wide text-slate-100">CLOUDPULSE</div>
              <div className="text-[11px] text-slate-400">Cloud Intelligence. Spend Smarter.</div>
            </div>
          </Link>

          <nav className="hidden items-center gap-6 text-xs font-medium text-slate-300 md:flex">
            <a href="#workflow" className="transition hover:text-sky-300">
              Workflow
            </a>
            <a href="#capabilities" className="transition hover:text-sky-300">
              Platform Modules
            </a>
            <a href="#demo-workspaces" className="transition hover:text-sky-300">
              Demo Workspaces
            </a>
            <a href="#security" className="transition hover:text-sky-300">
              Security Model
            </a>
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              href="/demo"
              className="inline-flex items-center gap-1.5 rounded-md border border-sky-400/40 bg-sky-500/10 px-3 py-1.5 text-xs font-medium text-sky-200 transition hover:bg-sky-500/20"
            >
              <FlaskConical className="h-3.5 w-3.5 text-sky-400" />
              Explore Demo
            </Link>
            {user && !isDemo ? (
              <Link
                href="/overview"
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400"
              >
                Open Workspace
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            ) : (
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 rounded-md bg-sky-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400"
              >
                Login / Get Started
              </Link>
            )}
          </div>
        </div>
      </header>

      <main>
        {/* Hero Section */}
        <section className="relative border-b border-white/[0.06] bg-gradient-to-b from-[#0E1520] to-[#0B0F14]">
          <div className="mx-auto grid max-w-7xl grid-cols-1 items-center gap-10 px-4 py-16 sm:px-6 lg:grid-cols-12 lg:px-8 lg:py-24">
            <div className="space-y-6 lg:col-span-7">
              <div className="inline-flex flex-wrap items-center gap-2 rounded-full border border-sky-500/30 bg-sky-500/10 px-3 py-1 text-[11px] font-medium text-sky-300">
                <span>MULTI-CLOUD FINOPS INTELLIGENCE</span>
                <span className="text-slate-500">·</span>
                <span>FOCUS 1.2 CANONICAL MODEL</span>
                <span className="text-slate-500">·</span>
                <span>READ-ONLY POSTURE</span>
              </div>

              <h1 className="text-3xl font-semibold tracking-tight text-slate-50 sm:text-5xl sm:leading-[1.12]">
                CLOUDPULSE — Cloud Cost Intelligence,{" "}
                <span className="text-sky-400">Without the Guesswork.</span>
              </h1>

              <p className="max-w-2xl text-base leading-relaxed text-slate-300">
                Built for startups, growth AI teams, and multi-cloud enterprises. Unify AWS,
                Microsoft Azure, and Google Cloud expenditure into deterministic cost explanations,
                statistical P10/P50/P90 forecasts, evidence-backed optimization recommendations,
                What-If scenario simulation, and counterfactual verified savings.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  href="/demo"
                  data-testid="landing-explore-demo"
                  className="inline-flex items-center gap-2 rounded-lg bg-sky-500 px-5 py-3 text-sm font-semibold text-slate-950 shadow-lg shadow-sky-500/15 transition hover:bg-sky-400"
                >
                  <FlaskConical className="h-4 w-4" />
                  Explore Demo (No Sign-Up)
                </Link>
                <Link
                  href="/register"
                  data-testid="landing-get-started"
                  className="inline-flex items-center gap-2 rounded-lg border border-white/[0.14] bg-[#111722] px-5 py-3 text-sm font-semibold text-slate-100 transition hover:border-sky-400/50 hover:bg-[#182130]"
                >
                  Get Started Free
                  <ArrowRight className="h-4 w-4 text-sky-400" />
                </Link>
                <Link
                  href="/login"
                  className="px-3 py-2 text-sm font-medium text-slate-400 transition hover:text-slate-100"
                >
                  Returning Customer Sign In →
                </Link>
              </div>

              <div className="grid grid-cols-2 gap-4 border-t border-white/[0.08] pt-6 sm:grid-cols-4">
                <div>
                  <div className="font-mono text-sm font-semibold text-slate-100">AWS · Azure · GCP</div>
                  <div className="text-xs text-slate-400">Provider-independent schema</div>
                </div>
                <div>
                  <div className="font-mono text-sm font-semibold text-emerald-400">NUMERIC(18,6)</div>
                  <div className="text-xs text-slate-400">Billed & Effective precision</div>
                </div>
                <div>
                  <div className="font-mono text-sm font-semibold text-sky-300">FORCE RLS</div>
                  <div className="text-xs text-slate-400">PostgreSQL tenant isolation</div>
                </div>
                <div>
                  <div className="font-mono text-sm font-semibold text-amber-300">Zero Mutations</div>
                  <div className="text-xs text-slate-400">100% read-only architecture</div>
                </div>
              </div>
            </div>

            {/* Product Preview Panel (explicitly labeled illustrative) */}
            <div className="lg:col-span-5">
              <div className="rounded-2xl border border-white/[0.1] bg-[#111722] p-5 shadow-2xl">
                <div className="mb-4 flex items-center justify-between border-b border-white/[0.08] pb-3">
                  <div>
                    <div className="text-xs font-semibold text-slate-100">
                      Closed-Loop FinOps Pipeline
                    </div>
                    <div className="text-[11px] text-slate-400">
                      Illustrative Workflow Preview · Try Explore Demo for Live Data
                    </div>
                  </div>
                  <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                    Read-Only
                  </span>
                </div>

                <div className="space-y-3 text-xs">
                  <div className="rounded-lg border border-white/[0.07] bg-[#0B0F14] p-3">
                    <div className="flex items-center justify-between text-slate-400">
                      <span>PVM Cost Movement Attribution</span>
                      <span className="font-mono text-sky-300">Exact Identity</span>
                    </div>
                    <div className="mt-1.5 font-mono text-[11px] text-slate-300">
                      ΔTotal = ΔNew + ΔVolume + ΔRate + ΔRemoved + ΔFees
                    </div>
                  </div>

                  <div className="rounded-lg border border-white/[0.07] bg-[#0B0F14] p-3">
                    <div className="flex items-center justify-between text-slate-400">
                      <span>Forecasting & Budgets</span>
                      <span className="font-mono text-emerald-300">StatsForecast AutoETS</span>
                    </div>
                    <div className="mt-1.5 text-slate-300">
                      P10 / P50 / P90 intervals, rolling-origin WAPE backtesting, and projected
                      budget exhaustion alerts.
                    </div>
                  </div>

                  <div className="rounded-lg border border-white/[0.07] bg-[#0B0F14] p-3">
                    <div className="flex items-center justify-between text-slate-400">
                      <span>Evidence & Savings Verification</span>
                      <span className="font-mono text-amber-300">Overlap-Protected</span>
                    </div>
                    <div className="mt-1.5 text-slate-300">
                      Separates estimated, simulated, implemented, and counterfactual verified
                      savings without double-counting shared resources.
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Closed-Loop Workflow */}
        <section id="workflow" className="border-b border-white/[0.06] py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="mb-10 max-w-2xl">
              <h2 className="text-2xl font-semibold text-slate-100">
                OBSERVE → EXPLAIN → DECIDE → SIMULATE → VERIFY
              </h2>
              <p className="mt-2 text-sm text-slate-400">
                CLOUDPULSE connects billing normalization directly to financial decisions and
                post-action verification instead of leaving teams with static spend charts.
              </p>
            </div>
            <div className="grid grid-cols-1 gap-4 md:grid-cols-5">
              {JOURNEY_STEPS.map((s) => (
                <div
                  key={s.step}
                  className="rounded-xl border border-white/[0.08] bg-[#111722] p-5 transition hover:border-sky-400/30"
                >
                  <div className="font-mono text-[11px] font-semibold text-sky-400">{s.step}</div>
                  <h3 className="mt-2 text-sm font-semibold text-slate-100">{s.title}</h3>
                  <p className="mt-2 text-xs leading-relaxed text-slate-400">{s.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Platform Capabilities */}
        <section id="capabilities" className="border-b border-white/[0.06] py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <h2 className="mb-8 text-2xl font-semibold text-slate-100">
              Integrated Intelligence Modules
            </h2>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {[
                {
                  icon: <Cloud className="h-4 w-4 text-sky-400" />,
                  title: "Multi-Cloud Ingestion",
                  desc: "CSV, gzipped CSV, and Apache Parquet normalized via Polars LazyFrames and DuckDB with SHA-256 idempotency.",
                },
                {
                  icon: <Activity className="h-4 w-4 text-sky-400" />,
                  title: "Pulse Overview & PVM",
                  desc: "Daily provider trends paired with Price-Volume-Mix movement attribution across services and SKUs.",
                },
                {
                  icon: <Search className="h-4 w-4 text-sky-400" />,
                  title: "Cloud Explorer & Lineage",
                  desc: "Multi-dimensional slice analysis down to individual canonical line items, tags, and source file rows.",
                },
                {
                  icon: <BarChart3 className="h-4 w-4 text-amber-400" />,
                  title: "Waste & Anomaly Engine",
                  desc: "Seasonal-aware STL + MAD anomalies and evidence cards that distinguish billing signals from telemetry.",
                },
                {
                  icon: <TrendingUp className="h-4 w-4 text-emerald-400" />,
                  title: "Forecasting & Budgets",
                  desc: "AutoETS & SeasonalNaive forecasts with P10/P50/P90 uncertainty bands, burn rates, and exhaustion dates.",
                },
                {
                  icon: <Sparkles className="h-4 w-4 text-emerald-400" />,
                  title: "Optimization Studio",
                  desc: "Category & confidence filters, methodology transparency, lifecycle workflows, and overlap capping.",
                },
                {
                  icon: <SlidersHorizontal className="h-4 w-4 text-sky-400" />,
                  title: "What-If Simulator",
                  desc: "Evaluate rightsizing, off-hours parking, storage tiers, and commitments on EffectiveCost & BilledCost.",
                },
                {
                  icon: <CheckCircle2 className="h-4 w-4 text-emerald-400" />,
                  title: "Savings Ledger",
                  desc: "Counterfactual verification comparing post-action billing against immutable pre-action 14d baselines.",
                },
              ].map((card) => (
                <div
                  key={card.title}
                  className="rounded-xl border border-white/[0.08] bg-[#111722] p-5"
                >
                  <div className="mb-3 flex h-8 w-8 items-center justify-center rounded-lg border border-white/[0.08] bg-[#0B0F14]">
                    {card.icon}
                  </div>
                  <h3 className="text-sm font-semibold text-slate-100">{card.title}</h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{card.desc}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Three Synthetic Demo Workspaces */}
        <section id="demo-workspaces" className="border-b border-white/[0.06] py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-2xl font-semibold text-slate-100">
                  Three Interactive Demo Workspaces
                </h2>
                <p className="mt-2 text-sm text-slate-400">
                  Explore real backend API responses over pre-seeded, coherent synthetic datasets
                  without creating an account.
                </p>
              </div>
              <Link
                href="/demo"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-sky-400 hover:text-sky-300"
              >
                Compare & Launch Workspaces →
              </Link>
            </div>

            <div className="grid grid-cols-1 gap-5 md:grid-cols-3">
              {DEMO_CARDS.map((card) => (
                <div
                  key={card.key}
                  className="flex flex-col justify-between rounded-xl border border-white/[0.08] bg-[#111722] p-6"
                >
                  <div>
                    <span className="inline-flex rounded border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-medium text-sky-300">
                      {card.badge}
                    </span>
                    <h3 className="mt-3 text-base font-semibold text-slate-100">{card.title}</h3>
                    <p className="mt-2 text-xs leading-relaxed text-slate-400">{card.summary}</p>
                  </div>
                  <Link
                    href={`/demo?workspace=${card.key}`}
                    className="mt-5 inline-flex items-center gap-1.5 text-xs font-semibold text-sky-400 hover:text-sky-300"
                  >
                    Launch Demo Workspace
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Security Architecture */}
        <section id="security" className="py-16">
          <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
            <div className="rounded-2xl border border-white/[0.08] bg-[#111722] p-6 sm:p-8">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
                  <Lock className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-lg font-semibold text-slate-100">
                    Read-Only Security & Tenant Isolation by Design
                  </h2>
                  <p className="mt-1.5 max-w-3xl text-xs leading-relaxed text-slate-400">
                    Every query executes under PostgreSQL 16{" "}
                    <code className="text-slate-200">FORCE ROW LEVEL SECURITY</code> via
                    transaction-scoped tenant context, backed by Argon2id password hashing, JWT
                    refresh-token reuse detection, backend-enforced RBAC, and AES-256-GCM envelope
                    encryption for read-only connector configurations.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
