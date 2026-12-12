import { AudioLines, Clock3, Globe } from "lucide-react";

const CHIPS = [
  { icon: AudioLines, label: "Voice only - just talk" },
  { icon: Clock3, label: "15-minute demo" },
  { icon: Globe, label: "Built from your website" },
];

export function DemoHero() {
  return (
    <section className="border-b border-[var(--border-hairline)] bg-[var(--surface-panel)]">
      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6 sm:py-14">
        <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--ink-muted)]">
          Live website demo
        </p>
        <h1 className="mt-3 max-w-3xl text-3xl font-bold tracking-tight sm:text-5xl">
          Hear your business answer the phone.
        </h1>
        <p className="mt-4 max-w-[62ch] text-base text-[var(--ink-secondary)] sm:text-lg">
          Paste your website. We read it, build a receptionist that knows your services, and hand
          you a 15-minute voice demo you can talk to - no phone number, no signup.
        </p>
        <div className="mt-6 flex flex-wrap gap-2">
          {CHIPS.map(({ icon: Icon, label }) => (
            <span
              key={label}
              className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--ink-secondary)]"
            >
              <Icon className="h-3.5 w-3.5 text-[var(--accent-signal)]" aria-hidden="true" />
              {label}
            </span>
          ))}
        </div>
      </div>
    </section>
  );
}
