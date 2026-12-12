import { formatClock, phaseFromElapsed, phaseLabel } from "@/lib/demo-utils";

interface DemoCountdownProps {
  remainingSeconds: number;
  maxSeconds: number;
  phase?: string;
}

/** Server-synced mm:ss countdown ring with the current demo phase. */
export function DemoCountdown({ remainingSeconds, maxSeconds, phase }: DemoCountdownProps) {
  const elapsed = Math.max(0, maxSeconds - remainingSeconds);
  const activePhase = phase || phaseFromElapsed(elapsed, maxSeconds);
  const radius = 26;
  const circumference = 2 * Math.PI * radius;
  const progress = Math.max(0, Math.min(1, remainingSeconds / Math.max(1, maxSeconds)));

  const urgent = remainingSeconds <= 60;
  const warning = !urgent && remainingSeconds <= 180;
  const clockTone = urgent
    ? "text-red-600"
    : warning
      ? "text-amber-600"
      : "text-[var(--accent-signal)]";
  const strokeTone = urgent
    ? "stroke-red-500"
    : warning
      ? "stroke-amber-500"
      : "stroke-[var(--accent-signal)]";

  return (
    <div
      className="flex items-center gap-3"
      aria-label={`${formatClock(remainingSeconds)} remaining`}
    >
      <svg width="64" height="64" viewBox="0 0 64 64" className="-rotate-90" aria-hidden="true">
        <circle
          cx="32"
          cy="32"
          r={radius}
          fill="none"
          strokeWidth="5"
          className="stroke-[var(--surface-subtle)]"
        />
        <circle
          cx="32"
          cy="32"
          r={radius}
          fill="none"
          strokeWidth="5"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * (1 - progress)}
          className={strokeTone}
          style={{ transition: "stroke-dashoffset 1s linear" }}
        />
      </svg>
      <div>
        <div className={`font-mono text-2xl font-semibold tabular-nums ${clockTone}`}>
          {formatClock(remainingSeconds)}
        </div>
        <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--ink-muted)]">
          {phaseLabel(activePhase)}
        </div>
      </div>
    </div>
  );
}
