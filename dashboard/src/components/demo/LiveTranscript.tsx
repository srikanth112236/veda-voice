"use client";

import { useEffect, useRef } from "react";
import type { TranscriptTurn } from "@/hooks/useLiveKitDemo";

interface LiveTranscriptProps {
  turns: TranscriptTurn[];
  interimText?: string;
}

/** Live two-speaker transcript fed by the agent's data-channel packets. */
export function LiveTranscript({ turns, interimText = "" }: LiveTranscriptProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    // Scroll only the transcript box - never the whole page.
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [turns.length, interimText]);

  return (
    <div
      ref={scrollRef}
      role="log"
      aria-live="polite"
      aria-label="Live transcript"
      className="flex h-56 flex-col overflow-y-auto rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3 sm:h-64"
    >
      {turns.length === 0 && !interimText ? (
        <div className="m-auto max-w-[36ch] text-center text-xs text-[var(--ink-muted)]">
          Say hello - your words and Veda&apos;s replies appear here live.
        </div>
      ) : (
        <>
          {turns.map((turn) => {
            const isCaller = turn.role === "user";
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
                    className={`font-mono text-[9px] uppercase tracking-wider ${
                      isCaller ? "text-[var(--surface-subtle)]" : "text-[var(--ink-muted)]"
                    }`}
                  >
                    {isCaller ? "You" : "Veda"}
                  </div>
                  <p className="mt-0.5 whitespace-pre-wrap">{turn.text}</p>
                </div>
              </div>
            );
          })}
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
