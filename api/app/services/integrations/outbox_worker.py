"""Transactional CRM Outbox Processor & Background Worker per SRS Addendum v1.1 Section 3.4."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from api.app.core.security import decrypt_crm_credentials, encrypt_crm_credentials
from api.app.models.crm_sync import CRMConnection, CRMEntityLink, CRMSyncOutbox
from api.app.services.integrations.gohighlevel import HighLevelProvider
from api.app.services.integrations.hubspot import HubSpotProvider
from api.app.services.integrations.pipedrive import PipedriveProvider
from api.app.services.integrations.zoho import ZohoProvider

logger = logging.getLogger("vedavoice.integrations.outbox_worker")


def enqueue_crm_outbox(
    db: Session,
    tenant_id: str,
    entity: str,
    internal_id: str,
    op: str,
    payload: dict[str, Any],
) -> list[CRMSyncOutbox]:
    """Atomically enqueue outbox jobs for all active CRM connections for a tenant."""
    connections = db.scalars(
        select(CRMConnection).where(
            CRMConnection.tenant_id == tenant_id,
            CRMConnection.status == "connected",
        )
    ).all()

    enqueued: list[CRMSyncOutbox] = []
    now = datetime.now(UTC)

    for conn in connections:
        job = CRMSyncOutbox(
            tenant_id=tenant_id,
            connection_id=conn.id,
            entity=entity,
            internal_id=internal_id,
            op=op,
            payload=payload,
            attempt=0,
            next_attempt_at=now,
            status="queued",
            created_at=now,
        )
        db.add(job)
        enqueued.append(job)

    db.flush()
    return enqueued


def get_crm_provider(provider_name: str) -> Any:
    """Resolve CrmProvider protocol implementation."""
    norm = provider_name.lower().strip()
    if norm == "hubspot":
        return HubSpotProvider()
    if norm in ("gohighlevel", "ghl", "leadconnector"):
        return HighLevelProvider()
    if norm == "pipedrive":
        return PipedriveProvider()
    if norm == "zoho":
        return ZohoProvider()
    raise NotImplementedError(f"CrmProvider '{provider_name}' not yet supported.")


def _is_token_expired(token_set: dict[str, Any], now: datetime) -> bool:
    exp = token_set.get("expires_at")
    if isinstance(exp, int | float):
        return float(exp) <= (now.timestamp() + 60.0)
    if isinstance(exp, str) and exp.strip():
        try:
            exp_dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
            return exp_dt <= (now + timedelta(seconds=60))
        except Exception:
            return False
    return False


def _is_unauthorized_error(err: Exception) -> bool:
    resp = getattr(err, "response", None)
    if resp is not None and getattr(resp, "status_code", None) == 401:
        return True
    msg = str(err).lower()
    return "401" in msg or "unauthorized" in msg or "expired" in msg


async def _refresh_and_persist_tokens(
    provider: Any, conn: CRMConnection, token_set: dict[str, Any], now: datetime
) -> str:
    refresh_tok = str(token_set.get("refresh_token") or "").strip()
    if not refresh_tok or not hasattr(provider, "refresh_tokens"):
        raise ValueError("Missing refresh_token for expired CRM connection")
    new_tokens = await provider.refresh_tokens(refresh_tok)
    merged = {**token_set, **new_tokens}
    if "expires_in" in new_tokens:
        try:
            merged["expires_at"] = now.timestamp() + float(new_tokens["expires_in"])
        except Exception:
            pass
    ciphertext, fingerprint = encrypt_crm_credentials(conn.tenant_id, conn.provider, merged)
    conn.token_ciphertext = ciphertext
    conn.key_fingerprint = fingerprint
    conn.updated_at = now
    return str(merged.get("access_token") or "")


async def _execute_outbox_job(
    provider: Any, access_token: str, job: CRMSyncOutbox, conn: CRMConnection, db: Session
) -> None:
    if job.op == "upsert" and job.entity == "contact":
        external_id = await provider.upsert_contact(access_token, job.payload)
        link = db.scalar(
            select(CRMEntityLink).where(
                CRMEntityLink.tenant_id == job.tenant_id,
                CRMEntityLink.provider == conn.provider,
                CRMEntityLink.entity == "contact",
                CRMEntityLink.internal_id == job.internal_id,
            )
        )
        if not link:
            db.add(
                CRMEntityLink(
                    tenant_id=job.tenant_id,
                    provider=conn.provider,
                    entity="contact",
                    internal_id=job.internal_id,
                    external_id=external_id,
                    updated_at=datetime.now(UTC),
                )
            )
        else:
            link.external_id = external_id
            link.updated_at = datetime.now(UTC)

    elif job.op == "log_call" and job.entity == "call":
        contact_internal_id = job.payload.get("contact_id")
        external_contact_id: str | None = None
        if contact_internal_id:
            link = db.scalar(
                select(CRMEntityLink).where(
                    CRMEntityLink.tenant_id == job.tenant_id,
                    CRMEntityLink.provider == conn.provider,
                    CRMEntityLink.entity == "contact",
                    CRMEntityLink.internal_id == contact_internal_id,
                )
            )
            if link:
                external_contact_id = link.external_id

        external_call_id = await provider.log_call(
            access_token, job.payload, external_contact_id=external_contact_id
        )
        db.add(
            CRMEntityLink(
                tenant_id=job.tenant_id,
                provider=conn.provider,
                entity="call",
                internal_id=job.internal_id,
                external_id=external_call_id,
                updated_at=datetime.now(UTC),
            )
        )

    elif job.op == "set_stage" and job.entity == "contact":
        link = db.scalar(
            select(CRMEntityLink).where(
                CRMEntityLink.tenant_id == job.tenant_id,
                CRMEntityLink.provider == conn.provider,
                CRMEntityLink.entity == "contact",
                CRMEntityLink.internal_id == job.internal_id,
            )
        )
        if link:
            await provider.set_stage(
                access_token, link.external_id, stage=job.payload.get("stage", "new_lead")
            )


async def process_outbox_batch(
    db: Session, batch_size: int = 50, tenant_id: str | None = None
) -> dict[str, Any]:
    """Process pending outbox jobs with exponential backoff and dead-letter quarantine (FR-INT-3)."""
    now = datetime.now(UTC)

    stmt = select(CRMSyncOutbox).where(
        CRMSyncOutbox.status.in_(["queued", "failed"]),
        CRMSyncOutbox.next_attempt_at <= now,
    )
    if tenant_id:
        stmt = stmt.where(CRMSyncOutbox.tenant_id == tenant_id)

    stmt = stmt.order_by(CRMSyncOutbox.created_at.asc()).limit(batch_size)
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    jobs = db.scalars(stmt).all()

    if not jobs:
        return {"processed": 0, "succeeded": 0, "failed": 0, "dead": 0}

    # Claim the entire batch before committing so PostgreSQL SKIP LOCKED locks
    # are not released on the remaining queued rows after the first job commits.
    for job in jobs:
        job.status = "in_progress"
    db.commit()

    succeeded = 0
    failed = 0
    dead = 0

    for job in jobs:
        conn = db.scalar(select(CRMConnection).where(CRMConnection.id == job.connection_id))
        if not conn or conn.status != "connected":
            job.status = "failed"
            job.last_error = f"Connection {job.connection_id} inactive or revoked."
            failed += 1
            db.commit()
            continue

        try:
            # 1. Decrypt credentials with per-tenant AES-256-GCM vault & dual-read fallback
            decrypted = decrypt_crm_credentials(
                conn.tenant_id, conn.provider, conn.token_ciphertext
            )
            token_set = (
                decrypted if isinstance(decrypted, dict) else {"access_token": str(decrypted)}
            )
            access_token = token_set.get("access_token", "")

            provider = get_crm_provider(conn.provider)

            # 2. Proactive OAuth token refresh if expired
            if _is_token_expired(token_set, now) and token_set.get("refresh_token"):
                try:
                    access_token = await _refresh_and_persist_tokens(provider, conn, token_set, now)
                except Exception as ref_err:
                    conn.status = "needs_reauth"
                    conn.last_error = f"OAuth refresh failed: {ref_err}"
                    raise

            # 3. Execute operation with reactive 401 refresh-and-retry
            try:
                await _execute_outbox_job(provider, access_token, job, conn, db)
            except Exception as exec_err:
                if _is_unauthorized_error(exec_err) and token_set.get("refresh_token"):
                    try:
                        access_token = await _refresh_and_persist_tokens(
                            provider, conn, token_set, now
                        )
                    except Exception as ref_err:
                        conn.status = "needs_reauth"
                        conn.last_error = f"OAuth refresh failed: {ref_err}"
                        raise
                    await _execute_outbox_job(provider, access_token, job, conn, db)
                else:
                    raise

            # Success
            job.status = "done"
            job.last_error = None
            conn.last_sync_at = datetime.now(UTC)
            conn.last_error = None
            succeeded += 1

        except Exception as err:
            logger.error("Outbox job %s failed for %s (%s): %s", job.id, conn.provider, job.op, err)
            job.attempt += 1
            job.last_error = str(err)
            conn.last_error = str(err)

            # Exponential backoff (1s, 2s, 4s, 8s, 16s)
            if job.attempt >= 5:
                job.status = "dead"  # Move to Dead-Letter Queue (FR-INT-3)
                dead += 1
            else:
                backoff_delay = 2**job.attempt
                job.next_attempt_at = datetime.now(UTC) + timedelta(seconds=backoff_delay)
                job.status = "failed"
                failed += 1

        db.commit()

    return {
        "processed": len(jobs),
        "succeeded": succeeded,
        "failed": failed,
        "dead": dead,
    }


def get_outbox_stats(db: Session, tenant_id: str) -> dict[str, Any]:
    """Retrieve outbox queue health metrics and recent dead-letter items."""
    jobs = db.scalars(
        select(CRMSyncOutbox)
        .where(CRMSyncOutbox.tenant_id == tenant_id)
        .order_by(desc(CRMSyncOutbox.created_at))
        .limit(20)
    ).all()

    counts = {"queued": 0, "in_progress": 0, "done": 0, "failed": 0, "dead": 0}
    for j in jobs:
        if j.status in counts:
            counts[j.status] += 1

    return {
        "counts": counts,
        "recent_jobs": [
            {
                "id": j.id,
                "entity": j.entity,
                "op": j.op,
                "status": j.status,
                "attempt": j.attempt,
                "last_error": j.last_error,
                "created_at": j.created_at.isoformat(),
            }
            for j in jobs
        ],
    }
