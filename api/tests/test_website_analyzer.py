"""Unit tests for the public demo website analyzer (SSRF, parsing, caching, sanitizing)."""

from __future__ import annotations

from unittest.mock import AsyncMock

import httpx
import pytest

from api.app.services import website_analyzer as wa


@pytest.fixture(autouse=True)
def _clear_analyzer_cache():
    wa.clear_cache()
    yield
    wa.clear_cache()


def _response(
    url: str,
    *,
    status_code: int = 200,
    headers: dict[str, str] | None = None,
    content: bytes = b"<html><body>Hello</body></html>",
) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers=headers or {},
        content=content,
        request=httpx.Request("GET", url),
    )


class _FakeClient:
    """Minimal async HTTP client double returning canned responses per URL."""

    def __init__(self, responses: dict[str, httpx.Response]) -> None:
        self.responses = responses
        self.calls: list[str] = []

    async def get(self, url: str, **_kwargs: object) -> httpx.Response:
        self.calls.append(url)
        return self.responses[url]


# ---------------------------------------------------------------------------
# URL normalization and SSRF protection
# ---------------------------------------------------------------------------


def test_normalize_url_adds_https_and_strips_fragment() -> None:
    assert wa.normalize_url("acme-plumbing.com/about#team") == "https://acme-plumbing.com/about"


def test_normalize_url_rejects_non_http_scheme() -> None:
    with pytest.raises(wa.BlockedUrlError):
        wa.normalize_url("ftp://acme-plumbing.com/files")


def test_normalize_url_rejects_non_standard_port() -> None:
    with pytest.raises(wa.BlockedUrlError):
        wa.normalize_url("http://acme-plumbing.com:22/")


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://localhost:8000/admin",
        "http://10.0.0.5/",
        "http://192.168.1.10/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
    ],
)
def test_assert_public_url_blocks_private_targets(url: str) -> None:
    with pytest.raises(wa.BlockedUrlError):
        wa.assert_public_url(url)


def test_assert_public_url_blocks_private_dns_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        wa.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(2, 1, 6, "", ("10.1.2.3", 0))],
    )
    with pytest.raises(wa.BlockedUrlError):
        wa.assert_public_url("https://internal-looking.example/")


def test_assert_public_url_allows_public_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        wa.socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [(2, 1, 6, "", ("93.184.216.34", 0))],
    )
    wa.assert_public_url("https://example.com/")


# ---------------------------------------------------------------------------
# HTML parsing
# ---------------------------------------------------------------------------


def test_html_to_text_strips_scripts_styles_and_tags() -> None:
    html = (
        "<html><head><title>Acme</title><script>alert('x')</script>"
        "<style>.a{color:red}</style></head>"
        "<body><h1>Acme Plumbing</h1><p>We fix leaks &amp; drains.</p></body></html>"
    )
    text = wa._html_to_text(html)
    assert "Acme Plumbing" in text
    assert "We fix leaks & drains." in text
    assert "alert" not in text
    assert "color:red" not in text


def test_extract_internal_links_prioritizes_and_filters_external() -> None:
    html = (
        '<a href="/blog/post">Blog</a>'
        '<a href="/services">Services</a>'
        '<a href="/about">About</a>'
        '<a href="/contact">Contact</a>'
        '<a href="https://other.example/page">External</a>'
        '<a href="/login">Login</a>'
        '<a href="/brochure.pdf">PDF</a>'
    )
    links = wa.extract_internal_links(html, "https://acme.example/")
    assert [link.rsplit("/", 1)[-1] for link in links[:3]] == ["contact", "about", "services"]
    assert all("other.example" not in link for link in links)
    assert all("/login" not in link for link in links)
    assert all(not link.endswith(".pdf") for link in links)


# ---------------------------------------------------------------------------
# Fetching (redirects, content type, size)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fetch_page_blocks_redirect_to_private_address() -> None:
    start = "https://93.184.216.34/"
    client = _FakeClient(
        {start: _response(start, status_code=302, headers={"location": "http://127.0.0.1/secret"})}
    )
    with pytest.raises(wa.BlockedUrlError):
        await wa._fetch_page(client, start)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_fetch_page_rejects_non_html_content() -> None:
    url = "https://93.184.216.34/"
    client = _FakeClient(
        {url: _response(url, headers={"content-type": "application/pdf"}, content=b"%PDF")}
    )
    with pytest.raises(wa.WebsiteFetchError):
        await wa._fetch_page(client, url)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_fetch_page_rejects_oversized_page() -> None:
    url = "https://93.184.216.34/"
    client = _FakeClient(
        {
            url: _response(
                url,
                headers={"content-type": "text/html"},
                content=b"x" * (wa.MAX_BYTES + 1),
            )
        }
    )
    with pytest.raises(wa.WebsiteFetchError):
        await wa._fetch_page(client, url)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_fetch_page_follows_public_redirect() -> None:
    start = "https://93.184.216.34/"
    target = "https://93.184.216.34/home"
    client = _FakeClient(
        {
            start: _response(start, status_code=301, headers={"location": "/home"}),
            target: _response(target, headers={"content-type": "text/html"}),
        }
    )
    final_url, html = await wa._fetch_page(client, start)  # type: ignore[arg-type]
    assert final_url == target
    assert "Hello" in html


# ---------------------------------------------------------------------------
# Heuristics and sanitizing
# ---------------------------------------------------------------------------


def test_heuristic_profile_extracts_contact_services_pricing_and_hours() -> None:
    html = (
        "<html><head><title>Acme Plumbing | Austin TX</title>"
        '<meta name="description" content="Emergency plumbing in Austin">'
        '<meta property="og:site_name" content="Acme Plumbing">'
        '</head><body><a href="tel:+15125550123">Call</a>'
        '<a href="mailto:help@acme.example">Email</a>'
        "<p>Drain cleaning and water heater repair available.</p>"
        "<p>We offer 24/7 emergency service. Mon-Fri 8am to 6pm.</p>"
        "<p>Diagnostic fee is $89.</p></body></html>"
    )
    text = wa._html_to_text(html)
    profile = wa._sanitize_profile(wa._heuristic_profile(html, text, "https://acme.example/"))
    assert profile["business_name"] == "Acme Plumbing"
    assert profile["industry"] == "plumbing"
    assert profile["phone"] == "+15125550123"
    assert profile["email"] == "help@acme.example"
    assert profile["services"]
    assert profile["hours"]
    assert "$89" in profile["pricing_notes"]
    assert profile["emergency_services"] is True


def test_sanitize_profile_whitelists_caps_and_computes_missing_fields() -> None:
    profile = wa._sanitize_profile(
        {
            "business_name": "A" * 5000,
            "services": [{"name": f"Service {i}"} for i in range(50)],
            "hours": {"mon": "8-5", "notaday": "x"},
            "faqs": [{"q": "Q", "a": "A"}],
            "confidence": {"business_name": 2.5, "industry": -1, "bad": "nope"},
            "unknown_key": "drop me",
        }
    )
    assert len(profile["business_name"]) <= 120
    assert len(profile["services"]) <= 20
    assert "notaday" not in profile["hours"]
    assert "unknown_key" not in profile
    assert profile["confidence"]["business_name"] == 1.0
    assert profile["confidence"]["industry"] == 0.0
    assert "pricing" in profile["missing_fields"]


# ---------------------------------------------------------------------------
# LLM enrichment and caching
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_llm_enrichment_merges_valid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-key")
    monkeypatch.setattr(
        wa,
        "_call_llm",
        AsyncMock(
            return_value=(
                '```json\n{"business_name": "Acme", "industry": "plumbing", '
                '"services": [{"name": "Drain cleaning"}]}\n```'
            )
        ),
    )
    profile = await wa._llm_enrich(
        {"business_name": "Old", "industry": ""}, "text", "https://acme.example"
    )
    assert profile["business_name"] == "Acme"
    assert profile["industry"] == "plumbing"


@pytest.mark.asyncio
async def test_llm_enrichment_ignores_invalid_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-key")
    monkeypatch.setattr(wa, "_call_llm", AsyncMock(return_value="not json at all"))
    profile = await wa._llm_enrich({"business_name": "Old"}, "text", "https://acme.example")
    assert profile["business_name"] == "Old"


@pytest.mark.asyncio
async def test_analyze_website_caches_results(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://93.184.216.34/"
    fetch = AsyncMock(
        return_value=(
            url,
            "<html><head><title>Acme Plumbing</title></head>"
            "<body><p>Drain cleaning and emergency repair.</p></body></html>",
        )
    )
    monkeypatch.setattr(wa, "_fetch_page", fetch)
    monkeypatch.setattr(wa, "_call_llm", AsyncMock(return_value=""))

    first = await wa.analyze_website(url)
    second = await wa.analyze_website(url)

    assert first.cached is False
    assert second.cached is True
    assert second.analysis_id == first.analysis_id
    assert fetch.await_count == 1


@pytest.mark.asyncio
async def test_analyze_website_skips_failed_subpages(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://93.184.216.34/"
    home = (
        "<html><head><title>Acme</title></head><body>"
        '<a href="/about">About</a><a href="/contact">Contact</a>'
        "</body></html>"
    )

    async def _fake_fetch(_client: object, target: str) -> tuple[str, str]:
        if target.endswith("/about"):
            raise wa.WebsiteFetchError("about page failed")
        if target.endswith("/contact"):
            return target, "<html><body>Contact us at 512-555-0123</body></html>"
        return url, home

    monkeypatch.setattr(wa, "_fetch_page", _fake_fetch)
    monkeypatch.setattr(wa, "_call_llm", AsyncMock(return_value=""))

    result = await wa.analyze_website(url)
    assert result.source_pages[0] == url
    assert any(page.endswith("/contact") for page in result.source_pages)
    assert not any(page.endswith("/about") for page in result.source_pages)


def test_infer_services_strips_nav_boilerplate_and_trims_on_word_boundary() -> None:
    text = (
        "Skip to content Services Solutions Industries View all 16 services. "
        "Services Solutions Industries Work Steyzi Insights About. "
        "We provide custom software services, AI voice systems, and automation workflows for growing businesses."
    )
    services = wa._infer_services(text)
    assert len(services) == 1
    name = services[0]["name"]
    assert not name.lower().startswith("skip to content")
    assert not name.lower().startswith("services solutions")
    assert "view all" not in name.lower()
    # Must not cut a word in half at 60 chars.
    assert name == "We provide custom software services, AI voice systems, and"
