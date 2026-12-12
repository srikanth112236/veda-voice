"""Internal endpoints dedicated to LiveKit Voice Agent worker."""

import hmac
import json
import logging
import math
import os
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api.app.core.config import settings
from api.app.core.security import create_access_token, decode_access_token
from api.app.db.session import get_db
from api.app.models.call import Call
from api.app.models.demo import DemoSession
from api.app.models.subscription import Subscription, UsageRecord
from api.app.models.tenant import PhoneNumber, Tenant
from api.app.services.calendar.availability import AvailableSlotsResponse, compute_available_slots
from api.app.services.calendar.booking import (
    SlotUnavailableError,
    confirm_booking,
    hold_time_slot,
)
from api.app.services.calendar.booking import (
    cancel_booking as cancel_booking_service,
)
from api.app.services.crm_ingest import link_booking_to_crm, upsert_crm_contact_from_call
from api.app.services.demo_sessions import (
    DemoNotFoundError,
    build_agent_demo_config,
    end_demo_session,
    get_demo_session_by_id,
)
from api.app.services.integrations.google_sheets import sync_call_result_to_sheets
from api.app.services.integrations.sync_dispatcher import dispatch_all_crm_and_webhook_sync
from api.app.services.intelligence import extract_post_call_intelligence
from api.app.services.notifier import dispatch_call_notifications
from api.app.services.outbound import record_caller_opt_out
from api.app.services.qa_scoring import evaluate_call_qa

logger = logging.getLogger("vedavoice.internal")

router = APIRouter(prefix="/internal", tags=["internal"])


class InternalTenantConfigResponse(BaseModel):
    tenant_id: str
    business_name: str
    timezone: str
    hours: str
    agent_name: str
    greeting: str
    tone: str
    voice_id: str = "Alex"
    tts_model: str = "inworld/inworld-tts-1"
    recording_disclosure: bool = True
    bilingual_spanish_enabled: bool = False
    patience_cadence: str = "balanced"
    silence_timeout_ms: int = 500
    speech_barge_in: bool = True
    phonetic_glossary: list[dict[str, Any]] = Field(default_factory=list)
    service_cities: list[str] = Field(default_factory=list)
    services: list[str]
    pricing_policy: str
    pricing_details: dict[str, Any]
    faq: list[dict[str, Any]]
    emergency_keywords: list[str]
    emergency_advice: str
    transfer_number: str
    call_token: str
    max_call_duration_seconds: int = 600
    location_id: str | None = None
    location_name: str | None = None
    location_city: str | None = None
    location_hours: str | None = None
    location_code: str | None = None
    location_phone: str | None = None
    location_address: str | None = None
    location_territory_zips: list[str] = Field(default_factory=list)
    location_transfer_number: str | None = None
    location_emergency_phone: str | None = None
    location_parking_directions: str | None = None
    location_diagnostic_fee: str | None = None
    location_regional_license: str | None = None
    location_faq_overrides: list[dict[str, str]] = Field(default_factory=list)
    location_service_neighborhoods: list[str] = Field(default_factory=list)
    location_service_cities: list[str] = Field(default_factory=list)
    location_allows_out_of_area: bool = True
    location_extended_dispatch_surcharge: str = ""
    location_greeting_override: str = ""
    location_custom_instructions_override: str = ""
    location_pricing_mode_override: str = ""
    location_services_override: list[str] = Field(default_factory=list)
    industry_pack_slug: str | None = None
    industry_pack_prompt: str | None = None
    industry_pack_intake_schema: dict[str, Any] = Field(default_factory=dict)
    custom_instructions: str = ""
    do_rules: list[str] = Field(default_factory=list)
    dont_rules: list[str] = Field(default_factory=list)
    objection_handlers: list[dict[str, Any]] = Field(default_factory=list)
    strict_grounding: bool = False
    unknown_fallback_script: str = ""
    escalation_rules: list[dict[str, Any]] = Field(default_factory=list)


class CallStartRequest(BaseModel):
    dialed_number: str
    caller_number: str = ""
    call_id: str
    direction: str = "inbound"  # "inbound" | "outbound"
    allow_overflow: bool = False
    tenant_id: str | None = None


class CallTurnRequest(BaseModel):
    call_id: str
    role: str
    text: str
    time: str | None = None


class CallStartResponse(BaseModel):
    allow: bool
    reason: str  # "approved", "tenant_concurrency_exceeded", "global_concurrency_exceeded", "tenant_suspended", "quota_exceeded"
    overload_action: str  # "proceed", "busy_callback_message", "reject"
    message: str | None = None
    call_id: str
    tenant_id: str
    call_token: str | None = None
    config: InternalTenantConfigResponse | None = None
    active_tenant_concurrency: int
    max_tenant_concurrency: int
    active_global_concurrency: int
    max_global_concurrency: int


class CallCompletionPayload(BaseModel):
    call_id: str
    dialed_number: str
    caller_number: str
    started_at: str
    ended_at: str | None = None
    duration_s: float
    outcome: str
    turn_count: int = 0
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0
    eou_p50_ms: float = 0.0
    eou_p95_ms: float = 0.0
    ttft_p50_ms: float = 0.0
    ttft_p95_ms: float = 0.0
    ttfb_p50_ms: float = 0.0
    ttfb_p95_ms: float = 0.0
    turn_latencies_ms: list[float] = []
    llm_prompt_tokens: int = 0
    llm_completion_tokens: int = 0
    tts_characters: int = 0
    recording_url: str | None = None
    recording_duration_s: float = 0.0
    recording_channels: int = 2
    recording_status: str = "not_recorded"
    tags: list[str] = []
    message: dict[str, Any] | None = None
    transcript: list[dict[str, Any]] = []


def _build_tenant_config(
    tenant: Tenant,
    call_id: str = "",
    max_duration_s: int = 600,
    location: Any | None = None,
    db: Session | None = None,
) -> InternalTenantConfigResponse:
    profile = tenant.agent_profile
    token_claims: dict[str, Any] = {
        "sub": "livekit-agent",
        "role": "agent",
        "tenant_id": tenant.id,
    }
    if call_id:
        token_claims["call_id"] = call_id
    if location and getattr(location, "id", None):
        token_claims["location_id"] = location.id
    token = create_access_token(token_claims)

    voice_id = getattr(profile, "voice_id", None) or "Alex"
    if voice_id in ("Arcana", "Luna", "Orion", "Astra"):
        tts_model = "rime/arcana"
    elif voice_id in ("Asteria", "Luna-Aura", "Orpheus", "Arcas"):
        tts_model = "deepgram/aura"
    else:
        tts_model = "inworld/inworld-tts-1"

    rec_disclosure = getattr(profile, "recording_disclosure", True)
    if rec_disclosure is None:
        rec_disclosure = True

    resolved_hours = (
        location.hours if location and getattr(location, "hours", None) else tenant.hours
    )
    resolved_tz = (
        location.timezone if location and getattr(location, "timezone", None) else tenant.timezone
    )
    resolved_transfer = (
        location.transfer_number
        if location and getattr(location, "transfer_number", None)
        else (profile.transfer_number if profile else "")
    )

    pack_slug: str | None = None
    pack_prompt: str | None = None
    pack_intake_schema: dict[str, Any] = {}
    if db:
        try:
            from api.app.services.industry_packs import (
                compile_tenant_prompt,
                get_tenant_effective_pack,
            )

            pack_data = get_tenant_effective_pack(tenant.id, db)
            if pack_data and pack_data.get("pack_slug"):
                pack_slug = pack_data["pack_slug"]
                pack_prompt = compile_tenant_prompt(tenant.id, db)
                pack_intake_schema = pack_data.get("intake_schema", {}) or {}
        except Exception as e:
            logger.debug("Could not resolve industry pack for %s: %s", tenant.id, e)

    return InternalTenantConfigResponse(
        tenant_id=tenant.id,
        business_name=tenant.name,
        timezone=resolved_tz,
        hours=resolved_hours,
        agent_name=profile.agent_name if profile else "receptionist",
        greeting=profile.greeting if profile else f"Thanks for calling {tenant.name}.",
        tone=profile.tone if profile else "direct",
        voice_id=voice_id,
        tts_model=tts_model,
        recording_disclosure=rec_disclosure,
        bilingual_spanish_enabled=bool(getattr(profile, "bilingual_spanish_enabled", False))
        if profile
        else False,
        patience_cadence=(getattr(profile, "patience_cadence", None) or "balanced")
        if profile
        else "balanced",
        silence_timeout_ms=int(getattr(profile, "silence_timeout_ms", 500) or 500)
        if profile
        else 500,
        speech_barge_in=True
        if (not profile or getattr(profile, "speech_barge_in", None) is None)
        else bool(profile.speech_barge_in),
        phonetic_glossary=(getattr(profile, "phonetic_glossary", None) or []) if profile else [],
        service_cities=(getattr(profile, "service_cities", None) or []) if profile else [],
        services=profile.services if profile else [],
        pricing_policy=profile.pricing_policy if profile else "diagnostic_fee_only",
        pricing_details=profile.pricing_details if profile else {},
        faq=profile.faq if profile else [],
        emergency_keywords=profile.emergency_keywords if profile else [],
        emergency_advice=profile.emergency_advice if profile else "",
        transfer_number=resolved_transfer,
        call_token=token,
        max_call_duration_seconds=max_duration_s,
        location_id=location.id if location else None,
        location_name=location.name if location else None,
        location_city=location.city if location else None,
        location_hours=resolved_hours if location else None,
        location_code=location.code if location else None,
        location_phone=location.phone if location else None,
        location_address=f"{location.address_line1}, {location.city}, {location.state} {location.postal_code}".strip(
            ", "
        )
        if location
        else None,
        location_territory_zips=location.service_territory_zips if location else [],
        location_transfer_number=location.transfer_number if location else None,
        location_emergency_phone=location.emergency_phone if location else None,
        location_parking_directions=getattr(location, "parking_directions", None)
        if location
        else None,
        location_diagnostic_fee=getattr(location, "diagnostic_fee", None) if location else None,
        location_regional_license=getattr(location, "regional_license_number", None)
        if location
        else None,
        location_faq_overrides=getattr(location, "faq_overrides", []) or [] if location else [],
        location_service_neighborhoods=getattr(location, "service_neighborhoods", []) or []
        if location
        else [],
        location_service_cities=getattr(location, "service_cities", []) or [] if location else [],
        location_allows_out_of_area=getattr(location, "allows_out_of_area_dispatch", True)
        if location
        else True,
        location_extended_dispatch_surcharge=getattr(location, "extended_dispatch_surcharge", "")
        or ""
        if location
        else "",
        location_greeting_override=(getattr(location, "greeting_override", "") or "")
        if location
        else "",
        location_custom_instructions_override=(
            getattr(location, "custom_instructions_override", "") or ""
        )
        if location
        else "",
        location_pricing_mode_override=(getattr(location, "pricing_mode_override", "") or "")
        if location
        else "",
        location_services_override=(getattr(location, "services_override", []) or [])
        if location
        else [],
        industry_pack_slug=pack_slug,
        industry_pack_prompt=pack_prompt,
        industry_pack_intake_schema=pack_intake_schema,
        custom_instructions=(getattr(profile, "custom_instructions", "") or "") if profile else "",
        do_rules=(getattr(profile, "do_rules", None) or []) if profile else [],
        dont_rules=(getattr(profile, "dont_rules", None) or []) if profile else [],
        objection_handlers=(getattr(profile, "objection_handlers", None) or []) if profile else [],
        strict_grounding=bool(getattr(profile, "strict_grounding", False)) if profile else False,
        unknown_fallback_script=(getattr(profile, "unknown_fallback_script", "") or "")
        if profile
        else "",
        escalation_rules=(getattr(profile, "escalation_rules", None) or []) if profile else [],
    )


def _verify_internal_secret(
    x_internal_key: str | None = Header(None, alias="X-Internal-Key"),
    x_internal_secret: str | None = Header(None, alias="X-Internal-Secret"),
) -> None:
    """Verify service-to-service shared secret for internal worker endpoints."""
    expected = settings.INTERNAL_SIGNING_KEY
    provided = x_internal_secret or x_internal_key or ""
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid internal service key",
        )


@router.get(
    "/tenants/by-number/{e164}",
    response_model=InternalTenantConfigResponse,
    dependencies=[Depends(_verify_internal_secret)],
)
def resolve_tenant_by_number(e164: str, db: Session = Depends(get_db)) -> Any:
    """Resolve dialed phone number to active tenant and agent configuration."""
    clean_number = e164.strip()
    stmt = select(PhoneNumber).where(
        PhoneNumber.e164 == clean_number, PhoneNumber.status == "active"
    )
    phone = db.scalar(stmt)

    if not (phone and phone.tenant):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Phone number '{clean_number}' is not assigned to any active tenant",
        )

    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == phone.tenant.id))
    max_dur = 600
    if sub and not sub.allow_overage:
        rem_s = int(sub.total_available_minutes * 60)
        max_dur = min(600, max(30, rem_s))

    return _build_tenant_config(
        phone.tenant, max_duration_s=max_dur, location=phone.location, db=db
    )


@router.get(
    "/tenants/{tenant_id}",
    response_model=InternalTenantConfigResponse,
    dependencies=[Depends(_verify_internal_secret)],
)
def get_tenant_config_by_id(tenant_id: str, db: Session = Depends(get_db)) -> Any:
    """Resolve tenant configuration directly by tenant_id for distributed workers and outbound dialers."""
    clean_id = tenant_id.strip()
    tenant = db.scalar(select(Tenant).where(Tenant.id == clean_id, Tenant.status == "active"))
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant '{clean_id}' not found or not active",
        )

    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    max_dur = 600
    if sub and not sub.allow_overage:
        rem_s = int(sub.total_available_minutes * 60)
        max_dur = min(600, max(30, rem_s))

    return _build_tenant_config(tenant, max_duration_s=max_dur, db=db)


class CallerOptOutRequest(BaseModel):
    phone_number: str
    call_id: str | None = None
    reason: str = "opt_out"
    notes: str = "Opt-out requested during automated call"


@router.post("/calls/opt-out")
def handle_caller_opt_out(
    payload: CallerOptOutRequest,
    x_call_token: str | None = Header(None, alias="X-Call-Token"),
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Register caller opt-out into tenant suppression list using call-scoped token."""
    raw_token = x_call_token
    if not raw_token and authorization and authorization.startswith("Bearer "):
        raw_token = authorization.split("Bearer ", 1)[1]

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing call-scoped authentication token (X-Call-Token or Bearer)",
        )

    claims = decode_access_token(raw_token)
    if not claims or "tenant_id" not in claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired call token",
        )

    tenant_id = claims["tenant_id"]
    record = record_caller_opt_out(
        db=db,
        tenant_id=tenant_id,
        phone_number=payload.phone_number,
        reason=payload.reason,
        notes=payload.notes,
    )
    return {
        "success": True,
        "suppression_id": record.id,
        "tenant_id": tenant_id,
        "phone_number": record.phone_number,
        "status": "suppressed",
    }


class CallTransferRequest(BaseModel):
    call_id: str
    target_number: str
    reason: str = "caller_requested_human"
    priority: str = "normal"  # normal, emergency
    notes: str = ""
    whisper_briefing: str | None = None
    caller_name: str | None = None
    caller_phone: str | None = None
    service_address: str | None = None
    emergency_details: dict[str, Any] = Field(default_factory=dict)


@router.post("/calls/transfer")
async def handle_call_transfer(
    payload: CallTransferRequest,
    x_call_token: str | None = Header(None, alias="X-Call-Token"),
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Audit and update call session when transferred to a human specialist with optional emergency briefing and SMS dispatch."""
    raw_token = x_call_token
    if not raw_token and authorization and authorization.startswith("Bearer "):
        raw_token = authorization.split("Bearer ", 1)[1]

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing call-scoped authentication token (X-Call-Token or Bearer)",
        )

    claims = decode_access_token(raw_token)
    if not claims or "tenant_id" not in claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired call token",
        )

    tenant_id = claims["tenant_id"]

    # Locate active call record if present and update outcome
    call = db.scalar(select(Call).where(Call.call_id == payload.call_id))
    sms_dispatched = False
    if call:
        if call.tenant_id != tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant transfer forbidden"
            )
        call.outcome = "transferred"
        call.transfer_to_number = payload.target_number
        call.transferred_at = datetime.now(UTC)
        call.whisper_briefing = payload.whisper_briefing

        current_tags = list(call.tags or [])
        if "transferred" not in current_tags:
            current_tags.append("transferred")

        if payload.priority == "emergency":
            if "emergency_transfer" not in current_tags:
                current_tags.append("emergency_transfer")
            call.emergency_recipient_phone = payload.target_number
            call.emergency_alert_dispatched = True

            # Emitting CRM Timeline Event if Contact exists
            if call.contact_id:
                try:
                    from api.app.models.crm import ContactTimelineEvent

                    emergency_timeline = ContactTimelineEvent(
                        tenant_id=tenant_id,
                        contact_id=call.contact_id,
                        event_type="emergency_escalated",
                        title=f"Emergency Escalation: {payload.reason}",
                        description=(
                            f"Bridged to on-call technician at {payload.target_number}. "
                            f"Briefing: {payload.whisper_briefing or 'Direct bridge'}."
                        ),
                        payload={
                            "call_id": payload.call_id,
                            "target_number": payload.target_number,
                            "reason": payload.reason,
                            "priority": payload.priority,
                            "whisper_briefing": payload.whisper_briefing,
                            "emergency_details": payload.emergency_details,
                        },
                        created_at=datetime.now(UTC),
                    )
                    db.add(emergency_timeline)
                except Exception as crm_err:
                    logger.debug("Failed to record emergency CRM timeline event: %s", crm_err)

            # High-Priority On-Call Technician SMS Dispatch
            try:
                from api.app.services.notifier import dispatch_emergency_transfer_alert

                cust_name = (
                    payload.caller_name or (call.contact.name if call.contact else "") or "Caller"
                )
                cust_phone = payload.caller_phone or call.caller_number or "Unverified"
                sms_dispatched = dispatch_emergency_transfer_alert(
                    tenant_id=tenant_id,
                    recipient_phone=payload.target_number,
                    customer_name=cust_name,
                    customer_phone=cust_phone,
                    reason=payload.reason,
                    whisper_briefing=payload.whisper_briefing or "",
                    service_address=payload.service_address or "",
                    call_id=payload.call_id,
                    db=db,
                )
            except Exception as sms_err:
                logger.warning("Could not dispatch emergency SMS alert: %s", sms_err)

        call.tags = current_tags
        db.commit()

        # Broadcast transfer event to live supervisor dashboard WebSockets
        try:
            from api.app.services.supervisor import supervisor_manager

            await supervisor_manager.broadcast_call_event(
                payload.call_id,
                {
                    "event": "call_transferred",
                    "call_id": payload.call_id,
                    "tenant_id": tenant_id,
                    "transfer_to": payload.target_number,
                    "reason": payload.reason,
                    "priority": payload.priority,
                    "whisper_briefing": payload.whisper_briefing,
                    "emergency_details": payload.emergency_details,
                    "emergency_alert_dispatched": sms_dispatched,
                    "timestamp": datetime.now(UTC).isoformat(),
                },
            )
        except Exception as b_err:
            logger.debug("Supervisor transfer broadcast notice: %s", b_err)

    return {
        "success": True,
        "call_id": payload.call_id,
        "tenant_id": tenant_id,
        "target_number": payload.target_number,
        "reason": payload.reason,
        "priority": payload.priority,
        "whisper_briefing": payload.whisper_briefing,
        "emergency_alert_dispatched": sms_dispatched or (payload.priority == "emergency"),
        "status": "transferred",
    }


@router.post("/calls/{call_id}/turn", dependencies=[Depends(_verify_internal_secret)])
async def record_call_turn(
    call_id: str,
    payload: CallTurnRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Record an incremental conversation turn and broadcast live to supervisor sockets."""
    turn_entry = {
        "role": payload.role,
        "text": payload.text,
        "time": payload.time or datetime.now(UTC).isoformat(),
    }
    call = db.scalar(select(Call).where((Call.call_id == call_id) | (Call.id == call_id)))
    turn_count = 1
    if call:
        current_transcript = list(call.transcript or [])
        current_transcript.append(turn_entry)
        call.transcript = current_transcript
        call.turn_count = len(current_transcript)
        turn_count = call.turn_count
        db.commit()

    # Broadcast to connected supervisor WebSockets
    try:
        from api.app.services.supervisor import supervisor_manager

        await supervisor_manager.broadcast_call_event(
            call_id,
            {
                "event": "call_turn",
                "call_id": call_id,
                "turn": turn_entry,
                "turn_count": turn_count,
                "transcript": call.transcript if call else [turn_entry],
            },
        )
    except Exception as e:
        logger.debug("Failed to broadcast supervisor turn event: %s", e)

    return {"status": "ok", "call_id": call_id, "turn_count": turn_count}


@router.post(
    "/calls/start",
    response_model=CallStartResponse,
    dependencies=[Depends(_verify_internal_secret)],
)
def start_call(payload: CallStartRequest, db: Session = Depends(get_db)) -> Any:
    """Evaluate capacity, check concurrency caps, and register active call session."""
    tenant: Tenant | None = None
    if payload.tenant_id:
        tenant = db.scalar(select(Tenant).where(Tenant.id == payload.tenant_id))

    if tenant is None:
        clean_number = payload.dialed_number.strip()
        phone = db.scalar(
            select(PhoneNumber).where(
                PhoneNumber.e164 == clean_number, PhoneNumber.status == "active"
            )
        )
        if phone and phone.tenant:
            tenant = phone.tenant
        else:
            fallback_tenant = db.scalar(
                select(Tenant).where(Tenant.status == "active").order_by(Tenant.created_at.asc())
            )
            if not fallback_tenant:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND, detail="No active tenant found"
                )
            tenant = fallback_tenant

    if tenant.status != "active":
        return CallStartResponse(
            allow=False,
            reason="tenant_suspended",
            overload_action="reject",
            message="This business line is currently suspended.",
            call_id=payload.call_id,
            tenant_id=tenant.id,
            active_tenant_concurrency=0,
            max_tenant_concurrency=tenant.max_concurrent_calls,
            active_global_concurrency=0,
            max_global_concurrency=settings.GLOBAL_MAX_CONCURRENT,
        )

    # 0. Check Tenant Subscription Status & Quota Gate
    sub = db.scalar(select(Subscription).where(Subscription.tenant_id == tenant.id))
    max_duration_seconds = 600

    if sub:
        # Check subscription status
        if sub.status in ("canceled", "past_due"):
            return CallStartResponse(
                allow=False,
                reason="tenant_suspended",
                overload_action="reject",
                message="This business line is currently suspended due to billing status.",
                call_id=payload.call_id,
                tenant_id=tenant.id,
                active_tenant_concurrency=0,
                max_tenant_concurrency=tenant.max_concurrent_calls,
                active_global_concurrency=0,
                max_global_concurrency=settings.GLOBAL_MAX_CONCURRENT,
            )

        # Check free trial expiration
        if sub.tier == "trial" and sub.is_trial_expired:
            return CallStartResponse(
                allow=False,
                reason="quota_exceeded",
                overload_action="reject",
                message="Your 14-day free trial or trial minute allocation has been exhausted. Please upgrade to continue receiving calls.",
                call_id=payload.call_id,
                tenant_id=tenant.id,
                active_tenant_concurrency=0,
                max_tenant_concurrency=tenant.max_concurrent_calls,
                active_global_concurrency=0,
                max_global_concurrency=settings.GLOBAL_MAX_CONCURRENT,
            )

        # Check plan minutes when overage is disabled
        if not sub.allow_overage:
            available_min = sub.total_available_minutes
            if available_min <= 0:
                return CallStartResponse(
                    allow=False,
                    reason="quota_exceeded",
                    overload_action="reject",
                    message="Included monthly call minutes are exhausted and overage is disabled for this account.",
                    call_id=payload.call_id,
                    tenant_id=tenant.id,
                    active_tenant_concurrency=0,
                    max_tenant_concurrency=tenant.max_concurrent_calls,
                    active_global_concurrency=0,
                    max_global_concurrency=settings.GLOBAL_MAX_CONCURRENT,
                )
            # Cap call duration to remaining minutes
            remaining_seconds = int(available_min * 60)
            max_duration_seconds = min(600, max(30, remaining_seconds))

    direction = payload.direction.lower()
    is_outbound = direction == "outbound"

    # Terminal call outcomes that are no longer active
    terminal_outcomes = [
        "completed",
        "message_taken",
        "abandoned",
        "transferred",
        "ended_by_agent",
        "silence_timeout",
        "max_duration_exceeded",
        "spam",
        "rejected",
        "failed",
        "voicemail_left",
        "no_answer",
        "busy",
        "skipped_compliance",
        "queued",
    ]

    # Stale call cutoff: telephony calls cannot exceed 15 minutes (max call duration is 10 minutes)
    now_utc = datetime.now(UTC)
    stale_cutoff = now_utc - timedelta(minutes=15)

    # Auto-reconcile stale calls older than 15 minutes to free line concurrency
    stale_dead_stmt = select(Call).where(
        Call.tenant_id == tenant.id,
        Call.ended_at.is_(None),
        Call.outcome.not_in(terminal_outcomes),
        Call.started_at < stale_cutoff,
    )
    stale_calls = db.scalars(stale_dead_stmt).all()
    if stale_calls:
        for sc in stale_calls:
            sc.ended_at = now_utc
            sc.outcome = "abandoned" if (sc.turn_count or 0) == 0 else "completed"
            sc_tags = list(sc.tags or [])
            if "auto_stale_reconciled" not in sc_tags:
                sc_tags.append("auto_stale_reconciled")
            sc.tags = sc_tags
        db.commit()

    # Concurrency calculations (exclude overflow_intake from primary active count)
    active_tenant_inbound = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.tenant_id == tenant.id,
                Call.ended_at.is_(None),
                Call.outcome.not_in([*terminal_outcomes, "overflow_intake"]),
                Call.direction == "inbound",
                Call.started_at >= stale_cutoff,
            )
        )
        or 0
    )

    active_tenant_overflow = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.tenant_id == tenant.id,
                Call.ended_at.is_(None),
                Call.outcome == "overflow_intake",
                Call.direction == "inbound",
                Call.started_at >= stale_cutoff,
            )
        )
        or 0
    )

    active_tenant_outbound = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.tenant_id == tenant.id,
                Call.ended_at.is_(None),
                Call.outcome.not_in(terminal_outcomes),
                Call.direction == "outbound",
                Call.started_at >= stale_cutoff,
            )
        )
        or 0
    )

    active_global_inbound = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.ended_at.is_(None),
                Call.outcome.not_in(terminal_outcomes),
                Call.direction == "inbound",
                Call.started_at >= stale_cutoff,
            )
        )
        or 0
    )

    active_global_outbound = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.ended_at.is_(None),
                Call.outcome.not_in(terminal_outcomes),
                Call.direction == "outbound",
                Call.started_at >= stale_cutoff,
            )
        )
        or 0
    )

    # 1. Tenant Concurrency Gate
    if is_outbound:
        tenant_cap = tenant.max_concurrent_outbound
        tenant_active = active_tenant_outbound
        global_cap = settings.GLOBAL_MAX_OUTBOUND
        global_active = active_global_outbound
    else:
        tenant_cap = tenant.max_concurrent_calls
        tenant_active = active_tenant_inbound
        global_cap = settings.GLOBAL_MAX_CONCURRENT
        global_active = active_global_inbound

    if tenant_active >= tenant_cap:
        # Overflow intake buffer (+5 slots) when enabled on inbound calls and global capacity allows
        if (
            not is_outbound
            and payload.allow_overflow
            and active_tenant_overflow < 5
            and global_active < global_cap
        ):
            now_ts = datetime.now(UTC)
            config = _build_tenant_config(tenant, payload.call_id, max_duration_s=120, db=db)
            call_token = create_access_token(
                {
                    "sub": "livekit-agent",
                    "role": "agent",
                    "tenant_id": tenant.id,
                    "call_id": payload.call_id,
                }
            )
            overflow_call = db.scalar(
                select(Call).where(
                    Call.tenant_id == tenant.id,
                    Call.call_id == payload.call_id,
                )
            )
            if not overflow_call:
                db.add(
                    Call(
                        tenant_id=tenant.id,
                        call_id=payload.call_id,
                        caller_number=payload.caller_number,
                        dialed_number=payload.dialed_number,
                        direction=direction,
                        started_at=now_ts,
                        outcome="overflow_intake",
                        tags=["busy_spike", "overflow_intake"],
                    )
                )
                db.commit()
            return CallStartResponse(
                allow=True,
                reason="overflow_intake",
                overload_action="intake_and_wait",
                message=(
                    f"All {tenant_cap} lines for {tenant.name} are busy right now, "
                    "but I can take your details and preferred date while we check for an open line."
                ),
                call_id=payload.call_id,
                tenant_id=tenant.id,
                call_token=call_token,
                config=config,
                active_tenant_concurrency=tenant_active,
                max_tenant_concurrency=tenant_cap,
                active_global_concurrency=global_active,
                max_global_concurrency=global_cap,
            )

        # Persist missed/busy call record so it surfaces in portal inbox for instant callback
        try:
            now_ts = datetime.now(UTC)
            busy_record = Call(
                tenant_id=tenant.id,
                call_id=payload.call_id,
                caller_number=payload.caller_number,
                dialed_number=payload.dialed_number,
                direction=direction,
                started_at=now_ts,
                ended_at=now_ts,
                duration_s=0.0,
                outcome="busy",
                urgency="urgent",
                tags=["busy_spike", "needs_callback"],
                message={
                    "name": "Incoming Caller",
                    "phone": payload.caller_number,
                    "message": f"All {tenant_cap} lines were occupied. Caller received busy notice with promised callback in minutes.",
                    "urgency": "urgent",
                },
            )
            db.add(busy_record)
            db.commit()
        except Exception as e:
            logger.warning("Could not persist busy call record: %s", e)
            db.rollback()

        return CallStartResponse(
            allow=False,
            reason="tenant_concurrency_exceeded",
            overload_action="busy_callback_message",
            message=(
                f"All {tenant_cap} lines for {tenant.name} are currently occupied. We have recorded your call and our coordinator will reach out to you shortly in a few minutes."
            ),
            call_id=payload.call_id,
            tenant_id=tenant.id,
            active_tenant_concurrency=tenant_active,
            max_tenant_concurrency=tenant_cap,
            active_global_concurrency=global_active,
            max_global_concurrency=global_cap,
        )

    # 2. Global Concurrency Gate
    if global_active >= global_cap:
        return CallStartResponse(
            allow=False,
            reason="global_concurrency_exceeded",
            overload_action="busy_callback_message",
            message="Platform voice capacity reached. Please hold or call back in a moment.",
            call_id=payload.call_id,
            tenant_id=tenant.id,
            active_tenant_concurrency=tenant_active,
            max_tenant_concurrency=tenant_cap,
            active_global_concurrency=global_active,
            max_global_concurrency=global_cap,
        )

    # 3. Register or Update In-Progress Call Record Atomically
    config = _build_tenant_config(
        tenant, payload.call_id, max_duration_s=max_duration_seconds, db=db
    )
    existing_call = db.scalar(
        select(Call).where(
            Call.tenant_id == tenant.id,
            Call.call_id == payload.call_id,
            Call.ended_at.is_(None),
        )
    )
    if existing_call:
        if payload.caller_number and existing_call.caller_number in (
            "LiveKit Console Caller",
            "WebRTC Browser Caller",
            "",
        ):
            existing_call.caller_number = payload.caller_number
        if payload.dialed_number and not existing_call.dialed_number:
            existing_call.dialed_number = payload.dialed_number
        existing_call.outcome = "in_progress"
        db.commit()
    else:
        in_progress_call = Call(
            tenant_id=tenant.id,
            location_id=config.location_id if config and config.location_id else None,
            call_id=payload.call_id,
            caller_number=payload.caller_number,
            dialed_number=payload.dialed_number,
            direction=direction,
            started_at=datetime.now(UTC),
            ended_at=None,
            duration_s=0.0,
            outcome="in_progress",
            urgency="normal",
            turn_count=0,
            latency_p50_ms=0.0,
            latency_p95_ms=0.0,
            turn_latencies_ms=[],
            transcript=[],
            message=None,
            tags=["in_progress", direction],
        )
        db.add(in_progress_call)
        db.commit()

    return CallStartResponse(
        allow=True,
        reason="approved",
        overload_action="proceed",
        message="Call session authorized and capacity reserved.",
        call_id=payload.call_id,
        tenant_id=tenant.id,
        call_token=config.call_token,
        config=config,
        active_tenant_concurrency=tenant_active + 1,
        max_tenant_concurrency=tenant_cap,
        active_global_concurrency=global_active + 1,
        max_global_concurrency=global_cap,
    )


@router.post("/calls/{call_id}/promote")
def promote_overflow_call(
    call_id: str,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Promote an overflow_intake call to in_progress once a tenant concurrency slot frees up."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    stale_cutoff = datetime.now(UTC) - timedelta(minutes=15)
    active_inbound = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.tenant_id == tenant_id,
                Call.direction == "inbound",
                Call.outcome == "in_progress",
                Call.started_at >= stale_cutoff,
            )
        )
        or 0
    )

    if active_inbound >= tenant.max_concurrent_calls:
        return {
            "promoted": False,
            "active_inbound": active_inbound,
            "max_concurrent_calls": tenant.max_concurrent_calls,
        }

    call_row = db.scalar(
        select(Call).where(
            Call.tenant_id == tenant_id,
            Call.call_id == call_id,
        )
    )
    if call_row and call_row.outcome == "overflow_intake":
        call_row.outcome = "in_progress"
        db.commit()

    return {
        "promoted": True,
        "active_inbound": active_inbound + 1,
        "max_concurrent_calls": tenant.max_concurrent_calls,
    }


@router.post("/calls/complete")
def save_call_record_from_agent(
    payload: CallCompletionPayload,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """Ingest completed call record from agent worker with call-scoped token verification."""
    token_data = _verify_agent_token(authorization)
    token_tenant_id: str | None = token_data.get("tenant_id")

    # Find existing in-progress call or look up tenant
    existing_call = db.scalar(
        select(Call).where((Call.call_id == payload.call_id) | (Call.id == payload.call_id))
    )

    if existing_call:
        # Cross-tenant security check: Agent token MUST match call's tenant_id
        if token_tenant_id and token_tenant_id != existing_call.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-tenant call completion forbidden",
            )
        tenant_id = existing_call.tenant_id
        call = existing_call
    else:
        # Backward compatibility if call was not registered via /calls/start
        target_tenant = None
        if token_tenant_id:
            target_tenant = db.scalar(select(Tenant).where(Tenant.id == token_tenant_id))
            if not target_tenant:
                target_tenant = db.scalar(select(Tenant).where(Tenant.name.ilike("%Apex%")))

        if not target_tenant and payload.dialed_number:
            phone = db.scalar(select(PhoneNumber).where(PhoneNumber.e164 == payload.dialed_number))
            if phone:
                target_tenant = phone.tenant

        if not target_tenant:
            target_tenant = db.scalar(
                select(Tenant).where(Tenant.status == "active").order_by(Tenant.created_at.asc())
            )

        if not target_tenant:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No tenant available to attribute call",
            )

        tenant_id = target_tenant.id
        call = Call(
            tenant_id=tenant_id,
            call_id=payload.call_id,
            caller_number=payload.caller_number,
            dialed_number=payload.dialed_number,
            direction="inbound",
            started_at=datetime.now(UTC),
        )
        db.add(call)

    # Determine urgency
    urgency = "normal"
    if payload.message and payload.message.get("urgency"):
        urgency = payload.message["urgency"].lower()
    elif "emergency" in payload.tags:
        urgency = "emergency"
    elif "urgent" in payload.tags:
        urgency = "urgent"

    def _parse_iso(s: str | None) -> datetime | None:
        if not s:
            return None
        try:
            return datetime.fromisoformat(s)
        except Exception:
            return datetime.now(UTC)

    started_dt = _parse_iso(payload.started_at) or call.started_at
    ended_dt = _parse_iso(payload.ended_at) or datetime.now(UTC)

    wall_duration_s = (
        round((ended_dt - started_dt).total_seconds(), 2)
        if payload.ended_at and ended_dt > started_dt
        else 0.0
    )
    transcript_span_s = 0.0
    turn_times: list[datetime] = []
    for entry in payload.transcript or []:
        t_raw = entry.get("time") if isinstance(entry, dict) else None
        if isinstance(t_raw, str) and t_raw:
            try:
                turn_times.append(datetime.fromisoformat(t_raw))
            except Exception:
                pass
    if len(turn_times) >= 2 and turn_times[-1] > turn_times[0]:
        transcript_span_s = round((turn_times[-1] - turn_times[0]).total_seconds(), 2)

    if payload.duration_s > 0:
        effective_duration_s = round(max(payload.duration_s, transcript_span_s), 2)
    else:
        effective_duration_s = round(max(wall_duration_s, transcript_span_s), 2)

    # Update call record and close active session (freeing concurrency slot)
    call.caller_number = payload.caller_number or call.caller_number
    call.dialed_number = payload.dialed_number or call.dialed_number
    call.started_at = started_dt
    call.ended_at = ended_dt
    call.duration_s = effective_duration_s
    call.outcome = (
        payload.outcome if payload.outcome not in ("in_progress", "active", "") else "completed"
    )
    call.urgency = urgency
    call.turn_count = payload.turn_count
    call.latency_p50_ms = payload.latency_p50_ms
    call.latency_p95_ms = payload.latency_p95_ms
    call.eou_p50_ms = payload.eou_p50_ms
    call.eou_p95_ms = payload.eou_p95_ms
    call.ttft_p50_ms = payload.ttft_p50_ms
    call.ttft_p95_ms = payload.ttft_p95_ms
    call.ttfb_p50_ms = payload.ttfb_p50_ms
    call.ttfb_p95_ms = payload.ttfb_p95_ms
    call.turn_latencies_ms = payload.turn_latencies_ms
    call.transcript = payload.transcript
    call.message = payload.message
    call.tags = [t for t in (payload.tags or []) if t not in ("in_progress", "active")]

    # Telecom minute resolution (Minute 60s rounding vs Exact Second Precision)
    sub = (
        db.scalar(select(Subscription).where(Subscription.tenant_id == call.tenant_id))
        if call.tenant_id
        else None
    )
    billing_increment = getattr(sub, "billing_increment", "minute") if sub else "minute"

    if billing_increment == "second":
        billable_minutes = (
            round(effective_duration_s / 60.0, 2) if effective_duration_s > 0 else 0.0
        )
    else:
        billable_minutes = (
            float(math.ceil(effective_duration_s / 60.0)) if effective_duration_s > 0 else 0.0
        )

    # Per-call COGS calculation
    stt_cost = (effective_duration_s / 60.0) * 0.0048
    llm_cost = ((payload.llm_prompt_tokens + payload.llm_completion_tokens) / 1_000_000.0) * 0.06
    tts_cost = (payload.tts_characters / 1_000_000.0) * 20.00
    carrier_cost = float(billable_minutes) * 0.0040
    estimated_cogs_usd = round(stt_cost + llm_cost + tts_cost + carrier_cost, 4)

    call.billable_minutes = billable_minutes
    call.llm_prompt_tokens = payload.llm_prompt_tokens
    call.llm_completion_tokens = payload.llm_completion_tokens
    call.tts_characters = payload.tts_characters
    call.estimated_cogs_usd = estimated_cogs_usd

    if payload.recording_url:
        call.recording_url = payload.recording_url
        call.recording_status = payload.recording_status or "completed"
    if payload.recording_duration_s > 0:
        call.recording_duration_s = payload.recording_duration_s
    call.recording_channels = payload.recording_channels

    # Automated Post-Call Intelligence and Sentiment Extraction
    intel = extract_post_call_intelligence(
        transcript=payload.transcript,
        outcome=payload.outcome,
        urgency=urgency,
    )
    call.sentiment_score = intel["sentiment_score"]
    call.sentiment_label = intel["sentiment_label"]
    call.lead_score = intel["lead_score"]
    call.lost_reason = intel["lost_reason"]
    call.key_objections = intel["key_objections"]

    # Automated Post-Call QA Rubric Evaluation & CSAT Prediction (Milestone M7b)
    tenant = (
        db.scalar(select(Tenant).where(Tenant.id == call.tenant_id)) if call.tenant_id else None
    )
    biz_name = tenant.name if tenant else "Our Business"
    agent_prof = getattr(tenant, "agent_profile", None) if tenant else None
    disclosure_needed = getattr(agent_prof, "recording_disclosure", True) if agent_prof else True

    qa_eval = evaluate_call_qa(
        transcript=payload.transcript,
        business_name=biz_name,
        recording_disclosure=disclosure_needed,
        message=payload.message,
        outcome=payload.outcome,
        urgency=urgency,
        latency_p50_ms=payload.latency_p50_ms,
        sentiment_label=intel["sentiment_label"],
    )
    call.qa_score = qa_eval["qa_score"]
    call.qa_rubric = qa_eval["rubric_breakdown"]
    call.qa_flags = qa_eval["qa_flags"]
    call.csat_score = qa_eval["csat_score"]
    call.csat_rationale = qa_eval["csat_rationale"]

    # Record minute usage in tenant subscription
    if call.tenant_id:
        sub = db.scalar(select(Subscription).where(Subscription.tenant_id == call.tenant_id))
        if sub:
            if sub.tier == "trial":
                sub.trial_minutes_used += float(billable_minutes)
            else:
                sub.used_minutes_this_cycle += float(billable_minutes)

            usage = UsageRecord(
                tenant_id=call.tenant_id,
                call_id=payload.call_id,
                duration_seconds=int(payload.duration_s),
                billable_minutes=float(billable_minutes),
                llm_prompt_tokens=payload.llm_prompt_tokens,
                llm_completion_tokens=payload.llm_completion_tokens,
                tts_characters=payload.tts_characters,
                estimated_cogs_usd=estimated_cogs_usd,
            )
            db.add(usage)

    # Multi-Tenant Native CRM Lead & Contact Ingestion Bridge (Phase 1)
    if call.tenant_id:
        call_id_str = call.call_id
        try:
            with db.begin_nested():
                upsert_crm_contact_from_call(
                    db=db,
                    tenant_id=call.tenant_id,
                    call=call,
                    payload_message=payload.message,
                )
            tenant_obj = db.get(Tenant, call.tenant_id)
            prof_obj = tenant_obj.agent_profile if tenant_obj else None
            if (
                prof_obj
                and getattr(prof_obj, "post_call_auto_quote_enabled", False)
                and call.caller_number
                and call.outcome not in ("booked", "appointment_confirmed")
                and any(
                    kw
                    in " ".join(
                        [
                            call.outcome or "",
                            " ".join(payload.tags or []),
                            str((payload.message or {}).get("issue", "")),
                        ]
                    ).lower()
                    for kw in ("quote", "estimate", "price", "pricing", "message_taken")
                )
            ):
                import secrets

                from api.app.models.quote_invoice import CustomerQuote

                caller_name = str(
                    (payload.message or {}).get("caller_name")
                    or (payload.message or {}).get("name")
                    or "Call Prospect"
                ).strip()
                issue_title = str(
                    (payload.message or {}).get("issue") or "Post-Call Service Estimate"
                ).strip()[:120]
                draft_quote = CustomerQuote(
                    tenant_id=call.tenant_id,
                    quote_number=f"QT-{secrets.token_hex(3).upper()}",
                    public_token=secrets.token_urlsafe(18),
                    customer_name=caller_name,
                    customer_phone=call.caller_number,
                    title=issue_title or "Post-Call Service Estimate",
                    notes=f"Auto-drafted from call {call.call_id}.",
                    line_items=[],
                    subtotal_cents=0,
                    tax_cents=0,
                    total_cents=0,
                    status="draft",
                )
                db.add(draft_quote)
        except Exception as err:
            logger.error(
                "Failed to upsert CRM contact for call %s: %s",
                call_id_str,
                err,
                exc_info=True,
            )

    db.commit()

    # Auto-queue compliance-gated callback on abandoned/busy inbound calls (15-min dedup)
    if (
        call.tenant_id
        and call.direction == "inbound"
        and call.outcome in ("abandoned", "busy")
        and call.caller_number
    ):
        try:
            from api.app.services.outbound import schedule_missed_call_callback

            schedule_missed_call_callback(
                db=db,
                tenant_id=call.tenant_id,
                caller_phone=call.caller_number,
                source_call_id=call.call_id,
            )
        except Exception as cb_err:
            logger.debug("Auto missed-call callback skipped: %s", cb_err)

    # Enqueue instant owner alert, Google Sheets writeback, and external CRM/webhook sync
    background_tasks.add_task(dispatch_call_notifications, payload.call_id)
    background_tasks.add_task(sync_call_result_to_sheets, payload.call_id)
    background_tasks.add_task(dispatch_all_crm_and_webhook_sync, payload.call_id)

    return {"status": "ok", "call_id": payload.call_id}


# ---------------------------------------------------------------------------
# Internal Voice Agent Calendar & Booking Endpoints (Milestone M3)
# ---------------------------------------------------------------------------


class CheckAvailabilityRequest(BaseModel):
    target_date: str  # YYYY-MM-DD
    duration_minutes: int = 60
    service_type: str = "general_appointment"
    postal_code: str | None = None
    location_id: str | None = None


class HoldSlotRequest(BaseModel):
    start_iso: str
    duration_minutes: int = 60
    service_type: str = "general_appointment"
    customer_name: str = "Prospective Customer"
    customer_phone: str = ""
    postal_code: str | None = None
    staff_id: str | None = None


class BookSlotRequest(BaseModel):
    start_iso: str
    duration_minutes: int = 60
    customer_name: str
    customer_phone: str
    customer_email: str | None = None
    service_type: str = "general_appointment"
    postal_code: str | None = None
    staff_id: str | None = None
    idempotency_key: str | None = None
    notes: str | None = None
    intake_details: dict[str, Any] = Field(default_factory=dict)


class CancelBookingRequest(BaseModel):
    booking_id: str


class RescheduleBookingRequest(BaseModel):
    booking_id: str
    new_start_iso: str
    notes: str | None = None


def _verify_agent_token(authorization: str | None) -> dict[str, Any]:
    """Verify call-scoped JWT token and extract claims."""
    if not (authorization and authorization.startswith("Bearer ")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header",
        )
    token = authorization.split(" ")[1]
    claims = decode_access_token(token)
    if not claims or claims.get("role") != "agent":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid agent token required for internal calendar tools",
        )
    return claims


@router.post("/calendar/availability", response_model=AvailableSlotsResponse)
def get_slot_availability(
    payload: CheckAvailabilityRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> Any:
    """Evaluate and return conflict-free bookable slots for target date."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    try:
        t_date = datetime.strptime(payload.target_date, "%Y-%m-%d").date()
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid target_date format. Expected YYYY-MM-DD",
        ) from err

    effective_loc_id = payload.location_id or claims.get("location_id")

    return compute_available_slots(
        tenant=tenant,
        target_date=t_date,
        db=db,
        service_duration_minutes=payload.duration_minutes,
        service_type=payload.service_type,
        postal_code=payload.postal_code,
        location_id=effective_loc_id,
    )


@router.post("/calendar/hold")
def hold_appointment_slot(
    payload: HoldSlotRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Acquire a temporary 5-minute hold on a slot during a call."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]
    call_id = claims.get("call_id", "live-call")

    try:
        slot_start = datetime.fromisoformat(payload.start_iso)
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid start_iso format"
        ) from err

    try:
        held = hold_time_slot(
            tenant_id=tenant_id,
            slot_start=slot_start,
            duration_minutes=payload.duration_minutes,
            call_id=call_id,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            service_type=payload.service_type,
            postal_code=payload.postal_code,
            staff_id=payload.staff_id,
            db=db,
        )
        return {
            "status": "held",
            "booking_id": held.id,
            "staff_id": held.staff_id,
            "start_at": held.start_at.isoformat(),
            "hold_expires_at": held.hold_expires_at.isoformat() if held.hold_expires_at else None,
        }
    except SlotUnavailableError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e


@router.post("/calendar/book")
def confirm_appointment_booking(
    payload: BookSlotRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Confirm appointment booking, generate Google Meet link, and record in calendar."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]
    call_id = claims.get("call_id")

    try:
        slot_start = datetime.fromisoformat(payload.start_iso)
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid start_iso format"
        ) from err

    # Construct auto-idempotency key if not passed
    idempotency_key = (
        payload.idempotency_key or f"{tenant_id}:{call_id or 'ext'}:{slot_start.isoformat()}"
    )

    try:
        booking = confirm_booking(
            tenant_id=tenant_id,
            slot_start=slot_start,
            duration_minutes=payload.duration_minutes,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            customer_email=payload.customer_email,
            service_type=payload.service_type,
            call_id=call_id,
            idempotency_key=idempotency_key,
            notes=payload.notes,
            postal_code=payload.postal_code,
            staff_id=payload.staff_id,
            intake_details=payload.intake_details,
            db=db,
        )

        # Multi-Tenant Native CRM Appointment Linkage (Phase 2)
        try:
            link_booking_to_crm(
                db=db,
                tenant_id=tenant_id,
                booking=booking,
                customer_phone=payload.customer_phone,
                customer_name=payload.customer_name,
                customer_email=payload.customer_email,
                service_type=payload.service_type,
                call_id=call_id,
                postal_code=payload.postal_code,
                intake_details=payload.intake_details,
            )
            db.commit()
        except Exception as err:
            logger.error(
                "Failed to link booking %s to CRM: %s",
                getattr(booking, "id", ""),
                err,
                exc_info=True,
            )

        staff_name = booking.staff.name if booking.staff is not None else None

        return {
            "status": "confirmed",
            "booking_id": booking.id,
            "staff_id": booking.staff_id,
            "staff_name": staff_name,
            "location_id": booking.location_id,
            "start_at": booking.start_at.isoformat(),
            "end_at": booking.end_at.isoformat(),
            "meet_link": booking.meet_link,
            "calendar_event_id": booking.calendar_event_id,
            "customer_name": booking.customer_name,
        }
    except SlotUnavailableError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e)) from e


@router.post("/calendar/cancel")
def cancel_appointment_booking(
    payload: CancelBookingRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cancel an appointment and delete external calendar event."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    try:
        cancelled = cancel_booking_service(
            booking_id=payload.booking_id,
            tenant_id=tenant_id,
            db=db,
        )
        return {"status": "cancelled", "booking_id": cancelled.id}
    except KeyError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found"
        ) from err


@router.post("/calendar/reschedule")
def reschedule_appointment_booking(
    payload: RescheduleBookingRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reschedule an existing appointment to a new start ISO datetime and sync calendar."""
    from datetime import timedelta

    from api.app.models.booking import Booking

    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    booking = db.scalar(
        select(Booking).where(
            Booking.id == payload.booking_id,
            Booking.tenant_id == tenant_id,
        )
    )
    if not booking:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    if booking.status in ("cancelled", "completed"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Booking is {booking.status} and cannot be rescheduled.",
        )

    try:
        new_start_dt = datetime.fromisoformat(payload.new_start_iso)
    except Exception as err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid new_start_iso datetime format.",
        ) from err

    if new_start_dt.tzinfo is None:
        from zoneinfo import ZoneInfo

        tenant_rec = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
        tz_name = tenant_rec.timezone if tenant_rec and tenant_rec.timezone else "America/Chicago"
        try:
            local_tz = ZoneInfo(tz_name)
        except Exception:
            local_tz = ZoneInfo("America/Chicago")
        new_start_dt = new_start_dt.replace(tzinfo=local_tz).astimezone(UTC)

    duration_min = 60
    if booking.start_at and booking.end_at:
        duration_min = max(15, int((booking.end_at - booking.start_at).total_seconds() / 60))
    new_end_dt = new_start_dt + timedelta(minutes=duration_min)

    conflict = db.scalar(
        select(Booking).where(
            Booking.tenant_id == tenant_id,
            Booking.id != booking.id,
            Booking.status.in_(["confirmed", "held"]),
            Booking.start_at < new_end_dt,
            Booking.end_at > new_start_dt,
        )
    )
    if conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Requested slot conflicts with another booking.",
        )

    from api.app.services.calendar.availability import _get_tenant_calendar_provider
    from api.app.services.calendar.booking import (
        SlotUnavailableError,
        assert_external_calendar_slot_free,
    )

    cal_provider, cal_id = _get_tenant_calendar_provider(tenant_id, db)
    try:
        assert_external_calendar_slot_free(cal_provider, cal_id, new_start_dt, new_end_dt)
    except SlotUnavailableError as ext_err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(ext_err),
        ) from ext_err

    booking.start_at = new_start_dt
    booking.end_at = new_end_dt
    booking.status = "confirmed"
    if payload.notes:
        booking.notes = f"{booking.notes or ''}\n[Rescheduled via Voice]: {payload.notes}".strip()

    if booking.calendar_event_id:
        try:
            from api.app.services.calendar.availability import _get_tenant_calendar_provider

            cal_provider, cal_id = _get_tenant_calendar_provider(tenant_id, db)
            if cal_provider and cal_id:
                cal_provider.update_event(
                    calendar_id=cal_id,
                    event_id=booking.calendar_event_id,
                    changes={"start": new_start_dt, "end": new_end_dt},
                )
        except Exception as cal_err:
            logger.warning("Calendar sync warning during voice reschedule: %s", cal_err)

    db.commit()
    db.refresh(booking)
    return {
        "status": "rescheduled",
        "booking_id": booking.id,
        "start_at": new_start_dt.isoformat(),
        "end_at": new_end_dt.isoformat(),
    }


class SendBookingLinkRequest(BaseModel):
    phone_number: str
    customer_name: str = "Valued Customer"


def send_self_serve_booking_link_sync(
    payload: SendBookingLinkRequest,
    authorization: str | None = None,
    db: Session | None = None,
) -> dict[str, Any]:
    """Send SMS containing tenant's Calendly or self-serve scheduling link directly to the caller."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    if db is None:
        from api.app.db.session import SessionLocal

        with SessionLocal() as session:
            return send_self_serve_booking_link_sync(payload, authorization, session)

    from api.app.models.booking import TenantIntegration

    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")

    # Look for tenant's configured Calendly link
    integration = db.scalar(
        select(TenantIntegration).where(
            TenantIntegration.tenant_id == tenant.id,
            TenantIntegration.provider == "calendly",
            TenantIntegration.status == "connected",
        )
    )
    if integration and integration.calendar_id and integration.calendar_id != "primary":
        booking_url = integration.calendar_id
    else:
        tenant_slug = tenant.name.lower().replace(" ", "-").replace("&", "and")
        booking_url = f"https://calendly.com/{tenant_slug}/service-visit"

    clean_name = payload.customer_name.strip() or "Valued Customer"
    msg_text = (
        f"Hi {clean_name}! Here is your direct link to schedule service with {tenant.name}: {booking_url}\n\n"
        f"Reply STOP to opt out."
    )

    from api.app.services.notifier import TelnyxSmsDispatcher

    sms_worker = TelnyxSmsDispatcher()
    sms_sent = sms_worker.send(payload.phone_number, msg_text)

    return {
        "success": True,
        "message": f"Scheduling link sent to {payload.phone_number}",
        "booking_url": booking_url,
        "phone_number": payload.phone_number,
        "sms_delivered": sms_sent,
    }


@router.post("/calendar/send-link")
def send_self_serve_booking_link_endpoint(
    payload: SendBookingLinkRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Endpoint for voice agent to text direct self-serve booking link to caller."""
    return send_self_serve_booking_link_sync(payload=payload, authorization=authorization, db=db)


class InternalKnowledgeSearchRequest(BaseModel):
    query: str
    top_k: int = 3
    confidence_threshold: float = 0.30
    location_id: str | None = None


class InternalTerritoryResolveRequest(BaseModel):
    query: str
    caller_phone: str | None = None
    postal_code: str | None = None


@router.post("/knowledge/search")
def internal_knowledge_search(
    payload: InternalKnowledgeSearchRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Internal RAG search endpoint for LiveKit voice agent lookup_business_info tool."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]
    loc_id = payload.location_id or claims.get("location_id")

    from api.app.services.knowledge import search_knowledge_base

    result = search_knowledge_base(
        db=db,
        tenant_id=tenant_id,
        query=payload.query,
        top_k=payload.top_k,
        confidence_threshold=payload.confidence_threshold,
        location_id=loc_id,
    )

    return result


@router.post("/territory/resolve")
def internal_territory_resolve(
    payload: InternalTerritoryResolveRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Internal smart geofencing and territory resolution for LiveKit voice agent.

    Supports exact postal code, wildcard zips, neighborhood names, cities, and out-of-area fallback.
    """
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    from api.app.models.location import Location, UnservedTerritoryLog

    clean_query = payload.query.strip()
    query_lower = clean_query.lower()

    # Extract any 5-digit zip code if present
    extracted_zip = payload.postal_code or None
    if not extracted_zip:
        m = re.search(r"\b\d{5}\b", clean_query)
        if m:
            extracted_zip = m.group(0)

    # 1. Fetch active locations for tenant
    active_locs = db.scalars(
        select(Location).where(Location.tenant_id == tenant_id, Location.is_active.is_(True))
    ).all()

    if not active_locs:
        return {
            "serviced": False,
            "is_out_of_area": True,
            "message": "No active service locations configured for this business.",
        }

    matched_loc: Location | None = None

    # Check 1: Postal code match
    if extracted_zip:
        for loc in active_locs:
            zips = loc.service_territory_zips or []
            if extracted_zip in zips or loc.postal_code == extracted_zip:
                matched_loc = loc
                break
            # Wildcard zip match (e.g. 787*)
            for z in zips:
                if z.endswith("*") and extracted_zip.startswith(z[:-1]):
                    matched_loc = loc
                    break
            if matched_loc:
                break

    # Check 2: Neighborhood & City match
    if not matched_loc:
        for loc in active_locs:
            # Check neighborhoods
            for n in getattr(loc, "service_neighborhoods", []) or []:
                if n and (n.lower() in query_lower or query_lower in n.lower()):
                    matched_loc = loc
                    break
            if matched_loc:
                break
            # Check cities
            for c in getattr(loc, "service_cities", []) or []:
                if c and (c.lower() in query_lower or query_lower in c.lower()):
                    matched_loc = loc
                    break
            if matched_loc:
                break
            # Check branch city/name
            if loc.city and loc.city.lower() in query_lower:
                matched_loc = loc
                break
            if loc.name and loc.name.lower() in query_lower:
                matched_loc = loc
                break

    # If direct match found:
    if matched_loc:
        msg = f"Service territory confirmed for {matched_loc.name}."
        if matched_loc.diagnostic_fee:
            msg += f" Standard diagnostic dispatch fee is {matched_loc.diagnostic_fee}."
        return {
            "serviced": True,
            "is_out_of_area": False,
            "location_id": matched_loc.id,
            "location_name": matched_loc.name,
            "location_code": matched_loc.code,
            "location_address": f"{matched_loc.address_line1}, {matched_loc.city}, {matched_loc.state} {matched_loc.postal_code}".strip(
                ", "
            ),
            "diagnostic_fee": matched_loc.diagnostic_fee or "",
            "parking_directions": matched_loc.parking_directions or "",
            "regional_license": matched_loc.regional_license_number or "",
            "transfer_number": matched_loc.transfer_number or "",
            "emergency_phone": matched_loc.emergency_phone or "",
            "message": msg,
        }

    # If no direct match: Check out-of-area dispatch fallback
    fallback_loc = next(
        (
            loc
            for loc in active_locs
            if getattr(loc, "allows_out_of_area_dispatch", True) and loc.is_primary
        ),
        next(
            (loc for loc in active_locs if getattr(loc, "allows_out_of_area_dispatch", True)),
            None,
        ),
    )

    if fallback_loc:
        surcharge = fallback_loc.extended_dispatch_surcharge or "$35"
        msg = (
            f"Your area is just outside our standard service boundary, but our {fallback_loc.name} "
            f"can dispatch with an extended territory surcharge of {surcharge}."
        )
        return {
            "serviced": True,
            "is_out_of_area": True,
            "location_id": fallback_loc.id,
            "location_name": fallback_loc.name,
            "location_code": fallback_loc.code,
            "location_address": f"{fallback_loc.address_line1}, {fallback_loc.city}, {fallback_loc.state} {fallback_loc.postal_code}".strip(
                ", "
            ),
            "extended_dispatch_surcharge": surcharge,
            "diagnostic_fee": fallback_loc.diagnostic_fee or "",
            "parking_directions": fallback_loc.parking_directions or "",
            "regional_license": fallback_loc.regional_license_number or "",
            "transfer_number": fallback_loc.transfer_number or "",
            "emergency_phone": fallback_loc.emergency_phone or "",
            "message": msg,
        }

    # Log unserved territory demand
    try:
        log_entry = UnservedTerritoryLog(
            tenant_id=tenant_id,
            caller_phone=payload.caller_phone or "",
            requested_location_raw=clean_query,
            postal_code=extracted_zip or "",
            notes="Inquiry outside all active branch boundaries with out-of-area dispatch disabled.",
        )
        db.add(log_entry)
        db.commit()
    except Exception as err:
        logger.error("Failed to log unserved territory: %s", err)

    return {
        "serviced": False,
        "is_out_of_area": True,
        "message": "We do not currently service this territory, but our dispatch team has logged the inquiry.",
    }


@router.post("/livekit/webhook")
async def handle_livekit_webhook(
    request: Request,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Receive live room and participant lifecycle events from LiveKit Cloud Webhooks."""
    raw_body = await request.body()
    body_str = raw_body.decode("utf-8")

    event_type = ""
    room_name = ""
    room_sid = ""
    participant_data: dict[str, Any] = {}

    # 1. Verify via LiveKit SDK WebhookReceiver when API keys are configured
    if settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET:
        if not authorization:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing LiveKit webhook Authorization header",
            )
        try:
            from livekit.api import TokenVerifier, WebhookReceiver

            receiver = WebhookReceiver(
                TokenVerifier(settings.LIVEKIT_API_KEY, settings.LIVEKIT_API_SECRET)
            )
            event = receiver.receive(body_str, authorization)
            event_type = getattr(event, "event", "")
            if hasattr(event, "room"):
                room_name = getattr(event.room, "name", "")
                room_sid = getattr(event.room, "sid", "")
            if hasattr(event, "participant"):
                p = event.participant
                participant_data = {
                    "identity": getattr(p, "identity", ""),
                    "attributes": dict(getattr(p, "attributes", {}) or {}),
                }
        except Exception as e:
            logger.warning("LiveKit Webhook signature validation failed: %s", e)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid LiveKit webhook signature",
            ) from e
    elif settings.ENVIRONMENT.lower() in ("prod", "production"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LiveKit webhook verification is not configured.",
        )
    elif body_str:
        # Local dev/test without LiveKit keys configured
        try:
            data = json.loads(body_str)
            event_type = data.get("event", "")
            room_info = data.get("room", {})
            room_name = room_info.get("name", "")
            room_sid = room_info.get("sid", "")
            participant_data = data.get("participant", {})
        except Exception:
            pass

    if not event_type:
        return {"status": "ignored", "reason": "empty_or_invalid_event"}

    logger.info("LiveKit Webhook received: event=%s room=%s", event_type, room_name)

    call_id = room_name or room_sid or f"livekit-{int(datetime.now(UTC).timestamp())}"
    lookup_keys = [k for k in [room_name, room_sid, call_id] if k]
    call = db.scalar(
        select(Call).where((Call.call_id.in_(lookup_keys)) | (Call.id.in_(lookup_keys)))
    )

    if event_type == "room_started":
        if not call:
            attrs = (
                participant_data.get("attributes", {}) if isinstance(participant_data, dict) else {}
            )
            tenant_id = attrs.get("tenant_id") if isinstance(attrs, dict) else None

            if not tenant_id:
                active_t = db.scalar(
                    select(Tenant)
                    .where(Tenant.status == "active")
                    .order_by(Tenant.created_at.asc())
                )
                tenant_id = active_t.id if active_t else "unassigned"

            call = Call(
                tenant_id=tenant_id,
                call_id=call_id,
                caller_number=attrs.get("caller_number", "") if isinstance(attrs, dict) else "",
                dialed_number=attrs.get("dialed_number", "") if isinstance(attrs, dict) else "",
                direction="inbound",
                started_at=datetime.now(UTC),
                outcome="in_progress",
                urgency="normal",
                tags=["livekit_webhook", "in_progress"],
            )
            db.add(call)
            db.commit()

    elif event_type in ("room_finished", "participant_left"):
        p_id = participant_data.get("identity", "") if isinstance(participant_data, dict) else ""
        # If an agent or supervisor leaves during participant_left, do not terminate caller session
        if event_type == "participant_left" and (
            p_id.startswith("agent-") or p_id.startswith("supervisor-")
        ):
            return {"status": "ignored", "reason": "internal_participant_left", "call_id": call_id}

        now_ts = datetime.now(UTC)
        if call:
            if call.outcome in ("in_progress", "active", "ringing", "dispatching"):
                call.outcome = "completed"
            if not call.ended_at:
                call.ended_at = now_ts
                if call.started_at:
                    started_aware = (
                        call.started_at
                        if call.started_at.tzinfo
                        else call.started_at.replace(tzinfo=UTC)
                    )
                    call.duration_s = max(1.0, round((now_ts - started_aware).total_seconds(), 2))
            tags_list = list(call.tags or [])
            if "webhook_reconciled" not in tags_list:
                tags_list.append("webhook_reconciled")
            call.tags = tags_list
            db.commit()
        else:
            active_t = db.scalar(
                select(Tenant).where(Tenant.status == "active").order_by(Tenant.created_at.asc())
            )
            tenant_id = active_t.id if active_t else "unassigned"
            call = Call(
                tenant_id=tenant_id,
                call_id=call_id,
                caller_number="",
                dialed_number="",
                direction="inbound",
                started_at=now_ts - timedelta(seconds=30),
                ended_at=now_ts,
                duration_s=30.0,
                outcome="completed",
                urgency="normal",
                tags=["livekit_webhook", "reconciled"],
            )
            db.add(call)
            db.commit()

    return {"status": "ok", "event": event_type, "call_id": call_id}


class InternalSendQuoteLinkRequest(BaseModel):
    phone_number: str
    customer_name: str = "Valued Customer"
    title: str = "Service Estimate"
    notes: str = ""
    amount_dollars: float = 0.0


@router.get("/caller-context")
def get_internal_caller_context(
    caller_number: str = Query(..., min_length=3),
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Hydrate pre-call caller memory (CRM contact, recent call, booking, quote, invoice)."""
    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    from api.app.models.booking import Booking
    from api.app.models.crm import Contact
    from api.app.models.quote_invoice import CustomerInvoice, CustomerQuote

    digits = re.sub(r"\D", "", caller_number)
    last10 = digits[-10:] if len(digits) >= 10 else digits

    contact = db.scalar(
        select(Contact)
        .where(
            Contact.tenant_id == tenant_id,
            Contact.phone.ilike(f"%{last10}") if last10 else Contact.phone == caller_number,
        )
        .order_by(Contact.updated_at.desc())
    )

    recent_call = db.scalar(
        select(Call)
        .where(
            Call.tenant_id == tenant_id,
            Call.caller_number.ilike(f"%{last10}")
            if last10
            else Call.caller_number == caller_number,
        )
        .order_by(Call.started_at.desc())
    )

    now_utc = datetime.now(UTC)
    upcoming_booking = db.scalar(
        select(Booking)
        .where(
            Booking.tenant_id == tenant_id,
            Booking.customer_phone.ilike(f"%{last10}")
            if last10
            else Booking.customer_phone == caller_number,
            Booking.status.in_(["confirmed", "pending"]),
            Booking.start_at >= now_utc,
        )
        .order_by(Booking.start_at.asc())
    )

    open_quote = db.scalar(
        select(CustomerQuote)
        .where(
            CustomerQuote.tenant_id == tenant_id,
            CustomerQuote.customer_phone.ilike(f"%{last10}")
            if last10
            else CustomerQuote.customer_phone == caller_number,
            CustomerQuote.status.in_(["draft", "sent", "viewed"]),
        )
        .order_by(CustomerQuote.created_at.desc())
    )

    open_invoice = db.scalar(
        select(CustomerInvoice)
        .where(
            CustomerInvoice.tenant_id == tenant_id,
            CustomerInvoice.customer_phone.ilike(f"%{last10}")
            if last10
            else CustomerInvoice.customer_phone == caller_number,
            CustomerInvoice.status.in_(["sent", "overdue"]),
        )
        .order_by(CustomerInvoice.created_at.desc())
    )

    returning = bool(contact or recent_call or upcoming_booking or open_quote or open_invoice)
    caller_name = ""
    if contact and contact.name:
        caller_name = contact.name
    elif upcoming_booking and upcoming_booking.customer_name:
        caller_name = upcoming_booking.customer_name
    elif open_quote and open_quote.customer_name:
        caller_name = open_quote.customer_name

    return {
        "returning_caller": returning,
        "caller_name": caller_name,
        "vip_tier": getattr(contact, "vip_tier", "") if contact else "",
        "recent_call_summary": (
            f"Last call outcome: {recent_call.outcome}"
            if recent_call and recent_call.outcome
            else ""
        ),
        "upcoming_booking": (
            {
                "id": upcoming_booking.id,
                "service_type": upcoming_booking.service_type,
                "start_utc": upcoming_booking.start_at.isoformat(),
                "status": upcoming_booking.status,
            }
            if upcoming_booking
            else None
        ),
        "open_quote": (
            {
                "quote_number": open_quote.quote_number,
                "title": open_quote.title,
                "status": open_quote.status,
                "total_cents": open_quote.total_cents,
            }
            if open_quote
            else None
        ),
        "open_invoice": (
            {
                "invoice_number": open_invoice.invoice_number,
                "status": open_invoice.status,
                "total_cents": open_invoice.total_cents,
            }
            if open_invoice
            else None
        ),
    }


@router.post("/quotes/send-link")
def internal_send_quote_link(
    payload: InternalSendQuoteLinkRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a CustomerQuote draft/sent record and text its self-serve link to the caller."""
    import secrets

    claims = _verify_agent_token(authorization)
    tenant_id = claims["tenant_id"]

    from api.app.models.quote_invoice import CustomerQuote

    tenant = db.get(Tenant, tenant_id)
    biz_name = tenant.name if tenant else "our team"

    total_cents = max(0, round(float(payload.amount_dollars or 0.0) * 100))
    quote_num = f"QT-{secrets.token_hex(3).upper()}"
    public_tok = secrets.token_urlsafe(18)

    line_items = (
        [{"description": payload.title, "quantity": 1, "unit_price_cents": total_cents}]
        if total_cents > 0
        else []
    )
    quote = CustomerQuote(
        tenant_id=tenant_id,
        quote_number=quote_num,
        public_token=public_tok,
        customer_name=(payload.customer_name or "Valued Customer").strip(),
        customer_phone=payload.phone_number.strip(),
        title=(payload.title or "Service Estimate").strip(),
        notes=(payload.notes or "").strip(),
        line_items=line_items,
        subtotal_cents=total_cents,
        tax_cents=0,
        total_cents=total_cents,
        status="sent",
        sent_at=datetime.now(UTC),
    )
    db.add(quote)
    db.commit()
    db.refresh(quote)

    dashboard_url = os.getenv(
        "DASHBOARD_URL",
        "https://dashboard.kindstone-eaab21b4.eastus2.azurecontainerapps.io",
    ).rstrip("/")
    quote_url = f"{dashboard_url}/quote/{quote.public_token}"

    sms_sent = False
    try:
        from api.app.services.sms import send_sms

        sms_body = (
            f"Hi {quote.customer_name}, here is your estimate from {biz_name} "
            f"({quote.quote_number}): {quote_url}"
        )
        sms_sent = bool(send_sms(to_number=quote.customer_phone, body=sms_body))
    except Exception as exc:
        logger.debug("Quote SMS dispatch skipped/failed: %s", exc)

    return {
        "status": "sent",
        "quote_id": quote.id,
        "quote_number": quote.quote_number,
        "quote_url": quote_url,
        "sms_sent": sms_sent,
    }


# ===========================================================================
# Public demo (/demo) agent endpoints
# ===========================================================================


class InternalDemoAgentConfigResponse(BaseModel):
    session_id: str
    business_name: str
    website_url: str
    profile: dict[str, Any]
    settings: dict[str, Any]
    max_seconds: int
    remaining_seconds: int
    ends_at: str
    access_mode: str


class InternalDemoCompleteRequest(BaseModel):
    transcript: list[dict[str, Any]] = Field(default_factory=list)
    end_reason: str = "agent_completed"
    duration_seconds: int | None = None


class InternalDemoCompleteResponse(BaseModel):
    status: str
    duration_seconds: int


@router.get(
    "/demo/sessions/{session_id}/config",
    response_model=InternalDemoAgentConfigResponse,
    dependencies=[Depends(_verify_internal_secret)],
)
def get_internal_demo_config(session_id: str, db: Session = Depends(get_db)) -> Any:
    """Return the demo business profile and settings to the voice agent."""
    try:
        session = get_demo_session_by_id(db, session_id)
    except DemoNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if session.status != "live":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This demo has already ended.",
        )

    return InternalDemoAgentConfigResponse(**build_agent_demo_config(session))


@router.post(
    "/demo/sessions/{session_id}/complete",
    response_model=InternalDemoCompleteResponse,
    dependencies=[Depends(_verify_internal_secret)],
)
def complete_internal_demo(
    session_id: str,
    payload: InternalDemoCompleteRequest,
    db: Session = Depends(get_db),
) -> InternalDemoCompleteResponse:
    """Store the final demo transcript and end the session."""
    session = db.get(DemoSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo session not found.")

    end_demo_session(
        db,
        session,
        reason=payload.end_reason or "agent_completed",
        transcript=payload.transcript,
        duration_seconds=payload.duration_seconds,
    )
    return InternalDemoCompleteResponse(
        status=session.status,
        duration_seconds=session.duration_seconds,
    )
