"""Tests for Superadmin-Only Veda Voice Pitch endpoints, client isolation, and metadata forwarding."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from api.app.core.security import create_access_token, hash_password
from api.app.db.session import SessionLocal
from api.app.main import app
from api.app.models.call import Call
from api.app.models.outbound import CampaignContact, ConsentRecord, VoiceCampaign
from api.app.models.tenant import PhoneNumber, Tenant
from api.app.models.user import User
from api.app.services.campaign_runner import run_campaign_step

client = TestClient(app)


def _create_admin_and_client_tokens() -> tuple[str, str, str]:
    suffix = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        tenant = Tenant(
            name=f"Client Biz {suffix}",
            timezone="America/New_York",
            hours="9am-5pm",
            status="active",
        )
        db.add(tenant)
        db.flush()

        db.add(
            PhoneNumber(
                tenant_id=tenant.id,
                e164=f"+1555100{suffix[:4]}",
                provider="livekit",
                status="active",
            )
        )

        admin_user = User(
            email=f"pitch-admin-{suffix}@vedavoice.io",
            hashed_password=hash_password("AdminPass123!"),
            full_name="Platform Superadmin",
            role="platform_admin",
            is_active=True,
        )
        client_user = User(
            email=f"pitch-client-{suffix}@client.com",
            hashed_password=hash_password("ClientPass123!"),
            full_name="Client Owner",
            role="tenant_user",
            tenant_id=tenant.id,
            is_active=True,
        )
        db.add(admin_user)
        db.add(client_user)
        db.commit()

        admin_tok = create_access_token({"sub": admin_user.id, "role": "platform_admin"})
        client_tok = create_access_token(
            {"sub": client_user.id, "role": "tenant_user", "tenant_id": tenant.id}
        )
        return admin_tok, client_tok, tenant.id


def test_client_cannot_access_admin_pitch_or_create_product_pitch_campaign() -> None:
    _, client_tok, _ = _create_admin_and_client_tokens()
    headers = {"Authorization": f"Bearer {client_tok}"}

    res_setup = client.get("/api/v1/admin/pitch/setup", headers=headers)
    assert res_setup.status_code == 403

    res_list = client.get("/api/v1/admin/pitch/campaigns", headers=headers)
    assert res_list.status_code == 403

    res_portal = client.post(
        "/api/v1/portal/campaigns",
        headers=headers,
        json={
            "name": "Unauthorized Pitch",
            "purpose": "product_pitch",
            "contacts": [],
        },
    )
    assert res_portal.status_code == 403


def test_superadmin_pitch_setup_campaign_live_listen_and_whisper() -> None:
    admin_tok, _, _ = _create_admin_and_client_tokens()
    headers = {"Authorization": f"Bearer {admin_tok}"}

    # 1. Register internal outbound number
    num = f"+15559{uuid.uuid4().int % 1000000:06d}"
    res_num = client.post(
        "/api/v1/admin/pitch/setup/number",
        headers=headers,
        json={"e164": num, "friendly_name": "Veda Main"},
    )
    assert res_num.status_code == 201
    assert res_num.json()["e164"] == num

    # 2. Create pitch campaign with business context
    prospect_phone = f"+15558{uuid.uuid4().int % 1000000:06d}"
    res_camp = client.post(
        "/api/v1/admin/pitch/campaigns",
        headers=headers,
        json={
            "name": "Dental Clinics Q4",
            "caller_id_e164": num,
            "contacts": [
                {
                    "phone_number": prospect_phone,
                    "recipient_name": "Dr. Lee",
                    "business_name": "Bright Smile Dental",
                    "industry": "dental clinic",
                    "pain_points": "missed lunch calls",
                    "business_tone": "warm and concise",
                    "website_notes": "2 locations",
                    "consented": True,
                }
            ],
        },
    )
    assert res_camp.status_code == 201
    body = res_camp.json()
    assert body["purpose"] == "product_pitch"
    assert body["total_contacts"] == 1

    # 3. Simulate an active pitch call & test supervision-token + whisper
    with SessionLocal() as db:
        call_id = f"pitch-call-{uuid.uuid4().hex[:8]}"
        db.add(
            Call(
                tenant_id="veda-voice-internal-pitch",
                call_id=call_id,
                caller_number=prospect_phone,
                dialed_number=num,
                direction="outbound",
                started_at=datetime.now(UTC),
                outcome="in_progress",
            )
        )
        db.commit()

    res_active = client.get("/api/v1/admin/pitch/calls/active", headers=headers)
    assert res_active.status_code == 200
    assert any(c["call_id"] == call_id for c in res_active.json()["active"])

    res_tok = client.post(f"/api/v1/admin/pitch/calls/{call_id}/supervision-token", headers=headers)
    assert res_tok.status_code == 200
    assert res_tok.json()["room_name"] == call_id
    assert res_tok.json()["token"]

    res_whisper = client.post(
        f"/api/v1/admin/pitch/calls/{call_id}/whisper",
        headers=headers,
        json={"instruction": "Ask about after-hours emergency calls"},
    )
    assert res_whisper.status_code == 200
    assert res_whisper.json()["instruction"] == "Ask about after-hours emergency calls"

    res_end = client.post(f"/api/v1/admin/pitch/calls/{call_id}/end", headers=headers)
    assert res_end.status_code == 200

    # Verify contacts drill-down, opt-out, and delete cleanup
    camp_id = body["id"]
    res_contacts = client.get(f"/api/v1/admin/pitch/campaigns/{camp_id}/contacts", headers=headers)
    assert res_contacts.status_code == 200
    assert len(res_contacts.json()) == 1
    contact_id = res_contacts.json()[0]["id"]

    res_opt = client.post(f"/api/v1/admin/pitch/contacts/{contact_id}/opt-out", headers=headers)
    assert res_opt.status_code == 200
    assert res_opt.json()["status"] == "opted_out"

    res_del_call = client.delete(f"/api/v1/admin/pitch/calls/{call_id}", headers=headers)
    assert res_del_call.status_code == 200
    res_del_camp = client.delete(f"/api/v1/admin/pitch/campaigns/{camp_id}", headers=headers)
    assert res_del_camp.status_code == 200


def test_campaign_runner_forwards_business_metadata_for_product_pitch() -> None:
    suffix = uuid.uuid4().hex[:6]
    from_phone = f"+15557{uuid.uuid4().int % 1000000:06d}"
    to_phone = f"+15556{uuid.uuid4().int % 1000000:06d}"

    with SessionLocal() as db:
        tenant = Tenant(
            id=f"pitch-runner-{suffix}",
            name="Veda Pitch Runner Test",
            timezone="America/New_York",
            hours="24/7",
            status="active",
            max_concurrent_outbound=5,
        )
        db.add(tenant)
        db.flush()
        db.add(
            PhoneNumber(
                tenant_id=tenant.id,
                e164=from_phone,
                provider="livekit",
                status="active",
            )
        )
        db.add(
            ConsentRecord(
                tenant_id=tenant.id,
                phone_number=to_phone,
                ai_voice_disclosed=True,
                method="web_form",
                seller_name="Veda Voice",
                source="demo_form",
                consent_confirmed=True,
                consent_text="Opted in",
            )
        )
        campaign = VoiceCampaign(
            tenant_id=tenant.id,
            name="Pitch Runner",
            purpose="product_pitch",
            caller_id_e164=from_phone,
            schedule_window_start="00:00",
            schedule_window_end="23:59",
            status="running",
            total_contacts=1,
        )
        db.add(campaign)
        db.flush()
        db.add(
            CampaignContact(
                campaign_id=campaign.id,
                tenant_id=tenant.id,
                phone_number=to_phone,
                recipient_name="Sam",
                status="pending",
                metadata_json={
                    "business_name": "Peak Plumbing",
                    "industry": "plumbing",
                    "pain_points": "after-hours dispatch",
                },
            )
        )
        db.commit()

        mock_trigger = AsyncMock(return_value="sip-pitch-1")
        with patch("agent.outbound.dialer.trigger_instant_outbound_call", mock_trigger):
            res = run_campaign_step(
                campaign.id,
                db,
                current_time=datetime(2026, 12, 6, 15, 0, tzinfo=UTC),
            )

        assert res["dispatched"] == 1
        assert mock_trigger.called
        call_kwargs = mock_trigger.call_args.kwargs
        meta = call_kwargs["lead_metadata"]
        assert meta["purpose"] == "product_pitch"
        assert meta["business_name"] == "Peak Plumbing"
        assert meta["industry"] == "plumbing"
        assert meta["pain_points"] == "after-hours dispatch"


def test_pitch_us_timezone_and_1_to_2_day_retry_and_stats() -> None:
    from api.app.routers.admin import _next_us_prime_window, _resolve_us_timezone
    from api.app.services.campaign_runner import handle_campaign_contact_outcome

    assert _resolve_us_timezone("120 Main St, Bedford, TX") == "America/Chicago"
    assert _resolve_us_timezone("Seattle, WA") == "America/Los_Angeles"

    admin_tok, _, _ = _create_admin_and_client_tokens()
    headers = {"Authorization": f"Bearer {admin_tok}"}
    res_stats = client.get("/api/v1/admin/pitch/stats", headers=headers)
    assert res_stats.status_code == 200
    assert res_stats.json()["december_target"] == 20

    res_setup = client.get("/api/v1/admin/pitch/setup", headers=headers)
    assert res_setup.status_code == 200
    assert "calendar_connected" in res_setup.json()

    # Verify 1-2 day US prime-window retry on disconnect
    with SessionLocal() as db:
        tenant_id = "veda-voice-internal-pitch"
        camp = VoiceCampaign(
            tenant_id=tenant_id,
            name="Retry Window Test",
            purpose="product_pitch",
            caller_id_e164="+15550109999",
            status="running",
            max_attempts_per_contact=3,
            total_contacts=1,
        )
        db.add(camp)
        db.flush()
        c = CampaignContact(
            campaign_id=camp.id,
            tenant_id=tenant_id,
            phone_number="+15550109900",
            recipient_name="Owner",
            status="calling",
            attempts_count=1,
            metadata_json={"us_timezone": "America/Chicago"},
        )
        db.add(c)
        db.commit()

        now = datetime(2026, 12, 7, 16, 0, tzinfo=UTC)
        handle_campaign_contact_outcome(db, c.id, "disconnected_early", current_time=now)
        db.refresh(c)
        assert c.status == "failed"
        assert c.next_attempt_at is not None
        next_at = (
            c.next_attempt_at.replace(tzinfo=UTC)
            if c.next_attempt_at.tzinfo is None
            else c.next_attempt_at
        )
        assert next_at >= _next_us_prime_window("America/Chicago", now=now, days_offset=1)


def test_pitch_calendar_events_manual_booking_conflict_and_smtp() -> None:
    from unittest.mock import MagicMock

    from api.app.models.booking import Booking
    from api.app.services.notifier import SmtpEmailDispatcher

    admin_tok, _, _ = _create_admin_and_client_tokens()
    headers = {"Authorization": f"Bearer {admin_tok}"}

    res_events = client.get("/api/v1/admin/pitch/calendar/events", headers=headers)
    assert res_events.status_code == 200
    assert "google_events" in res_events.json()
    assert "local_bookings" in res_events.json()

    # Manual booking & anti-double-booking check (mock external Google Calendar API calls)
    slot_iso = "2026-12-20T15:00:00Z"
    with (
        patch("api.app.services.calendar.google.GoogleCalendarProvider.free_busy", return_value=[]),
        patch(
            "api.app.services.calendar.google.GoogleCalendarProvider.create_event",
            side_effect=lambda cal_id, ev: ev,
        ),
    ):
        res_book = client.post(
            "/api/v1/admin/pitch/calendar/bookings/manual",
            headers=headers,
            json={
                "customer_name": "Dr. Patel",
                "business_name": "Floss & Gloss Dental",
                "customer_email": "patel@flossandglossdental.com",
                "start_at_iso": slot_iso,
                "duration_minutes": 30,
            },
        )
    assert res_book.status_code == 201
    booking_id = res_book.json()["id"]

    # Overlapping slot must return 409 Conflict
    res_conflict = client.post(
        "/api/v1/admin/pitch/calendar/bookings/manual",
        headers=headers,
        json={
            "customer_name": "Another Lead",
            "customer_email": "other@example.com",
            "start_at_iso": "2026-12-20T15:15:00Z",
            "duration_minutes": 30,
        },
    )
    assert res_conflict.status_code == 409

    # Cleanup booking
    with SessionLocal() as db:
        b = db.get(Booking, booking_id)
        if b:
            db.delete(b)
            db.commit()

    # Verify SmtpEmailDispatcher uses smtplib.SMTP when configured
    mock_server = MagicMock()
    with patch("smtplib.SMTP") as mock_smtp_cls:
        mock_smtp_cls.return_value.__enter__.return_value = mock_server
        dispatcher = SmtpEmailDispatcher(
            host="smtp.gmail.com",
            port=587,
            username="alerts@vedavoice.io",
            password="app-password",
            from_email="alerts@vedavoice.io",
        )
        ok = dispatcher.send(
            to_email="patel@flossandglossdental.com",
            subject="Demo Confirmed",
            text="Confirmed",
            html="<p>Confirmed</p>",
        )
        assert ok is True
        assert mock_server.send_message.called


def test_pitch_run_due_call_outcome_and_free_slots() -> None:
    from api.app.routers.admin import _get_or_create_pitch_tenant

    admin_tok, _, _ = _create_admin_and_client_tokens()
    headers = {"Authorization": f"Bearer {admin_tok}"}

    db = SessionLocal()
    pitch_tenant = _get_or_create_pitch_tenant(db)
    call_id = str(uuid.uuid4())
    try:
        call = Call(
            id=call_id,
            tenant_id=pitch_tenant.id,
            call_id=call_id,
            caller_number="+15550001234",
            dialed_number="+15559014851",
            direction="outbound",
            outcome="no_answer",
        )
        db.add(call)
        db.commit()

        # 1. Outcome update
        outcome_res = client.patch(
            f"/api/v1/admin/pitch/calls/{call_id}/outcome",
            headers=headers,
            json={"outcome": "demo_booked"},
        )
        assert outcome_res.status_code == 200, outcome_res.text
        assert outcome_res.json()["outcome"] == "demo_booked"

        # 2. Run-due campaigns trigger
        run_res = client.post(
            "/api/v1/admin/pitch/campaigns/run-due",
            headers=headers,
        )
        assert run_res.status_code == 200, run_res.text
        run_body = run_res.json()
        assert "campaigns_checked" in run_body
        assert "dispatched" in run_body
        assert "skipped" in run_body

        # 3. Free slots picker (with GoogleCalendarProvider.free_busy mocked)
        from datetime import timedelta
        from unittest.mock import MagicMock

        target_date = (datetime.now(UTC) + timedelta(days=1)).date().isoformat()
        with patch(
            "api.app.services.calendar.availability._get_tenant_calendar_provider",
            return_value=(MagicMock(free_busy=MagicMock(return_value=[])), "primary"),
        ):
            slots_res = client.get(
                f"/api/v1/admin/pitch/calendar/slots?date_str={target_date}",
                headers=headers,
            )
            assert slots_res.status_code == 200, slots_res.text
            slots_body = slots_res.json()
            assert slots_body["date"] == target_date
            assert isinstance(slots_body["slots"], list)
            assert len(slots_body["slots"]) > 0
            assert "start_iso" in slots_body["slots"][0]
    finally:
        db.query(Call).filter(Call.id == call_id).delete()
        db.commit()
        db.close()
