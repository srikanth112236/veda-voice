"""Tests for the staged 15-minute public demo timeline."""

from __future__ import annotations

import pytest

from agent.demo import (
    DEMO_PHASE_CLOSING,
    DEMO_PHASE_DEMO,
    DEMO_PHASE_SETUP,
    DEMO_PHASE_WRAP_UP,
    DemoTimeline,
)
from agent.safety import SafetyMonitor, SimulatedClock


def test_phases_for_full_fifteen_minute_demo() -> None:
    timeline = DemoTimeline()
    assert timeline.phase_for(0) == DEMO_PHASE_SETUP
    assert timeline.phase_for(59) == DEMO_PHASE_SETUP
    assert timeline.phase_for(60) == DEMO_PHASE_DEMO
    assert timeline.phase_for(719) == DEMO_PHASE_DEMO
    assert timeline.phase_for(720) == DEMO_PHASE_WRAP_UP
    assert timeline.phase_for(839) == DEMO_PHASE_WRAP_UP
    assert timeline.phase_for(840) == DEMO_PHASE_CLOSING
    assert timeline.phase_for(899) == DEMO_PHASE_CLOSING


def test_events_are_emitted_exactly_once() -> None:
    timeline = DemoTimeline()

    due, cursor = timeline.due_events(59, 0)
    assert due == []
    assert cursor == 0

    due, cursor = timeline.due_events(60, cursor)
    assert [event.kind for event in due] == ["phase"]
    assert due[0].phase == DEMO_PHASE_DEMO

    again, cursor = timeline.due_events(60, cursor)
    assert again == []

    due, cursor = timeline.due_events(780, cursor)
    due_keys = {(event.kind, event.at_seconds) for event in due}
    assert ("say", 720) in due_keys
    assert ("say", 780) in due_keys

    final, _ = timeline.due_events(10_000, cursor)
    phases = [event.phase for event in final if event.kind == "phase"]
    assert DEMO_PHASE_CLOSING in phases


def test_short_dev_demo_scales_cues_proportionally() -> None:
    timeline = DemoTimeline(max_seconds=90)
    # 720/900 of 90 seconds = 72 seconds.
    due, _ = timeline.due_events(72, 0)
    assert any(event.kind == "phase" and event.phase == DEMO_PHASE_WRAP_UP for event in due)


def test_minimum_demo_duration_is_enforced() -> None:
    assert DemoTimeline(max_seconds=1).max_seconds == 30


@pytest.mark.asyncio
async def test_demo_mode_never_hangs_up_on_silence() -> None:
    clock = SimulatedClock()
    ended: list[str] = []

    async def say(_text: str) -> None:
        return None

    async def end(reason: str) -> None:
        ended.append(reason)

    monitor = SafetyMonitor(
        clock=clock,
        max_duration_seconds=900,
        warn_duration_seconds=901,
        say_callback=say,
        end_call_callback=end,
        hangup_on_silence=False,
    )
    clock.advance(120)
    await monitor.check_step()
    assert monitor.ended is False
    assert ended == []


@pytest.mark.asyncio
async def test_normal_mode_still_hangs_up_on_silence() -> None:
    clock = SimulatedClock()
    ended: list[str] = []

    async def end(reason: str) -> None:
        ended.append(reason)

    monitor = SafetyMonitor(
        clock=clock,
        max_duration_seconds=900,
        warn_duration_seconds=901,
        end_call_callback=end,
    )
    clock.advance(31)
    await monitor.check_step()
    assert monitor.ended is True
    assert ended == ["silence_timeout"]
