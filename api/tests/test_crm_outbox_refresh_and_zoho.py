"""Phase 2 Tests: CRM OAuth Token Refresh in Outbox Worker & Live ZohoProvider."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from api.app.core.security import decrypt_crm_credentials, encrypt_crm_credentials
from api.app.db.session import SessionLocal
from api.app.models.crm_sync import CRMConnection, CRMSyncOutbox
from api.app.models.tenant import Tenant
from api.app.services.integrations.outbox_worker import (
    enqueue_crm_outbox,
    get_crm_provider,
    process_outbox_batch,
)
from api.app.services.integrations.zoho import ZohoProvider


@pytest.mark.asyncio
async def test_outbox_refreshes_expired_token_on_401_and_marks_needs_reauth_on_fail() -> None:
    tenant_id = f"tenant-ref-{uuid.uuid4().hex[:6]}"
    ciphertext, fp = encrypt_crm_credentials(
        tenant_id,
        "hubspot",
        {"access_token": "expired_tok", "refresh_token": "valid_ref_tok"},
    )

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="Refresh Plumbing", status="active"))
        db.flush()
        conn = CRMConnection(
            tenant_id=tenant_id,
            provider="hubspot",
            status="connected",
            token_ciphertext=ciphertext,
            key_fingerprint=fp,
        )
        db.add(conn)
        db.flush()
        conn_id = conn.id
        enqueue_crm_outbox(
            db=db,
            tenant_id=tenant_id,
            entity="contact",
            internal_id="c-1",
            op="upsert",
            payload={"name": "Alice", "phone": "+15125550101"},
        )
        db.commit()

        # Mock provider: first call raises 401, refresh_tokens returns new token, retry succeeds
        fake_provider = MagicMock()
        req = httpx.Request("POST", "https://api.hubapi.com/crm/v3/objects/contacts")
        resp_401 = httpx.Response(401, request=req)
        fake_provider.upsert_contact = AsyncMock(
            side_effect=[
                httpx.HTTPStatusError("401 Unauthorized", request=req, response=resp_401),
                "hs-ext-999",
            ]
        )
        fake_provider.refresh_tokens = AsyncMock(
            return_value={
                "access_token": "fresh_tok_2",
                "refresh_token": "ref_2",
                "expires_in": 1800,
            }
        )

        with patch(
            "api.app.services.integrations.outbox_worker.get_crm_provider",
            return_value=fake_provider,
        ):
            res = await process_outbox_batch(db=db, tenant_id=tenant_id)
            assert res["succeeded"] == 1
            assert res["failed"] == 0

        db.refresh(conn)
        updated_creds = decrypt_crm_credentials(tenant_id, "hubspot", conn.token_ciphertext)
        assert isinstance(updated_creds, dict)
        assert updated_creds["access_token"] == "fresh_tok_2"

        # Now test failed refresh -> conn.status == "needs_reauth"
        enqueue_crm_outbox(
            db=db,
            tenant_id=tenant_id,
            entity="contact",
            internal_id="c-2",
            op="upsert",
            payload={"name": "Bob", "phone": "+15125550102"},
        )
        db.commit()

        fake_provider_fail = MagicMock()
        fake_provider_fail.upsert_contact = AsyncMock(
            side_effect=httpx.HTTPStatusError("401 Unauthorized", request=req, response=resp_401)
        )
        fake_provider_fail.refresh_tokens = AsyncMock(side_effect=RuntimeError("revoked"))

        with patch(
            "api.app.services.integrations.outbox_worker.get_crm_provider",
            return_value=fake_provider_fail,
        ):
            res2 = await process_outbox_batch(db=db, tenant_id=tenant_id)
            assert res2["failed"] == 1

        conn_reloaded = db.get(CRMConnection, conn_id)
        assert conn_reloaded is not None
        assert conn_reloaded.status == "needs_reauth"
        assert db.query(CRMSyncOutbox).filter_by(tenant_id=tenant_id, status="done").count() == 1


@pytest.mark.asyncio
async def test_zoho_provider_wiring_and_http_calls() -> None:
    provider = get_crm_provider("zoho")
    assert isinstance(provider, ZohoProvider)

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"data": [{"details": {"id": "zoho-123"}}]}

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.post = AsyncMock(return_value=mock_resp)

    with patch("api.app.services.integrations.zoho.httpx.AsyncClient", return_value=mock_client):
        cid = await provider.upsert_contact(
            "zoho-tok", {"name": "Jane Doe", "phone": "+15125550155"}
        )
        assert cid == "zoho-123"
        call_id = await provider.log_call(
            "zoho-tok",
            {"direction": "inbound", "outcome": "completed", "summary": "Booked"},
            external_contact_id="zoho-123",
        )
        assert call_id == "zoho-123"


@pytest.mark.asyncio
async def test_outbox_batch_claims_all_jobs_in_progress_before_executing() -> None:
    """All jobs in a batch must be committed as in_progress before the first job executes."""
    import uuid
    from datetime import UTC, datetime

    from api.app.core.security import encrypt_crm_credentials
    from api.app.db.session import SessionLocal
    from api.app.models.crm_sync import CRMConnection, CRMSyncOutbox
    from api.app.models.tenant import Tenant
    from api.app.services.integrations.outbox_worker import process_outbox_batch

    tenant_id = f"tenant-claim-{uuid.uuid4().hex[:6]}"
    now = datetime.now(UTC)
    ct, fp = encrypt_crm_credentials(tenant_id, "zoho", {"access_token": "tok-1"})

    with SessionLocal() as db:
        db.add(Tenant(id=tenant_id, name="Claim Plumbing", status="active"))
        conn = CRMConnection(
            tenant_id=tenant_id,
            provider="zoho",
            status="connected",
            token_ciphertext=ct,
            key_fingerprint=fp,
        )
        db.add(conn)
        db.flush()
        j1 = CRMSyncOutbox(
            tenant_id=tenant_id,
            connection_id=conn.id,
            entity="contact",
            internal_id="c-1",
            op="upsert",
            payload={"name": "A", "phone": "+15125550001"},
            status="queued",
            next_attempt_at=now,
            created_at=now,
        )
        j2 = CRMSyncOutbox(
            tenant_id=tenant_id,
            connection_id=conn.id,
            entity="contact",
            internal_id="c-2",
            op="upsert",
            payload={"name": "B", "phone": "+15125550002"},
            status="queued",
            next_attempt_at=now,
            created_at=now,
        )
        db.add_all([j1, j2])
        db.commit()
        j2_id = j2.id

        observed_j2_status_during_j1: list[str] = []

        class FakeProvider:
            async def upsert_contact(self, access_token: str, contact_data: dict[str, str]) -> str:
                if contact_data.get("name") == "A":
                    with SessionLocal() as other_db:
                        row2 = other_db.get(CRMSyncOutbox, j2_id)
                        assert row2 is not None
                        observed_j2_status_during_j1.append(row2.status)
                return f"ext-{contact_data.get('name')}"

        with patch(
            "api.app.services.integrations.outbox_worker.get_crm_provider",
            return_value=FakeProvider(),
        ):
            res = await process_outbox_batch(db, batch_size=10, tenant_id=tenant_id)
            assert res["succeeded"] == 2
            assert observed_j2_status_during_j1 == ["in_progress"]
