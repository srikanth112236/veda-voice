"""Outbound Webhook Dispatcher for Zapier, Make, and custom endpoints."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.app.models.crm import WebhookSubscription

logger = logging.getLogger("vedavoice.integrations.webhooks")


def sign_webhook_payload(payload_bytes: bytes, secret: str) -> str:
    """Generate HMAC-SHA256 signature for webhook payload verification."""
    if not secret:
        return ""
    return hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()


def deliver_webhook_event(
    target_url: str,
    event_name: str,
    payload: dict[str, Any],
    secret: str = "",
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    """Execute synchronous or test HTTP POST delivery of signed webhook payload."""
    from api.app.core.deps import validate_public_webhook_url

    try:
        safe_url = validate_public_webhook_url(target_url)
    except Exception as sec_err:
        logger.warning("Webhook delivery blocked by SSRF guard for %s: %s", target_url, sec_err)
        return {
            "status": "blocked",
            "error": str(getattr(sec_err, "detail", sec_err)),
            "event": event_name,
        }

    data = {
        "event": event_name,
        "timestamp": datetime.now(UTC).isoformat(),
        "data": payload,
    }
    json_bytes = json.dumps(data, separators=(",", ":")).encode("utf-8")
    sig = sign_webhook_payload(json_bytes, secret)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "VedaVoice-Webhook/1.0",
        "X-VedaVoice-Event": event_name,
    }
    if sig:
        headers["X-VedaVoice-Signature"] = f"sha256={sig}"

    try:
        with httpx.Client(follow_redirects=False, timeout=timeout_s) as http_client:
            response = http_client.post(safe_url, content=json_bytes, headers=headers)
            if 300 <= response.status_code < 400:
                logger.warning(
                    "Webhook redirect blocked by SSRF guard for %s: HTTP %s",
                    target_url,
                    response.status_code,
                )
                return {
                    "status": "blocked",
                    "error": f"Webhook redirects are not allowed (HTTP {response.status_code}).",
                    "event": event_name,
                }
            response.raise_for_status()
            status_code = response.status_code
            logger.info("Webhook delivered successfully to %s: HTTP %s", target_url, status_code)
            return {"status": "delivered", "status_code": status_code, "event": event_name}
    except Exception as err:
        logger.warning("Webhook delivery failed to %s: %s", target_url, err)
        return {"status": "failed", "error": str(err), "event": event_name}


def dispatch_tenant_webhooks(
    db: Session,
    tenant_id: str,
    event_name: str,
    payload: dict[str, Any],
) -> list[dict[str, Any]]:
    """Dispatch event to all active tenant webhook subscriptions (Zapier/Make)."""
    subscriptions = db.scalars(
        select(WebhookSubscription).where(
            WebhookSubscription.tenant_id == tenant_id,
            WebhookSubscription.is_active.is_(True),
        )
    ).all()

    results = []
    for sub in subscriptions:
        if event_name in sub.events or "*" in sub.events:
            res = deliver_webhook_event(
                target_url=sub.target_url,
                event_name=event_name,
                payload=payload,
                secret=sub.secret,
            )
            if res["status"] == "failed":
                sub.failure_count += 1
            else:
                sub.failure_count = 0
            results.append(res)

    db.commit()
    return results
