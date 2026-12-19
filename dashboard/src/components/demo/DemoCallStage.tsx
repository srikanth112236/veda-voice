"use client";

import type { RefObject } from "react";
import { Loader2, Mic, MicOff, PhoneOff, Radio } from "lucide-react";
import type { DemoSession } from "@/lib/demo-types";
import type { DemoConnectionState, TranscriptTurn } from "@/hooks/useLiveKitDemo";
import { DemoCountdown } from "./DemoCountdown";
import { LiveTranscript } from "./LiveTranscript";

interface DemoCallStageProps {
  session: DemoSession;
  businessName: string;
  connection: DemoConnectionState;
  error: string | null;
  muted: boolean;
  audioBlocked: boolean;
  micLevel: number;
  interimText: string;
  agentInterimText: string;
  transcript: TranscriptTurn[];
  phase: string;
  remainingSeconds: number;
  maxSeconds: number;
  audioHostRef: RefObject<HTMLDivElement | null>;
  onToggleMute: () => void;
  onEnableAudio: () => void;
  onEnd: () => void;
}

/** The live voice demo: countdown, phase, transcript and call controls. */
export function DemoCallStage({
  session,
  businessName,
  connection,
  error,
  muted,
  audioBlocked,
  micLevel,
  interimText,
  agentInterimText,
  transcript,
  phase,
  remainingSeconds,
  maxSeconds,
  audioHostRef,
  onToggleMute,
  onEnableAudio,
  onEnd,
}: DemoCallStageProps) {
  const connecting = connection === "idle" || connection === "connecting";

  return (
    <div className="mx-auto max-w-3xl rounded-xl border border-[var(--border-hairline)] bg-[var(--surface-panel)] p-5 sm:p-6">
      {/* Remote agent audio is attached here by the LiveKit hook. */}
      <div ref={audioHostRef} className="sr-only" aria-hidden="true" />

      {audioBlocked ? (
        <button
          type="button"
          onClick={onEnableAudio}
          className="mb-4 flex w-full items-center justify-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 text-sm font-semibold text-amber-900"
        >
          Tap to enable Veda&apos;s voice (your browser blocked autoplay)
        </button>
      ) : null}

      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[var(--border-hairline)] pb-4">
        <div>
          <div className="inline-flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-[var(--accent-signal)]">
            <span className="relative flex h-2 w-2">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--accent-signal)] opacity-60" />
              <span className="relative inline-flex h-2 w-2 rounded-full bg-[var(--accent-signal)]" />
            </span>
            Live demo
          </div>
          <h2 className="mt-1 text-lg font-bold tracking-tight">{businessName}</h2>
          <p className="text-xs text-[var(--ink-muted)]">
            Room {session.room_name} · voice only
          </p>
        </div>
        <DemoCountdown
          remainingSeconds={remainingSeconds}
          maxSeconds={maxSeconds}
          phase={phase}
        />
      </div>

      {connecting ? (
        <div
          aria-live="polite"
          className="mt-4 flex items-center gap-2 rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] px-3 py-2 text-xs text-[var(--ink-secondary)]"
        >
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          Connecting your demo line - Veda will greet you in a moment.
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

      <div className="mt-3 flex items-center gap-2" aria-label="Your microphone level">
        <Mic className={`h-3.5 w-3.5 ${muted ? "text-red-500" : "text-[var(--ink-muted)]"}`} aria-hidden="true" />
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-[var(--surface-subtle)]">
          <div
            className={`h-full rounded-full transition-[width] duration-150 ${muted ? "bg-red-300" : "bg-[var(--accent-signal)]"}`}
            style={{ width: `${Math.round(micLevel * 100)}%` }}
          />
        </div>
        <span className="text-[11px] text-[var(--ink-muted)]">
          {muted ? "Mic muted" : "Your mic is live (not played back, to avoid echo)"}
        </span>
      </div>

      <div className="mt-4">
        <div className="mb-2 flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-[var(--ink-muted)]">
          <Radio className="h-3 w-3" aria-hidden="true" />
          Live transcript
        </div>
        <LiveTranscript
          turns={transcript}
          interimText={interimText}
          agentInterimText={agentInterimText}
        />
      </div>

      <div className="sticky bottom-2 mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-hairline)] bg-[var(--surface-panel)] pt-3">
        <button
          type="button"
          onClick={onToggleMute}
          aria-pressed={muted}
          className={`touch-target inline-flex items-center gap-2 rounded-lg border px-4 text-sm font-semibold transition-colors ${
            muted
              ? "border-red-200 bg-red-50 text-red-700"
              : "border-[var(--border-hairline)] bg-[var(--surface-panel)] text-[var(--ink-primary)] hover:border-[var(--ink-secondary)]"
          }`}
        >
          {muted ? (
            <MicOff className="h-4 w-4" aria-hidden="true" />
          ) : (
            <Mic className="h-4 w-4" aria-hidden="true" />
          )}
          {muted ? "Unmute" : "Mute"}
        </button>

        <button
          type="button"
          onClick={onEnd}
          className="touch-target inline-flex items-center gap-2 rounded-lg bg-[var(--ink-primary)] px-4 text-sm font-semibold text-[var(--surface-panel)]"
        >
          <PhoneOff className="h-4 w-4" aria-hidden="true" />
          End demo
        </button>
      </div>

      <p className="mt-3 text-center text-[11px] text-[var(--ink-muted)]">
        Speak naturally. Veda may interrupt politely, and the demo ends automatically at the time
        limit.
      </p>
    </div>
  );
}
