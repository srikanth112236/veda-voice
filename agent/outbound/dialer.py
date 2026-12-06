"""LiveKit SIP Telephony Call Dispatcher for Speed-to-Lead Outbound Pipeline.

Adheres strictly to docs/IMPLEMENTATION.md Section 3.4.
"""

import asyncio
import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger("vedavoice.dialer")


def classify_sip_dial_error(exc: Exception) -> str:
    """Classify a LiveKit SIP dial exception into permanent ('invalid_number') or transient outcomes."""
    msg = str(exc).lower()
    if any(
        tok in msg
        for tok in (
            "404",
            "410",
            "604",
            "not found",
            "does not exist",
            "unallocated",
            "invalid number",
        )
    ):
        return "invalid_number"
    if "busy" in msg or "486" in msg or "600" in msg:
        return "busy"
    if "no answer" in msg or "no_answer" in msg or "480" in msg or "408" in msg or "timeout" in msg:
        return "no_answer"
    return "failed"


async def trigger_instant_outbound_call(
    lk_api: Any,
    tenant_id: str,
    lead_phone: str,
    caller_id: str,
    trunk_id: str,
    lead_metadata: dict[str, Any] | None = None,
    on_dial_failure: Callable[[str], Any] | None = None,
) -> str:
    """Trigger instant outbound call via LiveKit Agent Dispatch and SIP Participant."""
    metadata = lead_metadata or {}
    room_name = str(metadata.get("call_id") or f"out-{tenant_id[:8]}-{uuid.uuid4().hex[:8]}")
    meta_json = json.dumps(metadata)

    # 1. Dispatch Voice Agent Worker to Room
    if hasattr(lk_api, "agent_dispatch") and hasattr(lk_api.agent_dispatch, "create_dispatch"):
        try:
            import livekit.api as lk_models

            req = lk_models.CreateAgentDispatchRequest(
                agent_name="receptionist",
                room=room_name,
                metadata=meta_json,
            )
            await lk_api.agent_dispatch.create_dispatch(req)
            logger.info("Agent dispatch created for room %s (tenant %s)", room_name, tenant_id)
        except Exception as e:
            logger.warning("LiveKit create_dispatch warning or mock: %s", e)

    # 2. Ring Lead via SIP Trunk
    sip_call_id = f"sip-{uuid.uuid4().hex[:12]}"
    if hasattr(lk_api, "sip") and hasattr(lk_api.sip, "create_sip_participant"):
        try:
            import livekit.api as lk_models

            participant = await lk_api.sip.create_sip_participant(
                lk_models.CreateSIPParticipantRequest(
                    sip_trunk_id=trunk_id,
                    sip_call_to=lead_phone,
                    sip_number=caller_id,
                    room_name=room_name,
                    participant_identity=f"lead-{lead_phone}",
                    wait_until_answered=True,
                )
            )
            sip_call_id = getattr(participant, "sip_call_id", sip_call_id)
            logger.info("SIP participant created: sip_call_id=%s for %s", sip_call_id, lead_phone)
        except Exception as e:
            outcome = classify_sip_dial_error(e)
            logger.warning("LiveKit create_sip_participant failed (%s): %s", outcome, e)
            if on_dial_failure is not None:
                try:
                    res = on_dial_failure(outcome)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception as cb_err:
                    logger.debug("on_dial_failure callback error: %s", cb_err)

    return sip_call_id


def resolve_outbound_branch_and_script(
    tenant_id: str,
    postal_code: str | None,
    db: Any,
) -> tuple[str, str, str]:
    """Resolve nearest branch phone caller ID, branch location_id, and campaign script."""
    from api.app.services.industry_packs import get_tenant_effective_pack
    from api.app.services.locations import resolve_location_for_caller

    loc = resolve_location_for_caller(tenant_id=tenant_id, db=db, postal_code=postal_code)
    caller_id = loc.phone if loc and loc.phone else ""
    loc_id = loc.id if loc else ""

    pack = get_tenant_effective_pack(tenant_id, db)
    outbound_scripts = pack.get("outbound_scripts", {})
    script = ""
    if outbound_scripts and isinstance(outbound_scripts, dict):
        script = next(iter(outbound_scripts.values()), "")

    return caller_id, loc_id, script


async def process_due_outbound_dispatches(
    db: Any,
    lk_api: Any = None,
    current_time: datetime | None = None,
    limit: int = 25,
    tenant_id: str | None = None,
) -> dict[str, int]:
    """Poll queued and due after-hours OutboundDispatch rows and dial via LiveKit SIP."""
    from sqlalchemy import select

    from api.app.core.config import settings
    from api.app.models.outbound import OutboundDispatch
    from api.app.services.compliance import evaluate_compliance_gate_v2

    now = current_time or datetime.now(UTC)
    stmt = select(OutboundDispatch).where(
        ((OutboundDispatch.status == "queued") & (OutboundDispatch.compliance_passed.is_(True)))
        | (
            (OutboundDispatch.status == "queued_after_hours")
            & (OutboundDispatch.scheduled_for.is_not(None))
            & (OutboundDispatch.scheduled_for <= now)
        )
    )
    if tenant_id is not None:
        stmt = stmt.where(OutboundDispatch.tenant_id == tenant_id)
    due_rows = db.scalars(stmt.order_by(OutboundDispatch.created_at.asc()).limit(limit)).all()

    dispatched = 0
    failed = 0
    skipped = 0

    for row in due_rows:
        if row.status == "queued_after_hours":
            verdict = evaluate_compliance_gate_v2(
                db=db,
                tenant_id=row.tenant_id,
                to_phone=row.to_phone,
                from_phone=row.from_phone,
                category="C" if row.purpose in ("call_triage", "speed_to_lead") else "B",
                purpose=row.purpose,
                current_time=now,
            )
            if not verdict.passed:
                if (
                    verdict.reason == "outside_calling_window"
                    and "scheduled_for" in verdict.details
                ):
                    try:
                        row.scheduled_for = datetime.fromisoformat(verdict.details["scheduled_for"])
                    except Exception:
                        pass
                    continue
                row.status = "skipped_compliance"
                row.skip_reason = verdict.reason
                row.compliance_passed = False
                row.compliance_verdict = verdict.to_dict()
                skipped += 1
                continue
            row.compliance_passed = True
            row.compliance_verdict = verdict.to_dict()

        dial_error_outcome: str | None = None

        def _on_fail(outcome: str) -> None:
            nonlocal dial_error_outcome
            dial_error_outcome = outcome

        meta = {
            "tenant_id": row.tenant_id,
            "call_id": row.call_id,
            "direction": "outbound",
            "purpose": row.purpose,
            "lead_id": row.lead_id,
        }
        await trigger_instant_outbound_call(
            lk_api=lk_api,
            tenant_id=row.tenant_id,
            lead_phone=row.to_phone,
            caller_id=row.from_phone,
            trunk_id=settings.LIVEKIT_SIP_OUTBOUND_TRUNK_ID,
            lead_metadata=meta,
            on_dial_failure=_on_fail,
        )
        if dial_error_outcome is not None:
            row.status = "failed"
            row.skip_reason = f"sip_{dial_error_outcome}"
            failed += 1
        else:
            row.status = "dispatched"
            row.dispatched_at = now
            dispatched += 1

    db.commit()
    return {"dispatched": dispatched, "failed": failed, "skipped": skipped}


if __name__ == "__main__":
    import signal

    logging.basicConfig(level=logging.INFO)
    stop_event = asyncio.Event()

    async def _run_dialer_worker(poll_interval_seconds: float = 5.0) -> None:
        from api.app.db.session import SessionLocal

        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:
                pass
        logger.info("Outbound dialer worker online and polling due dispatch jobs.")
        while not stop_event.is_set():
            try:
                with SessionLocal() as db:
                    await process_due_outbound_dispatches(db=db)
            except Exception as exc:
                logger.error("Dialer polling iteration error: %s", exc)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=poll_interval_seconds)
            except TimeoutError:
                pass

    asyncio.run(_run_dialer_worker())
