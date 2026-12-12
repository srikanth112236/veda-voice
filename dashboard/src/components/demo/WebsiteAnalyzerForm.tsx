"use client";

import { FormEvent, useState } from "react";
import { ArrowRight, Globe, Loader2 } from "lucide-react";

interface WebsiteAnalyzerFormProps {
  initialUrl?: string;
  busy: boolean;
  error: string | null;
  onAnalyze: (url: string) => void;
}

export function WebsiteAnalyzerForm({
  initialUrl = "",
  busy,
  error,
  onAnalyze,
}: WebsiteAnalyzerFormProps) {
  const [url, setUrl] = useState(initialUrl);
  const [localError, setLocalError] = useState<string | null>(null);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const clean = url.trim();
    if (!clean) {
      setLocalError("Enter your business website first.");
      return;
    }
    setLocalError(null);
    onAnalyze(clean);
  };

  const shownError = localError ?? error;

  return (
    <form onSubmit={submit} className="space-y-3" noValidate>
      <label
        htmlFor="demo-website-url"
        className="block text-sm font-semibold text-[var(--ink-primary)]"
      >
        Your business website
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <Globe
            className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--ink-muted)]"
            aria-hidden="true"
          />
          <input
            id="demo-website-url"
            name="url"
            type="text"
            inputMode="url"
            autoComplete="url"
            spellCheck={false}
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            disabled={busy}
            placeholder="yourbusiness.com"
            className="touch-target w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] pl-9 pr-3 text-sm text-[var(--ink-primary)] outline-none transition-colors placeholder:text-[var(--ink-muted)] focus:border-[var(--accent-signal)] disabled:opacity-60"
          />
        </div>
        <button
          type="submit"
          disabled={busy}
          className="touch-target interactive-lift inline-flex items-center justify-center gap-2 rounded-lg bg-[var(--ink-primary)] px-5 text-sm font-semibold text-[var(--surface-panel)] disabled:cursor-wait disabled:opacity-70"
        >
          {busy ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              Reading your site
            </>
          ) : (
            <>
              Analyze my website
              <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </>
          )}
        </button>
      </div>
      <p className="text-xs text-[var(--ink-muted)]">
        Public pages only - no login needed. We never call the number on your site.
      </p>
      {shownError ? (
        <p
          role="alert"
          className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
        >
          {shownError}
        </p>
      ) : null}
    </form>
  );
}
