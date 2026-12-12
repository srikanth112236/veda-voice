"use client";

import {
  AlertTriangle,
  BadgeCheck,
  CalendarClock,
  Mail,
  MapPin,
  Phone,
  RotateCcw,
  Sparkles,
} from "lucide-react";
import type { DemoAnalysis } from "@/lib/demo-types";

interface AnalysisPreviewProps {
  analysis: DemoAnalysis;
  onReset: () => void;
}

const DAY_LABELS: Record<string, string> = {
  mon: "Mon",
  tue: "Tue",
  wed: "Wed",
  thu: "Thu",
  fri: "Fri",
  sat: "Sat",
  sun: "Sun",
};

function hostOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function Fact({
  icon: Icon,
  label,
  value,
}: {
  icon: typeof Phone;
  label: string;
  value: string;
}) {
  return (
    <div className="flex items-start gap-2.5">
      <Icon className="mt-0.5 h-4 w-4 shrink-0 text-[var(--ink-muted)]" aria-hidden="true" />
      <div className="min-w-0">
        <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--ink-muted)]">
          {label}
        </div>
        <div className="truncate text-sm text-[var(--ink-primary)]" title={value}>
          {value}
        </div>
      </div>
    </div>
  );
}

export function AnalysisPreview({ analysis, onReset }: AnalysisPreviewProps) {
  const { profile } = analysis;
  const hours = Object.entries(profile.hours || {});
  const hoursText = hours
    .map(([day, value]) => `${DAY_LABELS[day] ?? day}: ${value}`)
    .join(" · ");

  return (
    <section
      aria-labelledby="analysis-heading"
      className="rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-hairline)] pb-4">
        <div className="min-w-0">
          <p className="font-mono text-[10px] uppercase tracking-wider text-[var(--ink-muted)]">
            What we found on your site
          </p>
          <h2
            id="analysis-heading"
            className="mt-1 truncate text-xl font-bold tracking-tight text-[var(--ink-primary)]"
          >
            {profile.business_name || hostOf(analysis.url)}
          </h2>
          <p className="mt-1 text-sm text-[var(--ink-secondary)]">
            {profile.tagline || profile.industry || "Local service business"}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-[var(--ink-secondary)]">
            <BadgeCheck className="h-3 w-3 text-[var(--accent-signal)]" aria-hidden="true" />
            {profile.industry || "business"}
          </span>
          <button
            type="button"
            onClick={onReset}
            className="touch-target inline-flex items-center gap-1 rounded-md px-2 text-xs font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)]"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Change
          </button>
        </div>
      </div>

      {profile.services.length > 0 ? (
        <div className="mt-4">
          <div className="font-mono text-[10px] uppercase tracking-wider text-[var(--ink-muted)]">
            Services
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            {profile.services.slice(0, 8).map((service) => (
              <span
                key={service.name}
                className="rounded-md border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-2 py-1 text-xs text-[var(--ink-primary)]"
              >
                {service.name}
              </span>
            ))}
            {profile.services.length > 8 ? (
              <span className="px-2 py-1 text-xs text-[var(--ink-muted)]">
                +{profile.services.length - 8} more
              </span>
            ) : null}
          </div>
        </div>
      ) : null}

      <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-2">
        {hoursText ? <Fact icon={CalendarClock} label="Hours" value={hoursText} /> : null}
        {profile.phone ? <Fact icon={Phone} label="Phone" value={profile.phone} /> : null}
        {profile.email ? <Fact icon={Mail} label="Email" value={profile.email} /> : null}
        {profile.service_area || profile.address ? (
          <Fact
            icon={MapPin}
            label="Service area"
            value={profile.service_area || profile.address}
          />
        ) : null}
      </div>

      <div className="mt-5 flex flex-wrap gap-2">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--surface-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--ink-secondary)]">
          <Sparkles className="h-3 w-3 text-[var(--accent-signal)]" aria-hidden="true" />
          {profile.faqs.length} FAQ{profile.faqs.length === 1 ? "" : "s"} detected
        </span>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--surface-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--ink-secondary)]">
          {profile.pricing_notes ? "Pricing hints found" : "No pricing on your site"}
        </span>
        {profile.emergency_services ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--surface-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--ink-secondary)]">
            Emergency service detected
          </span>
        ) : null}
      </div>

      {profile.missing_fields.length > 0 ? (
        <div className="mt-5 flex gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs text-amber-800">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <p>
            We could not find <strong>{profile.missing_fields.join(", ")}</strong> on your site.
            During the demo the assistant will say it does not have those details instead of
            guessing.
          </p>
        </div>
      ) : null}

      <p className="mt-5 border-t border-[var(--border-hairline)] pt-3 text-xs text-[var(--ink-muted)]">
        Read {analysis.source_pages.length} page
        {analysis.source_pages.length === 1 ? "" : "s"} from{" "}
        {analysis.source_pages.map(hostOf).filter((v, i, a) => a.indexOf(v) === i).join(", ")}
        {analysis.cached ? " · cached result" : ""}
      </p>
    </section>
  );
}
