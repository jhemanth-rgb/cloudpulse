"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, CheckCircle2, FlaskConical, ShieldCheck } from "lucide-react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { ErrorBanner } from "@/components/states/ErrorBanner";

export default function RegisterPage() {
  const { user, isLoading, register } = useAuth();
  const router = useRouter();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [scaleTier, setScaleTier] = useState<"startup" | "growth" | "enterprise">("startup");
  const [reportingCurrency, setReportingCurrency] = useState("USD");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const redirectingOnboardingRef = React.useRef(false);

  useEffect(() => {
    if (!isLoading && user && !redirectingOnboardingRef.current) {
      router.replace("/overview");
    }
  }, [isLoading, user, router]);

  const hasMinLen = password.length >= 10;
  const hasMixed = /[A-Z]/.test(password) && /[a-z]/.test(password);
  const hasNumOrSym = /[0-9!@#$%^&*]/.test(password);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!hasMinLen) {
      setError("Password must be at least 10 characters long.");
      return;
    }
    setSubmitting(true);
    redirectingOnboardingRef.current = true;
    try {
      await register({
        full_name: fullName,
        email,
        password,
        organization_name: organizationName,
        scale_tier: scaleTier,
        reporting_currency: reportingCurrency,
      });
      router.push("/onboarding");
    } catch (err) {
      redirectingOnboardingRef.current = false;
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Registration failed. Please check backend connectivity.");
      }
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#0B0F14] px-4 py-12">
      <div className="mb-4 w-full max-w-lg">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 transition hover:text-slate-100"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to CLOUDPULSE
        </Link>
      </div>

      <div className="w-full max-w-lg rounded-xl border border-white/[0.08] bg-[#111722] p-8 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500/10 text-sky-400">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-100">Create CLOUDPULSE Workspace</h1>
            <p className="text-xs text-slate-400">
              Start as a single-cloud workspace or multi-cloud enterprise org.
            </p>
          </div>
        </div>

        {error && (
          <div className="mb-4">
            <ErrorBanner message={error} />
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="fullName" className="mb-1.5 block text-xs font-medium text-slate-300">
                Full Name
              </label>
              <input
                id="fullName"
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Alex Rivera"
                className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="email" className="mb-1.5 block text-xs font-medium text-slate-300">
                Work Email
              </label>
              <input
                id="email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="alex@acme.io"
                className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label htmlFor="password" className="mb-1.5 block text-xs font-medium text-slate-300">
              Password (minimum 10 characters, Argon2id protected)
            </label>
            <input
              id="password"
              type="password"
              required
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
            />
            <div className="mt-2 flex flex-wrap gap-3 text-[11px]">
              <span className={hasMinLen ? "text-emerald-400" : "text-slate-500"}>
                <CheckCircle2 className="mr-1 inline h-3 w-3" />
                10+ chars
              </span>
              <span className={hasMixed ? "text-emerald-400" : "text-slate-500"}>
                <CheckCircle2 className="mr-1 inline h-3 w-3" />
                Upper & lowercase
              </span>
              <span className={hasNumOrSym ? "text-emerald-400" : "text-slate-500"}>
                <CheckCircle2 className="mr-1 inline h-3 w-3" />
                Number or symbol
              </span>
            </div>
          </div>

          <div>
            <label htmlFor="orgName" className="mb-1.5 block text-xs font-medium text-slate-300">
              Organization Name
            </label>
            <input
              id="orgName"
              type="text"
              required
              minLength={2}
              value={organizationName}
              onChange={(e) => setOrganizationName(e.target.value)}
              placeholder="Acme Cloud Labs"
              className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="scaleTier" className="mb-1.5 block text-xs font-medium text-slate-300">
                Organization Scale
              </label>
              <select
                id="scaleTier"
                value={scaleTier}
                onChange={(e) =>
                  setScaleTier(e.target.value as "startup" | "growth" | "enterprise")
                }
                className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 focus:border-sky-400 focus:outline-none"
              >
                <option value="startup">Startup</option>
                <option value="growth">Growth</option>
                <option value="enterprise">Enterprise</option>
              </select>
            </div>

            <div>
              <label htmlFor="currency" className="mb-1.5 block text-xs font-medium text-slate-300">
                Reporting Currency
              </label>
              <select
                id="currency"
                value={reportingCurrency}
                onChange={(e) => setReportingCurrency(e.target.value)}
                className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 focus:border-sky-400 focus:outline-none"
              >
                <option value="USD">USD ($)</option>
                <option value="EUR">EUR (€)</option>
                <option value="GBP">GBP (£)</option>
              </select>
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-md bg-sky-500 px-4 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-sky-400 disabled:opacity-60"
          >
            {submitting ? "Provisioning workspace..." : "Create Account & Continue Onboarding"}
          </button>
        </form>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.08] pt-5 text-xs">
          <Link
            href="/demo"
            className="inline-flex items-center gap-1.5 text-sky-400 hover:text-sky-300"
          >
            <FlaskConical className="h-3.5 w-3.5" />
            Explore Demo instead
          </Link>
          <span className="text-slate-400">
            Already registered?{" "}
            <Link href="/login" className="font-medium text-sky-400 hover:text-sky-300">
              Sign in
            </Link>
          </span>
        </div>
      </div>
    </div>
  );
}
