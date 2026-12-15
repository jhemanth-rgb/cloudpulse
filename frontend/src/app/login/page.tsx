"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, FlaskConical, Info, ShieldCheck } from "lucide-react";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { ErrorBanner } from "@/components/states/ErrorBanner";

export default function LoginPage() {
  const { user, isLoading, sessionExpired, clearSessionExpired, login } = useAuth();
  const router = useRouter();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isLoading && user) {
      router.replace("/overview");
    }
  }, [isLoading, user, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    clearSessionExpired();
    setSubmitting(true);
    try {
      await login(email, password);
      router.push("/overview");
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Unable to reach authentication service.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#0B0F14] px-4 py-12">
      <div className="mb-4 w-full max-w-md">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-xs text-slate-400 transition hover:text-slate-100"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to CLOUDPULSE
        </Link>
      </div>

      <div className="w-full max-w-md rounded-xl border border-white/[0.08] bg-[#111722] p-8 shadow-2xl">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-sky-400/30 bg-sky-500/10 text-sky-400">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-100">Sign in to CLOUDPULSE</h1>
            <p className="text-xs text-slate-400">Cloud Intelligence. Spend Smarter.</p>
          </div>
        </div>

        {sessionExpired && !error && (
          <div className="mb-4 flex items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-950/30 px-3.5 py-2.5 text-xs text-amber-200">
            <Info className="h-4 w-4 shrink-0 text-amber-400" />
            <span>Your session expired. Sign in again or launch Explore Demo.</span>
          </div>
        )}

        {error && (
          <div className="mb-4">
            <ErrorBanner message={error} />
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="email" className="mb-1.5 block text-xs font-medium text-slate-300">
              Work Email
            </label>
            <input
              id="email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alex@company.com"
              className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="password" className="mb-1.5 block text-xs font-medium text-slate-300">
              Password
            </label>
            <input
              id="password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              className="w-full rounded-md border border-white/[0.1] bg-[#0B0F14] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-sky-400 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full rounded-md bg-sky-500 px-4 py-2.5 text-sm font-medium text-slate-950 transition hover:bg-sky-400 disabled:opacity-60"
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>

        <div className="mt-5 border-t border-white/[0.08] pt-5">
          <Link
            href="/demo"
            className="flex w-full items-center justify-center gap-2 rounded-md border border-sky-400/35 bg-sky-500/10 px-4 py-2 text-xs font-medium text-sky-200 transition hover:bg-sky-500/20"
          >
            <FlaskConical className="h-3.5 w-3.5 text-sky-400" />
            Explore Demo Without an Account
          </Link>
        </div>

        <p className="mt-5 text-center text-xs text-slate-400">
          New organization?{" "}
          <Link href="/register" className="font-medium text-sky-400 hover:text-sky-300">
            Create an account & workspace
          </Link>
        </p>
      </div>
    </div>
  );
}
