"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import {
  Room,
  RoomEvent,
  Track,
  type Participant,
  type RemoteTrack,
  type RemoteTrackPublication,
  type TranscriptionSegment,
} from "livekit-client";
import type { DemoSession } from "@/lib/demo-types";
import { parseDemoDataPacket, turnKey } from "@/lib/demo-utils";

export type DemoConnectionState =
  | "idle"
  | "connecting"
  | "connected"
  | "disconnected"
  | "error";

export interface TranscriptTurn {
  id: string;
  role: string;
  text: string;
  time: string;
}

export interface UseLiveKitDemoResult {
  connection: DemoConnectionState;
  error: string | null;
  muted: boolean;
  audioBlocked: boolean;
  micLevel: number;
  interimText: string;
  agentInterimText: string;
  transcript: TranscriptTurn[];
  phase: string;
  audioHostRef: RefObject<HTMLDivElement | null>;
  connect: (session: DemoSession) => Promise<void>;
  disconnect: () => Promise<void>;
  toggleMute: () => Promise<void>;
  enableAudio: () => Promise<void>;
}

interface MicLevelHandle {
  timer: number;
  context: AudioContext;
}

function startMicLevel(room: Room, onLevel: (level: number) => void): MicLevelHandle | null {
  try {
    const publication = room.localParticipant.getTrackPublication(Track.Source.Microphone);
    const mediaTrack = (
      publication?.track as unknown as { mediaStreamTrack?: MediaStreamTrack } | undefined
    )?.mediaStreamTrack;
    if (!mediaTrack) return null;
    const context = new AudioContext();
    void context.resume().catch(() => {
      // Level meter is best-effort; a suspended context simply reports silence.
    });
    const source = context.createMediaStreamSource(new MediaStream([mediaTrack]));
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    const buffer = new Float32Array(analyser.fftSize);
    const timer = window.setInterval(() => {
      analyser.getFloatTimeDomainData(buffer);
      let sum = 0;
      for (let i = 0; i < buffer.length; i++) sum += buffer[i] * buffer[i];
      const rms = Math.sqrt(sum / buffer.length);
      onLevel(Math.min(1, rms * 5));
    }, 120);
    return { timer, context };
  } catch {
    return null;
  }
}

/**
 * Joins one demo LiveKit room: publishes the mic, plays the agent's audio and
 * renders the agent's live transcript/phase/interim packets from the data channel.
 */
export function useLiveKitDemo(): UseLiveKitDemoResult {
  const [connection, setConnection] = useState<DemoConnectionState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [interimText, setInterimText] = useState("");
  const [agentInterimText, setAgentInterimText] = useState("");
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([]);
  const [phase, setPhase] = useState("setup");
  const roomRef = useRef<Room | null>(null);
  const seenTurnsRef = useRef<Set<string>>(new Set());
  const agentSegmentsRef = useRef<Map<string, string>>(new Map());
  const hasAudioTrackRef = useRef(false);
  const micLevelRef = useRef<MicLevelHandle | null>(null);
  const audioHostRef = useRef<HTMLDivElement | null>(null);

  const stopMicLevel = useCallback(() => {
    const handle = micLevelRef.current;
    micLevelRef.current = null;
    if (handle) {
      window.clearInterval(handle.timer);
      void handle.context.close().catch(() => {
        // Already closed.
      });
    }
    setMicLevel(0);
  }, []);

  const connect = useCallback(async (session: DemoSession) => {
    await roomRef.current?.disconnect();
    roomRef.current = null;
    setConnection("connecting");
    setError(null);
    setTranscript([]);
    setPhase("setup");
    setMuted(false);
    setAudioBlocked(false);
    setInterimText("");
    setAgentInterimText("");
    agentSegmentsRef.current = new Map();
    hasAudioTrackRef.current = false;
    seenTurnsRef.current = new Set();

    const room = new Room({
      adaptiveStream: false,
      dynacast: false,
      audioCaptureDefaults: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    roomRef.current = room;

    room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack) => {
      if (track.kind !== Track.Kind.Audio) return;
      hasAudioTrackRef.current = true;
      const element = track.attach();
      element.setAttribute("data-demo-audio", "true");
      element.autoplay = true;
      element.setAttribute("playsinline", "true");
      audioHostRef.current?.appendChild(element);
      void element.play().catch(() => {
        // Browser autoplay policy blocked the agent voice: show a tap-to-enable control.
        setAudioBlocked(true);
      });
    });
    room.on(
      RoomEvent.TrackUnsubscribed,
      (track: RemoteTrack, _publication: RemoteTrackPublication) => {
        track.detach().forEach((element) => element.remove());
      }
    );
    room.on(RoomEvent.AudioPlaybackStatusChanged, (enabled: boolean) => {
      // The SDK knows when playback is blocked even if play() appeared to succeed.
      if (hasAudioTrackRef.current) setAudioBlocked(!enabled);
    });
    room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
      const message = parseDemoDataPacket(payload);
      if (!message) return;
      if (message.type === "demo_phase") {
        setPhase(message.phase);
        return;
      }
      if (message.type === "transcript_interim") {
        setInterimText(message.is_final ? "" : message.text);
        return;
      }
      if (message.role === "user") {
        setInterimText("");
      } else {
        agentSegmentsRef.current.clear();
        setAgentInterimText("");
      }
      const key = turnKey(message);
      if (seenTurnsRef.current.has(key)) return;
      seenTurnsRef.current.add(key);
      setTranscript((turns) => {
        const last = turns[turns.length - 1];
        if (last && last.role === message.role && last.text === message.text) {
          return turns;
        }
        return [
          ...turns,
          { id: key, role: message.role, text: message.text, time: message.time },
        ];
      });
    });
    room.on(
      RoomEvent.TranscriptionReceived,
      (segments: TranscriptionSegment[], participant?: Participant) => {
        // User interim captions come exclusively from data-channel `transcript_interim`
        // so the two streams never fight or juggle on screen.
        if (participant?.isLocal) return;
        let updated = false;
        for (const segment of segments) {
          const id = segment.id || "agent";
          const value = segment.text.trim();
          if (!value) continue;
          agentSegmentsRef.current.set(id, value);
          updated = true;
        }
        if (!updated) return;
        const combined = Array.from(agentSegmentsRef.current.values()).join(" ").trim();
        if (combined) {
          setAgentInterimText(combined);
        }
      }
    );
    room.on(RoomEvent.Disconnected, () => {
      setConnection((current) => (current === "error" ? current : "disconnected"));
    });
    room.on(RoomEvent.ParticipantDisconnected, () => {
      // The agent left (or the room emptied): stop pretending the demo is still live.
      if (room.remoteParticipants.size === 0) {
        setConnection((current) => (current === "error" ? current : "disconnected"));
      }
    });

    try {
      await room.connect(session.livekit_url, session.livekit_token);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not connect the demo call.");
      setConnection("error");
      await room.disconnect().catch(() => {
        // Already disconnected.
      });
      return;
    }

    // Unlock audible playback right away (still inside the Join click's activation window
    // on most browsers). If it fails, the tap-to-enable banner remains available.
    void room.startAudio().catch(() => {
      if (hasAudioTrackRef.current) setAudioBlocked(true);
    });

    try {
      await room.localParticipant.setMicrophoneEnabled(true);
      setMuted(false);
      micLevelRef.current = startMicLevel(room, setMicLevel);
    } catch {
      // Stay in the call so the caller can still hear the agent and retry the mic.
      setMuted(true);
      setError(
        "Connected, but the microphone could not be enabled. Check browser permissions, then press Unmute to retry."
      );
    }
    setConnection("connected");
  }, []);

  const disconnect = useCallback(async () => {
    stopMicLevel();
    const room = roomRef.current;
    roomRef.current = null;
    if (room) {
      await room.disconnect().catch(() => {
        // Already disconnected.
      });
    }
    audioHostRef.current?.replaceChildren();
    setConnection((current) => (current === "idle" ? current : "disconnected"));
  }, [stopMicLevel]);

  const toggleMute = useCallback(async () => {
    const room = roomRef.current;
    if (!room) return;
    const nextMuted = !muted;
    await room.localParticipant.setMicrophoneEnabled(!nextMuted);
    setMuted(nextMuted);
    if (nextMuted) {
      stopMicLevel();
    } else if (!micLevelRef.current) {
      micLevelRef.current = startMicLevel(room, setMicLevel);
    }
  }, [muted, stopMicLevel]);

  const enableAudio = useCallback(async () => {
    const room = roomRef.current;
    if (room) {
      try {
        await room.startAudio();
      } catch {
        // Fall through to per-element play attempts below.
      }
    }
    const elements = audioHostRef.current?.querySelectorAll("audio") ?? [];
    const results = await Promise.allSettled(
      Array.from(elements).map((element) => {
        element.muted = false;
        element.volume = 1;
        return element.play();
      })
    );
    if (results.every((result) => result.status === "fulfilled")) {
      setAudioBlocked(false);
    }
  }, []);

  useEffect(() => {
    return () => {
      stopMicLevel();
      void roomRef.current?.disconnect();
      roomRef.current = null;
    };
  }, [stopMicLevel]);

  return {
    connection,
    error,
    muted,
    audioBlocked,
    micLevel,
    interimText,
    agentInterimText,
    transcript,
    phase,
    audioHostRef,
    connect,
    disconnect,
    toggleMute,
    enableAudio,
  };
}
