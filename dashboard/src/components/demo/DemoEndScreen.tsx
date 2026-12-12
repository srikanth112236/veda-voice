"use client";

import { CalendarCheck, CheckCircle2, Clock3, MessagesSquare, RotateCcw } from "lucide-react";
import { formatClock } from "@/lib/demo-utils";

interface DemoEndScreenProps {
  businessName: string;
  endReason: string;
  durationSeconds: number;
  turnCount: number;
  onRestart: () => void;
  onBook: () => void;
}

const TITLES: Record<string, string> = {
  time_limit: "That is the full demo - time is up.",
  user_ended: "Demo ended.",
  silence: "Demo ended after a pause.",
  agent_completed: "Demo complete.",
  dispatch_failed: "The demo line could not connect.",
};

/** Post-demo summary with the conversion actions. */
export function DemoEndScreen({
  businessName,
  endReason,
  durationSeconds,
  turnCount,
  onRestart,
  onBook,
}: DemoEndScreenProps) {
  const title = TITLES[endReason] ?? "Demo ended.";

  return (
    <div className="mx-auto max-w-2xl rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-6 text-center sm:p-8">
      <CheckCircle2
        className="mx-auto h-8 w-8 text-[var(--accent-signal)]"
        aria-hidden="true"
      />
      <h2 className="mt-3 text-xl font-bold tracking-tight">{title}</h2>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">
        Thanks for talking to Veda about {businessName}. This is exactly the experience your
        customers would get on every call.
      </p>

      <div className="mx-auto mt-6 grid max-w-sm grid-cols-2 gap-3">
        <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3">
          <Clock3 className="mx-auto h-4 w-4 text-[var(--ink-muted)]" aria-hidden="true" />
          <div className="mt-1 font-mono text-lg font-semibold tabular-nums">
            {formatClock(durationSeconds)}
          </div>
          <div className="font-mono text-[9px] uppercase tracking-wider text-[var(--ink-muted)]">
            Demo time
          </div>
        </div>
        <div className="rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3">
          <MessagesSquare
            className="mx-auto h-4 w-4 text-[var(--ink-muted)]"
            aria-hidden="true"
          />
          <div className="mt-1 font-mono text-lg font-semibold tabular-nums">{turnCount}</div>
          <div className="font-mono text-[9px] uppercase tracking-wider text-[var(--ink-muted)]">
            Turns
          </div>
        </div>
      </div>

      <div className="mt-6 flex flex-col items-center gap-2">
        <button
          type="button"
          onClick={onBook}
          className="touch-target interactive-lift inline-flex w-full max-w-sm items-center justify-center gap-2 rounded-lg bg-[var(--ink-primary)] px-5 text-sm font-semibold text-[var(--surface-panel)]"
        >
          <CalendarCheck className="h-4 w-4" aria-hidden="true" />
          Book a full walkthrough
        </button>
        <button
          type="button"
          onClick={onRestart}
          className="touch-target inline-flex items-center gap-1.5 text-xs font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          Try another business
        </button>
      </div>

      <p className="mt-5 text-[11px] text-[var(--ink-muted)]">
        This demo transcript is kept for 7 days and then deleted.
      </p>
    </div>
  );
}
