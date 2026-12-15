"use client";

import React from "react";

export function LoadingState({ label = "Loading workspace..." }: { label?: string }) {
  return (
    <div className="space-y-4 animate-pulse" aria-busy="true" aria-label={label}>
      <div className="h-8 w-56 rounded bg-[#182130]" />
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((item) => (
          <div
            key={item}
            className="h-28 rounded-lg border border-white/[0.08] bg-[#111722] p-5"
          />
        ))}
      </div>
      <div className="h-72 rounded-lg border border-white/[0.08] bg-[#111722]" />
    </div>
  );
}
