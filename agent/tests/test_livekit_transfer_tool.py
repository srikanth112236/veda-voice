"""Tests for Voice Agent Human Transfer Tool and Message Fallback."""

import pytest

from agent.config import TenantConfig
from agent.tools.transfer import create_transfer_tool
from api.app.core.security import create_access_token


class MockLiveKitSession:
    def __init__(self) -> None:
        self.spoken_phrases: list[str] = []

    async def say(self, text: str, allow_interruptions: bool = True) -> None:
        self.spoken_phrases.append(text)


class MockRoom:
    def __init__(self) -> None:
        self.transferred_to: str | None = None

    async def transfer_sip_participant(self, transfer_to: str) -> None:
        self.transferred_to = transfer_to


@pytest.mark.asyncio
async def test_transfer_tool_happy_path() -> None:
    """Verify warm transfer speaks reassurance, notifies control plane, and initiates SIP transfer."""
    token = create_access_token({"sub": "agent", "role": "agent", "tenant_id": "tenant-test-123"})
    config = TenantConfig(
        tenant_id="tenant-test-123",
        business="Apex Plumbing",
        hours="Mon-Fri 8am-5pm",
        timezone="America/New_York",
        services=["Plumbing"],
        agent_name="Sarah",
        greeting="Hello!",
        transfer_number="+15125559876",
        call_token=token,
    )

    session = MockLiveKitSession()
    room = MockRoom()

    tool = create_transfer_tool(
        config=config,
        livekit_session=session,
        room=room,
        call_id="call-live-1",
    )

    result = await tool(reason="caller_requested_human", priority="normal")
    assert "Transfer initiated to on-call specialist at +15125559876" in result
    assert len(session.spoken_phrases) == 1
    assert (
        "Please hold on for just a moment while I transfer your call" in session.spoken_phrases[0]
    )
    assert room.transferred_to == "+15125559876"


@pytest.mark.asyncio
async def test_transfer_tool_emergency_reassurance() -> None:
    """Verify emergency transfer speaks urgent priority hold message."""
    config = TenantConfig(
        tenant_id="tenant-test-123",
        business="Apex Plumbing",
        hours="Mon-Fri 8am-5pm",
        timezone="America/New_York",
        services=["Plumbing"],
        agent_name="Sarah",
        greeting="Hello!",
        transfer_number="+15125559876",
    )
    session = MockLiveKitSession()
    room = MockRoom()

    tool = create_transfer_tool(
        config=config,
        livekit_session=session,
        room=room,
        call_id="call-live-2",
    )

    result = await tool(reason="emergency_gas_leak", priority="emergency")
    assert "Transfer initiated to on-call specialist" in result
    assert "on-call technician" in session.spoken_phrases[0]


@pytest.mark.asyncio
async def test_transfer_tool_fallback_when_unconfigured() -> None:
    """Verify graceful fallback to message taking when transfer_number is empty (FR-CALL-5)."""
    config = TenantConfig(
        tenant_id="tenant-test-123",
        business="Apex Plumbing",
        hours="Mon-Fri 8am-5pm",
        timezone="America/New_York",
        services=["Plumbing"],
        agent_name="Sarah",
        greeting="Hello!",
        transfer_number="",  # Not configured
    )
    session = MockLiveKitSession()
    room = MockRoom()

    tool = create_transfer_tool(
        config=config,
        livekit_session=session,
        room=room,
        call_id="call-live-3",
    )

    result = await tool(reason="caller_requested_human")
    assert "Our direct transfer line is currently not available" in result
    assert "confirm your name and callback number" in result
    assert len(session.spoken_phrases) == 0  # Reassurance was returned directly as tool response
    assert room.transferred_to is None


@pytest.mark.asyncio
async def test_warm_transfer_connects_and_25s_timeout_fallback() -> None:
    """Verify warm transfer dials human, speaks whisper, and falls back after timeout."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from agent.safety import SafetyMonitor, SimulatedClock

    config = TenantConfig(
        tenant_id="tenant-warm-1",
        business="Apex Plumbing",
        hours="Mon-Fri 8am-5pm",
        timezone="America/New_York",
        services=["Plumbing"],
        agent_name="Sarah",
        greeting="Hello!",
        transfer_number="+15125559876",
        numbers=["+15125550100"],
    )

    # 1. Warm transfer connects and delivers spoken whisper
    session_ok = MockLiveKitSession()
    room_ok = MockRoom()
    lk_ok = MagicMock()
    lk_ok.sip.create_sip_participant = AsyncMock(return_value=MagicMock(sip_call_id="sip-warm-1"))
    tool_ok = create_transfer_tool(
        config=config,
        livekit_session=session_ok,
        room=room_ok,
        call_id="call-warm-1",
        lk_api=lk_ok,
        outbound_trunk_id="ST_test_out",
    )
    res_ok = await tool_ok(reason="burst_pipe", priority="emergency", caller_name="Bob")
    assert "Warm transfer connected" in res_ok
    assert len(session_ok.spoken_phrases) == 2
    assert "Emergency transfer from Bob" in session_ok.spoken_phrases[1]

    # 2. Warm transfer times out -> resets safety monitor and takes message
    session_to = MockLiveKitSession()
    room_to = MockRoom()
    safety = SafetyMonitor(clock=SimulatedClock())

    async def _slow_dial(*args, **kwargs):
        await asyncio.sleep(0.2)

    lk_timeout = MagicMock()
    lk_timeout.sip.create_sip_participant = _slow_dial
    tool_to = create_transfer_tool(
        config=config,
        livekit_session=session_to,
        room=room_to,
        call_id="call-warm-2",
        safety_monitor=safety,
        lk_api=lk_timeout,
        outbound_trunk_id="ST_test_out",
        warm_transfer_timeout_seconds=0.05,
    )
    res_to = await tool_to(reason="caller_requested_human")
    assert "did not answer" in res_to
    assert "take your name, callback number" in res_to
    assert safety.call_transferred is False
    assert safety.is_agent_busy is False


@pytest.mark.asyncio
async def test_warm_transfer_failover_cascade_and_voicemail_guard() -> None:
    """Verify switched-off/voicemail leg fails over to backup number."""
    from unittest.mock import AsyncMock, MagicMock

    config = TenantConfig(
        tenant_id="tenant-failover-1",
        business="Apex Plumbing",
        hours="Mon-Fri 8am-5pm",
        timezone="America/New_York",
        services=["Plumbing"],
        agent_name="Sarah",
        greeting="Hello!",
        transfer_number="+15125550111",
        location_emergency_phone="+15125550999",
        numbers=["+15125550100"],
    )
    session = MockLiveKitSession()
    room = MockRoom()
    lk_api = MagicMock()
    lk_api.sip.create_sip_participant = AsyncMock(return_value=MagicMock(sip_call_id="sip-hop"))

    # First number (+15125550111) hits switched-off carrier voicemail (unconfirmed),
    # second number (+15125550999) confirms human ("accept" / press 1)
    confirmed_calls: list[str] = []

    async def _confirm_human(target: str) -> bool:
        confirmed_calls.append(target)
        return target == "+15125550999"

    tool = create_transfer_tool(
        config=config,
        livekit_session=session,
        room=room,
        call_id="call-failover-1",
        lk_api=lk_api,
        outbound_trunk_id="ST_test_out",
        confirm_human_callback=_confirm_human,
    )
    res = await tool(reason="caller_requested_human", priority="normal")
    assert confirmed_calls == ["+15125550111", "+15125550999"]
    assert "Warm transfer connected to on-call specialist at +15125550999" in res


@pytest.mark.asyncio
async def test_transfer_without_target_number_does_not_disable_safety_monitor() -> None:
    """Missing transfer_number must not leave safety_monitor.call_transferred=True."""
    from agent.safety import SafetyMonitor, SystemClock

    config = TenantConfig(
        tenant_id="tenant-no-xfer",
        business="NoXfer Plumbing",
        hours="24/7",
        timezone="America/Chicago",
        services=["Plumbing"],
        agent_name="receptionist",
        greeting="Hello",
        transfer_number="",
        escalation_numbers=[],
    )
    safety = SafetyMonitor(clock=SystemClock())
    tool = create_transfer_tool(config=config, safety_monitor=safety)
    res = await tool(reason="caller_requested_human", priority="normal")
    assert "not available" in res.lower()
    assert safety.call_transferred is False
    assert safety.is_agent_busy is False
