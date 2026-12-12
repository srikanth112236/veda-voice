"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { DemoSession, DemoSettings } from "@/lib/demo-types";

export type DemoSessionState = "idle" | "starting" | "live" | "ended" | "error";

interface StartDemoPayload {
  url: string;
  settings: DemoSettings;
  email?: string;
  consent?: boolean;
}

export interface UseDemoSessionResult {
  session: DemoSession | null;
  status: DemoSessionState;
  error: string | null;
  remainingSeconds: number;
  endReason: string;
  start: (payload: StartDemoPayload) => Promise<DemoSession | null>;
  end: (reason?: string) => Promise<void>;
  reset: () => void;
}

/**
 * Owns one demo session: creation, the server-authoritative countdown and ending.
 * The countdown is derived from the API's started_at/ends_at with clock-skew
 * correction, so refreshing or changing the local clock cannot extend a demo.
 */
export function useDemoSession(): UseDemoSessionResult {
  const [session, setSession] = useState<DemoSession | null>(null);
  const [status, setStatus] = useState<DemoSessionState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [remainingSeconds, setRemainingSeconds] = useState(0);
  const [endReason, setEndReason] = useState("");
  const endsAtRef = useRef<number | null>(null);
  const skewMsRef = useRef(0);

  const start = useCallback(async (payload: StartDemoPayload): Promise<DemoSession | null> => {
    setStatus("starting");
    setError(null);
    setEndReason("");
    try {
      const created = await api.createDemoSession(payload);
      const startedMs = new Date(created.started_at).getTime();
      const endsMs = new Date(created.ends_at).getTime();
      skewMsRef.current = Number.isFinite(startedMs) ? Date.now() - startedMs : 0;
      endsAtRef.current = Number.isFinite(endsMs) ? endsMs : null;
      setSession(created);
      setRemainingSeconds(
        Number.isFinite(startedMs) && Number.isFinite(endsMs)
          ? Math.max(0, Math.round((endsMs - startedMs) / 1000))
          : created.max_seconds
      );
      setStatus("live");
      return created;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the demo.");
      setStatus("error");
      return null;
    }
  }, []);

  useEffect(() => {
    if (status !== "live") return;
    const tick = () => {
      if (endsAtRef.current === null) return;
      const adjustedNow = Date.now() - skewMsRef.current;
      const remaining = Math.max(0, Math.round((endsAtRef.current - adjustedNow) / 1000));
      setRemainingSeconds(remaining);
      if (remaining <= 0) {
        setStatus("ended");
        setEndReason((current) => current || "time_limit");
      }
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [status]);

  const end = useCallback(
    async (reason = "user_ended") => {
      setStatus((current) => (current === "live" || current === "starting" ? "ended" : current));
      setEndReason((current) => current || reason);
      if (session) {
        try {
          await api.endDemoSession(session.public_token);
        } catch {
          // Best effort: the room disconnect and server expiry still end the demo.
        }
      }
    },
    [session]
  );

  const reset = useCallback(() => {
    setSession(null);
    setStatus("idle");
    setError(null);
    setRemainingSeconds(0);
    setEndReason("");
    endsAtRef.current = null;
    skewMsRef.current = 0;
  }, []);

  return { session, status, error, remainingSeconds, endReason, start, end, reset };
}
