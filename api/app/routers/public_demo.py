"""Public demo API endpoints.

These endpoints power the unauthenticated /demo page: analyzing a prospect's
website into a business profile. Session creation, LiveKit demos and rate limits
are added in later milestones.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from api.app.services.website_analyzer import (
    BlockedUrlError,
    WebsiteFetchError,
    analyze_website,
)

router = APIRouter(tags=["public_demo"])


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
