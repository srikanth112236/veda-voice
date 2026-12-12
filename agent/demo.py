"""Public demo (/demo) agent helpers.

Turns an analyzed business profile plus the four caller-facing settings into
tenant-style runtime config, a 15-minute staged timeline, and LiveKit data
packets for the live transcript shown in the browser.

Nothing here touches the database, the calendar or the carrier: the demo is
self-contained and platform-level.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, cast

from agent.config import EmergencyConfig, FAQItem, TenantConfig

DEFAULT_DEMO_MAX_SECONDS = 900
DEMO_PHASE_SETUP = "setup"
DEMO_PHASE_DEMO = "demo"
DEMO_PHASE_WRAP_UP = "wrap_up"
DEMO_PHASE_CLOSING = "closing"

TRANSCRIPT_TOPIC = "demo.transcript"
PHASE_TOPIC = "demo.phase"


@dataclass(frozen=True)
class DemoEvent:
    """One scheduled moment in a demo call."""

    at_seconds: int
    kind: str  # "phase" | "say"
    phase: str = ""
    text: str = ""


# Base timeline for a 15-minute demo. Scaled down automatically for shorter dev demos.
_BASE_EVENTS: tuple[DemoEvent, ...] = (
    DemoEvent(60, "phase", phase=DEMO_PHASE_DEMO),
    DemoEvent(720, "phase", phase=DEMO_PHASE_WRAP_UP),
    DemoEvent(
        720,
        "say",
        text="We have about three minutes left in the demo, so let us make them count.",
    ),
    DemoEvent(780, "say", text="About two minutes left now."),
    DemoEvent(840, "phase", phase=DEMO_PHASE_CLOSING),
    DemoEvent(
        840,
        "say",
        text="We are in the final minute, so let me start wrapping up.",
    ),
    DemoEvent(
        870,
        "say",
        text=(
            "That is the end of our demo time. Thanks for trying me out - "
            "you can book a full walkthrough from the page. Goodbye!"
        ),
    ),
)


class DemoTimeline:
    """Staged 15-minute demo clock: phases plus spoken cues, emitted exactly once."""

    def __init__(self, max_seconds: int = DEFAULT_DEMO_MAX_SECONDS) -> None:
        self.max_seconds = max(30, int(max_seconds))
        scale = self.max_seconds / DEFAULT_DEMO_MAX_SECONDS
        self.events: tuple[DemoEvent, ...] = tuple(
            DemoEvent(
                at_seconds=max(1, round(event.at_seconds * scale)),
                kind=event.kind,
                phase=event.phase,
                text=event.text,
            )
            for event in _BASE_EVENTS
        )

    def phase_for(self, elapsed_seconds: float) -> str:
        """Return the current phase label for the on-screen banner."""
        phase = DEMO_PHASE_SETUP
        for event in self.events:
            if event.kind == "phase" and elapsed_seconds >= event.at_seconds:
                phase = event.phase
        return phase

    def due_events(self, elapsed_seconds: float, cursor: int) -> tuple[list[DemoEvent], int]:
        """Return events due since ``cursor`` and the new cursor (no duplicates)."""
        due: list[DemoEvent] = []
        index = max(0, cursor)
        while index < len(self.events) and self.events[index].at_seconds <= elapsed_seconds:
            due.append(self.events[index])
            index += 1
        return due, index


def _clean(value: Any, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def build_demo_greeting(profile: dict[str, Any]) -> str:
    """Short, honest opening line for the demo receptionist."""
    business = _clean(profile.get("business_name"), 80) or "the business"
    return (
        f"Hi, thanks for calling {business}. I'm Veda, an automated AI assistant - "
        "this is a live demo, so feel free to ask me anything one of your customers might ask. "
        "What would you like to try?"
    )


def demo_profile_to_tenant_config(
    profile: dict[str, Any],
    demo_settings: dict[str, Any],
    *,
    session_id: str,
    max_seconds: int = DEFAULT_DEMO_MAX_SECONDS,
    timezone: str = "America/New_York",
) -> TenantConfig:
    """Adapt a demo profile into the TenantConfig shape the agent runtime already uses."""
    services: list[str] = []
    for item in profile.get("services") or []:
        name = _clean(item.get("name") if isinstance(item, dict) else item, 120)
        if name and name not in services:
            services.append(name)

    faq: list[FAQItem] = []
    for item in profile.get("faqs") or []:
        if not isinstance(item, dict):
            continue
        question = _clean(item.get("q"), 200)
        answer = _clean(item.get("a"), 500)
        if question and answer:
            faq.append(FAQItem(question=question, answer=answer))

    raw_hours = profile.get("hours")
    hours_map: dict[str, Any] = raw_hours if isinstance(raw_hours, dict) else {}
    hours_text = (
        ", ".join(f"{day}: {_clean(value, 60)}" for day, value in hours_map.items())
        or "Hours were not listed on the website"
    )

    pricing_notes = _clean(profile.get("pricing_notes"), 400)
    pricing_mode = str(demo_settings.get("pricing_mode") or "no_quote")
    if pricing_mode not in ("no_quote", "listed", "range"):
        pricing_mode = "no_quote"
    pricing_literal = cast(Literal["no_quote", "listed", "range"], pricing_mode)

    emergency = EmergencyConfig(
        keywords=[],
        approved_safety_script="",
        mode="priority_message",
    )

    return TenantConfig(
        tenant_id=f"demo-{session_id[:12]}",
        business=_clean(profile.get("business_name"), 80) or "Demo Business",
        numbers=[],
        timezone=timezone,
        hours=hours_text,
        greeting=build_demo_greeting(profile),
        tone="warm",
        voice_id="Alex",
        recording_disclosure=False,
        bilingual_spanish_enabled=True,
        patience_cadence="balanced",
        pricing_mode=pricing_literal,
        price_items=(
            [{"label": "Website pricing notes", "price": pricing_notes}] if pricing_notes else []
        ),
        services=services,
        service_area=_clean(profile.get("service_area") or profile.get("address"), 160),
        faq=faq,
        emergency=emergency,
        tools_enabled=["end_call"],
        max_call_duration_seconds=max(30, int(max_seconds)),
        business_notes="Public demo call. Never claim to be a human.",
        agent_name="Veda",
        transfer_number="",
        notification_email="",
        notification_phone="",
    )


def resolve_demo_context(
    job_meta: dict[str, Any], fetched: dict[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Resolve profile, settings and the time budget.

    Prefer the fresh API config (it carries the server clock), but fall back to
    the dispatch metadata so a transient internal-API failure never kills a demo.
    """
    fetched = fetched or {}

    profile = fetched.get("profile")
    if not isinstance(profile, dict) or not profile:
        meta_profile = job_meta.get("profile")
        profile = meta_profile if isinstance(meta_profile, dict) else {}

    settings = fetched.get("settings")
    if not isinstance(settings, dict) or not settings:
        meta_settings = job_meta.get("settings")
        settings = meta_settings if isinstance(meta_settings, dict) else {}

    configured = int(
        fetched.get("max_seconds") or job_meta.get("max_seconds") or DEFAULT_DEMO_MAX_SECONDS
    )
    remaining = int(fetched.get("remaining_seconds") or configured)
    return profile, settings, max(30, min(remaining, configured))


def build_interim_packet(*, role: str, text: str, is_final: bool) -> bytes:
    """Encode a partial (in-progress) caption for the caller's current utterance."""
    return json.dumps(
        {
            "type": "transcript_interim",
            "role": role,
            "text": text,
            "is_final": is_final,
        }
    ).encode("utf-8")


def build_transcript_turn_packet(
    *,
    call_id: str,
    role: str,
    text: str,
    time: str,
    interrupted: bool = False,
) -> bytes:
    """Encode one transcript turn for the browser's live transcript pane."""
    return json.dumps(
        {
            "type": "transcript_turn",
            "call_id": call_id,
            "role": role,
            "text": text,
            "time": time,
            "interrupted": interrupted,
        }
    ).encode("utf-8")


def build_phase_packet(*, phase: str, remaining_seconds: int) -> bytes:
    """Encode a demo phase change for the on-screen banner."""
    return json.dumps(
        {
            "type": "demo_phase",
            "phase": phase,
            "remaining_seconds": max(0, int(remaining_seconds)),
        }
    ).encode("utf-8")


def transcript_payload(entries: list[Any]) -> list[dict[str, str]]:
    """Serialize transcript entries for the demo completion endpoint (bounded)."""
    payload: list[dict[str, str]] = []
    for entry in entries[:500]:
        text = _clean(getattr(entry, "text", ""), 1000)
        if not text:
            continue
        payload.append(
            {
                "role": _clean(getattr(entry, "role", ""), 20) or "unknown",
                "text": text,
                "time": _clean(getattr(entry, "time", ""), 40),
            }
        )
    return payload


def map_end_reason(close_reason: str, safety_reason: str | None = None) -> str:
    """Map agent/safety close reasons to the API's demo end reasons."""
    reason = (close_reason or "").lower()
    safety = (safety_reason or "").lower()
    if "max_duration" in safety or "max_duration" in reason or "time" in reason:
        return "time_limit"
    if "silence" in safety or "silence" in reason:
        return "silence"
    if reason in ("user_ended", "participant_disconnected", "room_disconnected", "disconnected"):
        return "user_ended"
    return "agent_completed"
