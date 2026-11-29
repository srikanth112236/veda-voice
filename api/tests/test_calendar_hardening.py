"""Phase 3 Tests: Calendly Multi-Tenant Isolation & Microsoft Calendar Prod Auth Hardening."""

import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.app.db.session import SessionLocal
from api.app.main import app
from api.app.models.booking import TenantIntegration
from api.app.models.tenant import Tenant
from api.app.services.calendar.microsoft import MicrosoftOutlookProvider

client = TestClient(app)


def test_calendly_webhook_rejects_missing_phone_and_ambiguous_tenant() -> None:
    # 1. Missing phone -> 400 (no fake +15125550199)
    resp_no_phone = client.post(
        "/api/v1/portal/calendar/calendly/webhook",
        json={
            "event": "invitee.created",
            "tenant_id": "some-tenant",
            "payload": {"name": "No Phone", "email": "nophone@example.com", "scheduled_event": {}},
        },
    )
    assert resp_no_phone.status_code == 400
    assert "phone" in resp_no_phone.json()["detail"].lower()

    # 2. Multiple tenants with Calendly connected & no tenant_id -> 400 (no cross-tenant guess)
    t1_id = f"t-cal-1-{uuid.uuid4().hex[:6]}"
    t2_id = f"t-cal-2-{uuid.uuid4().hex[:6]}"
    try:
        with SessionLocal() as db:
            db.add(Tenant(id=t1_id, name="Cal Tenant 1", status="active"))
            db.add(Tenant(id=t2_id, name="Cal Tenant 2", status="active"))
            db.flush()
            db.add(TenantIntegration(tenant_id=t1_id, provider="calendly", status="connected"))
            db.add(TenantIntegration(tenant_id=t2_id, provider="calendly", status="connected"))
            db.commit()

        resp_ambig = client.post(
            "/api/v1/portal/calendar/calendly/webhook",
            json={
                "event": "invitee.created",
                "payload": {
                    "name": "Alice",
                    "text_reminder_number": "+15125550144",
                    "scheduled_event": {},
                },
            },
        )
        assert resp_ambig.status_code == 400
    finally:
        with SessionLocal() as db:
            db.query(TenantIntegration).filter(
                TenantIntegration.tenant_id.in_([t1_id, t2_id])
            ).delete(synchronize_session=False)
            db.commit()


def test_microsoft_calendar_raises_in_prod_when_refresh_fails() -> None:
    provider = MicrosoftOutlookProvider(refresh_token="bad-refresh-tok")
    with (
        patch("api.app.services.calendar.microsoft.settings.ENVIRONMENT", "production"),
        patch(
            "api.app.services.calendar.microsoft.urllib.request.urlopen",
            side_effect=RuntimeError("HTTP 401 invalid_grant"),
        ),
    ):
        with pytest.raises(RuntimeError, match="Microsoft OAuth token refresh failed"):
            provider._ensure_access_token()


def test_voice_reschedule_naive_datetime_uses_tenant_timezone() -> None:
    import uuid
    from datetime import UTC, datetime

    from api.app.core.security import create_access_token
    from api.app.models.booking import Booking
    from api.app.models.tenant import Tenant

    tenant_id = f"tenant-tz-{uuid.uuid4().hex[:6]}"
    booking_id = f"book-tz-{uuid.uuid4().hex[:6]}"
    with SessionLocal() as db:
        db.add(
            Tenant(
                id=tenant_id, name="Chicago Plumbing", timezone="America/Chicago", status="active"
            )
        )
        db.add(
            Booking(
                id=booking_id,
                tenant_id=tenant_id,
                customer_name="Jane Doe",
                customer_phone="+15125550199",
                service_type="drain_cleaning",
                start_at=datetime(2026, 12, 1, 16, 0, tzinfo=UTC),
                end_at=datetime(2026, 12, 1, 17, 0, tzinfo=UTC),
                status="confirmed",
            )
        )
        db.commit()

    token = create_access_token({"sub": "agent", "role": "agent", "tenant_id": tenant_id})
    resp = client.post(
        "/api/v1/internal/calendar/reschedule",
        headers={"Authorization": f"Bearer {token}"},
        json={"booking_id": booking_id, "new_start_iso": "2026-12-02T10:00:00"},
    )
    assert resp.status_code == 200
    # 10:00 AM America/Chicago (CST, UTC-6 in December) == 16:00 UTC
    with SessionLocal() as db:
        updated = db.get(Booking, booking_id)
        assert updated is not None
        assert updated.start_at.replace(tzinfo=UTC) == datetime(2026, 12, 2, 16, 0, tzinfo=UTC)
        assert updated.end_at.replace(tzinfo=UTC) == datetime(2026, 12, 2, 17, 0, tzinfo=UTC)


def test_calendar_provider_routing_microsoft_and_ignores_calendly() -> None:
    import uuid
    from datetime import UTC, datetime, timedelta

    from api.app.core.security import encrypt_token
    from api.app.models.tenant import Tenant
    from api.app.services.calendar.availability import _get_tenant_calendar_provider
    from api.app.services.calendar.google import GoogleCalendarProvider

    tenant_id = f"tenant-ms-{uuid.uuid4().hex[:6]}"
    naive_future = (datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None)
    enc_ms = encrypt_token({"refresh_token": "real_ms_ref", "access_token": "ms_acc_ok"})

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="MS Plumbing", status="active"))
        # Calendly connected too — must not shadow Microsoft/Google provider
        db.add(
            TenantIntegration(
                tenant_id=tenant_id,
                provider="calendly",
                status="connected",
                calendar_id="https://calendly.com/ms-plumbing",
            )
        )
        db.add(
            TenantIntegration(
                tenant_id=tenant_id,
                provider="microsoft",
                status="connected",
                calendar_id="tech@msplumbing.com",
                encrypted_tokens=enc_ms,
                token_expires_at=naive_future,
            )
        )
        db.commit()

        prov, cal_id = _get_tenant_calendar_provider(tenant_id, db)
        assert isinstance(prov, MicrosoftOutlookProvider)
        assert cal_id == "tech@msplumbing.com"
        # Naive token_expiry must not raise TypeError
        assert prov._ensure_access_token() == "ms_acc_ok"

        g_prov = GoogleCalendarProvider(
            refresh_token="real_g_ref", access_token="g_acc_ok", token_expiry=naive_future
        )
        assert g_prov._ensure_access_token() == "g_acc_ok"

        # Verify provider="google_calendar" (the DB value) resolves to GoogleCalendarProvider
        t_gc_id = f"tenant-gc-{uuid.uuid4().hex[:6]}"
        enc_gc = encrypt_token({"refresh_token": "real_gc_ref", "access_token": "gc_acc_ok"})
        db.add(Tenant(id=t_gc_id, name="GC Plumbing", status="active"))
        db.add(
            TenantIntegration(
                tenant_id=t_gc_id,
                provider="google_calendar",
                status="connected",
                calendar_id="primary",
                encrypted_tokens=enc_gc,
                token_expires_at=naive_future,
            )
        )
        db.commit()
        gc_prov, gc_cal = _get_tenant_calendar_provider(t_gc_id, db)
        assert isinstance(gc_prov, GoogleCalendarProvider)
        assert gc_cal == "primary"


def test_realtime_external_freebusy_blocks_confirm_and_reschedule() -> None:
    import uuid
    from datetime import UTC, datetime, timedelta

    from api.app.core.security import create_access_token
    from api.app.models.booking import Booking
    from api.app.models.tenant import Tenant
    from api.app.services.calendar.base import Interval
    from api.app.services.calendar.booking import SlotUnavailableError, confirm_booking

    tenant_id = f"tenant-extfb-{uuid.uuid4().hex[:6]}"
    slot_start = datetime(2026, 12, 5, 15, 0, tzinfo=UTC)
    busy_start = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)

    class FakeBusyProvider:
        def free_busy(self, calendar_id: str, start: datetime, end: datetime) -> list[Interval]:
            return [Interval(start=busy_start, end=busy_start + timedelta(minutes=60))]

        def create_event(self, calendar_id: str, event: object) -> object:
            return event

        def update_event(
            self, calendar_id: str, event_id: str, changes: dict[str, object]
        ) -> object:
            return changes

        def delete_event(self, calendar_id: str, event_id: str) -> None:
            pass

    fake_prov = FakeBusyProvider()

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="ExtFB Plumbing", timezone="UTC", status="active"))
        db.commit()

        # confirm_booking at 17:00 UTC must fail against external busy block
        with pytest.raises(SlotUnavailableError, match="external calendar event"):
            confirm_booking(
                tenant_id=tenant_id,
                slot_start=busy_start,
                duration_minutes=60,
                customer_name="Alice",
                customer_phone="+15125550101",
                custom_provider=fake_prov,  # type: ignore[arg-type]
                db=db,
            )

        # Create booking at 15:00 UTC, then try rescheduling into 17:00 UTC external busy block
        b = Booking(
            id=f"book-ext-{uuid.uuid4().hex[:6]}",
            tenant_id=tenant_id,
            customer_name="Bob",
            customer_phone="+15125550102",
            service_type="drain_cleaning",
            start_at=slot_start,
            end_at=slot_start + timedelta(minutes=60),
            status="confirmed",
        )
        db.add(b)
        db.commit()
        booking_id = b.id

    token = create_access_token({"sub": "agent", "role": "agent", "tenant_id": tenant_id})
    with patch(
        "api.app.services.calendar.availability._get_tenant_calendar_provider",
        return_value=(fake_prov, "primary"),
    ):
        resp = client.post(
            "/api/v1/internal/calendar/reschedule",
            headers={"Authorization": f"Bearer {token}"},
            json={"booking_id": booking_id, "new_start_iso": busy_start.isoformat()},
        )
        assert resp.status_code == 409
        assert "external calendar event" in resp.json()["detail"]
