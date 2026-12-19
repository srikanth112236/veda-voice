"""LiveKit Voice Agent entrypoint for Milestones M1a, M1b, M1c & M2-lite."""

import asyncio
import json
import logging
import os
import time
from datetime import UTC, datetime
from typing import Annotated, Any

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import (
    Agent,
    AgentSession,
    AgentStateChangedEvent,
    CloseEvent,
    ConversationItemAddedEvent,
    JobContext,
    MetricsCollectedEvent,
    UserInputTranscribedEvent,
    UserStateChangedEvent,
    WorkerOptions,
    cli,
    function_tool,
)
from livekit.agents.llm import ChatMessage
from livekit.agents.metrics import EOUMetrics, LLMMetrics, TTSMetrics
from livekit.plugins import silero

from agent.config import get_agent_settings, load_business_config, resolve_tenant
from agent.config_client import default_api_client
from agent.demo import (
    DEFAULT_DEMO_MAX_SECONDS,
    DemoTimeline,
    build_interim_packet,
    build_phase_packet,
    build_transcript_turn_packet,
    demo_profile_to_tenant_config,
    map_end_reason,
    resolve_demo_context,
    transcript_payload,
)
from agent.post_call import dispatch_post_call_notification
from agent.prompts import (
    build_outbound_greeting,
    build_outbound_system_prompt,
    build_public_demo_prompt,
    build_system_prompt,
)
from agent.records import CallRecord, FileCallStore, TranscriptEntry, sync_call_record_to_api
from agent.safety import SafetyMonitor, SystemClock
from agent.telemetry import LatencyTracker, parse_sip_attributes, redact_phone
from agent.tools.booking import create_booking_tools
from agent.tools.demo_tools import create_demo_tools
from agent.tools.knowledge import create_knowledge_tools
from agent.tools.message import MessageCollector, create_take_message_tool
from agent.tools.opt_out import create_opt_out_tool
from agent.tools.quote_links import create_quote_link_tools
from agent.tools.territory import create_territory_tools
from agent.tools.transfer import create_transfer_tool
from agent.tools.voicemail import create_voicemail_tool, is_voicemail_transcript

# Load local environment overrides first, then default environment file
load_dotenv(".env.local")
load_dotenv(".env")
logger = logging.getLogger("receptionist")

AGENT_NAME = "receptionist"


def get_agent_info(dialed_number: str = "") -> dict[str, str]:
    """Return basic agent metadata for verification."""
    config = resolve_tenant(dialed_number) if dialed_number else load_business_config("default")
    return {
        "name": AGENT_NAME,
        "tenant_id": config.tenant_id,
        "business": config.business,
        "status": "ready",
        "livekit_url": os.getenv("LIVEKIT_URL", "wss://<project>.livekit.cloud"),
    }


@function_tool(
    description="End the phone call cleanly when conversation is complete, caller says goodbye, or caller hangs up."
)
async def end_call(
    reason: Annotated[
        str, "Reason the call is ending (e.g. 'completed', 'caller_goodbye', 'spam')"
    ] = "completed",
) -> str:
    """End the call cleanly."""
    logger.info("end_call tool invoked: reason=%s", reason)
    return f"Call ended: {reason}"


def _build_turn_detector() -> Any:
    """Load LiveKit semantic turn detector when available, falling back cleanly."""
    try:
        from livekit.plugins.turn_detector.multilingual import MultilingualModel

        return MultilingualModel()
    except Exception as exc:
        logger.warning("Semantic turn detector unavailable; falling back to VAD: %s", exc)
        return None


def _build_noise_cancellation(is_sip: bool) -> Any:
    """Load LiveKit BVC / BVCTelephony noise cancellation filter when available."""
    try:
        import importlib

        noise_cancellation = importlib.import_module("livekit.plugins.noise_cancellation")

        return noise_cancellation.BVCTelephony() if is_sip else noise_cancellation.BVC()
    except Exception as exc:
        logger.debug("Noise cancellation plugin unavailable: %s", exc)
        return None


def _collect_stt_keyterms(config: Any) -> list[str]:
    """Collect deduplicated domain keyterms from phonetic glossary and service cities."""
    seen: set[str] = set()
    terms: list[str] = []

    def _add(val: str) -> None:
        clean = val.strip()
        if clean and len(clean) >= 2 and clean.lower() not in seen:
            seen.add(clean.lower())
            terms.append(clean)

    for item in getattr(config, "phonetic_glossary", []) or []:
        if isinstance(item, dict):
            for k in ("term", "word", "phrase", "target"):
                if isinstance(item.get(k), str):
                    _add(item[k])
        elif isinstance(item, str):
            _add(item)

    for city in getattr(config, "service_cities", []) or []:
        if isinstance(city, str):
            _add(city)
    for city in getattr(config, "location_service_cities", []) or []:
        if isinstance(city, str):
            _add(city)

    return terms[:50]


def _build_stt(settings: Any, config: Any) -> Any:
    """Configure LiveKit Inference STT with bilingual multi-language and keyterm boosting."""
    try:
        from livekit.agents import inference

        language = "multi" if getattr(config, "bilingual_spanish_enabled", False) else "en"
        keyterms = _collect_stt_keyterms(config)
        extra_kwargs: dict[str, Any] = {}
        if keyterms:
            extra_kwargs["keyterm"] = keyterms
        if extra_kwargs:
            return inference.STT(
                model=settings.stt_model,
                language=language,
                extra_kwargs=extra_kwargs,
            )
        return inference.STT(model=settings.stt_model, language=language)
    except Exception as exc:
        logger.debug("Falling back to string STT model: %s", exc)
        return settings.stt_model


def _resolve_endpointing_profile(
    config: Any, settings: Any, has_turn_detector: bool
) -> dict[str, Any]:
    """Map tenant patience_cadence and silence_timeout_ms into AgentSession VAD/EOU timings."""
    cadence = str(getattr(config, "patience_cadence", "balanced") or "balanced").lower()
    if cadence == "patient":
        min_ep = 0.9
        max_ep = 4.5
        base_silence = 0.75
    elif cadence == "brisk":
        min_ep = 0.25
        max_ep = 1.4
        base_silence = 0.30
    else:
        min_ep = 0.6
        max_ep = 3.0
        base_silence = settings.vad_min_silence_duration

    silence_ms = getattr(config, "silence_timeout_ms", None)
    if isinstance(silence_ms, int | float) and silence_ms > 0 and silence_ms != 500:
        base_silence = max(0.25, min(2.0, float(silence_ms) / 1000.0))

    if not has_turn_detector:
        base_silence = max(base_silence, 0.65)

    allow_barge_in = bool(getattr(config, "speech_barge_in", True))
    return {
        "min_silence_duration": round(base_silence, 2),
        "min_endpointing_delay": min_ep,
        "max_endpointing_delay": max_ep,
        "allow_interruptions": allow_barge_in,
    }


async def entrypoint(ctx: JobContext) -> None:
    """Main worker entrypoint for LiveKit Agent session with multi-tenant resolution."""
    room_name = ctx.room.name
    logger.info("Starting receptionist agent in room %s", room_name)
    settings = get_agent_settings()

    # Session state collectors
    tracker = LatencyTracker()
    message_collector = MessageCollector()
    call_store = FileCallStore()

    call_started_at = datetime.now(UTC).isoformat()
    call_start_mono = time.monotonic()
    sip_info: dict[str, str] = {
        "caller_number": "",
        "dialed_number": "",
        "call_id": "",
    }
    transcript_log: list[TranscriptEntry] = []
    recorded_tags: set[str] = set()
    call_outcome: str = "abandoned"  # Default if closed before resolution
    call_record_written = False
    turn_sync_queue: asyncio.Queue[tuple[str, str, str, str] | None] | None = None
    is_outbound: bool = False
    vm_tool: Any = None
    is_overflow_intake: bool = False
    overflow_promoted: bool = False

    await ctx.connect()

    # Check connected participant attributes
    attrs: dict[str, Any] = {}
    for participant in ctx.room.remote_participants.values():
        attrs = getattr(participant, "attributes", {}) or {}
        sip_info = parse_sip_attributes(attrs)
        break

    # Parse job dispatch metadata early (used by WebRTC test calls and outbound dialer)
    job_meta: dict[str, Any] = {}
    raw_job_meta = getattr(ctx.job, "metadata", "") or ""
    if raw_job_meta:
        try:
            parsed_job_meta = json.loads(raw_job_meta)
            if isinstance(parsed_job_meta, dict):
                job_meta = parsed_job_meta
        except Exception:
            pass

    # Resolve tenant config from explicit tenant_id, dialed number, or participant attributes
    dialed_number = (
        sip_info["dialed_number"]
        or (attrs.get("dialed_number") if isinstance(attrs, dict) else "")
        or (attrs.get("phone_number") if isinstance(attrs, dict) else "")
        or str(job_meta.get("dialed_number") or "")
    )
    tenant_hint = (attrs.get("tenant_id") if isinstance(attrs, dict) else "") or str(
        job_meta.get("tenant_id") or ""
    )

    # Public /demo browser call: platform-level, no tenant, no call record, no handshake.
    is_public_demo = str(job_meta.get("purpose") or "") == "public_demo"
    demo_session_id = str(job_meta.get("demo_session_id") or "")
    demo_config: dict[str, Any] = {}
    demo_profile: dict[str, Any] = {}
    demo_settings: dict[str, Any] = {}
    demo_max_seconds = DEFAULT_DEMO_MAX_SECONDS
    if is_public_demo:
        has_dispatch_profile = isinstance(job_meta.get("profile"), dict) and bool(
            job_meta.get("profile")
        )
        # Skip the blocking config fetch when dispatch metadata already carries the profile
        # so the first greeting reaches the caller faster.
        if has_dispatch_profile:
            fetched_config = None
        else:
            fetched_config = await asyncio.to_thread(
                lambda: default_api_client.fetch_demo_config(demo_session_id)
            )
        demo_config = fetched_config or {}
        demo_profile, demo_settings, demo_max_seconds = resolve_demo_context(
            job_meta, fetched_config
        )
        if fetched_config is None and demo_profile and not has_dispatch_profile:
            logger.warning(
                "Demo config fetch failed for '%s'; using dispatch metadata fallback",
                demo_session_id,
            )

    if is_public_demo:
        config = demo_profile_to_tenant_config(
            demo_profile,
            demo_settings,
            session_id=demo_session_id or room_name,
            max_seconds=demo_max_seconds,
        )
        if not demo_config and not demo_profile:
            logger.warning(
                "Demo session '%s' unavailable; playing fallback notice", demo_session_id
            )
            demo_max_seconds = 30
            config.greeting = (
                "This demo is no longer available. Please start a new demo from the website. "
                "Goodbye."
            )
            config.max_call_duration_seconds = 30
    elif tenant_hint:
        try:
            config = await asyncio.to_thread(load_business_config, tenant_hint)
        except Exception:
            config = (
                await asyncio.to_thread(resolve_tenant, dialed_number)
                if dialed_number
                else await asyncio.to_thread(load_business_config, "default")
            )
    elif dialed_number:
        config = await asyncio.to_thread(resolve_tenant, dialed_number)
    else:
        logger.info(
            "Direct session without dialed number; defaulting to active business config (Apex Plumbing)"
        )
        config = await asyncio.to_thread(load_business_config, "default")

    message_collector.tenant_id = config.tenant_id
    message_collector.caller_id_phone = sip_info["caller_number"]
    logger.info(
        "Resolved tenant '%s' (%s) for dialed number '%s'",
        config.tenant_id,
        config.business,
        redact_phone(dialed_number or config.numbers[0] if config.numbers else "[default]"),
    )

    # Distributed HTTP call-start handshake (capacity check, quota gate, and call token)
    # Public demos are platform-level: no tenant, no capacity/quota handshake.
    start_handshake: dict[str, Any] = (
        {}
        if is_public_demo
        else await asyncio.to_thread(
            default_api_client.start_call_session,
            dialed_number=dialed_number or (config.numbers[0] if config.numbers else ""),
            caller_number=sip_info.get("caller_number", ""),
            call_id=room_name or sip_info.get("call_id") or "call",
            tenant_id=tenant_hint or None,
        )
    )
    if start_handshake and start_handshake.get("allow") is False:
        rejection_msg = (
            start_handshake.get("message")
            or f"All lines for {config.business} are currently busy. We have recorded your call and our coordinator will reach out to you shortly in a few minutes. Goodbye!"
        )
        logger.warning(
            "Call rejected by control plane for tenant '%s': reason=%s message=%s",
            config.tenant_id,
            start_handshake.get("reason"),
            rejection_msg,
        )
        try:
            # Connect briefly to speak the busy callback notice before terminating call
            await ctx.connect()
            busy_session: AgentSession = AgentSession(tts=settings.tts_model)
            await busy_session.start(room=ctx.room, agent=Agent(instructions=""))
            await busy_session.say(rejection_msg, allow_interruptions=False)
            await asyncio.sleep(0.5)
        except Exception as e:
            logger.warning("Could not speak rejection notice: %s", e)
        try:
            await ctx.room.disconnect()
        except Exception:
            pass
        return

    if start_handshake and start_handshake.get("overload_action") == "intake_and_wait":
        is_overflow_intake = True
        logger.info(
            "Call %s entered 1-2 minute overflow intake mode for tenant '%s'",
            room_name,
            config.tenant_id,
        )

    if start_handshake and start_handshake.get("call_token"):
        config.call_token = start_handshake["call_token"]
    if start_handshake and start_handshake.get("config"):
        raw_cfg = start_handshake["config"]
        if isinstance(raw_cfg, dict):
            if raw_cfg.get("tenant_id"):
                config.tenant_id = str(raw_cfg["tenant_id"])
                message_collector.tenant_id = config.tenant_id
            if raw_cfg.get("business_name"):
                config.business = str(raw_cfg["business_name"])
            if raw_cfg.get("greeting"):
                config.greeting = str(raw_cfg["greeting"])
            if raw_cfg.get("timezone"):
                config.timezone = str(raw_cfg["timezone"])
            if raw_cfg.get("hours"):
                config.hours = str(raw_cfg["hours"])
            if "max_call_duration_seconds" in raw_cfg:
                config.max_call_duration_seconds = raw_cfg["max_call_duration_seconds"]
            if raw_cfg.get("location_id"):
                config.location_id = raw_cfg["location_id"]
                config.location_name = raw_cfg.get("location_name")
                config.location_city = raw_cfg.get("location_city")
                config.location_code = raw_cfg.get("location_code")
                config.location_phone = raw_cfg.get("location_phone")
                config.location_address = raw_cfg.get("location_address")
                config.location_territory_zips = raw_cfg.get("location_territory_zips") or []
                config.location_transfer_number = raw_cfg.get("location_transfer_number")
                config.location_emergency_phone = raw_cfg.get("location_emergency_phone")
                if raw_cfg.get("location_hours"):
                    config.hours = raw_cfg["location_hours"]
            if raw_cfg.get("industry_pack_slug"):
                config.industry_pack_slug = raw_cfg["industry_pack_slug"]
            if raw_cfg.get("industry_pack_prompt"):
                config.industry_pack_prompt = raw_cfg["industry_pack_prompt"]

    # Fallback local signed token generation only in test environments
    if (
        not is_public_demo
        and not config.call_token
        and (os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TESTING"))
    ):
        try:
            from api.app.core.security import create_access_token

            config.call_token = create_access_token(
                {
                    "sub": "livekit-agent",
                    "role": "agent",
                    "tenant_id": config.tenant_id,
                    "call_id": sip_info.get("call_id") or room_name or "call",
                }
            )
            logger.info("Generated local signed call token for tenant '%s'", config.tenant_id)
        except Exception as e:
            logger.warning("Could not generate fallback local call token: %s", e)

    # Initialize take_message tool bound to this session's collector
    take_message_tool = create_take_message_tool(message_collector)

    # Initialize AgentSession with tenant-tuned VAD, STT keyterms, turn detection, and barge-in guardrails
    is_pitch_call = str(job_meta.get("purpose") or "") == "product_pitch"
    turn_detector = None if is_pitch_call else _build_turn_detector()
    ep_profile = _resolve_endpointing_profile(
        config, settings, has_turn_detector=turn_detector is not None
    )
    if is_pitch_call:
        ep_profile["min_silence_duration"] = 0.22
        ep_profile["min_endpointing_delay"] = 0.15
        ep_profile["max_endpointing_delay"] = 0.55
    if is_public_demo:
        # Tight, responsive endpointing for browser demos while still avoiding abrupt cutoffs.
        ep_profile["min_silence_duration"] = 0.30
        ep_profile["min_endpointing_delay"] = 0.35
        ep_profile["max_endpointing_delay"] = 1.8
    stt_instance = _build_stt(settings, config)
    session_kwargs: dict[str, Any] = {
        "stt": stt_instance,
        "llm": settings.llm_model,
        "tts": settings.tts_model,
        "vad": silero.VAD.load(
            min_silence_duration=ep_profile["min_silence_duration"],
            prefix_padding_duration=settings.vad_prefix_padding_duration,
        ),
        "min_endpointing_delay": ep_profile["min_endpointing_delay"],
        "max_endpointing_delay": ep_profile["max_endpointing_delay"],
        "allow_interruptions": ep_profile["allow_interruptions"],
        "min_interruption_duration": 0.6,
        "min_interruption_words": 2,
        "false_interruption_timeout": 1.5,
        "resume_false_interruption": True,
        "user_away_timeout": 15.0,
    }
    if is_public_demo:
        session_kwargs["preemptive_generation"] = True
    if turn_detector is not None:
        session_kwargs["turn_detection"] = turn_detector

    session: AgentSession = AgentSession(**session_kwargs)

    # Safety Monitor (Inactivity prompts + max call length)
    clock = SystemClock()

    async def monitor_say(text: str) -> None:
        # Avoid speaking silence warning over active user speech
        if getattr(session, "user_state", None) == "speaking":
            safety_monitor.on_user_activity()
            return
        try:
            await session.say(text, allow_interruptions=True)
        except Exception as e:
            logger.warning("Failed to speak safety monitor message: %s", e)

    async def monitor_end_call(reason: str) -> None:
        nonlocal call_outcome
        call_outcome = "ended_by_agent"
        if reason == "silence_timeout":
            recorded_tags.add("silence_timeout")
        elif reason == "max_duration_exceeded":
            recorded_tags.add("max_duration_exceeded")
        try:
            await ctx.room.disconnect()
        except Exception:
            pass

    max_dur = float(config.max_call_duration_seconds)
    warn_dur = max(30.0, max_dur - 60.0) if max_dur > 60.0 else (max_dur + 1.0)
    if is_public_demo:
        # Staged demo cues handle the spoken warnings; the monitor enforces the hard stop.
        warn_dur = max_dur + 1.0
    safety_monitor = SafetyMonitor(
        clock=clock,
        max_duration_seconds=max_dur,
        warn_duration_seconds=warn_dur,
        inactivity_offset_seconds=(15.0 if is_pitch_call else (60.0 if is_public_demo else 0.0)),
        say_callback=monitor_say,
        end_call_callback=monitor_end_call,
        hangup_on_silence=not is_public_demo,
    )

    # Background periodic tick task for safety monitor
    async def safety_tick_loop() -> None:
        while not safety_monitor.ended:
            try:
                await asyncio.sleep(1.0)
                await safety_monitor.check_step()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Error in safety monitor tick: %s", e)

    safety_task = asyncio.create_task(safety_tick_loop())

    # Per-turn metric accumulator state
    current_eou_delay_ms: float = 0.0
    current_llm_ttft_ms: float = 0.0
    current_llm_calls_this_turn: int = 0
    last_turn_latency_ms: float | None = None
    consecutive_interruptions: int = 0
    adaptive_ep_applied: bool = False

    @session.on("metrics_collected")
    def on_metrics_collected(event: MetricsCollectedEvent) -> None:
        """Track turn stages: EOU delay, LLM TTFT, and TTS TTFB."""
        nonlocal \
            current_eou_delay_ms, \
            current_llm_ttft_ms, \
            current_llm_calls_this_turn, \
            last_turn_latency_ms
        m = event.metrics
        if isinstance(m, EOUMetrics):
            current_eou_delay_ms = m.end_of_utterance_delay * 1000.0
            current_llm_ttft_ms = 0.0
            current_llm_calls_this_turn = 0
            safety_monitor.on_user_activity()
        elif isinstance(m, LLMMetrics):
            current_llm_calls_this_turn += 1
            if current_llm_ttft_ms == 0.0 and m.ttft > 0:
                current_llm_ttft_ms = m.ttft * 1000.0
            p_tok = getattr(m, "prompt_tokens", 0) or 0
            c_tok = getattr(m, "completion_tokens", 0) or 0
            tracker.record_tokens(p_tok, c_tok)
        elif isinstance(m, TTSMetrics):
            chars_cnt = getattr(m, "characters_count", 0) or 0
            tracker.record_tts_characters(chars_cnt)
            tts_ttfb_ms = max(0.0, float(getattr(m, "ttfb", 0.0) or 0.0) * 1000.0)
            pipeline_latency_ms = round(current_eou_delay_ms + current_llm_ttft_ms + tts_ttfb_ms, 2)
            if chars_cnt <= 0 or pipeline_latency_ms <= 0:
                return

            lib_e2e_ms: float | None = None
            early_metrics = getattr(session, "_early_assistant_metrics", None)
            if (
                isinstance(early_metrics, dict)
                and "e2e_latency" in early_metrics
                and early_metrics["e2e_latency"] is not None
            ):
                lib_e2e_ms = round(float(early_metrics["e2e_latency"]) * 1000.0, 2)

            llm_calls = max(1, current_llm_calls_this_turn)
            tracker.record_turn(
                pipeline_latency_ms=pipeline_latency_ms,
                eou_delay_ms=current_eou_delay_ms,
                llm_ttft_ms=current_llm_ttft_ms,
                tts_ttfb_ms=tts_ttfb_ms,
                library_e2e_ms=lib_e2e_ms,
                llm_calls=llm_calls,
            )

            logger.info(
                "turn_latency_ms=%.2f pipeline_latency_ms=%.2f e2e_latency_ms=%s (eou_ms=%.2f ttft_ms=%.2f tts_ttfb_ms=%.2f llm_calls=%d speech_id=%s) [server-side pipeline latency (EOU + LLM TTFT + TTS TTFB), not including phone-network delay]",
                pipeline_latency_ms,
                pipeline_latency_ms,
                f"{lib_e2e_ms:.2f}" if lib_e2e_ms is not None else "none",
                current_eou_delay_ms,
                current_llm_ttft_ms,
                tts_ttfb_ms,
                llm_calls,
                m.speech_id or "unknown",
            )

            current_eou_delay_ms = 0.0
            current_llm_ttft_ms = 0.0
            current_llm_calls_this_turn = 0
            last_turn_latency_ms = pipeline_latency_ms

            # Backfill the most recent assistant transcript entry if it arrived before TTSMetrics
            for t_entry in reversed(transcript_log):
                if t_entry.role in ("assistant", "agent"):
                    if t_entry.latency_ms is None:
                        t_entry.latency_ms = pipeline_latency_ms
                        last_turn_latency_ms = None
                    break

    @session.on("agent_state_changed")
    def on_agent_state_changed(event: AgentStateChangedEvent) -> None:
        """Pause safety silence timer while agent is speaking or thinking."""
        is_busy = event.new_state in ("speaking", "thinking")
        safety_monitor.set_agent_busy(is_busy)

    @session.on("user_state_changed")
    def on_user_state_changed(event: UserStateChangedEvent) -> None:
        """User state changed from speaking/listening/away."""
        if event.new_state in ("speaking", "listening"):
            safety_monitor.on_user_activity()

    @session.on("user_input_transcribed")
    def on_user_input_transcribed(event: UserInputTranscribedEvent) -> None:
        """Publish live partial captions so callers see their words as they speak."""
        if not is_public_demo:
            return
        text = (event.transcript or "").strip()
        if not text:
            return
        try:
            packet = build_interim_packet(role="user", text=text, is_final=event.is_final)
            asyncio.create_task(ctx.room.local_participant.publish_data(packet, reliable=True))
        except Exception as d_err:
            logger.debug("Interim caption publish notice: %s", d_err)

    @session.on("conversation_item_added")
    def on_conversation_item_added(event: ConversationItemAddedEvent) -> None:
        """Record transcript entry and broadcast live turn to supervisors in real time."""
        nonlocal \
            call_outcome, \
            last_turn_latency_ms, \
            consecutive_interruptions, \
            adaptive_ep_applied, \
            turn_sync_queue
        item = event.item
        if isinstance(item, ChatMessage):
            text_str = item.text_content or ""
            entry_time = datetime.now(UTC).isoformat()
            was_interrupted = bool(getattr(item, "interrupted", False))
            raw_conf = getattr(item, "transcript_confidence", None)
            conf_val = float(raw_conf) if isinstance(raw_conf, int | float) else None
            if item.role == "user" and conf_val is not None and conf_val < 0.65:
                logger.warning(
                    "Low STT transcript_confidence=%.2f on caller turn in room %s",
                    conf_val,
                    room_name,
                )

            turn_lat_val: float | None = None
            if item.role in ("assistant", "agent"):
                if last_turn_latency_ms is not None:
                    turn_lat_val = last_turn_latency_ms
                    last_turn_latency_ms = None
                if was_interrupted:
                    consecutive_interruptions += 1
                    if consecutive_interruptions >= 2 and not adaptive_ep_applied:
                        adaptive_ep_applied = True
                        try:
                            session.update_options(
                                min_endpointing_delay=min(
                                    1.2, ep_profile["min_endpointing_delay"] + 0.3
                                ),
                                max_endpointing_delay=min(
                                    5.0, ep_profile["max_endpointing_delay"] + 1.0
                                ),
                            )
                            logger.info(
                                "Widened endpointing delay after %d consecutive interruptions",
                                consecutive_interruptions,
                            )
                        except Exception as ep_err:
                            logger.debug("Adaptive endpointing update skipped: %s", ep_err)
                else:
                    consecutive_interruptions = 0

            transcript_log.append(
                TranscriptEntry(
                    role=item.role,
                    text=text_str,
                    time=entry_time,
                    interrupted=was_interrupted,
                    latency_ms=turn_lat_val,
                    confidence=conf_val,
                )
            )

            # 1. Publish real-time turn packet over LiveKit room data channel
            try:
                data_packet = build_transcript_turn_packet(
                    call_id=room_name,
                    role=item.role,
                    text=text_str,
                    time=entry_time,
                    interrupted=was_interrupted,
                )
                asyncio.create_task(
                    ctx.room.local_participant.publish_data(data_packet, reliable=True)
                )
            except Exception as d_err:
                logger.debug("LiveKit data channel publish notice: %s", d_err)

            # 2. Enqueue turn for ordered non-blocking control-plane sync
            # (public demos have no tenant call record; the final transcript is posted once)
            canonical_call_id = sip_info.get("call_id") or room_name
            api_base = getattr(default_api_client, "base_url", None)
            if api_base and not is_public_demo:
                if turn_sync_queue is None:
                    turn_sync_queue = asyncio.Queue()
                    active_queue = turn_sync_queue

                    async def _turn_sync_worker() -> None:
                        import httpx

                        with httpx.Client(timeout=2.0) as http_client:
                            while True:
                                payload_item = await active_queue.get()
                                if payload_item is None:
                                    active_queue.task_done()
                                    break
                                c_id, t_role, t_text, t_time = payload_item
                                try:
                                    await asyncio.to_thread(
                                        http_client.post,
                                        f"{api_base}/api/v1/internal/calls/{c_id}/turn",
                                        headers=default_api_client._get_headers(config.call_token),
                                        json={
                                            "call_id": c_id,
                                            "role": t_role,
                                            "text": t_text,
                                            "time": t_time,
                                        },
                                    )
                                except Exception as s_err:
                                    logger.debug("Turn API broadcast notice: %s", s_err)
                                finally:
                                    active_queue.task_done()

                    asyncio.create_task(_turn_sync_worker())

                turn_sync_queue.put_nowait((canonical_call_id, item.role, text_str, entry_time))

            # Auto-disconnect watchdog: when assistant delivers goodbye, cleanly terminate room after TTS finishes
            # Public demos must not end on a polite phrase mid-call; the timeline/end_call/safety
            # monitor owns ending them.
            if item.role in ("assistant", "agent") and not is_public_demo:
                low_text = text_str.lower()
                goodbye_triggers = (
                    "goodbye",
                    "good-bye",
                    "have a great day",
                    "have a wonderful day",
                    "bye now",
                )
                if any(trigger in low_text for trigger in goodbye_triggers):
                    if call_outcome not in ("spam", "wrong_number", "transferred"):
                        call_outcome = "completed"
                    logger.info(
                        "Assistant delivered goodbye closing phrase; scheduling graceful room disconnect in 2.5s"
                    )

                    async def _delayed_goodbye_disconnect() -> None:
                        await asyncio.sleep(2.5)
                        try:
                            await ctx.room.disconnect()
                        except Exception as disc_err:
                            logger.debug("Delayed goodbye disconnect notice: %s", disc_err)

                    asyncio.create_task(_delayed_goodbye_disconnect())

            # Scan for emergency keywords or spam in text
            low = text_str.lower()
            for kw in config.emergency.keywords:
                if kw in low:
                    recorded_tags.add("emergency")
            if "spam" in low or "robocall" in low:
                recorded_tags.add("spam")

            # Deterministic AMD fallback on early outbound turns
            if (
                is_outbound
                and vm_tool is not None
                and item.role == "user"
                and len(transcript_log) <= 4
                and is_voicemail_transcript(text_str)
                and call_outcome != "voicemail_left"
            ):
                logger.info("Deterministic AMD matched voicemail greeting in room %s", room_name)
                asyncio.create_task(vm_tool(detected_reason="answering_machine_greeting"))

    @ctx.room.on("participant_connected")
    def on_participant_connected(participant: rtc.RemoteParticipant) -> None:
        """Log incoming participant details with phone numbers redacted and resolve tenant."""
        nonlocal sip_info, config
        sip_info = parse_sip_attributes(participant.attributes)
        message_collector.caller_id_phone = sip_info["caller_number"]
        caller_masked = redact_phone(sip_info["caller_number"])
        dialed_masked = redact_phone(sip_info["dialed_number"])

        async def _refresh_tenant() -> None:
            nonlocal config
            if sip_info["dialed_number"]:
                resolved = await asyncio.to_thread(resolve_tenant, sip_info["dialed_number"])
                if not config.call_token:
                    config = resolved
                    message_collector.tenant_id = config.tenant_id

        asyncio.create_task(_refresh_tenant())
        logger.info(
            "Caller joined room %s: identity=%s caller=%s dialed=%s call_id=%s tenant=%s",
            room_name,
            participant.identity,
            caller_masked,
            dialed_masked,
            sip_info["call_id"] or "none",
            config.tenant_id,
        )

    @ctx.room.on("data_received")
    def on_data_received(data_packet: rtc.DataPacket) -> None:
        """Handle real-time data channel messages (portal test chat & supervisor whisper)."""
        sender = getattr(data_packet, "participant", None)
        sender_identity = getattr(sender, "identity", "") if sender else ""

        if sender_identity.startswith("portal-caller-"):
            try:
                raw_data = data_packet.data.decode("utf-8")
                payload = json.loads(raw_data)
                if payload.get("type") == "portal_chat":
                    user_text = str(payload.get("text") or "").strip()
                    if user_text:
                        safety_monitor.on_user_activity()
                        session.generate_reply(user_input=user_text, input_modality="text")
            except Exception as chat_err:
                logger.debug("Portal test chat data_received error: %s", chat_err)
            return

        if not sender_identity.startswith("supervisor-"):
            return

        try:
            raw_data = data_packet.data.decode("utf-8")
            payload = json.loads(raw_data)
        except Exception:
            return

        msg_type = payload.get("type") or payload.get("action")
        if msg_type in ("supervisor_whisper", "whisper"):
            instruction = payload.get("instruction", "").strip()
            if instruction:
                supervisor_tag = payload.get("supervisor_email") or "Supervisor"
                logger.info(
                    "Received supervisor whisper from %s in room %s: '%s'",
                    supervisor_tag,
                    room_name,
                    instruction,
                )
                try:
                    coaching_text = (
                        f'[SUPERVISOR COACHING WHISPER from {supervisor_tag}]: "{instruction}". '
                        "Adopt this coaching immediately in your next response to the caller."
                    )
                    session.history.add_message(role="system", content=coaching_text)
                    logger.info("Supervisor whisper successfully injected into LLM chat context.")
                except Exception as ctx_err:
                    logger.warning(
                        "Failed to inject supervisor whisper into chat context: %s", ctx_err
                    )

    overflow_task: asyncio.Task[None] | None = None
    demo_task: asyncio.Task[None] | None = None
    demo_timeline = DemoTimeline(max_seconds=demo_max_seconds) if is_public_demo else None
    call_ended = False

    @ctx.room.on("participant_disconnected")
    def on_participant_disconnected(participant: rtc.RemoteParticipant) -> None:
        """Trigger immediate session disconnect when caller hangs up."""
        caller_identity = getattr(participant, "identity", "")
        logger.info("Participant disconnected: %s from room %s", caller_identity, room_name)
        # Check if any non-agent callers remain
        remaining_callers = [
            p
            for p in ctx.room.remote_participants.values()
            if not getattr(p, "identity", "").startswith("agent-")
            and not getattr(p, "identity", "").startswith("supervisor-")
            and getattr(p, "identity", "") != caller_identity
        ]
        if not remaining_callers:
            nonlocal call_ended
            call_ended = True
            if overflow_task is not None and not overflow_task.done():
                overflow_task.cancel()
            logger.info(
                "All remote callers left room %s. Disconnecting session cleanly.", room_name
            )
            asyncio.create_task(ctx.room.disconnect())

    def write_shutdown_call_record(close_reason: str = "") -> None:
        """Persist final CallRecord to data/calls/<tenant_id>/ upon any session termination."""
        nonlocal call_record_written, call_outcome, call_ended
        call_ended = True
        if overflow_task is not None and not overflow_task.done():
            overflow_task.cancel()
        if call_record_written:
            return
        call_record_written = True

        if is_public_demo:
            # Demo calls are platform-level: no local PII record, no tenant sync.
            # Post the bounded transcript once so the session can be closed and purged.
            if demo_task is not None and not demo_task.done():
                demo_task.cancel()
            end_reason = map_end_reason(
                close_reason,
                safety_monitor.end_reason if safety_monitor.ended else None,
            )
            duration = int(time.monotonic() - call_start_mono)
            asyncio.create_task(
                asyncio.to_thread(
                    default_api_client.complete_demo_session,
                    demo_session_id,
                    transcript_payload(transcript_log),
                    end_reason,
                    duration,
                )
            )
            return

        ended_at = datetime.now(UTC).isoformat()
        duration_s = round(time.monotonic() - call_start_mono, 2)
        summary = tracker.summary()

        # Determine outcome
        if message_collector.latest_message is not None:
            call_outcome = "message_taken"
            if message_collector.latest_message.urgency == "emergency":
                recorded_tags.add("emergency")
            elif message_collector.latest_message.urgency == "urgent":
                recorded_tags.add("urgent")
        elif "spam" in recorded_tags:
            call_outcome = "ended_by_agent"
        elif close_reason in ("error", "failed"):
            call_outcome = "error"
        elif call_outcome == "abandoned" and duration_s > 15.0 and len(transcript_log) > 2:
            call_outcome = "info_provided"

        def _clean_str(val: Any) -> str:
            return str(val) if isinstance(val, str | int | float) else ""

        # Canonical call_id matches the room_name registered during /calls/start
        safe_call_id = _clean_str(room_name) or _clean_str(sip_info.get("call_id")) or "call"
        if sip_info.get("call_id"):
            recorded_tags.add(f"sip_call_id:{sip_info['call_id']}")
        safe_dialed = _clean_str(sip_info.get("dialed_number"))
        safe_caller = _clean_str(sip_info.get("caller_number"))

        record = CallRecord(
            tenant_id=config.tenant_id,
            call_id=safe_call_id,
            dialed_number=safe_dialed,
            caller_number=safe_caller,
            started_at=call_started_at,
            ended_at=ended_at,
            duration_s=duration_s,
            outcome=call_outcome,
            message=message_collector.latest_message,
            message_history=message_collector.history,
            tags=sorted(recorded_tags),
            turn_count=int(summary["turn_count"]),
            latency_p50_ms=float(summary["pipeline_median_ms"]),
            latency_p95_ms=float(summary["pipeline_p95_ms"]),
            eou_p50_ms=float(summary["eou_p50_ms"]),
            eou_p95_ms=float(summary["eou_p95_ms"]),
            ttft_p50_ms=float(summary["ttft_p50_ms"]),
            ttft_p95_ms=float(summary["ttft_p95_ms"]),
            ttfb_p50_ms=float(summary["ttfb_p50_ms"]),
            ttfb_p95_ms=float(summary["ttfb_p95_ms"]),
            turn_latencies_ms=tracker.pipeline_latencies_ms,
            llm_prompt_tokens=int(summary.get("prompt_tokens", 0)),
            llm_completion_tokens=int(summary.get("completion_tokens", 0)),
            tts_characters=int(summary.get("tts_characters", 0)),
            transcript=transcript_log,
        )

        try:
            if turn_sync_queue is not None:
                turn_sync_queue.put_nowait(None)
            saved_path = call_store.save_call_record(record, tenant_id=config.tenant_id)
            logger.info(
                "Call record successfully stored at %s for tenant %s", saved_path, config.tenant_id
            )
            # Sync call record and billable minutes asynchronously so teardown never blocks event loop
            asyncio.create_task(
                asyncio.to_thread(sync_call_record_to_api, record, config.call_token)
            )
            asyncio.create_task(asyncio.to_thread(dispatch_post_call_notification, record, config))
        except Exception as e:
            logger.error("Failed to write call record: %s", e)

    @session.on("close")
    def on_session_close(event: CloseEvent) -> None:
        """Handle session termination and persist call record."""
        safety_task.cancel()
        reason_str = str(event.reason) if event.reason else ""
        if event.error is not None:
            reason_str = "error"
        write_shutdown_call_record(close_reason=reason_str)

    # Register async shutdown hook on JobContext
    async def on_job_shutdown() -> None:
        write_shutdown_call_record("shutdown")

    ctx.add_shutdown_callback(on_job_shutdown)

    # Check if outbound speed-to-lead call
    metadata_raw = getattr(ctx.job, "metadata", "") or ""
    outbound_meta: dict[str, Any] = {}
    if metadata_raw:
        try:
            outbound_meta = json.loads(metadata_raw)
        except Exception:
            pass

    is_outbound = (
        room_name.startswith("out-")
        or room_name.startswith("test-")
        or outbound_meta.get("direction") == "outbound"
        or outbound_meta.get("purpose")
        in (
            "call_triage",
            "speed_to_lead",
            "appointment_reminder",
            "callback_scheduled",
            "reactivation",
            "product_pitch",
            "portal_test_call",
        )
    )

    outbound_lead_name = str(
        outbound_meta.get("caller_name")
        or outbound_meta.get("lead_name")
        or outbound_meta.get("recipient_name")
        or "there"
    )
    outbound_service = str(outbound_meta.get("service_requested") or "your requested service")
    outbound_source = str(outbound_meta.get("source") or "online inquiry")
    outbound_purpose = str(outbound_meta.get("purpose") or "speed_to_lead")
    outbound_appt_time = str(outbound_meta.get("appointment_time") or "")
    outbound_business_context = {
        "business_name": outbound_meta.get("business_name") or "",
        "industry": outbound_meta.get("industry") or "",
        "pain_points": outbound_meta.get("pain_points") or "",
        "business_tone": outbound_meta.get("business_tone") or "",
        "business_address": outbound_meta.get("business_address") or "",
        "business_email": outbound_meta.get("business_email") or "",
        "website_notes": outbound_meta.get("website_notes") or "",
    }

    if outbound_purpose == "product_pitch":
        config.business = "Veda Voice"
        config.agent_name = "Veda"
        config.patience_cadence = "brisk"
        if "booking" not in config.tools_enabled:
            config.tools_enabled = [*config.tools_enabled, "booking"]

    if is_public_demo:
        prompt = build_public_demo_prompt(
            demo_profile,
            demo_settings,
            max_seconds=demo_max_seconds,
        )
    elif is_outbound:
        prompt = build_outbound_system_prompt(
            config,
            lead_name=outbound_lead_name,
            service_requested=outbound_service,
            source=outbound_source,
            caller_phone=sip_info["caller_number"],
            purpose=outbound_purpose,
            appointment_time=outbound_appt_time,
            business_context=outbound_business_context,
        )
    else:
        caller_ctx: dict[str, Any] = {}
        if config.call_token and sip_info.get("caller_number"):
            caller_ctx = await asyncio.to_thread(
                default_api_client.fetch_caller_context,
                sip_info["caller_number"],
                config.call_token,
            )
        prompt = build_system_prompt(
            config,
            caller_phone=sip_info["caller_number"],
            caller_context=caller_ctx,
        )
        if is_overflow_intake:
            overflow_preface = (
                "=== OVERFLOW INTAKE MODE (1-2 MINUTE WAIT) ===\n"
                "All primary lines are currently busy. While waiting up to 2 minutes for a line to open:\n"
                "1. Collect the caller's full name, best callback phone number, service issue, and preferred date/time.\n"
                "2. Keep responses warm and concise; never leave the caller in silence.\n"
                "3. As soon as a line opens, you will be notified—immediately use the details and date you already collected to book or assist without asking again.\n"
                "==============================================\n\n"
            )
            prompt = overflow_preface + prompt

    @function_tool(
        description="Mandatory tool to cleanly disconnect and terminate the phone call when conversation is finished, caller says goodbye, or caller says that is all they need."
    )
    async def end_call_tool(
        reason: Annotated[
            str,
            "Reason the call is ending (e.g. 'completed', 'caller_goodbye', 'spam', 'wrong_number')",
        ] = "completed",
    ) -> str:
        nonlocal call_outcome
        logger.info("end_call tool invoked: reason=%s", reason)
        call_outcome = reason

        async def _graceful_tool_disconnect() -> None:
            await asyncio.sleep(2.0)
            try:
                await ctx.room.disconnect()
            except Exception:
                pass

        asyncio.create_task(_graceful_tool_disconnect())
        return f"Call ended cleanly: {reason}"

    # Tools enabled per tenant config
    active_tools: list[Any] = [end_call_tool]
    if is_public_demo:
        active_tools.extend(create_demo_tools(demo_profile))
    if "take_message" in config.tools_enabled:
        active_tools.append(take_message_tool)

    # Attach calendar booking tools if booking is enabled
    if any(
        b in config.tools_enabled
        for b in ("booking", "book_appointment", "check_availability", "calendar")
    ):
        if config.call_token:
            booking_tools = create_booking_tools(
                config.call_token,
                caller_phone=sip_info.get("caller_number", ""),
            )
            active_tools.extend(booking_tools)
            active_tools.extend(
                create_quote_link_tools(
                    config.call_token,
                    caller_phone=sip_info.get("caller_number", ""),
                )
            )

    # Attach knowledge base RAG tool (Milestone M10a)
    if config.call_token:
        knowledge_tools = create_knowledge_tools(config.call_token)
        active_tools.extend(knowledge_tools)

    # Attach smart geofence territory tool (Phase B)
    if config.call_token:
        territory_tools = create_territory_tools(
            call_token=config.call_token,
            caller_phone=sip_info.get("caller_number", ""),
        )
        active_tools.extend(territory_tools)

    # Attach opt-out tool for DNC compliance if call token is available
    if config.call_token:
        opt_out_tool = create_opt_out_tool(
            call_token=config.call_token,
            phone_number=sip_info.get("caller_number", ""),
        )
        active_tools.append(opt_out_tool)

    # Attach human transfer tool if configured or enabled
    if bool(config.transfer_number) or ("transfer" in config.tools_enabled):
        lk_api_client: Any = None
        lk_url = os.getenv("LIVEKIT_URL", "").strip()
        lk_key = os.getenv("LIVEKIT_API_KEY", "").strip()
        lk_secret = os.getenv("LIVEKIT_API_SECRET", "").strip()
        if lk_url and lk_key and lk_secret:
            try:
                from livekit import api as lk_api_mod

                lk_api_client = lk_api_mod.LiveKitAPI(
                    url=lk_url, api_key=lk_key, api_secret=lk_secret
                )
            except Exception as lk_err:
                logger.debug("LiveKitAPI client init skipped for transfer: %s", lk_err)

        async def _confirm_human_dtmf_or_speech(target_num: str) -> bool:
            """Guard against switched-off carrier voicemail by waiting up to 8s for DTMF 1 or 'accept'."""
            confirmed_event = asyncio.Event()

            def _on_dtmf(digit: Any, participant: Any = None, *args: Any) -> None:
                val = str(getattr(digit, "digit", digit) or "")
                if val.strip() == "1":
                    confirmed_event.set()

            def _on_conv(ev: ConversationItemAddedEvent) -> None:
                it = getattr(ev, "item", None)
                if isinstance(it, ChatMessage) and it.role == "user":
                    txt = (it.text_content or "").lower()
                    if any(w in txt for w in ("accept", "yes", "connected", "go ahead")):
                        confirmed_event.set()

            ctx.room.on("sip_dtmf_received", _on_dtmf)
            session.on("conversation_item_added", _on_conv)
            try:
                await asyncio.wait_for(confirmed_event.wait(), timeout=8.0)
                return True
            except TimeoutError:
                return False
            finally:
                try:
                    ctx.room.off("sip_dtmf_received", _on_dtmf)
                    session.off("conversation_item_added", _on_conv)
                except Exception:
                    pass

        transfer_tool = create_transfer_tool(
            config=config,
            livekit_session=session,
            room=ctx.room,
            call_id=sip_info.get("call_id") or room_name,
            safety_monitor=safety_monitor,
            lk_api=lk_api_client,
            outbound_trunk_id=os.getenv(
                "LIVEKIT_SIP_OUTBOUND_TRUNK_ID", "ST_outbound_twilio_elastic"
            ),
            confirm_human_callback=_confirm_human_dtmf_or_speech if lk_api_client else None,
        )
        active_tools.append(transfer_tool)

    # Attach automated voicemail drop tool for outbound calls
    if is_outbound:

        def _set_voicemail_outcome(outcome_val: str) -> None:
            nonlocal call_outcome
            call_outcome = outcome_val

        vm_tool = create_voicemail_tool(
            config=config,
            livekit_session=session,
            room=ctx.room,
            lead_name=outbound_lead_name,
            service_requested=outbound_service,
            on_voicemail_dropped=_set_voicemail_outcome,
        )
        active_tools.append(vm_tool)

    # Initialize Voice Agent
    agent = Agent(
        instructions=prompt,
        tools=active_tools,
    )

    # Start session with telephony/WebRTC noise cancellation when available
    is_sip_call = bool(sip_info.get("call_id") or sip_info.get("caller_number"))
    nc_filter = _build_noise_cancellation(is_sip=is_sip_call)
    start_kwargs: dict[str, Any] = {
        "room": ctx.room,
        "agent": agent,
    }
    if nc_filter is not None:
        from livekit.agents import room_io

        start_kwargs["room_options"] = room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(noise_cancellation=nc_filter)
        )

    await session.start(**start_kwargs)

    if is_public_demo and demo_timeline is not None:

        async def demo_cue_loop() -> None:
            """Publish phase banners and speak staged time-box cues exactly once."""
            cursor = 0
            started = time.monotonic()
            while not call_ended:
                await asyncio.sleep(1.0)
                elapsed = time.monotonic() - started
                due, cursor = demo_timeline.due_events(elapsed, cursor)
                for event in due:
                    try:
                        if event.kind == "phase":
                            packet = build_phase_packet(
                                phase=event.phase,
                                remaining_seconds=int(demo_max_seconds - elapsed),
                            )
                            await ctx.room.local_participant.publish_data(packet, reliable=True)
                        elif event.kind == "say" and event.text:
                            await session.say(event.text, allow_interruptions=True)
                    except Exception as cue_err:
                        logger.debug("Demo cue notice: %s", cue_err)

        demo_task = asyncio.create_task(demo_cue_loop())

    if is_overflow_intake and config.call_token:

        async def _overflow_promote_loop() -> None:
            nonlocal overflow_promoted, call_outcome
            canonical_id = sip_info.get("call_id") or room_name or "call"
            deadline = time.monotonic() + 120.0
            while time.monotonic() < deadline and not overflow_promoted and not call_ended:
                await asyncio.sleep(5.0)
                if call_ended:
                    return
                try:
                    res = await asyncio.to_thread(
                        default_api_client.promote_overflow_call,
                        canonical_id,
                        config.call_token or "",
                    )
                    if res.get("promoted"):
                        overflow_promoted = True
                        call_outcome = "in_progress"
                        try:
                            await agent.update_instructions(
                                prompt + "\n\n[LINE OPENED]: A primary line just opened! "
                                "Immediately greet the transition and proceed using the caller's "
                                "already-collected details and preferred date/time without re-asking."
                            )
                        except Exception as upd_err:
                            logger.debug("Overflow instruction update notice: %s", upd_err)
                        return
                except Exception as prom_err:
                    logger.debug("Overflow promote poll notice: %s", prom_err)

            if not overflow_promoted:
                call_outcome = "busy"
                recorded_tags.add("busy_spike")
                recorded_tags.add("needs_callback")
                try:
                    await session.say(
                        f"All lines for {config.business} are still occupied, "
                        "but I have saved your details and preferred date for an immediate callback. Goodbye!",
                        allow_interruptions=False,
                    )
                except Exception:
                    pass
                try:
                    await ctx.room.disconnect()
                except Exception:
                    pass

        overflow_task = asyncio.create_task(_overflow_promote_loop())

    if is_public_demo and not ctx.room.remote_participants:
        # Give the browser caller a short window to finish joining without stalling the greeting.
        try:
            await asyncio.wait_for(ctx.wait_for_participant(), timeout=1.5)
        except TimeoutError:
            logger.info("Demo caller did not join within 1.5s; greeting anyway")

    greeting_text = (
        build_outbound_greeting(
            config,
            lead_name=outbound_lead_name,
            purpose=outbound_purpose,
            service_requested=outbound_service,
            appointment_time=outbound_appt_time,
            business_context=outbound_business_context,
        )
        if is_outbound
        else (
            str(start_handshake.get("message"))
            if is_overflow_intake and start_handshake and start_handshake.get("message")
            else config.greeting
        )
    )
    if config.recording_disclosure:
        if "recorded" not in greeting_text.lower():
            disclosure_text = "This call may be recorded for quality assurance."
            logger.info("Speaking mandatory disclosure for tenant '%s'", config.tenant_id)
            await session.say(disclosure_text, allow_interruptions=False)
            logger.info("Speaking greeting for tenant '%s': '%s'", config.tenant_id, greeting_text)
            await session.say(greeting_text, allow_interruptions=True)
        else:
            logger.info(
                "Speaking combined disclosure+greeting for tenant '%s': '%s'",
                config.tenant_id,
                greeting_text,
            )
            await session.say(greeting_text, allow_interruptions=False)
    else:
        logger.info("Speaking greeting for tenant '%s': '%s'", config.tenant_id, greeting_text)
        if is_public_demo:
            # Show the greeting on screen the moment audio starts rather than waiting
            # for TTS playback to finish before conversation_item_added fires.
            try:
                greeting_packet = build_transcript_turn_packet(
                    call_id=room_name,
                    role="assistant",
                    text=greeting_text,
                    time=datetime.now(UTC).isoformat(),
                    interrupted=False,
                )
                asyncio.create_task(
                    ctx.room.local_participant.publish_data(greeting_packet, reliable=True)
                )
            except Exception as d_err:
                logger.debug("Demo greeting caption publish notice: %s", d_err)
        await session.say(greeting_text, allow_interruptions=True)


def run_app() -> None:
    """CLI runner for LiveKit agent."""
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=AGENT_NAME,
            num_idle_processes=2,
        )
    )


if __name__ == "__main__":
    run_app()
