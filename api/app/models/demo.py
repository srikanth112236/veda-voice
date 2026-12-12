"""Public demo page session model.

Demo sessions are platform-level marketing data, not tenant data: they hold a
temporary business profile and settings for one browser voice demo and are
purged after the configured retention window. No tenant_id or RLS applies.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from api.app.models.base import Base


class DemoSession(Base):
    """One 15-minute public voice demo, from creation to retention purge."""

    __tablename__ = "demo_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    public_token: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    website_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    profile_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    access_mode: Mapped[str] = mapped_column(String(16), default="captcha", nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="created", nullable=False, index=True)
    livekit_room: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    # Salted hash only: the raw visitor IP is never stored.
    ip_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    end_reason: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    transcript_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), nullable=False, index=True
    )
