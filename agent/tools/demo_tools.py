"""Demo-safe receptionist tools.

These mirror what the real receptionist can do, but they are simulated: no
database, no calendar, no carrier, no outbound calls and no customer records.
"""

from __future__ import annotations

import hashlib
from typing import Annotated, Any

from livekit.agents import FunctionTool, function_tool

_DEMO_SLOTS = (
    "Tomorrow at 9:00 AM",
    "Tomorrow at 2:00 PM",
    "The day after tomorrow at 11:00 AM",
)

# Callers say "price" while websites say "pricing"/"fee"/"$"; expand common synonyms.
_QUERY_SYNONYMS: dict[str, tuple[str, ...]] = {
    "price": ("pricing", "fee", "cost", "$"),
    "cost": ("pricing", "fee", "price", "$"),
    "hours": ("open", "hour"),
    "open": ("hours",),
    "area": ("location", "service"),
    "location": ("area", "address"),
    "phone": ("call", "number", "contact"),
    "address": ("location", "where"),
}


def _expand_query(topic: str) -> list[str]:
    words = [word for word in str(topic or "").lower().split() if len(word) > 2]
    expanded = list(words)
    for word in words:
        expanded.extend(_QUERY_SYNONYMS.get(word, ()))
    return expanded


def _summarize_hours(profile: dict[str, Any]) -> str:
    hours = profile.get("hours")
    if not isinstance(hours, dict) or not hours:
        return ""
    return ", ".join(f"{day}: {value}" for day, value in hours.items())


def _profile_facts(profile: dict[str, Any]) -> list[tuple[str, str]]:
    """Flatten the profile into (label, text) facts for keyword search."""
    facts: list[tuple[str, str]] = []
    if profile.get("tagline"):
        facts.append(("about", str(profile["tagline"])))
    for service in profile.get("services") or []:
        if isinstance(service, dict):
            name = str(service.get("name") or "").strip()
            desc = str(service.get("description") or "").strip()
            price = str(service.get("price_hint") or "").strip()
            text = " - ".join(part for part in (name, desc) if part)
            if price:
                text = f"{text} (price hint: {price})"
            if text:
                facts.append(("service", text))
        elif str(service).strip():
            facts.append(("service", str(service).strip()))
    for faq in profile.get("faqs") or []:
        if isinstance(faq, dict):
            question = str(faq.get("q") or "").strip()
            answer = str(faq.get("a") or "").strip()
            if question and answer:
                facts.append(("faq", f"{question}: {answer}"))
    hours = _summarize_hours(profile)
    if hours:
        facts.append(("hours", hours))
    if profile.get("pricing_notes"):
        facts.append(("pricing", str(profile["pricing_notes"])))
    if profile.get("service_area"):
        facts.append(("service area", str(profile["service_area"])))
    if profile.get("address"):
        facts.append(("address", str(profile["address"])))
    if profile.get("phone"):
        facts.append(("phone", str(profile["phone"])))
    if profile.get("email"):
        facts.append(("email", str(profile["email"])))
    return facts


def search_profile(profile: dict[str, Any], topic: str) -> str:
    """Return the best matching profile facts for a caller topic, or a safe fallback."""
    query_words = _expand_query(topic)
    scored: list[tuple[int, str]] = []
    for label, text in _profile_facts(profile):
        haystack = f"{label} {text}".lower()
        score = sum(1 for word in query_words if word in haystack)
        if score:
            scored.append((score, text))
    if not scored:
        return (
            "I don't have that detail in this demo profile. I can take your name and number "
            "and the team would follow up."
        )
    scored.sort(key=lambda item: item[0], reverse=True)
    return " | ".join(text for _, text in scored[:2])[:600]


def _confirmation_code(name: str, slot: str) -> str:
    digest = hashlib.sha1(f"{name}|{slot}".encode()).hexdigest()[:6].upper()
    return f"DEMO-{digest}"


def create_demo_tools(profile: dict[str, Any]) -> list[FunctionTool]:
    """Create the simulated receptionist tools bound to one demo profile."""

    @function_tool(
        description="Look up services, hours, pricing notes, service area or FAQ answers for this business."
    )
    async def lookup_business_info(
        topic: Annotated[str, "The caller's question or topic, e.g. 'water heater price'"],
    ) -> str:
        return search_profile(profile, topic)

    @function_tool(
        description="Check simulated appointment availability. No real calendar is touched."
    )
    async def check_demo_availability(
        date_range: Annotated[str, "Preferred date range, e.g. 'this week'"] = "this week",
    ) -> str:
        slots = "; ".join(_DEMO_SLOTS)
        return (
            f"Simulated availability for the demo ({date_range}): {slots}. "
            "These are example slots, not a real calendar."
        )

    @function_tool(description="Create a SIMULATED appointment for the demo. Never a real booking.")
    async def book_demo_appointment(
        name: Annotated[str, "Caller's name"],
        phone: Annotated[str, "Caller's phone number"],
        slot: Annotated[str, "Chosen slot from check_demo_availability"],
    ) -> str:
        code = _confirmation_code(name, slot)
        return (
            f"SIMULATED BOOKING for the demo only: {name}, {slot}. "
            f"Confirmation {code}. No real appointment was created and no phone number was stored."
        )

    @function_tool(
        description="Take a message in the demo. The message is not stored or sent anywhere."
    )
    async def take_demo_message(
        name: Annotated[str, "Caller's name"],
        phone: Annotated[str, "Callback phone number"],
        message: Annotated[str, "The message or request"],
    ) -> str:
        return (
            f"Thanks {name} - in a real deployment the team would get this message right away. "
            "For the demo it is not stored or sent."
        )

    return [lookup_business_info, check_demo_availability, book_demo_appointment, take_demo_message]
