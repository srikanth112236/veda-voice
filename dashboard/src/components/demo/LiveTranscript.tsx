"use client";

import { useEffect, useRef } from "react";
import type { TranscriptTurn } from "@/hooks/useLiveKitDemo";

interface LiveTranscriptProps {
  turns: TranscriptTurn[];
}

/** Live two-speaker transcript fed by the agent's data-channel packets. */
export function LiveTranscript({ turns }: LiveTranscriptProps) {
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length]);

  return (
    <div
      role="log"
      aria-live="polite"
      aria-label="Live transcript"
      className="flex h-64 flex-col overflow-y-auto rounded-lg border border-[var(--border-hairline)] bg-[var(--surface-canvas)] p-3 sm:h-80"
    >
      {turns.length === 0 ? (
        <div className="m-auto max-w-[36ch] text-center text-xs text-[var(--ink-muted)]">
          Say hello - your words and Veda&apos;s replies appear here live.
        </div>
      ) : (
        turns.map((turn) => {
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
        })
      )}
      <div ref={endRef} />
    </div>
  );
}
