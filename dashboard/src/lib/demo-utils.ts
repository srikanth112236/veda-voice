/** Pure helpers shared by the /demo live call components. */

export interface DemoTranscriptMessage {
  type: "transcript_turn";
  role: string;
  text: string;
  time: string;
  call_id?: string;
  interrupted?: boolean;
}

export interface DemoPhaseMessage {
  type: "demo_phase";
  phase: string;
  remaining_seconds: number;
}

export interface DemoInterimMessage {
  type: "transcript_interim";
  role: string;
  text: string;
  is_final: boolean;
}

export type DemoDataMessage = DemoTranscriptMessage | DemoPhaseMessage | DemoInterimMessage;

export const PHASE_LABELS: Record<string, string> = {
  setup: "Getting started",
  demo: "Open Q&A",
  wrap_up: "Wrapping up",
  closing: "Final minute",
};

export function phaseLabel(phase: string): string {
  return PHASE_LABELS[phase] ?? "Demo";
}

/** mm:ss clock used by the countdown. */
export function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

/** Phase fallback when the agent has not published a phase packet yet. */
export function phaseFromElapsed(elapsedSeconds: number, maxSeconds: number): string {
  const scale = maxSeconds > 0 ? maxSeconds / 900 : 1;
  if (elapsedSeconds >= 840 * scale) return "closing";
  if (elapsedSeconds >= 720 * scale) return "wrap_up";
  if (elapsedSeconds >= 60 * scale) return "demo";
  return "setup";
}

/** Parse a LiveKit data-channel packet published by the demo agent. */
export function parseDemoDataPacket(payload: Uint8Array): DemoDataMessage | null {
  try {
    const parsed = JSON.parse(new TextDecoder().decode(payload)) as Record<string, unknown>;
    if (parsed.type === "transcript_turn" && typeof parsed.text === "string") {
      return {
        type: "transcript_turn",
        role: String(parsed.role || "agent"),
        text: parsed.text,
        time: String(parsed.time || ""),
        call_id: typeof parsed.call_id === "string" ? parsed.call_id : undefined,
        interrupted: Boolean(parsed.interrupted),
      };
    }
    if (parsed.type === "demo_phase" && typeof parsed.phase === "string") {
      return {
        type: "demo_phase",
        phase: parsed.phase,
        remaining_seconds: Number(parsed.remaining_seconds) || 0,
      };
    }
    if (parsed.type === "transcript_interim" && typeof parsed.text === "string") {
      return {
        type: "transcript_interim",
        role: String(parsed.role || "user"),
        text: parsed.text,
        is_final: Boolean(parsed.is_final),
      };
    }
    return null;
  } catch {
    return null;
  }
}

/** Stable key so duplicate transcript packets are dropped. */
export function turnKey(message: DemoTranscriptMessage): string {
  return `${message.role}|${message.time}|${message.text}`;
}
