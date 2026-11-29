"use client";

import React from "react";
import { AlertTriangle, CheckCircle2, RefreshCw, RotateCcw } from "lucide-react";

export interface OutboxJobSummary {
  id: string;
  entity: string;
  op: string;
  status: string;
  attempt: number;
  last_error: string | null;
  created_at: string;
}

export interface OutboxDashboardData {
  counts: {
    queued: number;
    in_progress: number;
    done: number;
    failed: number;
    dead: number;
  };
  recent_jobs: OutboxJobSummary[];
}

interface SyncHealthBarProps {
  connectedCount: number;
  needsReauthCount: number;
  outboxData: OutboxDashboardData | null;
  processingOutbox: boolean;
  retryingDead: boolean;
  onProcessOutbox: () => void;
  onRetryDead: () => void;
}

export function SyncHealthBar({
  connectedCount,
  needsReauthCount,
  outboxData,
  processingOutbox,
  retryingDead,
  onProcessOutbox,
  onRetryDead,
}: SyncHealthBarProps) {
  const counts = outboxData?.counts ?? {
    queued: 0,
    in_progress: 0,
    done: 0,
    failed: 0,
    dead: 0,
  };

  return (
    <section
      aria-label="CRM Sync Health"
      className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 rounded-2xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-4 py-3"
    >
      <div className="flex flex-wrap items-center gap-3 text-xs">
        <span className="inline-flex items-center gap-1.5 font-semibold text-zinc-900">
          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          <span>{connectedCount} Connected</span>
        </span>

        {needsReauthCount > 0 && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 font-semibold text-rose-700">
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>{needsReauthCount} Needs Reauth</span>
          </span>
        )}

        <span className="h-3.5 w-px bg-zinc-200 hidden sm:inline-block" />

        <div className="flex flex-wrap items-center gap-2 text-[11px] font-medium text-zinc-600">
          <span className="rounded-md bg-zinc-100 px-2 py-0.5">
            Queued: <strong className="text-zinc-900">{counts.queued}</strong>
          </span>
          <span className="rounded-md bg-emerald-50 text-emerald-800 px-2 py-0.5">
            Synced: <strong>{counts.done}</strong>
          </span>
          {counts.failed > 0 && (
            <span className="rounded-md bg-amber-50 text-amber-800 px-2 py-0.5">
              Retrying: <strong>{counts.failed}</strong>
            </span>
          )}
          {counts.dead > 0 && (
            <span className="rounded-md bg-rose-50 text-rose-800 px-2 py-0.5">
              Dead-Letter: <strong>{counts.dead}</strong>
            </span>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onProcessOutbox}
          disabled={processingOutbox}
          className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--border-hairline)] bg-white px-3 py-1.5 text-xs font-semibold text-zinc-800 hover:bg-zinc-50 active:scale-[0.98] transition-all focus-visible:outline-2 focus-visible:outline-indigo-600 disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${processingOutbox ? "animate-spin" : ""}`} />
          <span>{processingOutbox ? "Processing..." : "Process Outbox"}</span>
        </button>

        {counts.dead > 0 && (
          <button
            type="button"
            onClick={onRetryDead}
            disabled={retryingDead}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100 active:scale-[0.98] transition-all focus-visible:outline-2 focus-visible:outline-rose-600 disabled:opacity-50"
          >
            <RotateCcw className={`w-3.5 h-3.5 ${retryingDead ? "animate-spin" : ""}`} />
            <span>{retryingDead ? "Retrying..." : "Retry Dead-Letter"}</span>
          </button>
        )}
      </div>
    </section>
  );
}
