"use client";

import { useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  Headphones,
  Loader2,
  Mic,
  MicOff,
  ShieldCheck,
} from "lucide-react";

interface PreCallCheckProps {
  accessMode: string;
  maxSeconds: number;
  busy: boolean;
  error: string | null;
  onJoin: (details: { email?: string; consent: boolean }) => void;
  onBack: () => void;
}

type MicState = "idle" | "checking" | "ready" | "denied";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/;

/** Final step before joining: microphone permission, browser notes and the optional email gate. */
export function PreCallCheck({
  accessMode,
  maxSeconds,
  busy,
  error,
  onJoin,
  onBack,
}: PreCallCheckProps) {
  const [micState, setMicState] = useState<MicState>("idle");
  const [micLabel, setMicLabel] = useState("");
  const [email, setEmail] = useState("");
  const [consent, setConsent] = useState(false);

  const minutes = Math.max(1, Math.round(maxSeconds / 60));
  const requiresEmail = accessMode === "email";
  const emailValid = !requiresEmail || (EMAIL_RE.test(email.trim()) && consent);

  const testMic = async () => {
    setMicState("checking");
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("unsupported");
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const track = stream.getAudioTracks()[0];
      setMicLabel(track?.label || "Microphone ready");
      stream.getTracks().forEach((t) => t.stop());
      setMicState("ready");
    } catch {
      setMicState("denied");
    }
  };

  return (
    <div className="mx-auto max-w-2xl rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 sm:p-6">
      <button
        type="button"
        onClick={onBack}
        disabled={busy}
        className="touch-target inline-flex items-center gap-1 text-xs font-medium text-[var(--ink-secondary)] hover:text-[var(--ink-primary)] disabled:opacity-60"
      >
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        Back to settings
      </button>

      <h2 className="mt-3 text-lg font-bold tracking-tight">You are about to talk to Veda</h2>
      <p className="mt-1 text-sm text-[var(--ink-secondary)]">
        {minutes} minutes, voice only. Veda is an automated AI assistant built from your website -
        she will say so at the start.
      </p>

      <ul className="mt-4 space-y-1.5 text-xs text-[var(--ink-secondary)]">
        <li className="flex items-center gap-2">
          <Headphones className="h-3.5 w-3.5 text-[var(--ink-muted)]" aria-hidden="true" />
          Headphones avoid echo on laptop speakers.
        </li>
        <li className="flex items-center gap-2">
          <ShieldCheck className="h-3.5 w-3.5 text-[var(--ink-muted)]" aria-hidden="true" />
          Bookings and messages in this demo are simulated - nothing is saved or sent.
        </li>
      </ul>

      <div className="mt-5 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-sm font-semibold">Microphone</div>
            <div className="text-xs text-[var(--ink-muted)]">
              {micState === "ready"
                ? micLabel
                : micState === "denied"
                  ? "Permission blocked - allow the microphone in your browser settings."
                  : "We only listen while you are in the demo call."}
            </div>
          </div>
          <button
            type="button"
            onClick={testMic}
            disabled={micState === "checking" || busy}
            className="touch-target inline-flex items-center gap-2 rounded-md border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 text-xs font-semibold disabled:opacity-60"
          >
            {micState === "checking" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : micState === "ready" ? (
              <CheckCircle2
                className="h-3.5 w-3.5 text-[var(--accent-signal)]"
                aria-hidden="true"
              />
            ) : micState === "denied" ? (
              <MicOff className="h-3.5 w-3.5 text-red-500" aria-hidden="true" />
            ) : (
              <Mic className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {micState === "ready" ? "Mic ready" : "Test microphone"}
          </button>
        </div>
      </div>

      {requiresEmail ? (
        <div className="mt-4 space-y-2">
          <label htmlFor="demo-email" className="block text-sm font-semibold">
            Work email
          </label>
          <input
            id="demo-email"
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            disabled={busy}
            placeholder="you@yourbusiness.com"
            className="touch-target w-full rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-panel)] px-3 text-sm outline-none focus:border-[var(--accent-signal)]"
          />
          <label className="flex items-start gap-2 text-xs text-[var(--ink-secondary)]">
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
              disabled={busy}
              className="mt-0.5"
            />
            I consent to VedaVoice contacting me about this demo. No marketing spam.
          </label>
        </div>
      ) : null}

      {error ? (
        <p
          role="alert"
          className="mt-4 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
        >
          {error}
        </p>
      ) : null}

      <button
        type="button"
        onClick={() => onJoin({ email: requiresEmail ? email.trim() : undefined, consent })}
        disabled={micState !== "ready" || !emailValid || busy}
        className="touch-target interactive-lift mt-5 inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[var(--ink-primary)] px-5 text-sm font-semibold text-[var(--surface-panel)] disabled:cursor-not-allowed disabled:opacity-50"
      >
        {busy ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            Connecting your demo line
          </>
        ) : (
          "Join the demo call"
        )}
      </button>
      {micState !== "ready" ? (
        <p className="mt-2 text-center text-[11px] text-[var(--ink-muted)]">
          Test the microphone first so Veda can hear you.
        </p>
      ) : null}
    </div>
  );
}
