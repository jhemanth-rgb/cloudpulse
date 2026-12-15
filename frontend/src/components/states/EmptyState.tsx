"use client";

import React from "react";
import Link from "next/link";

export function EmptyState({
  icon,
  title,
  description,
  actionLabel,
  actionHref,
  badge,
}: {
  icon: React.ReactNode;
  title: string;
  description: string;
  actionLabel?: string;
  actionHref?: string;
  badge?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-white/[0.08] bg-[#111722] px-6 py-14 text-center">
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-lg border border-white/[0.08] bg-[#182130] text-sky-400">
        {icon}
      </div>
      {badge && (
        <span className="mb-2 inline-flex items-center rounded-full border border-sky-500/30 bg-sky-950/50 px-2.5 py-0.5 text-xs font-medium text-sky-300">
          {badge}
        </span>
      )}
      <h2 className="text-lg font-semibold text-slate-100">{title}</h2>
      <p className="mt-2 max-w-lg text-sm leading-relaxed text-slate-400">{description}</p>
      {actionLabel && actionHref && (
        <Link
          href={actionHref}
          className="mt-6 inline-flex items-center rounded-md bg-sky-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-sky-400"
        >
          {actionLabel}
        </Link>
      )}
    </div>
  );
}
