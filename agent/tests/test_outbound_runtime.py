"""Tests for outbound purpose, greeting, and metadata wiring."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from agent.config import TenantConfig
from agent.outbound.dialer import (
    classify_sip_dial_error,
    process_due_outbound_dispatches,
    trigger_instant_outbound_call,
)
from agent.prompts import build_outbound_greeting, build_outbound_system_prompt
from agent.tools.booking import create_booking_tools
from api.app.core.security import create_access_token
from api.app.db.session import SessionLocal
from api.app.models.booking import Booking
from api.app.models.tenant import Tenant


def _make_config() -> TenantConfig:
    return TenantConfig(
        tenant_id="tenant-out-1",
        business="Apex Plumbing",
        hours="Mon-Fri 8am-5pm",
        timezone="America/Chicago",
        services=["Plumbing", "Water Heater"],
        agent_name="Sarah",
        greeting="Thank you for calling Apex Plumbing, how can I help you?",
    )


def test_outbound_greeting_by_purpose() -> None:
    cfg = _make_config()

    rem = build_outbound_greeting(
        cfg,
        lead_name="Alice",
        purpose="appointment_reminder",
        appointment_time="tomorrow at 10:00 AM",
    )
    assert "automated assistant" in rem.lower()
    assert "Apex Plumbing" in rem
    assert "Alice" in rem
    assert "tomorrow at 10:00 AM" in rem
    assert "Thank you for calling" not in rem

    cb = build_outbound_greeting(cfg, lead_name="Bob", purpose="callback_scheduled")
    assert "returning your requested call" in cb.lower()
    assert "Bob" in cb

    react = build_outbound_greeting(
        cfg, lead_name="Cara", purpose="reactivation", service_requested="HVAC Tune-up"
    )
    assert "HVAC Tune-up" in react
    assert "Cara" in react

    stl = build_outbound_greeting(
        cfg, lead_name="Dan", purpose="speed_to_lead", service_requested="Drain Cleaning"
    )
    assert "inquiry for Drain Cleaning" in stl
    assert "Dan" in stl


def test_outbound_prompt_respects_purpose_and_appointment_time() -> None:
    cfg = _make_config()
    prompt = build_outbound_system_prompt(
        cfg,
        lead_name="Alice",
        purpose="appointment_reminder",
        appointment_time="Friday at 2:00 PM",
    )
    assert "OUTBOUND APPOINTMENT REMINDER CALL PROTOCOL" in prompt
    assert "Friday at 2:00 PM" in prompt


@pytest.mark.asyncio
async def test_reschedule_booking_tool_updates_db() -> None:
    tenant_id = f"tenant-resched-{uuid.uuid4().hex[:6]}"
    booking_id = f"book-{uuid.uuid4().hex[:6]}"
    orig_start = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    new_start = datetime(2026, 12, 2, 14, 0, tzinfo=UTC)

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="Resched Plumbing", status="active"))
        db.add(
            Booking(
                id=booking_id,
                tenant_id=tenant_id,
                customer_name="Jane Doe",
                customer_phone="+15125550199",
                service_type="drain_cleaning",
                start_at=orig_start,
                end_at=orig_start + timedelta(minutes=60),
                status="confirmed",
            )
        )
        db.commit()

    token = create_access_token({"sub": "agent", "role": "agent", "tenant_id": tenant_id})
    tools = {t.__name__: t for t in create_booking_tools(call_token=token)}
    assert "reschedule_booking" in tools

    res = await tools["reschedule_booking"](
        booking_id=booking_id,
        new_start_iso=new_start.isoformat(),
        notes="Customer asked for afternoon",
    )
    assert "has been rescheduled" in res

    with SessionLocal() as db:
        updated = db.get(Booking, booking_id)
        assert updated is not None
        assert updated.start_at.replace(tzinfo=UTC) == new_start
        assert "Customer asked for afternoon" in (updated.notes or "")


@pytest.mark.asyncio
async def test_dialer_polling_and_sip_failure_classification() -> None:
    from unittest.mock import AsyncMock, MagicMock

    from api.app.models.outbound import OutboundDispatch

    assert classify_sip_dial_error(RuntimeError("SIP 486 Busy Here")) == "busy"
    assert (
        classify_sip_dial_error(RuntimeError("480 Temporarily Unavailable / no answer"))
        == "no_answer"
    )
    assert (
        classify_sip_dial_error(RuntimeError("SIP 404 Not Found / unallocated")) == "invalid_number"
    )
    assert classify_sip_dial_error(RuntimeError("500 trunk error")) == "failed"

    # Verify on_dial_failure callback fires on SIP error
    mock_lk_fail = MagicMock()
    mock_lk_fail.agent_dispatch.create_dispatch = AsyncMock(return_value=None)
    mock_lk_fail.sip.create_sip_participant = AsyncMock(
        side_effect=RuntimeError("SIP 486 Busy Here")
    )
    captured: list[str] = []
    await trigger_instant_outbound_call(
        lk_api=mock_lk_fail,
        tenant_id="tenant-dial-1",
        lead_phone="+15125550101",
        caller_id="+15125550100",
        trunk_id="ST_test",
        on_dial_failure=captured.append,
    )
    assert captured == ["busy"]

    # Verify process_due_outbound_dispatches picks up queued dispatch
    tenant_id = f"tenant-poll-{uuid.uuid4().hex[:6]}"
    dispatch_id = f"disp-{uuid.uuid4().hex[:6]}"
    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="Poll Plumbing", status="active"))
        db.add(
            OutboundDispatch(
                id=dispatch_id,
                tenant_id=tenant_id,
                call_id=f"out-{uuid.uuid4().hex[:8]}",
                to_phone="+15125550122",
                from_phone="+15125550100",
                purpose="portal_test_call",
                status="queued",
                compliance_passed=True,
                compliance_verdict={"passed": True},
            )
        )
        db.commit()

        mock_lk_ok = MagicMock()
        mock_lk_ok.agent_dispatch.create_dispatch = AsyncMock(return_value=None)
        mock_lk_ok.sip.create_sip_participant = AsyncMock(
            return_value=MagicMock(sip_call_id="sip-ok-1")
        )
        summary = await process_due_outbound_dispatches(
            db=db, lk_api=mock_lk_ok, tenant_id=tenant_id
        )
        assert summary["dispatched"] >= 1
        row = db.get(OutboundDispatch, dispatch_id)
        assert row is not None
        assert row.status == "dispatched"
        assert row.dispatched_at is not None


def test_missed_call_callback_and_24h_voice_reminders() -> None:
    from api.app.models.outbound import ConsentRecord, OutboundDispatch
    from api.app.models.tenant import PhoneNumber
    from api.app.services.outbound import (
        dispatch_24h_voice_reminders,
        schedule_missed_call_callback,
    )

    tenant_id = f"tenant-rem-{uuid.uuid4().hex[:6]}"
    unique_from = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    # 16:00 UTC = 10:00 AM America/Chicago (inside calling window)
    in_window_now = datetime(2026, 12, 1, 16, 0, tzinfo=UTC)
    booking_id = f"book-rem-{uuid.uuid4().hex[:6]}"

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="Reminder Plumbing", status="active"))
        db.add(
            PhoneNumber(
                tenant_id=tenant_id,
                e164=unique_from,
                status="active",
                label="Main",
            )
        )
        db.add(
            ConsentRecord(
                tenant_id=tenant_id,
                phone_number="+15125550188",
                category="C",
                consent_confirmed=True,
            )
        )
        db.add(
            ConsentRecord(
                tenant_id=tenant_id,
                phone_number="+15125550199",
                category="B",
                consent_confirmed=True,
            )
        )
        db.add(
            Booking(
                id=booking_id,
                tenant_id=tenant_id,
                customer_name="Alex",
                customer_phone="+15125550199",
                service_type="leak_repair",
                start_at=in_window_now + timedelta(hours=12),
                end_at=in_window_now + timedelta(hours=13),
                status="confirmed",
            )
        )
        db.commit()

        cb_disp, cb_verdict = schedule_missed_call_callback(
            db=db,
            tenant_id=tenant_id,
            caller_phone="+15125550188",
            source_call_id="in-missed-1",
            current_time=in_window_now,
        )
        assert cb_verdict.passed is True
        assert cb_disp.purpose == "callback_scheduled"
        assert cb_disp.status == "queued"

        rem_res = dispatch_24h_voice_reminders(
            db=db, current_time=in_window_now, tenant_id=tenant_id
        )
        assert rem_res["reminders_queued"] == 1
        assert booking_id in rem_res["queued_booking_ids"]  # type: ignore[operator]
        rem_row = (
            db.query(OutboundDispatch)
            .filter_by(tenant_id=tenant_id, purpose="appointment_reminder")
            .first()
        )
        assert rem_row is not None
        assert rem_row.status == "queued"
