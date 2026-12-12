"""Public demo API endpoints.

Powers the unauthenticated /demo page: analyzing a prospect's website into a
business profile and running one 15-minute browser voice demo per session.
No tenant data is read or written here; demo sessions are platform-level and
are purged after the configured retention window.
"""

from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.app.core.config import settings
from api.app.db.session import get_db
from api.app.models.demo import DemoSession
from api.app.services.demo_sessions import (
    DemoBudgetExceededError,
    DemoBusyError,
    DemoDisabledError,
    DemoNotFoundError,
    DemoRateLimitError,
    create_demo_session,
    end_demo_session,
    get_demo_session,
    remaining_seconds,
    validate_settings,
)
from api.app.services.website_analyzer import (
    BlockedUrlError,
    WebsiteFetchError,
    analyze_website,
)

logger = logging.getLogger("vedavoice.public_demo")

router = APIRouter(tags=["public_demo"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


class DemoConfigResponse(BaseModel):
    enabled: bool
    access_mode: str
    turnstile_site_key: str
    max_seconds: int


class AnalyzeWebsiteRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    turnstile_token: str | None = Field(
        default=None,
        description="CAPTCHA token; verified once Turnstile is enabled.",
    )


class AnalyzeWebsiteResponse(BaseModel):
    analysis_id: str
    url: str
    profile: dict[str, Any]
    source_pages: list[str]
    cached: bool


class CreateDemoSessionRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)
    settings: dict[str, Any] = Field(default_factory=dict)
    email: str | None = None
    consent: bool = False
    turnstile_token: str | None = None


class CreateDemoSessionResponse(BaseModel):
    public_token: str
    livekit_url: str
    livekit_token: str
    room_name: str
    started_at: str
    ends_at: str
    max_seconds: int


class DemoSessionStatusResponse(BaseModel):
    status: str
    remaining_seconds: int
    end_reason: str
    max_seconds: int


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""


def _client_ip(request: Request) -> str:
    forwarded = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def build_demo_dispatch_metadata(session: DemoSession, max_seconds: int) -> dict[str, Any]:
    """Metadata the agent needs to run a demo even if the internal API is briefly unavailable."""
    profile = session.profile_json if isinstance(session.profile_json, dict) else {}
    settings_payload = session.settings_json if isinstance(session.settings_json, dict) else {}
    return {
        "purpose": "public_demo",
        "demo_session_id": session.id,
        "max_seconds": int(max_seconds),
        "business_name": str(profile.get("business_name") or ""),
        "profile": profile,
        "settings": settings_payload,
    }


async def _start_livekit_demo(
    room_name: str, session: DemoSession, max_seconds: int
) -> tuple[str, str]:
    """Dispatch the receptionist agent and return (livekit_url, browser_join_token)."""
    lk_url = str(os.getenv("LIVEKIT_URL") or settings.LIVEKIT_URL)
    lk_key = str(os.getenv("LIVEKIT_API_KEY") or settings.LIVEKIT_API_KEY)
    lk_secret = str(os.getenv("LIVEKIT_API_SECRET") or settings.LIVEKIT_API_SECRET)
    testing = bool(os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TESTING"))

    if not lk_key or not lk_secret:
        if testing:
            return lk_url or "wss://test.livekit.invalid", "test-demo-token"
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LiveKit credentials are not configured.",
        )

    from livekit import api as lk_api

    try:
        async with lk_api.LiveKitAPI(lk_url, lk_key, lk_secret) as lk:
            await lk.agent_dispatch.create_dispatch(
                lk_api.CreateAgentDispatchRequest(
                    agent_name="receptionist",
                    room=room_name,
                    metadata=json.dumps(build_demo_dispatch_metadata(session, max_seconds)),
                )
            )
    except Exception as exc:  # dispatch failure must not block the browser join
        logger.warning("LiveKit public demo dispatch warning for %s: %s", room_name, exc)

    token = (
        lk_api.AccessToken(lk_key, lk_secret)
        .with_identity(f"demo-caller-{session.id[:8]}")
        .with_name("Demo caller")
        .with_grants(
            lk_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        .to_jwt()
    )
    return lk_url, token


@router.get("/public/demo/config", response_model=DemoConfigResponse)
def get_demo_config() -> DemoConfigResponse:
    """Feature flags and browser-safe settings for the /demo page."""
    return DemoConfigResponse(
        enabled=settings.PUBLIC_DEMO_ENABLED,
        access_mode=settings.PUBLIC_DEMO_ACCESS_MODE.lower(),
        turnstile_site_key=settings.TURNSTILE_SITE_KEY,
        max_seconds=int(settings.PUBLIC_DEMO_MAX_SECONDS),
    )


@router.post(
    "/public/demo/analyze",
    response_model=AnalyzeWebsiteResponse,
    status_code=status.HTTP_200_OK,
)
async def analyze_demo_website(payload: AnalyzeWebsiteRequest) -> AnalyzeWebsiteResponse:
    """Analyze a public business website into a structured demo profile."""
    try:
        result = await analyze_website(payload.url)
    except BlockedUrlError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except WebsiteFetchError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return AnalyzeWebsiteResponse(
        analysis_id=result.analysis_id,
        url=result.url,
        profile=result.profile,
        source_pages=result.source_pages,
        cached=result.cached,
    )


@router.post(
    "/public/demo/sessions",
    response_model=CreateDemoSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_public_demo_session(
    payload: CreateDemoSessionRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> CreateDemoSessionResponse:
    """Start one 15-minute demo: analyze the site, gate access, create the session."""
    if not settings.PUBLIC_DEMO_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The public demo is temporarily unavailable.",
        )

    access_mode = settings.PUBLIC_DEMO_ACCESS_MODE.lower()
    email = (payload.email or "").strip().lower()
    if access_mode == "email":
        if not _EMAIL_RE.match(email) or not payload.consent:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A valid email and consent are required for this demo mode.",
            )

    try:
        analysis = await analyze_website(payload.url)
    except BlockedUrlError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except WebsiteFetchError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    try:
        session = create_demo_session(
            db,
            website_url=analysis.url,
            profile=analysis.profile,
            settings_json=validate_settings(payload.settings),
            access_mode=access_mode,
            email=email or None,
            ip_address=_client_ip(request),
        )
    except DemoDisabledError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except (DemoRateLimitError, DemoBusyError, DemoBudgetExceededError) as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc

    room_name = f"demo-{session.public_token[:16]}"
    session.livekit_room = room_name
    db.commit()
    db.refresh(session)

    try:
        livekit_url, livekit_token = await _start_livekit_demo(
            room_name, session, int(settings.PUBLIC_DEMO_MAX_SECONDS)
        )
    except HTTPException:
        end_demo_session(db, session, reason="dispatch_failed")
        raise

    return CreateDemoSessionResponse(
        public_token=session.public_token,
        livekit_url=livekit_url,
        livekit_token=livekit_token,
        room_name=room_name,
        started_at=_iso(session.started_at),
        ends_at=_iso(session.ends_at),
        max_seconds=int(settings.PUBLIC_DEMO_MAX_SECONDS),
    )


@router.get(
    "/public/demo/sessions/{public_token}",
    response_model=DemoSessionStatusResponse,
)
def get_public_demo_session(
    public_token: str,
    db: Session = Depends(get_db),
) -> DemoSessionStatusResponse:
    """Return the authoritative countdown/status for a demo (server is the clock)."""
    try:
        session = get_demo_session(db, public_token)
    except DemoNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return DemoSessionStatusResponse(
        status=session.status,
        remaining_seconds=remaining_seconds(session),
        end_reason=session.end_reason,
        max_seconds=int(settings.PUBLIC_DEMO_MAX_SECONDS),
    )


@router.post(
    "/public/demo/sessions/{public_token}/end",
    response_model=DemoSessionStatusResponse,
)
def end_public_demo_session(
    public_token: str,
    db: Session = Depends(get_db),
) -> DemoSessionStatusResponse:
    """End a demo early (idempotent)."""
    try:
        session = get_demo_session(db, public_token)
    except DemoNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if session.status == "live":
        end_demo_session(db, session, reason="user_ended")

    return DemoSessionStatusResponse(
        status=session.status,
        remaining_seconds=remaining_seconds(session),
        end_reason=session.end_reason,
        max_seconds=int(settings.PUBLIC_DEMO_MAX_SECONDS),
    )
