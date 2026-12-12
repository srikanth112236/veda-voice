"""Tests for public demo session lifecycle, settings and internal agent endpoints."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from api.app.core.config import settings
from api.app.db.session import SessionLocal
from api.app.main import app
from api.app.models.demo import DemoSession
from api.app.routers.public_demo import build_demo_dispatch_metadata
from api.app.services.demo_sessions import hash_ip
from api.app.services.website_analyzer import AnalysisResult

client = TestClient(app)


@pytest.fixture(autouse=True)
def _demo_test_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ACCESS_MODE", "open")
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SECONDS", 900)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_CONCURRENT", 5)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_HOUR", 100)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_DAY", 1000)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_DAILY_MINUTES_BUDGET", 10_000)
    monkeypatch.setattr(
        "api.app.routers.public_demo.analyze_website",
        AsyncMock(
            return_value=AnalysisResult(
                analysis_id="analysis-1",
                url="https://acme.example/",
                profile={
                    "business_name": "Acme Plumbing",
                    "industry": "plumbing",
                    "services": [{"name": "Drain cleaning"}],
                    "missing_fields": ["hours"],
                },
                source_pages=["https://acme.example/"],
            )
        ),
    )
    monkeypatch.setattr(
        "api.app.routers.public_demo._start_livekit_demo",
        AsyncMock(return_value=("wss://test.livekit.invalid", "test-token")),
    )
    _delete_demo_sessions()
    yield
    _delete_demo_sessions()


def _delete_demo_sessions() -> None:
    with SessionLocal() as db:
        db.execute(delete(DemoSession))
        db.commit()


def _start_session(
    *,
    ip: str = "203.0.113.10",
    settings_payload: dict[str, object] | None = None,
    email: str | None = None,
    consent: bool = False,
) -> object:
    return client.post(
        "/api/v1/public/demo/sessions",
        json={
            "url": "https://acme.example/",
            "settings": settings_payload or {},
            "email": email,
            "consent": consent,
        },
        headers={"X-Forwarded-For": ip},
    )


def _get_session(public_token: str) -> DemoSession:
    with SessionLocal() as db:
        session = db.scalar(select(DemoSession).where(DemoSession.public_token == public_token))
        assert session is not None
        return session


def test_config_endpoint_exposes_browser_safe_flags() -> None:
    response = client.get("/api/v1/public/demo/config")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is True
    assert body["access_mode"] == "open"
    assert body["max_seconds"] == 900
    assert "secret" not in response.text.lower()


def test_create_session_returns_token_and_hashes_ip() -> None:
    response = _start_session()
    assert response.status_code == 201
    body = response.json()
    assert body["public_token"]
    assert body["room_name"].startswith("demo-")
    assert body["livekit_token"] == "test-token"

    session = _get_session(body["public_token"])
    assert session.status == "live"
    assert session.ip_hash == hash_ip("203.0.113.10")
    assert session.ip_hash != "203.0.113.10"
    assert session.ends_at is not None and session.started_at is not None
    assert 890 <= (session.ends_at - session.started_at).total_seconds() <= 910


def test_dispatch_metadata_carries_demo_profile() -> None:
    response = _start_session(settings_payload={"pricing_mode": "range"})
    session = _get_session(response.json()["public_token"])

    metadata = build_demo_dispatch_metadata(session, 900)

    assert metadata["purpose"] == "public_demo"
    assert metadata["demo_session_id"] == session.id
    assert metadata["max_seconds"] == 900
    assert metadata["business_name"] == "Acme Plumbing"
    assert metadata["settings"]["pricing_mode"] == "range"
    assert metadata["profile"]["industry"] == "plumbing"


def test_settings_are_whitelisted() -> None:
    response = _start_session(
        settings_payload={
            "pricing_mode": "range",
            "sensitive_info": "balanced",
            "answer_style": "brief",
            "anti_irritation": False,
            "attacker_key": "drop me",
        }
    )
    assert response.status_code == 201
    session = _get_session(response.json()["public_token"])
    assert session.settings_json == {
        "pricing_mode": "range",
        "sensitive_info": "balanced",
        "answer_style": "brief",
        "anti_irritation": False,
    }


def test_invalid_settings_fall_back_to_defaults() -> None:
    response = _start_session(
        settings_payload={"pricing_mode": "evil", "sensitive_info": "leak", "answer_style": "x"}
    )
    assert response.status_code == 201
    session = _get_session(response.json()["public_token"])
    assert session.settings_json["pricing_mode"] == "no_quote"
    assert session.settings_json["sensitive_info"] == "strict"
    assert session.settings_json["answer_style"] == "natural"
    assert session.settings_json["anti_irritation"] is True


def test_disabled_demo_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", False)
    response = _start_session()
    assert response.status_code == 503


def test_email_mode_requires_valid_email_and_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ACCESS_MODE", "email")

    missing_email = _start_session(consent=True)
    assert missing_email.status_code == 400

    bad_email = _start_session(email="not-an-email", consent=True)
    assert bad_email.status_code == 400

    no_consent = _start_session(email="owner@acme.example", consent=False)
    assert no_consent.status_code == 400

    ok = _start_session(email="Owner@Acme.example", consent=True)
    assert ok.status_code == 201
    session = _get_session(ok.json()["public_token"])
    assert session.email == "owner@acme.example"


def test_status_endpoint_auto_expires_after_ends_at() -> None:
    response = _start_session()
    token = response.json()["public_token"]

    live = client.get(f"/api/v1/public/demo/sessions/{token}")
    assert live.status_code == 200
    assert live.json()["status"] == "live"
    assert 880 <= live.json()["remaining_seconds"] <= 900

    with SessionLocal() as db:
        session = db.scalar(select(DemoSession).where(DemoSession.public_token == token))
        assert session is not None
        session.ends_at = datetime.now(UTC) - timedelta(seconds=5)
        db.commit()

    expired = client.get(f"/api/v1/public/demo/sessions/{token}")
    assert expired.status_code == 200
    assert expired.json()["status"] == "ended"
    assert expired.json()["end_reason"] == "time_limit"
    assert expired.json()["remaining_seconds"] == 0


def test_end_session_is_idempotent() -> None:
    response = _start_session()
    token = response.json()["public_token"]

    first = client.post(f"/api/v1/public/demo/sessions/{token}/end")
    assert first.status_code == 200
    assert first.json()["status"] == "ended"
    assert first.json()["end_reason"] == "user_ended"

    second = client.post(f"/api/v1/public/demo/sessions/{token}/end")
    assert second.status_code == 200
    assert second.json()["status"] == "ended"
    assert second.json()["end_reason"] == "user_ended"


def test_unknown_token_returns_404() -> None:
    assert client.get("/api/v1/public/demo/sessions/nope").status_code == 404
    assert client.post("/api/v1/public/demo/sessions/nope/end").status_code == 404


def test_internal_config_requires_secret_and_returns_profile() -> None:
    response = _start_session(settings_payload={"pricing_mode": "listed"})
    token = response.json()["public_token"]
    session_id = _get_session(token).id

    unauthorized = client.get(f"/api/v1/internal/demo/sessions/{session_id}/config")
    assert unauthorized.status_code == 401

    authorized = client.get(
        f"/api/v1/internal/demo/sessions/{session_id}/config",
        headers={"X-Internal-Key": settings.INTERNAL_SIGNING_KEY},
    )
    assert authorized.status_code == 200
    body = authorized.json()
    assert body["session_id"] == session_id
    assert body["business_name"] == "Acme Plumbing"
    assert body["profile"]["industry"] == "plumbing"
    assert body["settings"]["pricing_mode"] == "listed"
    assert body["max_seconds"] == 900
    assert body["remaining_seconds"] > 0


def test_internal_complete_stores_transcript_and_ends_session() -> None:
    response = _start_session()
    session_id = _get_session(response.json()["public_token"]).id
    headers = {"X-Internal-Key": settings.INTERNAL_SIGNING_KEY}

    completed = client.post(
        f"/api/v1/internal/demo/sessions/{session_id}/complete",
        headers=headers,
        json={
            "transcript": [
                {"role": "agent", "text": "Hi, this is Veda."},
                {"role": "caller", "text": "Do you fix leaks?"},
            ],
            "end_reason": "agent_completed",
        },
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "ended"

    session = _get_session(response.json()["public_token"])
    assert session.status == "ended"
    assert session.end_reason == "agent_completed"
    assert len(session.transcript_json) == 2

    after_end = client.get(f"/api/v1/internal/demo/sessions/{session_id}/config", headers=headers)
    assert after_end.status_code == 410


def test_internal_complete_unknown_session_returns_404() -> None:
    response = client.post(
        "/api/v1/internal/demo/sessions/does-not-exist/complete",
        headers={"X-Internal-Key": settings.INTERNAL_SIGNING_KEY},
        json={"transcript": []},
    )
    assert response.status_code == 404
