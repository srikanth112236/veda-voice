"""Public demo session lifecycle, limits and retention.

Platform-level marketing feature: sessions are not tenant data, never touch
tenant tables, and are purged after the configured retention window.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from api.app.core.config import settings
from api.app.models.demo import DemoSession

DEMO_STATUS_LIVE = "live"
DEMO_STATUS_ENDED = "ended"

SETTING_CHOICES: dict[str, tuple[str, ...]] = {
    "pricing_mode": ("no_quote", "listed", "range"),
    "sensitive_info": ("strict", "balanced"),
    "answer_style": ("natural", "professional", "brief"),
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "pricing_mode": "no_quote",
    "sensitive_info": "strict",
    "answer_style": "natural",
    "anti_irritation": True,
}


class DemoDisabledError(RuntimeError):
    """Raised when the public demo is switched off."""


class DemoBusyError(RuntimeError):
    """Raised when all demo lines are in use."""


class DemoRateLimitError(RuntimeError):
    """Raised when a visitor hits a per-IP or global demo limit."""


class DemoBudgetExceededError(DemoRateLimitError):
    """Raised when the daily demo minutes budget is exhausted."""


class DemoNotFoundError(LookupError):
    """Raised when a demo token does not exist."""


class DemoExpiredError(RuntimeError):
    """Raised when a demo has already ended or expired."""


def _as_utc(value: datetime | None) -> datetime | None:
    """Return a timezone-aware UTC datetime (SQLite drops the timezone)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def hash_ip(ip_address: str) -> str:
    """Return a stable salted hash of a visitor IP; the raw IP is never stored."""
    salt = settings.INTERNAL_SIGNING_KEY.encode("utf-8")
    digest = hmac.new(salt, (ip_address or "unknown").encode("utf-8"), hashlib.sha256)
    return digest.hexdigest()[:32]


def validate_settings(raw: Any) -> dict[str, Any]:
    """Whitelist the four demo settings and fall back to safe defaults."""
    clean = dict(DEFAULT_SETTINGS)
    if not isinstance(raw, dict):
        return clean

    for key, choices in SETTING_CHOICES.items():
        value = str(raw.get(key) or "").strip().lower()
        if value in choices:
            clean[key] = value

    if "anti_irritation" in raw:
        value = raw["anti_irritation"]
        if isinstance(value, bool):
            clean["anti_irritation"] = value
        elif isinstance(value, str):
            clean["anti_irritation"] = value.strip().lower() not in ("false", "0", "no", "off")
        elif value is not None:
            clean["anti_irritation"] = bool(value)
    return clean


def remaining_seconds(session: DemoSession, now: datetime | None = None) -> int:
    """Seconds left before the hard 15-minute stop (0 when ended)."""
    if session.status != DEMO_STATUS_LIVE:
        return 0
    ends_at = _as_utc(session.ends_at)
    if ends_at is None:
        return 0
    delta = (ends_at - (now or datetime.now(UTC))).total_seconds()
    return max(0, int(delta))


def _count_sessions(db: Session, *, since: datetime, ip_hash: str | None = None) -> int:
    stmt = select(func.count()).select_from(DemoSession).where(DemoSession.created_at >= since)
    if ip_hash is not None:
        stmt = stmt.where(DemoSession.ip_hash == ip_hash)
    return int(db.scalar(stmt) or 0)


def _used_seconds_today(db: Session, now: datetime) -> int:
    since = now - timedelta(days=1)
    stmt = select(func.coalesce(func.sum(DemoSession.duration_seconds), 0)).where(
        DemoSession.created_at >= since
    )
    return int(db.scalar(stmt) or 0)


def create_demo_session(
    db: Session,
    *,
    website_url: str,
    profile: dict[str, Any],
    settings_json: dict[str, Any],
    access_mode: str,
    email: str | None,
    ip_address: str,
) -> DemoSession:
    """Create a live demo session after enforcing feature, rate, concurrency and budget gates."""
    if not settings.PUBLIC_DEMO_ENABLED:
        raise DemoDisabledError("The public demo is temporarily unavailable.")

    now = datetime.now(UTC)
    ip_hash = hash_ip(ip_address)

    hour_count = _count_sessions(db, since=now - timedelta(hours=1), ip_hash=ip_hash)
    if hour_count >= settings.PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_HOUR:
        raise DemoRateLimitError(
            "Too many demos started from this network. Please try again later."
        )

    day_count = _count_sessions(db, since=now - timedelta(days=1), ip_hash=ip_hash)
    if day_count >= settings.PUBLIC_DEMO_MAX_SESSIONS_PER_IP_PER_DAY:
        raise DemoRateLimitError("Daily demo limit reached for this network. Please try tomorrow.")

    live_count = int(
        db.scalar(
            select(func.count())
            .select_from(DemoSession)
            .where(DemoSession.status == DEMO_STATUS_LIVE)
        )
        or 0
    )
    if live_count >= settings.PUBLIC_DEMO_MAX_CONCURRENT:
        raise DemoBusyError("All demo lines are busy right now. Please try again in a minute.")

    if _used_seconds_today(db, now) >= settings.PUBLIC_DEMO_DAILY_MINUTES_BUDGET * 60:
        raise DemoBudgetExceededError(
            "The daily demo budget is used up. Please try again tomorrow."
        )

    max_seconds = max(30, int(settings.PUBLIC_DEMO_MAX_SECONDS))
    session = DemoSession(
        public_token=secrets.token_urlsafe(24),
        website_url=website_url,
        profile_json=profile,
        settings_json=validate_settings(settings_json),
        access_mode=access_mode,
        email=email,
        status=DEMO_STATUS_LIVE,
        ip_hash=ip_hash,
        started_at=now,
        ends_at=now + timedelta(seconds=max_seconds),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def get_demo_session(db: Session, public_token: str, *, expire: bool = True) -> DemoSession:
    """Load a session by its public token, ending it first if its time is up."""
    session = db.scalar(select(DemoSession).where(DemoSession.public_token == public_token))
    if session is None:
        raise DemoNotFoundError("Demo session not found.")
    if expire and session.status == DEMO_STATUS_LIVE and remaining_seconds(session) <= 0:
        end_demo_session(db, session, reason="time_limit")
    return session


def get_demo_session_by_id(db: Session, session_id: str, *, expire: bool = True) -> DemoSession:
    """Load a session by primary key for internal agent endpoints."""
    session = db.get(DemoSession, session_id)
    if session is None:
        raise DemoNotFoundError("Demo session not found.")
    if expire and session.status == DEMO_STATUS_LIVE and remaining_seconds(session) <= 0:
        end_demo_session(db, session, reason="time_limit")
    return session


def end_demo_session(
    db: Session,
    session: DemoSession,
    *,
    reason: str,
    transcript: list[dict[str, Any]] | None = None,
    duration_seconds: int | None = None,
) -> DemoSession:
    """End a demo idempotently, recording duration, reason and (optionally) transcript."""
    now = datetime.now(UTC)
    if session.status == DEMO_STATUS_LIVE:
        started_at = _as_utc(session.started_at) or now
        elapsed = max(0, int((now - started_at).total_seconds()))
        if duration_seconds is not None:
            session.duration_seconds = max(0, min(int(duration_seconds), elapsed + 5))
        else:
            session.duration_seconds = min(elapsed, int(settings.PUBLIC_DEMO_MAX_SECONDS))
        session.status = DEMO_STATUS_ENDED
        session.ended_at = now
        session.end_reason = (reason or "ended")[:32]
    elif not session.end_reason:
        session.end_reason = (reason or "ended")[:32]

    if transcript is not None:
        session.transcript_json = transcript[:500]

    db.commit()
    db.refresh(session)
    return session


def expire_stale_demo_sessions(db: Session, now: datetime | None = None) -> int:
    """End every live demo whose hard stop has passed. Returns how many were ended."""
    current = now or datetime.now(UTC)
    live = db.scalars(select(DemoSession).where(DemoSession.status == DEMO_STATUS_LIVE)).all()
    expired = 0
    for session in live:
        if remaining_seconds(session, current) <= 0:
            end_demo_session(db, session, reason="time_limit")
            expired += 1
    return expired


def purge_demo_sessions(
    db: Session,
    *,
    retention_days: int | None = None,
    now: datetime | None = None,
) -> int:
    """Delete sessions older than the retention window. Returns rows deleted."""
    days = settings.PUBLIC_DEMO_RETENTION_DAYS if retention_days is None else retention_days
    cutoff = (now or datetime.now(UTC)) - timedelta(days=max(0, int(days)))
    result = db.execute(delete(DemoSession).where(DemoSession.created_at < cutoff))
    db.commit()
    return int(getattr(result, "rowcount", 0) or 0)


def build_agent_demo_config(session: DemoSession) -> dict[str, Any]:
    """Configuration the voice agent needs to play a demo receptionist."""
    profile = session.profile_json if isinstance(session.profile_json, dict) else {}
    ends_at = _as_utc(session.ends_at)
    return {
        "session_id": session.id,
        "business_name": str(profile.get("business_name") or "this business"),
        "website_url": session.website_url,
        "profile": profile,
        "settings": validate_settings(session.settings_json),
        "max_seconds": int(settings.PUBLIC_DEMO_MAX_SECONDS),
        "remaining_seconds": remaining_seconds(session),
        "ends_at": ends_at.isoformat() if ends_at else "",
        "access_mode": session.access_mode,
    }
