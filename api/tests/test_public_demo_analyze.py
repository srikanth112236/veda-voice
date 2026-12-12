"""Tests for the public demo analyze endpoint (no network, no raw HTML leakage)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from api.app.main import app
from api.app.services.website_analyzer import (
    AnalysisResult,
    BlockedUrlError,
    WebsiteFetchError,
)

client = TestClient(app)


def test_analyze_endpoint_returns_structured_profile() -> None:
    result = AnalysisResult(
        analysis_id="analysis-123",
        url="https://acme.example/",
        profile={"business_name": "Acme Plumbing", "services": [], "missing_fields": ["hours"]},
        source_pages=["https://acme.example/", "https://acme.example/about"],
        cached=False,
    )
    with patch(
        "api.app.routers.public_demo.analyze_website",
        new=AsyncMock(return_value=result),
    ):
        response = client.post(
            "/api/v1/public/demo/analyze",
            json={"url": "acme.example"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["analysis_id"] == "analysis-123"
    assert body["profile"]["business_name"] == "Acme Plumbing"
    assert body["source_pages"] == ["https://acme.example/", "https://acme.example/about"]
    assert body["cached"] is False
    assert "<html" not in response.text.lower()


def test_analyze_endpoint_rejects_private_url() -> None:
    with patch(
        "api.app.routers.public_demo.analyze_website",
        new=AsyncMock(side_effect=BlockedUrlError("Private addresses are not allowed.")),
    ):
        response = client.post(
            "/api/v1/public/demo/analyze",
            json={"url": "http://127.0.0.1/"},
        )

    assert response.status_code == 400
    assert "Private" in response.json()["detail"]


def test_analyze_endpoint_returns_422_for_unreadable_site() -> None:
    with patch(
        "api.app.routers.public_demo.analyze_website",
        new=AsyncMock(side_effect=WebsiteFetchError("Could not fetch the website.")),
    ):
        response = client.post(
            "/api/v1/public/demo/analyze",
            json={"url": "https://unreachable.example/"},
        )

    assert response.status_code == 422


def test_analyze_endpoint_requires_url() -> None:
    response = client.post("/api/v1/public/demo/analyze", json={})
    assert response.status_code == 422
