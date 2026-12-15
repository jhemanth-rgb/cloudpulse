"use client";

import React from "react";
import { Layers } from "lucide-react";
import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/states/EmptyState";

export function StagePlaceholderPage({
  title,
  stageLabel,
  description,
}: {
  title: string;
  stageLabel: string;
  description: string;
}) {
  return (
    <AppShell>
      <div className="mx-auto max-w-5xl space-y-6">
        <h1 className="text-xl font-semibold text-slate-100">{title}</h1>
        <EmptyState
          badge={stageLabel}
          icon={<Layers className="h-6 w-6" />}
          title={`${title} activates in ${stageLabel}`}
          description={description}
          actionLabel="Return to Pulse Overview"
          actionHref="/overview"
        />
      </div>
    </AppShell>
  );
}
