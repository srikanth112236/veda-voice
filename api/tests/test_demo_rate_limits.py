"""Tests for public demo rate limits, concurrency caps and daily budget."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from api.app.core.config import settings
from api.app.db.session import SessionLocal
from api.app.main import app
from api.app.models.demo import DemoSession
from api.app.services.website_analyzer import AnalysisResult

client = TestClient(app)


@pytest.fixture(autouse=True)
def _demo_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ENABLED", True)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_ACCESS_MODE", "open")
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SECONDS", 900)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_CONCURRENT", 50)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_HOUR", 100)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_DAY", 1000)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_DAILY_MINUTES_BUDGET", 10_000)
    monkeypatch.setattr(
        "api.app.routers.public_demo.analyze_website",
        AsyncMock(
            return_value=AnalysisResult(
                analysis_id="analysis-1",
                url="https://acme.example/",
                profile={"business_name": "Acme Plumbing"},
                source_pages=["https://acme.example/"],
            )
        ),
    )
    monkeypatch.setattr(
        "api.app.routers.public_demo._start_livekit_demo",
        AsyncMock(return_value=("wss://test.livekit.invalid", "test-token")),
    )
    with SessionLocal() as db:
        db.execute(delete(DemoSession))
        db.commit()
    yield
    with SessionLocal() as db:
        db.execute(delete(DemoSession))
        db.commit()


def _start(ip: str) -> object:
    return client.post(
        "/api/v1/public/demo/sessions",
        json={"url": "https://acme.example/"},
        headers={"X-Forwarded-For": ip},
    )


def test_hourly_per_ip_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_HOUR", 1)
    assert _start("198.51.100.1").status_code == 201
    limited = _start("198.51.100.1")
    assert limited.status_code == 429
    assert "Too many demos" in limited.json()["detail"]


def test_daily_per_ip_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_HOUR", 100)
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_DAY", 1)
    assert _start("198.51.100.2").status_code == 201
    limited = _start("198.51.100.2")
    assert limited.status_code == 429
    assert "Daily demo limit" in limited.json()["detail"]


def test_global_concurrency_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_MAX_CONCURRENT", 1)
    assert _start("198.51.100.3").status_code == 201
    busy = _start("198.51.100.4")
    assert busy.status_code == 429
    assert "busy" in busy.json()["detail"].lower()


def test_daily_minutes_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_DAILY_MINUTES_BUDGET", 1)
    now = datetime.now(UTC)
    with SessionLocal() as db:
        db.add(
            DemoSession(
                public_token="budget-used-token",
                website_url="https://old.example/",
                profile_json={},
                settings_json={},
                access_mode="open",
                status="ended",
                started_at=now,
                ends_at=now,
                ended_at=now,
                end_reason="user_ended",
                duration_seconds=60,
            )
        )
        db.commit()

    exhausted = _start("198.51.100.5")
    assert exhausted.status_code == 429
    assert "budget" in exhausted.json()["detail"].lower()
