"""Tests for business-mirrored Veda Voice product_pitch prompt and room_name sync."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from agent.config import TenantConfig
from agent.outbound.dialer import trigger_instant_outbound_call
from agent.prompts import build_outbound_greeting, build_outbound_system_prompt


def _make_veda_config() -> TenantConfig:
    return TenantConfig(
        tenant_id="veda-voice-internal-pitch",
        business="Veda Voice",
        agent_name="Veda",
        timezone="America/New_York",
        hours="Mon-Fri 9am-6pm",
        greeting="Hi, this is Veda from Veda Voice.",
        services=["24/7 AI Voice Receptionist", "Automated Demo Booking"],
        faq=[],
    )


def test_product_pitch_greeting_mirrors_business_and_asks_contextual_question() -> None:
    cfg = _make_veda_config()
    greeting = build_outbound_greeting(
        cfg,
        lead_name="Dr. Sarah",
        purpose="product_pitch",
        business_context={
            "business_name": "Apex Dental",
            "industry": "dental clinic",
        },
    )
    assert "Dr. Sarah" in greeting
    assert "Veda Voice" in greeting or "Apex Dental" in greeting
    assert "Apex Dental" in greeting
    assert "patient" in greeting
    assert "?" in greeting


def test_product_pitch_prompt_enforces_adaptive_contextual_questioning() -> None:
    cfg = _make_veda_config()
    prompt = build_outbound_system_prompt(
        cfg,
        lead_name="Mike",
        purpose="product_pitch",
        business_context={
            "business_name": "Summit HVAC",
            "industry": "HVAC & cooling",
            "pain_points": "missed emergency after-hours calls",
            "business_tone": "direct and practical",
            "business_email": "mike@summithvac.com",
            "website_notes": "24/7 residential AC repair",
        },
    )
    assert "Summit HVAC" in prompt
    assert "HVAC & cooling" in prompt
    assert "missed emergency after-hours calls" in prompt
    assert "24/7 residential AC repair" in prompt
    assert "mike@summithvac.com" in prompt
    assert "FLIP 80/20" in prompt
    assert "CRISP & SHORT SPOKEN TURNS" in prompt
    assert "NEVER push, beg, or repeat a demo/meeting ask" in prompt
    assert "opt_out_tool" in prompt


@pytest.mark.asyncio
async def test_dialer_uses_call_id_as_room_name_for_live_listen() -> None:
    lk_api = MagicMock()
    lk_api.agent_dispatch.create_dispatch = AsyncMock()
    sip_participant = MagicMock()
    sip_participant.sip_call_id = "sip-test-999"
    lk_api.sip.create_sip_participant = AsyncMock(return_value=sip_participant)

    sip_id = await trigger_instant_outbound_call(
        lk_api=lk_api,
        tenant_id="veda-voice-internal-pitch",
        lead_phone="+15559876543",
        caller_id="+15550001111",
        trunk_id="ST_test",
        lead_metadata={"call_id": "call-room-abc123", "business_name": "Apex Dental"},
    )
    assert sip_id == "sip-test-999"
    dispatch_req = lk_api.agent_dispatch.create_dispatch.call_args[0][0]
    sip_req = lk_api.sip.create_sip_participant.call_args[0][0]
    assert dispatch_req.room == "call-room-abc123"
    assert sip_req.room_name == "call-room-abc123"
