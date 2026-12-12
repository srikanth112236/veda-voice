"""Tests for demo session expiry and 7-day retention cleanup."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select

from api.app.core.config import settings
from api.app.db.session import SessionLocal
from api.app.models.demo import DemoSession
from api.app.services.demo_cleanup import run_demo_cleanup_once
from api.app.services.demo_sessions import (
    expire_stale_demo_sessions,
    purge_demo_sessions,
)


@pytest.fixture(autouse=True)
def _clean_demo_sessions():
    with SessionLocal() as db:
        db.execute(delete(DemoSession))
        db.commit()
    yield
    with SessionLocal() as db:
        db.execute(delete(DemoSession))
        db.commit()


def _add_session(
    token: str,
    *,
    created_at: datetime | None = None,
    status: str = "ended",
    ends_at: datetime | None = None,
) -> None:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        db.add(
            DemoSession(
                public_token=token,
                website_url="https://acme.example/",
                profile_json={},
                settings_json={},
                access_mode="open",
                status=status,
                started_at=now - timedelta(minutes=10),
                ends_at=ends_at or now,
                ended_at=now if status == "ended" else None,
                end_reason="user_ended" if status == "ended" else "",
                duration_seconds=120 if status == "ended" else 0,
                created_at=created_at or now,
                transcript_json=[{"role": "agent", "text": "hello"}],
            )
        )
        db.commit()


def _tokens() -> set[str]:
    with SessionLocal() as db:
        return set(db.scalars(select(DemoSession.public_token)).all())


def test_purge_deletes_only_sessions_past_retention() -> None:
    old = datetime.now(UTC) - timedelta(days=8)
    _add_session("old-demo", created_at=old)
    _add_session("recent-demo")

    with SessionLocal() as db:
        deleted = purge_demo_sessions(db, retention_days=7)

    assert deleted == 1
    assert _tokens() == {"recent-demo"}


def test_expire_stale_sessions_marks_time_limit() -> None:
    _add_session(
        "stale-live",
        status="live",
        ends_at=datetime.now(UTC) - timedelta(seconds=10),
    )
    _add_session(
        "still-live",
        status="live",
        ends_at=datetime.now(UTC) + timedelta(minutes=5),
    )

    with SessionLocal() as db:
        expired = expire_stale_demo_sessions(db)

    assert expired == 1
    with SessionLocal() as db:
        stale = db.scalar(select(DemoSession).where(DemoSession.public_token == "stale-live"))
        alive = db.scalar(select(DemoSession).where(DemoSession.public_token == "still-live"))
        assert stale is not None and stale.status == "ended"
        assert stale.end_reason == "time_limit"
        assert alive is not None and alive.status == "live"


def test_cleanup_once_expires_and_purges(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "PUBLIC_DEMO_RETENTION_DAYS", 7)
    old = datetime.now(UTC) - timedelta(days=8)
    _add_session("old-ended", created_at=old)
    _add_session(
        "stale-live",
        status="live",
        ends_at=datetime.now(UTC) - timedelta(seconds=5),
    )

    result = run_demo_cleanup_once()

    assert result == {"expired": 1, "purged": 1}
    assert _tokens() == {"stale-live"}
