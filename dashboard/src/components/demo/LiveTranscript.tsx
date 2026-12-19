"use client";

import { useEffect, useRef } from "react";
import type { TranscriptTurn } from "@/hooks/useLiveKitDemo";

interface LiveTranscriptProps {
  turns: TranscriptTurn[];
  interimText?: string;
  agentInterimText?: string;
}

function formatTurnTime(isoTime: string): string {
  if (!isoTime) return "";
  const parsed = new Date(isoTime);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** Live two-speaker transcript fed by the agent's data-channel packets and synced LiveKit captions. */
export function LiveTranscript({
  turns,
  interimText = "",
  agentInterimText = "",
}: LiveTranscriptProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    // Scroll only the transcript box - never the whole page.
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns.length, interimText, agentInterimText]);

  return (
    <div
      ref={scrollRef}
      role="log"
      aria-live="polite"
      aria-label="Live transcript"
      className="flex h-56 flex-col overflow-y-auto rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3 sm:h-64"
    >
      {turns.length === 0 && !interimText && !agentInterimText ? (
        <div className="m-auto max-w-[36ch] text-center text-xs text-[var(--ink-muted)]">
          Say hello - your words and Veda&apos;s replies appear here live.
        </div>
      ) : (
        <>
          {turns.map((turn) => {
            const isCaller = turn.role === "user";
            const timestamp = formatTurnTime(turn.time);
            return (
              <div
                key={turn.id}
                className={`mb-2 flex ${isCaller ? "justify-end" : "justify-start"}`}
              >
                <div
                  className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm ${
                    isCaller
                      ? "bg-[var(--ink-primary)] text-[var(--surface-panel)]"
                      : "bg-[var(--surface-subtle)] text-[var(--ink-primary)]"
                  }`}
                >
                  <div
                    className={`flex items-center justify-between gap-3 font-mono text-[9px] uppercase tracking-wider ${
                      isCaller ? "text-[var(--surface-subtle)]" : "text-[var(--ink-muted)]"
                    }`}
                  >
                    <span>{isCaller ? "You" : "Veda"}</span>
                    {timestamp ? <span>{timestamp}</span> : null}
                  </div>
                  <p className="mt-0.5 whitespace-pre-wrap">{turn.text}</p>
                </div>
              </div>
            );
          })}
          {agentInterimText ? (
            <div className="mb-2 flex justify-start" aria-hidden="true">
              <div className="max-w-[85%] rounded-2xl border border-dashed border-[var(--accent-signal)] bg-[var(--surface-subtle)] px-3 py-2 text-sm text-[var(--ink-primary)]">
                <div className="font-mono text-[9px] uppercase tracking-wider text-[var(--accent-signal)]">
                  Veda · speaking…
                </div>
                <p className="mt-0.5 whitespace-pre-wrap">{agentInterimText}</p>
              </div>
            </div>
          ) : null}
          {interimText ? (
            <div className="mb-2 flex justify-end" aria-hidden="true">
              <div className="max-w-[85%] rounded-2xl border border-dashed border-[var(--ink-muted)] px-3 py-2 text-sm text-[var(--ink-secondary)]">
                <div className="font-mono text-[9px] uppercase tracking-wider text-[var(--ink-muted)]">
                  You · hearing you…
                </div>
                <p className="mt-0.5 italic whitespace-pre-wrap">{interimText}</p>
              </div>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
