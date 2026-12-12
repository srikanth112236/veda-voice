"use client";

import { ArrowRight, Clock3, Headphones, Info, Mic, ShieldCheck } from "lucide-react";
import type {
  DemoAnswerStyle,
  DemoSensitivity,
  DemoSettings as DemoSettingsType,
  DemoPricingMode,
} from "@/lib/demo-types";

interface DemoSettingsProps {
  settings: DemoSettingsType;
  maxSeconds: number;
  onChange: (next: DemoSettingsType) => void;
  onStart: () => void;
  onBook: () => void;
}

interface Option {
  value: string;
  label: string;
  hint: string;
}

function OptionGroup({
  legend,
  description,
  name,
  value,
  options,
  onChange,
  columns = 3,
}: {
  legend: string;
  description: string;
  name: string;
  value: string;
  options: Option[];
  onChange: (value: string) => void;
  columns?: 2 | 3;
}) {
  return (
    <fieldset>
      <legend className="text-sm font-semibold text-[var(--ink-primary)]">{legend}</legend>
      <p className="mt-0.5 text-xs text-[var(--ink-muted)]">{description}</p>
      <div
        className={`mt-2 grid grid-cols-1 gap-2 ${
          columns === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2"
        }`}
      >
        {options.map((option) => {
          const active = option.value === value;
          return (
            <label
              key={option.value}
              className={`cursor-pointer rounded-lg border p-3 transition-colors focus-within:ring-2 focus-within:ring-[var(--accent-signal)] ${
                active
                  ? "border-[var(--ink-primary)] bg-[var(--surface-canvas)]"
                  : "border-[var(--border-hairline)] bg-[var(--surface-panel)] hover:border-[var(--ink-secondary)]"
              }`}
            >
              <input
                type="radio"
                name={name}
                value={option.value}
                checked={active}
                onChange={() => onChange(option.value)}
                className="sr-only"
              />
              <span className="block text-xs font-semibold text-[var(--ink-primary)]">
                {option.label}
              </span>
              <span className="mt-0.5 block text-[11px] leading-snug text-[var(--ink-muted)]">
                {option.hint}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export function DemoSettings({
  settings,
  maxSeconds,
  onChange,
  onStart,
  onBook,
}: DemoSettingsProps) {
  const minutes = Math.max(1, Math.round(maxSeconds / 60));

  return (
    <section
      aria-labelledby="settings-heading"
      className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 sm:p-6"
    >
      <div className="flex items-center gap-2 border-b border-[var(--border-hairline)] pb-4">
        <ShieldCheck className="h-4 w-4 text-[var(--accent-signal)]" aria-hidden="true" />
        <div>
          <h2 id="settings-heading" className="text-base font-bold tracking-tight">
            Tune your demo
          </h2>
          <p className="text-xs text-[var(--ink-muted)]">
            Four settings. Change them and the assistant changes with you.
          </p>
        </div>
      </div>

      <div className="mt-4 space-y-5">
        <OptionGroup
          legend="Pricing answers"
          description="How should the receptionist talk about money?"
          name="pricing-mode"
          value={settings.pricing_mode}
          onChange={(value) =>
            onChange({ ...settings, pricing_mode: value as DemoPricingMode })
          }
          options={[
            { value: "no_quote", label: "No prices", hint: "Defers to your team" },
            { value: "listed", label: "Listed only", hint: "Quotes exactly what your site says" },
            { value: "range", label: "Ranges", hint: "Shares ranges with a caveat" },
          ]}
        />

        <OptionGroup
          legend="Sensitive info"
          description="How guarded should it be with private details?"
          name="sensitivity"
          value={settings.sensitive_info}
          onChange={(value) =>
            onChange({ ...settings, sensitive_info: value as DemoSensitivity })
          }
          options={[
            { value: "strict", label: "Strict", hint: "Only clearly public details" },
            { value: "balanced", label: "Balanced", hint: "Normal info, still no advice" },
          ]}
          columns={2}
        />

        <OptionGroup
          legend="Answer style"
          description="How should it sound?"
          name="answer-style"
          value={settings.answer_style}
          onChange={(value) =>
            onChange({ ...settings, answer_style: value as DemoAnswerStyle })
          }
          options={[
            { value: "natural", label: "Natural", hint: "Warm, human, varied" },
            { value: "professional", label: "Professional", hint: "Polished and formal" },
            { value: "brief", label: "Brief", hint: "One or two sentences" },
          ]}
        />

        <div className="flex items-start justify-between gap-4 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3">
          <div>
            <div className="flex items-center gap-1.5 text-sm font-semibold text-[var(--ink-primary)]">
              <Info className="h-3.5 w-3.5 text-[var(--ink-muted)]" aria-hidden="true" />
              Anti-irritation
            </div>
            <p className="mt-0.5 text-xs text-[var(--ink-muted)]">
              No repeated questions, no interrupting, no long speeches.
            </p>
          </div>
          <button
            type="button"
            role="switch"
            aria-checked={settings.anti_irritation}
            aria-label="Anti-irritation"
            onClick={() =>
              onChange({ ...settings, anti_irritation: !settings.anti_irritation })
            }
            className={`relative mt-0.5 h-6 w-11 shrink-0 rounded-full transition-colors ${
              settings.anti_irritation
                ? "bg-[var(--accent-signal)]"
                : "bg-[var(--border-hairline)]"
            }`}
          >
            <span
              className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow-sm transition-transform ${
                settings.anti_irritation ? "translate-x-[22px]" : "translate-x-0.5"
              }`}
            />
          </button>
        </div>
      </div>

      <div className="mt-6 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-4">
        <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-[var(--ink-secondary)]">
          <span className="inline-flex items-center gap-1">
            <Clock3 className="h-3 w-3" aria-hidden="true" />
            {minutes} minutes
          </span>
          <span aria-hidden="true">·</span>
          <span className="inline-flex items-center gap-1">
            <Mic className="h-3 w-3" aria-hidden="true" />
            Voice only
          </span>
          <span aria-hidden="true">·</span>
          <span className="inline-flex items-center gap-1">
            <Headphones className="h-3 w-3" aria-hidden="true" />
            Headphones recommended
          </span>
        </div>

        <button
          type="button"
          onClick={onStart}
          className="touch-target interactive-lift mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[var(--ink-primary)] px-5 text-sm font-semibold text-[var(--surface-panel)]"
        >
          Start {minutes}-minute demo
          <ArrowRight className="h-4 w-4" aria-hidden="true" />
        </button>

        <button
          type="button"
          onClick={onBook}
          className="mt-2 w-full text-center text-xs font-medium text-[var(--ink-secondary)] underline-offset-4 hover:text-[var(--ink-primary)] hover:underline"
        >
          Prefer a human? Book a walkthrough
        </button>
      </div>
    </section>
  );
}
