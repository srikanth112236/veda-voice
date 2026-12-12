"""Tests for the demo-safe receptionist tools (no DB, calendar or carrier)."""

from __future__ import annotations

import pytest

from agent.tools.demo_tools import create_demo_tools, search_profile

PROFILE = {
    "business_name": "Acme Plumbing",
    "services": [
        {"name": "Water heater repair", "description": "Same-day install", "price_hint": "$150"}
    ],
    "faqs": [{"q": "Do you fix leaks?", "a": "Yes, we repair leaks fast."}],
    "hours": {"mon": "8-6"},
    "pricing_notes": "$89 diagnostic fee",
    "service_area": "Austin, TX",
    "phone": "+15125550123",
}


def test_search_finds_faq_answer() -> None:
    result = search_profile(PROFILE, "do you fix leaks")
    assert "leaks" in result.lower()


def test_search_finds_hours_pricing_and_area() -> None:
    assert "8-6" in search_profile(PROFILE, "hours open")
    assert "$89" in search_profile(PROFILE, "price cost")
    assert "Austin" in search_profile(PROFILE, "service area location")


def test_search_unknown_topic_returns_safe_fallback() -> None:
    result = search_profile(PROFILE, "quantum physics")
    assert "don't have that detail" in result.lower()


@pytest.mark.asyncio
async def test_demo_tools_are_simulated_and_harmless() -> None:
    tools = create_demo_tools(PROFILE)
    assert len(tools) == 4

    lookup, availability, booking, message = tools

    found = await lookup(topic="water heater")
    assert "Water heater" in found

    slots = await availability(date_range="this week")
    assert "Simulated availability" in slots
    assert "not a real calendar" in slots

    confirmed = await booking(name="Jane", phone="5125550199", slot="Tomorrow at 9:00 AM")
    assert "SIMULATED BOOKING" in confirmed
    assert "DEMO-" in confirmed
    assert "No real appointment" in confirmed

    saved = await message(name="Jane", phone="5125550199", message="Leak under sink")
    assert "not stored or sent" in saved


@pytest.mark.asyncio
async def test_booking_confirmation_is_deterministic() -> None:
    _, _, booking, _ = create_demo_tools(PROFILE)
    first = await booking(name="Jane", phone="5125550199", slot="Tomorrow at 9:00 AM")
    second = await booking(name="Jane", phone="5125550199", slot="Tomorrow at 9:00 AM")
    assert first == second
