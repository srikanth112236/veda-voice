"""Tests for demo transcript/phase packets and end-reason mapping."""

from __future__ import annotations

import json

from agent.demo import (
    build_interim_packet,
    build_phase_packet,
    build_transcript_turn_packet,
    map_end_reason,
    transcript_payload,
)
from agent.records import TranscriptEntry


def test_transcript_turn_packet_shape() -> None:
    packet = json.loads(
        build_transcript_turn_packet(
            call_id="demo-123",
            role="assistant",
            text="Hi, this is Veda.",
            time="2026-12-12T10:00:00+00:00",
        )
    )
    assert packet == {
        "type": "transcript_turn",
        "call_id": "demo-123",
        "role": "assistant",
        "text": "Hi, this is Veda.",
        "time": "2026-12-12T10:00:00+00:00",
        "interrupted": False,
    }


def test_interim_packet_shape() -> None:
    packet = json.loads(build_interim_packet(role="user", text="Hola, hablo espa", is_final=False))
    assert packet == {
        "type": "transcript_interim",
        "role": "user",
        "text": "Hola, hablo espa",
        "is_final": False,
    }


def test_phase_packet_shape_and_clamping() -> None:
    packet = json.loads(build_phase_packet(phase="wrap_up", remaining_seconds=120))
    assert packet == {"type": "demo_phase", "phase": "wrap_up", "remaining_seconds": 120}
    assert (
        json.loads(build_phase_packet(phase="closing", remaining_seconds=-5))["remaining_seconds"]
        == 0
    )


def test_transcript_payload_skips_empty_and_bounds_text() -> None:
    entries = [
        TranscriptEntry(role="user", text="Hello", time="t1"),
        TranscriptEntry(role="assistant", text="", time="t2"),
        TranscriptEntry(role="assistant", text="x" * 5000, time="t3"),
    ]
    payload = transcript_payload(entries)
    assert payload[0] == {"role": "user", "text": "Hello", "time": "t1"}
    assert len(payload) == 2
    assert len(payload[1]["text"]) == 1000


def test_map_end_reason() -> None:
    assert map_end_reason("shutdown", "max_duration_exceeded") == "time_limit"
    assert map_end_reason("shutdown", "silence_timeout") == "silence"
    assert map_end_reason("user_ended") == "user_ended"
    assert map_end_reason("disconnected") == "user_ended"
    assert map_end_reason("completed") == "agent_completed"
