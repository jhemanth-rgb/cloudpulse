"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  ChevronRight,
  Compass,
  FlaskConical,
  LogOut,
  Menu,
  Search,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  TrendingUp,
  Upload,
  X,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";
import { LoadingState } from "@/components/states/LoadingState";

interface NavItem {
  label: string;
  href: string;
  icon: React.ReactNode;
  section: string;
}

const NAV_ITEMS: NavItem[] = [
  {
    section: "OBSERVE & EXPLAIN",
    label: "Pulse Overview",
    href: "/overview",
    icon: <Activity className="h-4 w-4" />,
  },
  {
    section: "OBSERVE & EXPLAIN",
    label: "Cloud Explorer",
    href: "/explorer",
    icon: <Search className="h-4 w-4" />,
  },
  {
    section: "OBSERVE & EXPLAIN",
    label: "Forecasting",
    href: "/forecasting",
    icon: <TrendingUp className="h-4 w-4" />,
  },
  {
    section: "DECIDE, SIMULATE & VERIFY",
    label: "Waste Intelligence",
    href: "/waste",
    icon: <BarChart3 className="h-4 w-4" />,
  },
  {
    section: "DECIDE, SIMULATE & VERIFY",
    label: "Optimization Studio",
    href: "/optimization",
    icon: <SlidersHorizontal className="h-4 w-4" />,
  },
  {
    section: "DECIDE, SIMULATE & VERIFY",
    label: "Savings Ledger",
    href: "/savings-ledger",
    icon: <CheckCircle2 className="h-4 w-4" />,
  },
  {
    section: "WORKSPACE",
    label: "Billing Imports",
    href: "/imports",
    icon: <Upload className="h-4 w-4" />,
  },
  {
    section: "WORKSPACE",
    label: "Onboarding",
    href: "/onboarding",
    icon: <Compass className="h-4 w-4" />,
  },
  {
    section: "WORKSPACE",
    label: "Settings",
    href: "/settings",
    icon: <Settings className="h-4 w-4" />,
  },
];

const ROUTE_TITLES: Record<string, string> = {
  "/overview": "Overview",
  "/explorer": "Cloud Explorer",
  "/forecasting": "Cost Forecasting & Budgets",
  "/waste": "Waste Intelligence",
  "/optimization": "Optimization Studio",
  "/savings-ledger": "Savings Ledger",
  "/imports": "Billing Imports",
  "/onboarding": "Guided Onboarding",
  "/settings": "Organization Settings",
};

export function AppShell({ children }: { children: React.ReactNode }) {
  const {
    user,
    memberships,
    activeOrgId,
    activeRole,
    activeCurrency,
    costBasis,
    isDemo,
    isLoading,
    setCostBasis,
    selectOrganization,
    logout,
  } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!isLoading && !user) {
      router.replace("/login");
    }
  }, [isLoading, user, router]);

  if (isLoading || !user) {
    return (
      <div className="min-h-screen bg-[#0B0F14] p-8">
        <LoadingState label="Authenticating CLOUDPULSE session..." />
      </div>
    );
  }

  const sections = ["OBSERVE & EXPLAIN", "DECIDE, SIMULATE & VERIFY", "WORKSPACE"];
  const visibleNavItems = isDemo
    ? NAV_ITEMS.filter((item) => item.href !== "/onboarding")
    : NAV_ITEMS;

  const handleLogout = async () => {
    const wasDemo = isDemo;
    await logout();
    router.push(wasDemo ? "/demo" : "/login");
  };

  const currentPageLabel = ROUTE_TITLES[pathname] ?? "Workspace";

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between border-r border-white/[0.08] bg-[#0E131B] px-3 py-5">
      <div>
        <Link href="/" className="mb-6 flex items-center gap-2.5 px-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md border border-sky-400/30 bg-sky-500/10 text-sky-400">
            <ShieldCheck className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-wide text-slate-100">CLOUDPULSE</div>
            <div className="text-[11px] text-slate-400">
              {isDemo ? "Interactive Demo" : "Cloud Intelligence"}
            </div>
          </div>
        </Link>

        <nav className="space-y-5" aria-label="Main Navigation">
          {sections.map((section) => {
            const items = visibleNavItems.filter((item) => item.section === section);
            if (items.length === 0) return null;
            return (
              <div key={section}>
                <div className="mb-1.5 px-3 text-[10px] font-semibold tracking-wider text-slate-500">
                  {section}
                </div>
                <ul className="space-y-1">
                  {items.map((item) => {
                    const active = pathname === item.href;
                    return (
                      <li key={item.href}>
                        <Link
                          href={item.href}
                          onClick={() => setMobileOpen(false)}
                          className={`flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition ${
                            active
                              ? "bg-[#182130] font-medium text-sky-300"
                              : "text-slate-300 hover:bg-[#111722] hover:text-slate-100"
                          }`}
                        >
                          {item.icon}
                          <span>{item.label}</span>
                        </Link>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-white/[0.08] pt-4">
        <div className="px-3 pb-3">
          <div className="truncate text-xs font-medium text-slate-200">{user.full_name}</div>
          <div className="truncate text-[11px] text-slate-400">
            {isDemo ? "Synthetic Sandbox Session" : user.email}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {activeRole && (
              <span className="inline-flex rounded border border-white/[0.1] bg-[#182130] px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-sky-300">
                {activeRole}
              </span>
            )}
            {isDemo && (
              <span className="inline-flex rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-amber-300">
                Demo Mode
              </span>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm text-slate-400 transition hover:bg-[#182130] hover:text-slate-100"
        >
          <LogOut className="h-4 w-4" />
          <span>{isDemo ? "Exit Demo" : "Sign out"}</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen overflow-x-hidden bg-[#0B0F14] text-slate-100">
      {/* Desktop Sidebar */}
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-label="Mobile Navigation">
          <div className="w-64">{sidebarContent}</div>
          <button
            type="button"
            aria-label="Close navigation"
            className="flex-1 bg-black/60"
            onClick={() => setMobileOpen(false)}
          />
          <button
            type="button"
            aria-label="Close menu"
            onClick={() => setMobileOpen(false)}
            className="absolute right-4 top-4 rounded-md bg-[#111722] p-2 text-slate-200"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        {isDemo && (
          <div
            data-testid="demo-mode-banner"
            className="flex flex-wrap items-center justify-between gap-2 border-b border-amber-500/25 bg-amber-950/35 px-4 py-2 text-xs text-amber-200 sm:px-6"
          >
            <div className="flex items-center gap-2">
              <FlaskConical className="h-3.5 w-3.5 shrink-0 text-amber-400" />
              <span>
                <strong>Explore Demo (Synthetic Data):</strong> Strictly read-only isolated sandbox.
                Zero real customer data, cloud credentials, or mutations permitted.
              </span>
            </div>
            <div className="flex items-center gap-2">
              <Link
                href="/demo"
                className="rounded border border-amber-400/30 bg-amber-500/15 px-2.5 py-1 text-[11px] font-medium text-amber-100 hover:bg-amber-500/25"
              >
                Switch Demo Workspace
              </Link>
              <Link
                href="/register"
                className="rounded bg-sky-500 px-2.5 py-1 text-[11px] font-semibold text-slate-950 hover:bg-sky-400"
              >
                Get Started
              </Link>
            </div>
          </div>
        )}

        <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.08] bg-[#0B0F14]/95 px-4 py-3 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              aria-label="Open navigation"
              onClick={() => setMobileOpen(true)}
              className="rounded-md border border-white/[0.08] bg-[#111722] p-2 text-slate-300 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>

            <label className="sr-only" htmlFor="org-switcher">
              Active Organization
            </label>
            <select
              id="org-switcher"
              value={activeOrgId || ""}
              onChange={(e) => void selectOrganization(e.target.value)}
              className="max-w-[230px] truncate rounded-md border border-white/[0.08] bg-[#111722] px-3 py-1.5 text-xs text-slate-100 focus:border-sky-400 focus:outline-none sm:max-w-xs sm:text-sm"
            >
              {memberships.map((m) => (
                <option key={m.organization_id} value={m.organization_id}>
                  {m.organization_name} ({m.scale_tier})
                </option>
              ))}
            </select>

            <nav aria-label="Breadcrumb" className="hidden items-center gap-1.5 text-xs text-slate-400 md:flex">
              <ChevronRight className="h-3.5 w-3.5 text-slate-600" />
              <span className="font-medium text-slate-200">{currentPageLabel}</span>
            </nav>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <span className="hidden rounded border border-white/[0.08] bg-[#111722] px-2 py-1 font-mono text-[11px] text-slate-300 sm:inline-flex">
              {activeCurrency}
            </span>

            <div
              className="inline-flex rounded-md border border-white/[0.08] bg-[#111722] p-0.5 text-xs"
              role="group"
              aria-label="Cost Basis Toggle"
            >
              <button
                type="button"
                onClick={() => setCostBasis("effective")}
                className={`rounded px-2.5 py-1 transition ${
                  costBasis === "effective"
                    ? "bg-[#182130] font-medium text-sky-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Effective Cost
              </button>
              <button
                type="button"
                onClick={() => setCostBasis("billed")}
                className={`rounded px-2.5 py-1 transition ${
                  costBasis === "billed"
                    ? "bg-[#182130] font-medium text-sky-300"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Billed Cost
              </button>
            </div>

            <span className="hidden items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-950/30 px-2.5 py-1 text-[11px] font-medium text-emerald-300 md:inline-flex">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Read-Only Posture
            </span>
          </div>
        </header>

        <main className="flex-1 px-4 py-6 sm:px-6 lg:px-8">{children}</main>
      </div>
    </div>
  );
}
