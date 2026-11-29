"""Phase 1 Integration Security Hardening Tests (SSRF, OAuth flow, mock_ guard, Twilio proxy)."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.app.core.security import create_access_token
from api.app.main import app
from api.app.routers.public_reschedule import _verify_twilio_signature
from api.app.services.integrations.gohighlevel import HighLevelProvider
from api.app.services.integrations.hubspot import HubSpotProvider
from api.app.services.integrations.pipedrive import PipedriveProvider
from api.app.services.integrations.webhooks import deliver_webhook_event

client = TestClient(app)


def test_webhook_delivery_blocks_ssrf_targets() -> None:
    for bad_url in (
        "http://127.0.0.1:8000/internal",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/hook",
        "ftp://example.com/hook",
    ):
        res = deliver_webhook_event(
            target_url=bad_url,
            event_name="call.completed",
            payload={"call_id": "c-1"},
        )
        assert res["status"] == "blocked"


def test_crm_oauth_callback_rejects_mismatched_flow() -> None:
    wrong_state = create_access_token({"tenant_id": "tenant-1", "flow": "user_login"})
    for path in (
        "/api/v1/integrations/hubspot/callback",
        "/api/v1/integrations/gohighlevel/callback",
        "/api/v1/integrations/pipedrive/callback",
    ):
        resp = client.get(path, params={"code": "mock_code_1", "state": wrong_state})
        assert resp.status_code == 400
        assert "Invalid or expired OAuth state" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_mock_oauth_code_blocked_in_production() -> None:
    with patch("api.app.services.integrations.hubspot.settings.ENVIRONMENT", "production"):
        with pytest.raises(ValueError, match="not configured for production"):
            await HubSpotProvider().exchange_code("mock_abc", "https://app.example.com/cb")

    with patch("api.app.services.integrations.gohighlevel.settings.ENVIRONMENT", "production"):
        with pytest.raises(ValueError, match="not configured for production"):
            await HighLevelProvider().exchange_code("mock_abc", "https://app.example.com/cb")

    with patch("api.app.services.integrations.pipedrive.settings.ENVIRONMENT", "production"):
        with pytest.raises(ValueError, match="not configured for production"):
            await PipedriveProvider().exchange_code("mock_abc", "https://app.example.com/cb")


def test_twilio_signature_respects_x_forwarded_proto() -> None:
    import base64
    import hashlib
    import hmac

    auth_token = "test_twilio_auth_token_123"
    https_url = "https://testserver/api/v1/webhooks/sms/inbound"
    params = {"From": "+15125550101", "Body": "CONFIRM"}

    signed_data = https_url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    sig = base64.b64encode(
        hmac.new(auth_token.encode("utf-8"), signed_data.encode("utf-8"), hashlib.sha1).digest()
    ).decode("utf-8")

    assert _verify_twilio_signature(https_url, params, sig, auth_token) is True

    with (
        patch("api.app.routers.public_reschedule.settings.TWILIO_AUTH_TOKEN", auth_token),
        patch("api.app.routers.public_reschedule.settings.TELNYX_PUBLIC_KEY", ""),
    ):
        resp = client.post(
            "/api/v1/webhooks/sms/inbound",
            data=params,
            headers={
                "X-Twilio-Signature": sig,
                "X-Forwarded-Proto": "https",
            },
        )
        assert resp.status_code == 200


def test_webhook_delivery_blocks_http_redirects() -> None:
    import httpx

    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})

    transport = httpx.MockTransport(_handler)
    real_client = httpx.Client

    with (
        patch("api.app.core.deps.validate_public_webhook_url", side_effect=lambda u: u),
        patch(
            "api.app.services.integrations.webhooks.httpx.Client",
            side_effect=lambda **kw: real_client(transport=transport, **kw),
        ),
    ):
        res = deliver_webhook_event(
            target_url="https://hooks.example.com/redir",
            event_name="call.completed",
            payload={"call_id": "c-1"},
        )
        assert res["status"] == "blocked"
        assert "redirects are not allowed" in res["error"].lower()
