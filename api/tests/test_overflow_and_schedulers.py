"""Tests for max_concurrent_calls=10, overflow intake/promote, and strict schedulers."""

import uuid

import pytest
from fastapi.testclient import TestClient

from api.app.core.config import settings
from api.app.db.session import SessionLocal
from api.app.main import app
from api.app.models.call import Call
from api.app.models.tenant import AgentProfile, PhoneNumber, Tenant

client = TestClient(app)


def test_tenant_default_max_concurrent_calls_is_10() -> None:
    tenant_id = f"tenant-def10-{uuid.uuid4().hex[:6]}"
    with SessionLocal() as db:
        t = Tenant(id=tenant_id, name="Default Ten Plumbing", status="active")
        db.add(t)
        db.commit()
        db.refresh(t)
        assert t.max_concurrent_calls == 10


def test_overflow_intake_and_promote_flow() -> None:
    suffix = uuid.uuid4().hex[:6]
    dialed = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    with SessionLocal() as db:
        tenant = Tenant(
            name=f"Overflow Plumbing {suffix}",
            status="active",
            max_concurrent_calls=10,
        )
        db.add(tenant)
        db.flush()
        db.add(PhoneNumber(tenant_id=tenant.id, e164=dialed, status="active", provider="twilio"))
        db.add(AgentProfile(tenant_id=tenant.id, agent_name="receptionist", greeting="Hi!"))
        db.commit()
        tenant_id = tenant.id

    # Fill 10 active inbound calls and clean them up in finally so global concurrency is never leaked
    call_ids: list[str] = []
    ov_cid = f"in-ov-{suffix}"
    try:
        for i in range(10):
            cid = f"in-full-{suffix}-{i}"
            call_ids.append(cid)
            resp = client.post(
                "/api/v1/internal/calls/start",
                headers={"X-Internal-Secret": settings.INTERNAL_SIGNING_KEY},
                json={
                    "dialed_number": dialed,
                    "caller_number": f"+151255500{i:02d}",
                    "call_id": cid,
                    "direction": "inbound",
                    "allow_overflow": True,
                },
            )
            assert resp.status_code == 200
            assert resp.json()["allow"] is True
            assert resp.json()["reason"] == "approved"

        # 11th call enters overflow_intake mode
        ov_resp = client.post(
            "/api/v1/internal/calls/start",
            headers={"X-Internal-Secret": settings.INTERNAL_SIGNING_KEY},
            json={
                "dialed_number": dialed,
                "caller_number": "+15125550099",
                "call_id": ov_cid,
                "direction": "inbound",
                "allow_overflow": True,
            },
        )
        assert ov_resp.status_code == 200
        ov_data = ov_resp.json()
        assert ov_data["allow"] is True
        assert ov_data["reason"] == "overflow_intake"
        assert ov_data["overload_action"] == "intake_and_wait"
        ov_token = ov_data["call_token"]

        # Promote while still at 10/10 -> False
        prom1 = client.post(
            f"/api/v1/internal/calls/{ov_cid}/promote",
            headers={"Authorization": f"Bearer {ov_token}"},
        )
        assert prom1.status_code == 200
        assert prom1.json()["promoted"] is False

        # Free 1 primary slot
        with SessionLocal() as db:
            first_call = db.query(Call).filter_by(tenant_id=tenant_id, call_id=call_ids[0]).first()
            assert first_call is not None
            first_call.outcome = "completed"
            db.commit()

        # Promote now -> True and DB outcome becomes in_progress
        prom2 = client.post(
            f"/api/v1/internal/calls/{ov_cid}/promote",
            headers={"Authorization": f"Bearer {ov_token}"},
        )
        assert prom2.status_code == 200
        assert prom2.json()["promoted"] is True

        with SessionLocal() as db:
            ov_row = db.query(Call).filter_by(tenant_id=tenant_id, call_id=ov_cid).first()
            assert ov_row is not None
            assert ov_row.outcome == "in_progress"
    finally:
        with SessionLocal() as db:
            for c in db.query(Call).filter_by(tenant_id=tenant_id).all():
                c.outcome = "completed"
            db.commit()


@pytest.mark.asyncio
async def test_missed_call_15min_dedup_and_scheduler_cycle() -> None:
    from datetime import UTC, datetime

    from api.app.main import run_outbound_scheduler_cycle
    from api.app.models.outbound import ConsentRecord
    from api.app.services.outbound import schedule_missed_call_callback

    tenant_id = f"tenant-sched-{uuid.uuid4().hex[:6]}"
    unique_from = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    unique_to = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    in_window_now = datetime(2026, 12, 1, 16, 0, tzinfo=UTC)  # 10:00 AM America/Chicago

    with SessionLocal() as db:
        db.add(
            Tenant(
                id=tenant_id,
                name="Sched Plumbing",
                timezone="America/Chicago",
                status="active",
            )
        )
        db.add(PhoneNumber(tenant_id=tenant_id, e164=unique_from, status="active"))
        db.add(
            ConsentRecord(
                tenant_id=tenant_id,
                phone_number=unique_to,
                category="C",
                consent_confirmed=True,
            )
        )
        db.commit()

        d1, v1 = schedule_missed_call_callback(
            db=db,
            tenant_id=tenant_id,
            caller_phone=unique_to,
            source_call_id="call-miss-1",
            current_time=in_window_now,
        )
        assert v1.passed is True
        d2, v2 = schedule_missed_call_callback(
            db=db,
            tenant_id=tenant_id,
            caller_phone=unique_to,
            source_call_id="call-miss-2",
            current_time=in_window_now,
        )
        assert v2.reason == "dedup_cooldown_active"
        assert d2.id == d1.id

    res = await run_outbound_scheduler_cycle(current_time=in_window_now, run_reminders=True)
    assert "campaigns_run" in res
    assert "reminders_queued" in res


@pytest.mark.asyncio
async def test_outbound_scheduler_waits_for_campaign_tasks_before_closing_lk_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    from datetime import UTC, datetime
    from typing import Any

    from api.app.main import run_outbound_scheduler_cycle
    from api.app.models.outbound import CampaignContact, ConsentRecord, VoiceCampaign

    tenant_id = f"tenant-lk-{uuid.uuid4().hex[:6]}"
    unique_from = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    unique_to = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    in_window_now = datetime(2026, 12, 1, 16, 0, tzinfo=UTC)  # 10:00 AM America/Chicago

    events: list[str] = []

    class FakeAgentDispatch:
        async def create_dispatch(self, req: Any) -> None:
            await asyncio.sleep(0.01)

    class FakeSIP:
        async def create_sip_participant(self, req: Any) -> Any:
            await asyncio.sleep(0.02)
            assert not fake_lk.closed, "lk_client was closed before campaign dial finished"
            events.append("dialed")

            class _P:
                sip_call_id = "sip-ok"

            return _P()

    class FakeLiveKitClient:
        closed = False
        agent_dispatch = FakeAgentDispatch()
        sip = FakeSIP()

        async def aclose(self) -> None:
            self.closed = True
            events.append("closed")

    fake_lk = FakeLiveKitClient()
    monkeypatch.setattr("api.app.services.outbound.build_livekit_api_client", lambda: fake_lk)

    with SessionLocal() as db:
        db.add(
            Tenant(
                id=tenant_id,
                name="LK Lifecycle Plumbing",
                timezone="America/Chicago",
                status="active",
            )
        )
        db.add(PhoneNumber(tenant_id=tenant_id, e164=unique_from, status="active"))
        db.add(
            ConsentRecord(
                tenant_id=tenant_id,
                phone_number=unique_to,
                category="C",
                consent_confirmed=True,
            )
        )
        camp = VoiceCampaign(
            tenant_id=tenant_id,
            name="Lifecycle Test Campaign",
            purpose="speed_to_lead",
            caller_id_e164=unique_from,
            status="running",
            schedule_window_start="09:00",
            schedule_window_end="18:00",
            total_contacts=1,
        )
        db.add(camp)
        db.flush()
        db.add(
            CampaignContact(
                campaign_id=camp.id,
                tenant_id=tenant_id,
                recipient_name="Test Lead",
                phone_number=unique_to,
                status="pending",
            )
        )
        db.commit()
        camp_id = camp.id

    try:
        res = await run_outbound_scheduler_cycle(current_time=in_window_now, run_reminders=False)
        assert res["campaigns_run"] >= 1
        assert fake_lk.closed is True
        assert "dialed" in events
        assert events[-1] == "closed"
    finally:
        with SessionLocal() as db:
            camp_row = db.query(VoiceCampaign).filter_by(id=camp_id).first()
            if camp_row:
                camp_row.status = "paused"
            db.commit()


def test_overflow_cap_rejects_sixth_overflow_call() -> None:
    suffix = uuid.uuid4().hex[:6]
    dialed = f"+1512{int(uuid.uuid4().hex[:7], 16) % 10000000:07d}"
    with SessionLocal() as db:
        tenant = Tenant(
            name=f"Cap6 Plumbing {suffix}",
            status="active",
            max_concurrent_calls=2,
        )
        db.add(tenant)
        db.flush()
        db.add(PhoneNumber(tenant_id=tenant.id, e164=dialed, status="active", provider="twilio"))
        db.add(AgentProfile(tenant_id=tenant.id, agent_name="receptionist", greeting="Hi!"))
        db.commit()
        tenant_id = tenant.id

    try:
        # 2 primary calls
        for i in range(2):
            r = client.post(
                "/api/v1/internal/calls/start",
                headers={"X-Internal-Secret": settings.INTERNAL_SIGNING_KEY},
                json={
                    "dialed_number": dialed,
                    "caller_number": f"+151255510{i:02d}",
                    "call_id": f"in-p-{suffix}-{i}",
                    "direction": "inbound",
                    "allow_overflow": True,
                },
            )
            assert r.status_code == 200
            assert r.json()["reason"] == "approved"

        # 5 overflow calls allowed
        for i in range(5):
            r = client.post(
                "/api/v1/internal/calls/start",
                headers={"X-Internal-Secret": settings.INTERNAL_SIGNING_KEY},
                json={
                    "dialed_number": dialed,
                    "caller_number": f"+151255520{i:02d}",
                    "call_id": f"in-o-{suffix}-{i}",
                    "direction": "inbound",
                    "allow_overflow": True,
                },
            )
            assert r.status_code == 200
            assert r.json()["reason"] == "overflow_intake"

        # 6th overflow call must be rejected
        r6 = client.post(
            "/api/v1/internal/calls/start",
            headers={"X-Internal-Secret": settings.INTERNAL_SIGNING_KEY},
            json={
                "dialed_number": dialed,
                "caller_number": "+15125552099",
                "call_id": f"in-o-{suffix}-5",
                "direction": "inbound",
                "allow_overflow": True,
            },
        )
        assert r6.status_code == 200
        assert r6.json()["allow"] is False
        assert r6.json()["reason"] == "tenant_concurrency_exceeded"
    finally:
        with SessionLocal() as db:
            for c in db.query(Call).filter_by(tenant_id=tenant_id).all():
                c.outcome = "completed"
            db.commit()


def test_start_call_with_explicit_tenant_id_uses_own_greeting() -> None:
    suffix = uuid.uuid4().hex[:6]
    with SessionLocal() as db:
        tenant = Tenant(
            name=f"Elite Solar {suffix}",
            status="active",
        )
        db.add(tenant)
        db.flush()
        db.add(
            AgentProfile(
                tenant_id=tenant.id,
                agent_name="receptionist",
                greeting=f"Thanks for calling Elite Solar {suffix}. How can we power your home today?",
            )
        )
        db.commit()
        tenant_id = tenant.id

    cid = f"in-portal-{suffix}"
    try:
        resp = client.post(
            "/api/v1/internal/calls/start",
            headers={"X-Internal-Secret": settings.INTERNAL_SIGNING_KEY},
            json={
                "dialed_number": "+18005550199",
                "caller_number": "WebRTC Browser Caller",
                "call_id": cid,
                "direction": "inbound",
                "tenant_id": tenant_id,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["allow"] is True
        assert data["tenant_id"] == tenant_id
        assert data["config"]["business_name"] == f"Elite Solar {suffix}"
        assert f"Elite Solar {suffix}" in data["config"]["greeting"]
    finally:
        with SessionLocal() as db:
            for c in db.query(Call).filter_by(tenant_id=tenant_id).all():
                c.outcome = "completed"
            db.commit()
