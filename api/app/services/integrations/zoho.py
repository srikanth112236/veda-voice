"""Zoho CRM Integration Adapter (REST API v3 Contacts & Calls)."""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from typing import Any

import httpx

from api.app.models.call import Call
from api.app.models.crm import Contact
from api.app.services.integrations.crm_base import BaseCRMAdapter

logger = logging.getLogger("vedavoice.integrations.zoho")


class ZohoAdapter(BaseCRMAdapter):
    """Syncs contacts and logs phone call activities into Zoho CRM."""

    def __init__(self, auth_token: str, domain: str = "https://www.zohoapis.com") -> None:
        self.auth_token = auth_token
        self.domain = domain.rstrip("/")

    def sync_contact(self, contact: Contact) -> dict[str, Any]:
        """Format and payload for Zoho CRM Contacts API."""
        name_parts = contact.name.split(" ", 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else "Lead"

        payload = {
            "data": [
                {
                    "First_Name": first_name,
                    "Last_Name": last_name,
                    "Phone": contact.phone,
                    "Email": contact.email or "",
                    "Lead_Source": contact.source,
                    "Description": f"Stage: {contact.stage} | Tags: {', '.join(contact.tags)}",
                }
            ]
        }

        logger.info("Zoho CRM sync_contact formatted for contact %s", contact.id)
        return {
            "status": "success",
            "provider": "zoho",
            "endpoint": f"{self.domain}/crm/v3/Contacts",
            "payload": payload,
        }

    def log_call(self, call: Call, contact: Contact | None = None) -> dict[str, Any]:
        """Format and payload for Zoho CRM Calls API."""
        summary = ""
        if call.message and isinstance(call.message, dict):
            summary = call.message.get("summary") or call.message.get("notes") or ""
        elif call.transcript:
            summary = f"Completed conversation ({call.turn_count} turns)."
        else:
            summary = f"Outcome: {call.outcome}"

        sentiment_label_str = (call.sentiment_label or "neutral").upper()
        sentiment_score_val = call.sentiment_score if call.sentiment_score is not None else 0.0

        description = (
            f"AI Call Summary:\n{summary}\n"
            f"Sentiment: {sentiment_label_str} ({sentiment_score_val:+.2f})\n"
            f"Audio Recording: {call.recording_url or 'None'}"
        )

        start_time_iso = (call.started_at or datetime.now(UTC)).isoformat()

        payload = {
            "data": [
                {
                    "Subject": f"AI Call - {call.outcome.title()}",
                    "Call_Type": "Inbound" if call.direction == "inbound" else "Outbound",
                    "Call_Duration": f"{int(call.duration_s // 60):02d}:{int(call.duration_s % 60):02d}",
                    "Call_Result": call.outcome,
                    "Description": description,
                    "Call_Start_Time": start_time_iso,
                }
            ]
        }

        logger.info("Zoho CRM log_call formatted for call %s", call.call_id)
        return {
            "status": "success",
            "provider": "zoho",
            "endpoint": f"{self.domain}/crm/v3/Calls",
            "payload": payload,
        }


class ZohoProvider:
    """Async Zoho CRM v3 Provider implementing CrmProvider protocol."""

    BASE_API_URL = "https://www.zohoapis.com"
    BASE_ACCOUNTS_URL = "https://accounts.zoho.com"

    def __init__(
        self,
        client_id: str | None = None,
        client_secret: str | None = None,
        domain: str | None = None,
    ) -> None:
        self.client_id = client_id or os.getenv("ZOHO_CLIENT_ID", "")
        self.client_secret = client_secret or os.getenv("ZOHO_CLIENT_SECRET", "")
        self.domain = (domain or self.BASE_API_URL).rstrip("/")

    async def refresh_tokens(self, refresh_token: str) -> dict[str, Any]:
        """Refresh Zoho OAuth access token."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.BASE_ACCOUNTS_URL}/oauth/v2/token",
                data={
                    "refresh_token": refresh_token,
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            return dict(resp.json())

    async def upsert_contact(self, access_token: str, contact_data: dict[str, Any]) -> str:
        """Upsert contact into Zoho CRM v3 Contacts."""
        full_name = str(contact_data.get("name") or "Unknown Lead").strip()
        parts = full_name.split(" ", 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else "Lead"
        body = {
            "data": [
                {
                    "First_Name": first_name,
                    "Last_Name": last_name,
                    "Phone": contact_data.get("phone", ""),
                    "Email": contact_data.get("email") or "",
                    "Lead_Source": contact_data.get("source") or "VedaVoice",
                }
            ],
            "duplicate_check_fields": ["Phone", "Email"],
        }
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.domain}/crm/v3/Contacts/upsert",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                json=body,
            )
            resp.raise_for_status()
            data = resp.json()
            rows = data.get("data") or []
            if rows and isinstance(rows[0], dict):
                details = rows[0].get("details") or {}
                return str(details.get("id") or rows[0].get("id") or "zoho_contact")
            return "zoho_contact"

    async def log_call(
        self,
        access_token: str,
        call_data: dict[str, Any],
        external_contact_id: str | None = None,
    ) -> str:
        """Log call activity into Zoho CRM v3 Calls."""
        payload_item: dict[str, Any] = {
            "Subject": f"AI Call - {str(call_data.get('outcome') or 'completed').title()}",
            "Call_Type": "Inbound" if call_data.get("direction") == "inbound" else "Outbound",
            "Call_Result": str(call_data.get("outcome") or "completed"),
            "Description": str(call_data.get("summary") or ""),
            "Call_Start_Time": str(call_data.get("started_at") or datetime.now(UTC).isoformat()),
        }
        if external_contact_id:
            payload_item["Who_Id"] = external_contact_id
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{self.domain}/crm/v3/Calls",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                json={"data": [payload_item]},
            )
            resp.raise_for_status()
            data = resp.json()
            rows = data.get("data") or []
            if rows and isinstance(rows[0], dict):
                details = rows[0].get("details") or {}
                return str(details.get("id") or rows[0].get("id") or "zoho_call")
            return "zoho_call"

    async def set_stage(self, access_token: str, external_contact_id: str, stage: str) -> None:
        """Update contact stage/description in Zoho CRM v3."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.put(
                f"{self.domain}/crm/v3/Contacts/{external_contact_id}",
                headers={"Authorization": f"Zoho-oauthtoken {access_token}"},
                json={"data": [{"Lead_Status": stage}]},
            )
            resp.raise_for_status()
