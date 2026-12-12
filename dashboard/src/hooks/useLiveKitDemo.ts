"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { RefObject } from "react";
import {
  Room,
  RoomEvent,
  Track,
  type RemoteTrack,
  type RemoteTrackPublication,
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
  transcript: TranscriptTurn[];
  phase: string;
  audioHostRef: RefObject<HTMLDivElement | null>;
  connect: (session: DemoSession) => Promise<void>;
  disconnect: () => Promise<void>;
  toggleMute: () => Promise<void>;
  enableAudio: () => Promise<void>;
}

/**
 * Joins one demo LiveKit room: publishes the mic, plays the agent's audio and
 * renders the agent's live transcript/phase packets from the data channel.
 */
export function useLiveKitDemo(): UseLiveKitDemoResult {
  const [connection, setConnection] = useState<DemoConnectionState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [transcript, setTranscript] = useState<TranscriptTurn[]>([]);
  const [phase, setPhase] = useState("setup");
  const roomRef = useRef<Room | null>(null);
  const seenTurnsRef = useRef<Set<string>>(new Set());
  const audioHostRef = useRef<HTMLDivElement | null>(null);

  const connect = useCallback(async (session: DemoSession) => {
    await roomRef.current?.disconnect();
    roomRef.current = null;
    setConnection("connecting");
    setError(null);
    setTranscript([]);
    setPhase("setup");
    setMuted(false);
    setAudioBlocked(false);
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
    room.on(RoomEvent.DataReceived, (payload: Uint8Array) => {
      const message = parseDemoDataPacket(payload);
      if (!message) return;
      if (message.type === "demo_phase") {
        setPhase(message.phase);
        return;
      }
      const key = turnKey(message);
      if (seenTurnsRef.current.has(key)) return;
      seenTurnsRef.current.add(key);
      setTranscript((turns) => [
        ...turns,
        { id: key, role: message.role, text: message.text, time: message.time },
      ]);
    });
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

    try {
      await room.localParticipant.setMicrophoneEnabled(true);
      setMuted(false);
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
    const room = roomRef.current;
    roomRef.current = null;
    if (room) {
      await room.disconnect().catch(() => {
        // Already disconnected.
      });
    }
    audioHostRef.current?.replaceChildren();
    setConnection((current) => (current === "idle" ? current : "disconnected"));
  }, []);

  const toggleMute = useCallback(async () => {
    const room = roomRef.current;
    if (!room) return;
    const nextMuted = !muted;
    await room.localParticipant.setMicrophoneEnabled(!nextMuted);
    setMuted(nextMuted);
  }, [muted]);

  const enableAudio = useCallback(async () => {
    const elements = audioHostRef.current?.querySelectorAll("audio") ?? [];
    const results = await Promise.allSettled(
      Array.from(elements).map((element) => element.play())
    );
    if (results.every((result) => result.status === "fulfilled")) {
      setAudioBlocked(false);
    }
  }, []);

  useEffect(() => {
    return () => {
      void roomRef.current?.disconnect();
      roomRef.current = null;
    };
  }, []);

  return {
    connection,
    error,
    muted,
    audioBlocked,
    transcript,
    phase,
    audioHostRef,
    connect,
    disconnect,
    toggleMute,
    enableAudio,
  };
}
