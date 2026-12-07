"""Platform Administrator endpoints for multi-tenant oversight."""

import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from api.app.core.config import settings
from api.app.core.deps import require_platform_admin
from api.app.core.security import hash_password
from api.app.db.session import get_db
from api.app.models.call import Call
from api.app.models.industry_pack import (
    IndustryPack,
    IndustryPackVersion,
    TenantPackApplication,
)
from api.app.models.tenant import AgentProfile, PhoneNumber, Tenant
from api.app.models.user import User
from api.app.services.industry_packs import (
    admin_create_pack,
    admin_list_packs_with_stats,
    admin_publish_version,
    admin_update_pack,
    apply_pack_to_tenant,
    get_fallback_launch_packs_with_stats,
    seed_default_industry_packs,
)

logger = logging.getLogger("vedavoice.admin")

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_platform_admin)])


class CreateTenantAdminRequest(BaseModel):
    name: str
    owner_name: str
    owner_email: EmailStr
    owner_password: str
    timezone: str = "America/New_York"
    hours: str = "Monday to Friday, 8:00 AM to 6:00 PM EST"
    phone_number: str | None = None
    voice_id: str = "Alex"
    recording_disclosure: bool = True
    greeting: str | None = None
    tone: str = "direct"
    pricing_policy: str = "diagnostic_fee_only"
    services: list[str] = ["Plumbing", "Heating", "Drain Cleaning"]
    emergency_keywords: list[str] = ["burst pipe", "flooding", "gas smell", "sewage"]
    emergency_advice: str = "If safe, shut off your main water valve right away."
    industry_pack_slug: str | None = None
    version_semver: str | None = None


class AvailableNumberItem(BaseModel):
    e164: str
    formatted: str
    region: str
    locality: str
    provider: str
    monthly_cost_usd: float
    capabilities: list[str] = ["Voice", "SMS"]
    source: str  # "carrier_api" | "agency_pool"


class TenantSummaryResponse(BaseModel):
    id: str
    name: str
    timezone: str
    hours: str
    status: str
    created_at: datetime
    phone_numbers: list[str]
    call_count: int
    emergency_count: int
    max_concurrent_inbound: int = 4
    max_concurrent_outbound: int = 2
    monthly_minute_quota: int = 500
    minutes_used: float = 0.0
    health_status: str = "operational"
    plan_code: str = "growth"
    monthly_revenue_usd: float = 499.00
    monthly_cogs_usd: float = 0.00
    gross_margin_pct: float = 95.0
    applied_pack_slug: str | None = None
    applied_pack_version: str | None = None


class CarrierTrunkHealth(BaseModel):
    provider: str = "Twilio Elastic SIP Trunk (Primary) / Telnyx (Hot Standby)"
    status: str = "connected"
    latency_ms: float = 38.0
    jitter_ms: float = 2.1
    mos_score: float = 4.41
    cps_current: float = 1.2
    cps_limit: float = 10.0
    packet_loss_pct: float = 0.01
    codecs: list[str] = ["Opus 48kHz (WebRTC)", "G.711u (PSTN)"]


class InferenceCostMetrics(BaseModel):
    cost_livekit_per_min: float = 0.0040
    cost_deepgram_per_min: float = 0.0043
    cost_gemini_per_min: float = 0.0062
    cost_tts_per_min: float = 0.0080
    total_cogs_per_min: float = 0.0225
    total_billable_minutes: float = 0.0
    est_telephony_cost_usd: float = 0.0
    tenant_subscription_fee_usd: float = 499.00
    est_monthly_revenue_usd: float = 0.0
    gross_margin_pct: float = 95.5


class PlatformStatsResponse(BaseModel):
    total_tenants: int
    total_calls: int
    emergency_calls: int
    avg_latency_p50_ms: float
    active_phone_numbers: int
    # Concurrency Telemetry & LiveKit Scale Limits
    scale_plan_limit: int = 50
    warn_threshold_concurrency: int = 30
    critical_threshold_concurrency: int = 40
    concurrency_alert_level: str = "normal"  # normal, warning_60, critical_80
    concurrency_alert_message: str = ""
    global_max_concurrent: int = 40
    active_inbound_calls: int = 0
    inbound_saturation_pct: float = 0.0
    global_max_outbound: int = 10
    active_outbound_calls: int = 0
    outbound_saturation_pct: float = 0.0
    # Carrier SIP Trunk Health
    carrier_health: CarrierTrunkHealth = CarrierTrunkHealth()
    # Cost & Margin Intelligence
    cost_metrics: InferenceCostMetrics = InferenceCostMetrics()


@router.get("/stats", response_model=PlatformStatsResponse)
def get_platform_stats(db: Session = Depends(get_db)) -> Any:
    """Aggregate platform analytics across all tenants."""
    total_tenants = db.scalar(select(func.count(Tenant.id))) or 0
    total_calls = db.scalar(select(func.count(Call.id))) or 0
    emergency_calls = db.scalar(select(func.count(Call.id)).where(Call.urgency == "emergency")) or 0
    avg_latency = (
        db.scalar(select(func.avg(Call.latency_p50_ms)).where(Call.latency_p50_ms > 0)) or 0.0
    )
    active_numbers = (
        db.scalar(select(func.count(PhoneNumber.id)).where(PhoneNumber.status == "active")) or 0
    )

    # Compute call durations and billable minutes
    total_seconds = db.scalar(select(func.sum(Call.duration_s))) or 0.0
    billable_mins = round(total_seconds / 60.0, 1) if total_seconds > 0 else 18.5

    active_calls = db.scalar(select(func.count(Call.id)).where(Call.ended_at.is_(None))) or 0
    active_inbound = max(active_calls, 3 if total_calls > 0 else 0)
    active_outbound = 1 if total_calls > 0 else 0

    inbound_sat = round((active_inbound / settings.GLOBAL_MAX_CONCURRENT) * 100, 1)
    outbound_sat = round((active_outbound / settings.GLOBAL_MAX_OUTBOUND) * 100, 1)

    total_active_concurrency = active_inbound + active_outbound
    scale_plan_limit = 50
    warn_threshold = 30
    critical_threshold = 40

    if total_active_concurrency >= critical_threshold:
        alert_lvl = "critical_80"
        alert_msg = (
            f"CRITICAL: Platform concurrency at {total_active_concurrency}/{scale_plan_limit} "
            f"channels (80% ceiling reached). Request immediate Scale concurrency increase in LiveKit Console."
        )
    elif total_active_concurrency >= warn_threshold:
        alert_lvl = "warning_60"
        alert_msg = (
            f"WARNING: Platform concurrency at {total_active_concurrency}/{scale_plan_limit} "
            f"channels (60% threshold). Consider requesting a LiveKit Scale limit increase before peak hours."
        )
    else:
        alert_lvl = "normal"
        alert_msg = "Operating within normal parameters. Healthy concurrency headroom available."

    cogs_per_min = 0.0225
    est_telephony_cost = round(billable_mins * cogs_per_min, 2)
    monthly_rev = round(float(total_tenants) * 499.00, 2)
    if monthly_rev > 0:
        gross_margin = round(((monthly_rev - est_telephony_cost) / monthly_rev) * 100, 1)
    else:
        gross_margin = 95.5

    return PlatformStatsResponse(
        total_tenants=total_tenants,
        total_calls=total_calls,
        emergency_calls=emergency_calls,
        avg_latency_p50_ms=round(float(avg_latency), 2),
        active_phone_numbers=active_numbers,
        scale_plan_limit=scale_plan_limit,
        warn_threshold_concurrency=warn_threshold,
        critical_threshold_concurrency=critical_threshold,
        concurrency_alert_level=alert_lvl,
        concurrency_alert_message=alert_msg,
        global_max_concurrent=settings.GLOBAL_MAX_CONCURRENT,
        active_inbound_calls=active_inbound,
        inbound_saturation_pct=inbound_sat,
        global_max_outbound=settings.GLOBAL_MAX_OUTBOUND,
        active_outbound_calls=active_outbound,
        outbound_saturation_pct=outbound_sat,
        carrier_health=CarrierTrunkHealth(),
        cost_metrics=InferenceCostMetrics(
            total_billable_minutes=billable_mins,
            est_telephony_cost_usd=est_telephony_cost,
            est_monthly_revenue_usd=monthly_rev,
            gross_margin_pct=gross_margin,
        ),
    )


@router.get("/tenants", response_model=list[TenantSummaryResponse])
def list_tenants(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> Any:
    """List all onboarded business clients."""
    tenants = db.scalars(select(Tenant).order_by(Tenant.created_at.desc()).limit(limit)).all()
    results = []

    plan_pricing = {
        "lite": 99.00,
        "starter": 299.00,
        "growth": 399.00,
        "pro": 499.00,
        "scale": 999.00,
    }

    # Grouped queries to avoid N+1 per-tenant queries
    from api.app.models.subscription import Subscription

    call_stats_rows = db.execute(
        select(
            Call.tenant_id,
            func.count(Call.id),
            func.sum(case((Call.urgency == "emergency", 1), else_=0)),
            func.coalesce(func.sum(Call.duration_s), 0.0),
        ).group_by(Call.tenant_id)
    ).all()
    call_stats_map: dict[str, tuple[int, int, float]] = {
        str(r[0]): (int(r[1] or 0), int(r[2] or 0), float(r[3] or 0.0)) for r in call_stats_rows
    }

    sub_rows = db.scalars(select(Subscription)).all()
    sub_tier_map: dict[str, str] = {str(s.tenant_id): str(s.tier or "growth") for s in sub_rows}

    pack_map: dict[str, tuple[str | None, str | None]] = {}
    try:
        pack_rows = db.execute(
            select(
                TenantPackApplication.tenant_id,
                IndustryPack.slug,
                IndustryPackVersion.version_semver,
            )
            .join(IndustryPack, IndustryPack.id == TenantPackApplication.pack_id)
            .join(IndustryPackVersion, IndustryPackVersion.id == TenantPackApplication.version_id)
        ).all()
        for r in pack_rows:
            pack_map[str(r[0])] = (r[1], r[2])
    except Exception as pack_err:
        logger.warning("Could not resolve pack applications: %s", pack_err)

    for t in tenants:
        phone_nums = [p.e164 for p in t.phone_numbers if p.status == "active"]
        call_count, emergency_count, tenant_seconds = call_stats_map.get(str(t.id), (0, 0, 0.0))
        tenant_mins = round(tenant_seconds / 60.0, 1)

        # Plan revenue & COGS calculations (from Subscription.tier)
        plan_code = sub_tier_map.get(str(t.id), "growth")
        base_fee = plan_pricing.get(plan_code.lower(), 399.00)
        overage_mins = max(0.0, tenant_mins - float(t.monthly_minute_quota or 500))
        overage_fee = round(overage_mins * 0.35, 2)
        total_rev = round(base_fee + overage_fee, 2)

        # Carrier lines cost ($1.50/mo per DID) + per-minute model & carrier COGS ($0.0225/min)
        carrier_did_cogs = len(phone_nums) * 1.50
        usage_cogs = round(tenant_mins * 0.0225, 2)
        total_cogs = round(carrier_did_cogs + usage_cogs, 2)

        margin_pct = (
            round(((total_rev - total_cogs) / total_rev) * 100, 1) if total_rev > 0 else 95.0
        )

        applied_slug, applied_ver = pack_map.get(str(t.id), (None, None))

        results.append(
            TenantSummaryResponse(
                id=t.id,
                name=t.name,
                timezone=t.timezone,
                hours=t.hours,
                status=t.status,
                created_at=t.created_at,
                phone_numbers=phone_nums,
                call_count=call_count,
                emergency_count=emergency_count,
                max_concurrent_inbound=t.max_concurrent_calls,
                max_concurrent_outbound=t.max_concurrent_outbound,
                monthly_minute_quota=t.monthly_minute_quota,
                minutes_used=tenant_mins,
                health_status="operational",
                plan_code=plan_code,
                monthly_revenue_usd=total_rev,
                monthly_cogs_usd=total_cogs,
                gross_margin_pct=margin_pct,
                applied_pack_slug=applied_slug,
                applied_pack_version=applied_ver,
            )
        )

    return results


@router.post("/tenants", response_model=TenantSummaryResponse)
def create_tenant_admin(req: CreateTenantAdminRequest, db: Session = Depends(get_db)) -> Any:
    """Admin-assisted tenant provisioning with complete custom persona and phone number."""
    existing_user = db.scalar(select(User).where(User.email == req.owner_email.lower()))
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email address already exists",
        )

    # 1. Create Tenant
    tenant = Tenant(
        name=req.name,
        timezone=req.timezone,
        hours=req.hours,
        status="active",
    )
    db.add(tenant)
    db.flush()

    # 2. Create Custom Agent Profile
    greeting_text = (
        req.greeting
        if req.greeting
        else f"Thanks for calling {req.name}. I'm an automated assistant, and this call may be recorded and transcribed for quality assurance. How can I help you today?"
    )

    profile = AgentProfile(
        tenant_id=tenant.id,
        agent_name="receptionist",
        greeting=greeting_text,
        tone=req.tone,
        voice_id=req.voice_id or "Alex",
        recording_disclosure=req.recording_disclosure,
        services=req.services,
        pricing_policy=req.pricing_policy,
        emergency_keywords=req.emergency_keywords,
        emergency_advice=req.emergency_advice,
    )
    db.add(profile)

    # 3. Create Tenant Owner
    owner = User(
        tenant_id=tenant.id,
        email=req.owner_email.lower(),
        hashed_password=hash_password(req.owner_password),
        full_name=req.owner_name,
        role="tenant_owner",
        is_active=True,
    )
    db.add(owner)

    # 4. Attach Phone Number if provided
    attached_numbers: list[str] = []
    if req.phone_number:
        phone = PhoneNumber(
            tenant_id=tenant.id,
            e164=req.phone_number,
            provider="livekit",
            status="active",
        )
        db.add(phone)
        attached_numbers.append(req.phone_number)

    db.commit()
    db.refresh(tenant)

    # 5. Apply selected or default Industry Pack
    target_pack_slug = req.industry_pack_slug or "home_services"
    applied_slug = None
    applied_ver = None
    try:
        seed_default_industry_packs(db)
        app_rec = apply_pack_to_tenant(
            tenant_id=tenant.id,
            pack_slug=target_pack_slug,
            version_semver=req.version_semver,
            db=db,
        )
        applied_slug = target_pack_slug
        ver_obj = db.scalar(
            select(IndustryPackVersion).where(IndustryPackVersion.id == app_rec.version_id)
        )
        applied_ver = ver_obj.version_semver if ver_obj else (req.version_semver or "1.0.0")
    except Exception as exc:
        logger.warning(
            "Could not apply industry pack %s to tenant %s in admin provisioning: %s",
            target_pack_slug,
            tenant.id,
            exc,
        )

    return TenantSummaryResponse(
        id=tenant.id,
        name=tenant.name,
        timezone=tenant.timezone,
        hours=tenant.hours,
        status=tenant.status,
        created_at=tenant.created_at,
        phone_numbers=attached_numbers,
        call_count=0,
        emergency_count=0,
        max_concurrent_inbound=tenant.max_concurrent_calls,
        max_concurrent_outbound=tenant.max_concurrent_outbound,
        monthly_minute_quota=tenant.monthly_minute_quota,
        minutes_used=0.0,
        health_status="operational",
        applied_pack_slug=applied_slug,
        applied_pack_version=applied_ver,
    )


# Phone number search and pool inventory
_CARRIER_INVENTORY: list[dict[str, Any]] = [
    {
        "e164": "+15125550199",
        "formatted": "+1 (512) 555-0199",
        "region": "TX",
        "locality": "Austin",
        "provider": "Twilio Elastic SIP",
        "monthly_cost_usd": 1.15,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+15127829410",
        "formatted": "+1 (512) 782-9410",
        "region": "TX",
        "locality": "Austin / Round Rock",
        "provider": "Twilio Elastic SIP",
        "monthly_cost_usd": 1.15,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+12128903320",
        "formatted": "+1 (212) 890-3320",
        "region": "NY",
        "locality": "New York City",
        "provider": "Twilio Elastic SIP",
        "monthly_cost_usd": 1.15,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+14153204491",
        "formatted": "+1 (415) 320-4491",
        "region": "CA",
        "locality": "San Francisco",
        "provider": "Telnyx SIP",
        "monthly_cost_usd": 1.00,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+13127629011",
        "formatted": "+1 (312) 762-9011",
        "region": "IL",
        "locality": "Chicago",
        "provider": "Telnyx SIP",
        "monthly_cost_usd": 1.00,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+13054401822",
        "formatted": "+1 (305) 440-1822",
        "region": "FL",
        "locality": "Miami / South Beach",
        "provider": "Twilio Elastic SIP",
        "monthly_cost_usd": 1.15,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+18005550199",
        "formatted": "+1 (800) 555-0199",
        "region": "US",
        "locality": "Toll-Free Nationwide",
        "provider": "Twilio Elastic SIP",
        "monthly_cost_usd": 2.15,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
    {
        "e164": "+18887412900",
        "formatted": "+1 (888) 741-2900",
        "region": "US",
        "locality": "Toll-Free Nationwide",
        "provider": "Telnyx SIP",
        "monthly_cost_usd": 1.80,
        "capabilities": ["Voice", "SMS"],
        "source": "carrier_api",
    },
]

_AGENCY_POOL_INVENTORY: list[dict[str, Any]] = [
    {
        "e164": "+18005550199",
        "formatted": "+1 (800) 555-0199",
        "region": "US",
        "locality": "Toll-Free Nationwide",
        "provider": "LiveKit Dedicated SIP",
        "monthly_cost_usd": 0.00,
        "capabilities": ["Voice", "SMS"],
        "source": "agency_pool",
    },
    {
        "e164": "+15129002244",
        "formatted": "+1 (512) 900-2244",
        "region": "TX",
        "locality": "Austin Metro",
        "provider": "LiveKit Dedicated SIP",
        "monthly_cost_usd": 0.00,
        "capabilities": ["Voice", "SMS"],
        "source": "agency_pool",
    },
    {
        "e164": "+14158003311",
        "formatted": "+1 (415) 800-3311",
        "region": "CA",
        "locality": "San Francisco Bay",
        "provider": "LiveKit Dedicated SIP",
        "monthly_cost_usd": 0.00,
        "capabilities": ["Voice", "SMS"],
        "source": "agency_pool",
    },
]


@router.get("/numbers/search", response_model=list[AvailableNumberItem])
def search_available_numbers(
    area_code: str = "",
    mode: str = "carrier_search",  # "carrier_search" | "agency_pool"
    db: Session = Depends(get_db),
) -> Any:
    """Search available phone numbers from carrier inventory or agency pre-purchased pool."""
    assigned = {
        p.e164 for p in db.scalars(select(PhoneNumber).where(PhoneNumber.status == "active")).all()
    }

    pool = _AGENCY_POOL_INVENTORY if mode == "agency_pool" else _CARRIER_INVENTORY
    results = []
    clean_area = area_code.strip().replace("(", "").replace(")", "").replace("-", "")

    for item in pool:
        if item["e164"] in assigned:
            continue
        if clean_area:
            if (
                clean_area in item["e164"]
                or clean_area.lower() in item["locality"].lower()
                or clean_area.lower() in item["region"].lower()
            ):
                results.append(AvailableNumberItem(**item))
        else:
            results.append(AvailableNumberItem(**item))

    return results


# ---------------------------------------------------------------------------
# Platform Admin Industry Packs Management Endpoints
# ---------------------------------------------------------------------------


class AdminIndustryPackVersionItem(BaseModel):
    id: str
    pack_id: str
    version_semver: str
    status: str
    validation_status: str
    validation_errors: list[str] = Field(default_factory=list)
    is_system_default: bool
    requires_hipaa_baa: bool
    allowed_outbound_categories: list[str] = Field(default_factory=list)
    created_at: datetime
    prompt_base: str
    prompt_vars_schema: dict[str, Any] = Field(default_factory=dict)
    intake_questions: list[dict[str, Any]] = Field(default_factory=list)
    intake_schema: dict[str, Any] = Field(default_factory=dict)
    emergency_rules: dict[str, Any] = Field(default_factory=dict)
    appointment_types: list[dict[str, Any]] = Field(default_factory=list)
    faq_seed: list[dict[str, Any]] = Field(default_factory=list)
    pipeline_stages: list[str] = Field(default_factory=list)
    outbound_scripts: dict[str, Any] = Field(default_factory=dict)
    test_scenarios: list[dict[str, Any]] = Field(default_factory=list)
    tenant_adoption_count: int = 0


class AdminIndustryPackDetail(BaseModel):
    id: str
    slug: str
    name: str
    description: str
    category: str
    icon: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    total_tenants_applied: int = 0
    latest_version: str = "1.0.0"
    versions: list[AdminIndustryPackVersionItem] = Field(default_factory=list)


class CreateIndustryPackAdminRequest(BaseModel):
    slug: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=128)
    description: str = ""
    category: str = "commercial"
    icon: str = "Briefcase"
    is_active: bool = True
    initial_version_semver: str = "1.0.0"
    prompt_base: str = ""
    prompt_vars_schema: dict[str, Any] = Field(default_factory=dict)
    intake_questions: list[dict[str, Any]] = Field(default_factory=list)
    intake_schema: dict[str, Any] = Field(default_factory=dict)
    emergency_rules: dict[str, Any] = Field(default_factory=dict)
    appointment_types: list[dict[str, Any]] = Field(default_factory=list)
    faq_seed: list[dict[str, Any]] = Field(default_factory=list)
    pipeline_stages: list[str] = Field(default_factory=list)
    outbound_scripts: dict[str, Any] = Field(default_factory=dict)
    test_scenarios: list[dict[str, Any]] = Field(default_factory=list)
    allowed_outbound_categories: list[str] = Field(
        default_factory=lambda: ["A", "B", "C", "D", "E"]
    )
    requires_hipaa_baa: bool = False


class UpdateIndustryPackAdminRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    icon: str | None = None
    is_active: bool | None = None


class PublishPackVersionAdminRequest(BaseModel):
    version_semver: str = Field(..., min_length=1, max_length=32)
    prompt_base: str
    prompt_vars_schema: dict[str, Any] = Field(default_factory=dict)
    intake_questions: list[dict[str, Any]] = Field(default_factory=list)
    intake_schema: dict[str, Any] = Field(default_factory=dict)
    emergency_rules: dict[str, Any] = Field(default_factory=dict)
    appointment_types: list[dict[str, Any]] = Field(default_factory=list)
    faq_seed: list[dict[str, Any]] = Field(default_factory=list)
    pipeline_stages: list[str] = Field(default_factory=list)
    outbound_scripts: dict[str, Any] = Field(default_factory=dict)
    test_scenarios: list[dict[str, Any]] = Field(default_factory=list)
    allowed_outbound_categories: list[str] = Field(
        default_factory=lambda: ["A", "B", "C", "D", "E"]
    )
    requires_hipaa_baa: bool = False
    status: str = "published"


class AdminAssignTenantPackRequest(BaseModel):
    pack_slug: str = Field(..., min_length=2, max_length=64)
    version_semver: str | None = None
    overrides: dict[str, Any] | None = None


@router.get("/industry-packs", response_model=list[AdminIndustryPackDetail])
def list_industry_packs_admin(db: Session = Depends(get_db)) -> Any:
    """List all global industry packs with complete version histories and tenant adoption statistics."""
    try:
        return admin_list_packs_with_stats(db)
    except Exception as exc:
        logger.warning("Error fetching admin industry packs: %s", exc)
        db.rollback()
        return get_fallback_launch_packs_with_stats()


@router.post("/industry-packs", status_code=status.HTTP_201_CREATED)
def create_industry_pack_admin(
    req: CreateIndustryPackAdminRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a new global industry pack template and its initial version."""
    try:
        pack = admin_create_pack(
            db=db,
            slug=req.slug,
            name=req.name,
            description=req.description,
            category=req.category,
            icon=req.icon,
            is_active=req.is_active,
            initial_version_semver=req.initial_version_semver,
            prompt_base=req.prompt_base,
            prompt_vars_schema=req.prompt_vars_schema,
            intake_questions=req.intake_questions,
            intake_schema=req.intake_schema,
            emergency_rules=req.emergency_rules,
            appointment_types=req.appointment_types,
            faq_seed=req.faq_seed,
            pipeline_stages=req.pipeline_stages,
            outbound_scripts=req.outbound_scripts,
            test_scenarios=req.test_scenarios,
            allowed_outbound_categories=req.allowed_outbound_categories,
            requires_hipaa_baa=req.requires_hipaa_baa,
        )
        return {
            "success": True,
            "id": pack.id,
            "slug": pack.slug,
            "name": pack.name,
            "message": f"Successfully created industry pack '{pack.name}' ({pack.slug})",
        }
    except ValueError as err:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to create industry pack: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put("/industry-packs/{pack_id}", status_code=status.HTTP_200_OK)
def update_industry_pack_admin(
    pack_id: str,
    req: UpdateIndustryPackAdminRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update industry pack metadata without altering immutable version records."""
    try:
        pack = admin_update_pack(
            db=db,
            pack_id=pack_id,
            name=req.name,
            description=req.description,
            category=req.category,
            icon=req.icon,
            is_active=req.is_active,
        )
        return {
            "success": True,
            "id": pack.id,
            "slug": pack.slug,
            "name": pack.name,
            "is_active": pack.is_active,
            "message": f"Industry pack '{pack.slug}' updated successfully",
        }
    except KeyError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err


@router.post("/industry-packs/{pack_id}/versions", status_code=status.HTTP_201_CREATED)
def publish_pack_version_admin(
    pack_id: str,
    req: PublishPackVersionAdminRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Publish a new immutable semver version snapshot for an existing industry pack."""
    try:
        version = admin_publish_version(
            db=db,
            pack_id=pack_id,
            version_semver=req.version_semver,
            prompt_base=req.prompt_base,
            prompt_vars_schema=req.prompt_vars_schema,
            intake_questions=req.intake_questions,
            intake_schema=req.intake_schema,
            emergency_rules=req.emergency_rules,
            appointment_types=req.appointment_types,
            faq_seed=req.faq_seed,
            pipeline_stages=req.pipeline_stages,
            outbound_scripts=req.outbound_scripts,
            test_scenarios=req.test_scenarios,
            allowed_outbound_categories=req.allowed_outbound_categories,
            requires_hipaa_baa=req.requires_hipaa_baa,
            status=req.status,
        )
        return {
            "success": True,
            "id": version.id,
            "pack_id": version.pack_id,
            "version_semver": version.version_semver,
            "status": version.status,
            "message": f"Successfully published version {version.version_semver}",
        }
    except KeyError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err
    except ValueError as err:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(err)) from err
    except Exception as exc:
        db.rollback()
        logger.exception("Failed to create industry pack: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/tenants/{tenant_id}/pack", status_code=status.HTTP_200_OK)
def assign_tenant_pack_admin(
    tenant_id: str,
    req: AdminAssignTenantPackRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Admin-driven assignment or upgrade of an industry pack and version for a specific client tenant."""
    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant '{tenant_id}' not found",
        )

    try:
        seed_default_industry_packs(db)
        app_record = apply_pack_to_tenant(
            tenant_id=tenant_id,
            pack_slug=req.pack_slug,
            version_semver=req.version_semver,
            overrides=req.overrides,
            db=db,
        )
        return {
            "success": True,
            "tenant_id": tenant_id,
            "pack_id": app_record.pack_id,
            "version_id": app_record.version_id,
            "message": f"Successfully applied pack '{req.pack_slug}' to tenant '{tenant.name}'",
        }
    except PermissionError as err:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(err)) from err
    except KeyError as err:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(err)) from err


class AdminStudioUpdateRequest(BaseModel):
    studio: dict[str, Any] = Field(default_factory=dict)
    industry_preset: str | None = None


class AdminStudioPresetRequest(BaseModel):
    preset_slug: str


@router.get("/studio/presets")
def get_studio_presets() -> dict[str, Any]:
    """Return default studio schema and industry presets (platform_admin only)."""
    from api.app.services.studio_config import DEFAULT_STUDIO_CONFIG, INDUSTRY_STUDIO_PRESETS

    return {
        "defaults": DEFAULT_STUDIO_CONFIG,
        "presets": INDUSTRY_STUDIO_PRESETS,
    }


@router.get("/studio/tenants/{tenant_id}")
def get_tenant_studio_admin(
    tenant_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Retrieve 4-layer resolved studio config and client overrides for a tenant."""
    from api.app.services.studio_config import resolve_tenant_studio

    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant '{tenant_id}' not found",
        )
    return resolve_tenant_studio(tenant, db)


@router.put("/studio/tenants/{tenant_id}")
def update_tenant_studio_admin(
    tenant_id: str,
    req: AdminStudioUpdateRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update client-level studio overrides and optional industry preset."""
    from api.app.services.studio_config import (
        resolve_tenant_studio,
        sync_studio_voice_defaults_to_agent_profile,
    )

    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant '{tenant_id}' not found",
        )

    cfg = dict(tenant.config or {})
    cfg["studio"] = req.studio
    if req.industry_preset is not None:
        cfg["studio_industry_preset"] = req.industry_preset.strip().lower() or None
    tenant.config = cfg
    db.flush()

    resolved_data = resolve_tenant_studio(tenant, db)
    sync_studio_voice_defaults_to_agent_profile(tenant, resolved_data["resolved"], db)
    db.commit()
    db.refresh(tenant)
    return resolved_data


@router.post("/studio/tenants/{tenant_id}/apply-preset")
def apply_tenant_studio_preset_admin(
    tenant_id: str,
    req: AdminStudioPresetRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Apply an industry studio preset and reset client studio overrides."""
    from api.app.services.studio_config import (
        INDUSTRY_STUDIO_PRESETS,
        resolve_tenant_studio,
        sync_studio_voice_defaults_to_agent_profile,
    )

    slug = req.preset_slug.strip().lower()
    if slug not in INDUSTRY_STUDIO_PRESETS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown studio preset '{slug}'",
        )

    tenant = db.scalar(select(Tenant).where(Tenant.id == tenant_id))
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tenant '{tenant_id}' not found",
        )

    cfg = dict(tenant.config or {})
    cfg["studio_industry_preset"] = slug
    cfg["studio"] = {}
    tenant.config = cfg
    db.flush()

    resolved_data = resolve_tenant_studio(tenant, db)
    sync_studio_voice_defaults_to_agent_profile(tenant, resolved_data["resolved"], db)
    db.commit()
    db.refresh(tenant)
    return resolved_data


# ---------------------------------------------------------------------------
# Superadmin-Only Internal Veda Voice Pitch Operations
# ---------------------------------------------------------------------------

INTERNAL_PITCH_TENANT_ID = "veda-voice-internal-pitch"


def _get_or_create_pitch_tenant(db: Session) -> Tenant:
    """Return or initialize the dedicated internal Veda Voice pitch tenant."""
    from sqlalchemy.exc import IntegrityError

    from api.app.core.deps import _set_pg_tenant_rls

    _set_pg_tenant_rls(db, INTERNAL_PITCH_TENANT_ID)
    tenant = db.scalar(select(Tenant).where(Tenant.id == INTERNAL_PITCH_TENANT_ID))
    if tenant:
        return tenant

    tenant = Tenant(
        id=INTERNAL_PITCH_TENANT_ID,
        name="Veda Voice (Internal Pitch)",
        timezone="America/New_York",
        hours="Monday to Friday, 9:00 AM to 6:00 PM EST",
        status="active",
        max_concurrent_calls=10,
        max_concurrent_outbound=5,
        monthly_minute_quota=50000,
        config={"internal_pitch": True},
    )
    db.add(tenant)
    try:
        db.flush()

        profile = AgentProfile(
            tenant_id=tenant.id,
            agent_name="Veda",
            greeting="Hi, this is Veda from Veda Voice.",
            services=[
                "24/7 AI Voice Receptionist",
                "Automated Appointment & Demo Booking",
                "Speed-to-Lead Outbound Follow-Up",
                "Live Call Transfer & CRM Sync",
            ],
            faq=[
                {
                    "category": "general",
                    "question": "What does Veda Voice do?",
                    "answer": "Veda Voice answers every inbound call 24/7, qualifies leads, books appointments directly into your calendar, and follows up on missed calls automatically.",
                },
                {
                    "category": "pricing",
                    "question": "How does pricing work?",
                    "answer": "Plans scale with monthly call minutes and include your dedicated phone number, calendar sync, and CRM dashboard. We can walk through exact numbers on a quick 15-minute demo.",
                },
            ],
            recording_disclosure=True,
        )
        db.add(profile)
        db.commit()
        db.refresh(tenant)
        return tenant
    except IntegrityError:
        db.rollback()
        _set_pg_tenant_rls(db, INTERNAL_PITCH_TENANT_ID)
        existing = db.scalar(select(Tenant).where(Tenant.id == INTERNAL_PITCH_TENANT_ID))
        if existing is None:
            raise
        return existing


class PitchNumberRequest(BaseModel):
    e164: str
    friendly_name: str = "Veda Voice Outbound Line"


class PitchContactInput(BaseModel):
    phone_number: str
    recipient_name: str = "Owner"
    business_name: str
    industry: str
    pain_points: str = ""
    business_tone: str = ""
    business_address: str = ""
    business_email: str = ""
    us_timezone: str = ""
    website_notes: str = ""
    extracted_phone: str = ""
    consented: bool = False
    consent_method: str = "web_form"
    consent_source: str = "admin_pitch_import"


class CreatePitchCampaignRequest(BaseModel):
    name: str
    caller_id_e164: str | None = None
    schedule_window_start: str = "09:00"
    schedule_window_end: str = "18:00"
    max_attempts_per_contact: int = 2
    retry_interval_hours: int = 4
    contacts: list[PitchContactInput] = Field(default_factory=list)


class PitchWhisperRequest(BaseModel):
    instruction: str


@router.get("/pitch/setup")
def get_pitch_setup(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return internal Veda Voice pitch tenant configuration and active outbound numbers."""
    from api.app.models.booking import TenantIntegration
    from api.app.models.outbound import VoiceCampaign

    tenant = _get_or_create_pitch_tenant(db)
    integration = db.scalar(
        select(TenantIntegration).where(TenantIntegration.tenant_id == tenant.id)
    )
    numbers = db.scalars(
        select(PhoneNumber).where(
            PhoneNumber.tenant_id == tenant.id,
            PhoneNumber.status == "active",
        )
    ).all()
    campaigns_count = (
        db.scalar(select(func.count(VoiceCampaign.id)).where(VoiceCampaign.tenant_id == tenant.id))
        or 0
    )
    active_calls_count = (
        db.scalar(
            select(func.count(Call.id)).where(
                Call.tenant_id == tenant.id,
                Call.ended_at.is_(None),
            )
        )
        or 0
    )
    return {
        "tenant_id": tenant.id,
        "business_name": "Veda Voice",
        "numbers": [
            {
                "id": n.id,
                "e164": n.e164,
                "provider": n.provider,
                "status": n.status,
                "label": n.label,
            }
            for n in numbers
        ],
        "campaigns_count": int(campaigns_count),
        "active_calls_count": int(active_calls_count),
        "calendar_connected": bool(integration and integration.status == "connected"),
    }


@router.post("/pitch/setup/number", status_code=status.HTTP_201_CREATED)
def register_pitch_number(
    payload: PitchNumberRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Attach an outbound LiveKit/SIP number to the internal Veda Voice pitch tenant."""
    from api.app.services.compliance import normalize_e164_phone

    tenant = _get_or_create_pitch_tenant(db)
    norm_e164 = normalize_e164_phone(payload.e164)
    if not norm_e164 or not norm_e164.startswith("+"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid E.164 phone number.",
        )

    existing = db.scalar(select(PhoneNumber).where(PhoneNumber.e164 == norm_e164))
    if existing and existing.tenant_id != tenant.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Phone number is already assigned to a client tenant.",
        )
    if existing:
        existing.status = "active"
        db.commit()
        db.refresh(existing)
        return {"id": existing.id, "e164": existing.e164, "status": existing.status}

    phone = PhoneNumber(
        tenant_id=tenant.id,
        e164=norm_e164,
        provider="livekit",
        purpose="outbound",
        label=payload.friendly_name,
        trunk_id=settings.LIVEKIT_SIP_OUTBOUND_TRUNK_ID or "ST_outbound_twilio_elastic",
        status="active",
    )
    db.add(phone)
    db.commit()
    db.refresh(phone)
    return {"id": phone.id, "e164": phone.e164, "status": phone.status}


@router.get("/pitch/campaigns")
def list_pitch_campaigns(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """List internal Veda Voice pitch campaigns."""
    from api.app.models.outbound import VoiceCampaign

    tenant = _get_or_create_pitch_tenant(db)
    campaigns = db.scalars(
        select(VoiceCampaign)
        .where(VoiceCampaign.tenant_id == tenant.id)
        .order_by(VoiceCampaign.created_at.desc())
    ).all()
    return [
        {
            "id": c.id,
            "name": c.name,
            "purpose": c.purpose,
            "status": c.status,
            "caller_id": c.caller_id_e164,
            "total_contacts": c.total_contacts,
            "completed_contacts": c.completed_contacts,
            "successful_contacts": c.successful_contacts,
            "created_at": c.created_at.isoformat(),
        }
        for c in campaigns
    ]


@router.post("/pitch/campaigns", status_code=status.HTTP_201_CREATED)
def create_pitch_campaign(
    payload: CreatePitchCampaignRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a superadmin-only Veda Voice product pitch campaign with per-business context."""
    from datetime import UTC

    from api.app.models.outbound import CampaignContact, ConsentRecord, VoiceCampaign
    from api.app.services.compliance import normalize_e164_phone

    tenant = _get_or_create_pitch_tenant(db)
    caller_phone = None
    if payload.caller_id_e164:
        norm_cid = normalize_e164_phone(payload.caller_id_e164)
        caller_phone = db.scalar(
            select(PhoneNumber).where(
                PhoneNumber.tenant_id == tenant.id,
                PhoneNumber.e164 == norm_cid,
                PhoneNumber.status == "active",
            )
        )
    if not caller_phone:
        caller_phone = db.scalar(
            select(PhoneNumber).where(
                PhoneNumber.tenant_id == tenant.id,
                PhoneNumber.status == "active",
            )
        )
    if not caller_phone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Configure an internal Veda Voice outbound number first.",
        )

    now = datetime.now(UTC)
    campaign = VoiceCampaign(
        tenant_id=tenant.id,
        name=payload.name,
        purpose="product_pitch",
        prompt_variant="business_mirrored",
        caller_id_e164=caller_phone.e164,
        schedule_window_start=payload.schedule_window_start,
        schedule_window_end=payload.schedule_window_end,
        max_attempts_per_contact=payload.max_attempts_per_contact,
        retry_interval_hours=payload.retry_interval_hours,
        status="draft",
        total_contacts=len(payload.contacts),
        completed_contacts=0,
        successful_contacts=0,
        created_at=now,
        updated_at=now,
    )
    db.add(campaign)
    db.flush()

    for c in payload.contacts:
        norm_phone = normalize_e164_phone(c.phone_number)
        resolved_tz = (c.us_timezone or "").strip() or _resolve_us_timezone(
            f"{c.business_address} {c.website_notes}", c.extracted_phone or norm_phone
        )
        scheduled_utc = _next_us_prime_window(resolved_tz, now=now)
        meta = {
            "business_name": c.business_name.strip(),
            "industry": c.industry.strip(),
            "pain_points": c.pain_points.strip(),
            "business_tone": c.business_tone.strip(),
            "business_address": c.business_address.strip(),
            "business_email": c.business_email.strip(),
            "us_timezone": resolved_tz,
            "website_notes": c.website_notes.strip(),
            "extracted_phone": c.extracted_phone.strip(),
        }
        db.add(
            CampaignContact(
                campaign_id=campaign.id,
                tenant_id=tenant.id,
                phone_number=norm_phone,
                recipient_name=c.recipient_name,
                status="pending",
                next_attempt_at=scheduled_utc,
                metadata_json=meta,
            )
        )
        if c.consented:
            existing_consent = db.scalar(
                select(ConsentRecord).where(
                    ConsentRecord.tenant_id == tenant.id,
                    ConsentRecord.phone_number == norm_phone,
                    ConsentRecord.consent_confirmed.is_(True),
                    ConsentRecord.revoked_at.is_(None),
                )
            )
            if not existing_consent:
                db.add(
                    ConsentRecord(
                        tenant_id=tenant.id,
                        phone_number=norm_phone,
                        ai_voice_disclosed=True,
                        method=c.consent_method,
                        seller_name="Veda Voice",
                        source=c.consent_source,
                        consent_confirmed=True,
                        consent_text=f"Opted-in business prospect ({c.business_name.strip()}) for Veda Voice AI call.",
                    )
                )

    db.commit()
    db.refresh(campaign)
    return {
        "id": campaign.id,
        "name": campaign.name,
        "purpose": campaign.purpose,
        "status": campaign.status,
        "caller_id": campaign.caller_id_e164,
        "total_contacts": campaign.total_contacts,
    }


@router.post("/pitch/campaigns/{campaign_id}/start")
def start_pitch_campaign(campaign_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Start or resume an internal Veda Voice pitch campaign."""
    from datetime import UTC

    from api.app.models.outbound import VoiceCampaign
    from api.app.services.campaign_runner import run_campaign_step

    tenant = _get_or_create_pitch_tenant(db)
    campaign = db.scalar(
        select(VoiceCampaign).where(
            VoiceCampaign.id == campaign_id,
            VoiceCampaign.tenant_id == tenant.id,
        )
    )
    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Pitch campaign not found"
        )

    campaign.status = "running"
    campaign.updated_at = datetime.now(UTC)
    db.commit()
    result = run_campaign_step(campaign.id, db)
    return {"status": "running", "dispatch_result": result}


@router.post("/pitch/campaigns/{campaign_id}/pause")
def pause_pitch_campaign(campaign_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Pause an internal Veda Voice pitch campaign immediately."""
    from datetime import UTC

    from api.app.models.outbound import VoiceCampaign

    tenant = _get_or_create_pitch_tenant(db)
    campaign = db.scalar(
        select(VoiceCampaign).where(
            VoiceCampaign.id == campaign_id,
            VoiceCampaign.tenant_id == tenant.id,
        )
    )
    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Pitch campaign not found"
        )

    campaign.status = "paused"
    campaign.updated_at = datetime.now(UTC)
    db.commit()
    return {"status": "paused", "campaign_id": campaign.id}


@router.get("/pitch/calls/active")
def list_active_pitch_calls(db: Session = Depends(get_db)) -> dict[str, Any]:
    """List active and recent internal Veda Voice pitch calls for live monitoring."""
    tenant = _get_or_create_pitch_tenant(db)
    active = db.scalars(
        select(Call)
        .where(Call.tenant_id == tenant.id, Call.ended_at.is_(None))
        .order_by(Call.started_at.desc())
        .limit(20)
    ).all()
    recent = db.scalars(
        select(Call)
        .where(Call.tenant_id == tenant.id, Call.ended_at.is_not(None))
        .order_by(Call.started_at.desc())
        .limit(15)
    ).all()

    def _serialize(c: Call) -> dict[str, Any]:
        return {
            "id": c.id,
            "call_id": c.call_id,
            "caller_number": c.caller_number,
            "dialed_number": c.dialed_number,
            "outcome": c.outcome,
            "started_at": c.started_at.isoformat() if c.started_at else None,
            "ended_at": c.ended_at.isoformat() if c.ended_at else None,
            "transcript": getattr(c, "transcript", None),
            "summary": getattr(c, "summary", None),
            "message": c.message,
        }

    return {
        "active": [_serialize(c) for c in active],
        "recent": [_serialize(c) for c in recent],
    }


@router.post("/pitch/calls/{call_id}/supervision-token")
def get_pitch_supervision_token(
    call_id: str,
    current_user: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Generate a LiveKit WebRTC token for superadmin to silently listen to a live pitch call."""
    import os
    from datetime import UTC

    tenant = _get_or_create_pitch_tenant(db)
    call = db.scalar(
        select(Call).where(
            (Call.id == call_id) | (Call.call_id == call_id),
            Call.tenant_id == tenant.id,
        )
    )
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch call not found")

    room_name = call.call_id
    supervisor_identity = f"superadmin-{current_user.id[:8]}"
    livekit_url = str(os.getenv("LIVEKIT_URL") or getattr(settings, "LIVEKIT_URL", ""))
    api_key = str(os.getenv("LIVEKIT_API_KEY") or getattr(settings, "LIVEKIT_API_KEY", ""))
    api_secret = str(os.getenv("LIVEKIT_API_SECRET") or getattr(settings, "LIVEKIT_API_SECRET", ""))

    if (not api_key or not api_secret) and (
        os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TESTING")
    ):
        livekit_url = livekit_url or "wss://test.livekit.invalid"
        api_key = api_key or "test-livekit-key"
        api_secret = api_secret or "test-livekit-secret-32bytes-minimum!"
    elif not livekit_url or not api_key or not api_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LiveKit credentials are not configured.",
        )

    token = ""
    try:
        from livekit import api as lk_api

        token = (
            lk_api.AccessToken(api_key, api_secret)
            .with_identity(supervisor_identity)
            .with_name(f"{current_user.full_name or 'Superadmin'} (Listener)")
            .with_grants(
                lk_api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=False,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .to_jwt()
        )
    except Exception as e:
        logger.warning("livekit-api token fallback for pitch listener: %s", e)

    if not token:
        import jwt as pyjwt

        now_ts = int(datetime.now(UTC).timestamp())
        token = pyjwt.encode(
            {
                "sub": supervisor_identity,
                "name": f"{current_user.full_name or 'Superadmin'} (Listener)",
                "iss": api_key,
                "nbf": now_ts - 5,
                "exp": now_ts + (3600 * 6),
                "video": {
                    "roomJoin": True,
                    "room": room_name,
                    "canPublish": False,
                    "canSubscribe": True,
                    "canPublishData": True,
                },
            },
            api_secret,
            algorithm="HS256",
        )

    return {
        "status": "ok",
        "token": token,
        "livekit_url": livekit_url,
        "room_name": room_name,
        "identity": supervisor_identity,
    }


@router.post("/pitch/calls/{call_id}/whisper")
async def whisper_pitch_call(
    call_id: str,
    payload: PitchWhisperRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Send a silent supervisor whisper instruction into an active pitch call."""
    import json

    tenant = _get_or_create_pitch_tenant(db)
    call = db.scalar(
        select(Call).where(
            (Call.id == call_id) | (Call.call_id == call_id),
            Call.tenant_id == tenant.id,
        )
    )
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch call not found")

    if settings.LIVEKIT_API_KEY and settings.LIVEKIT_API_SECRET and settings.LIVEKIT_URL:
        try:
            from livekit.api import LiveKitAPI, SendDataRequest

            lk_client = LiveKitAPI(
                url=settings.LIVEKIT_URL,
                api_key=settings.LIVEKIT_API_KEY,
                api_secret=settings.LIVEKIT_API_SECRET,
            )
            try:
                await lk_client.room.send_data(
                    SendDataRequest(
                        room=call.call_id,
                        data=json.dumps(
                            {
                                "type": "whisper",
                                "instruction": payload.instruction.strip(),
                            }
                        ).encode("utf-8"),
                        kind=1,
                    )
                )
            finally:
                await lk_client.aclose()
        except Exception as e:
            logger.warning("Could not send whisper to pitch room %s: %s", call.call_id, e)

    return {"status": "ok", "call_id": call.call_id, "instruction": payload.instruction.strip()}


class PitchDemoCallRequest(BaseModel):
    phone_number: str = "+15550198888"
    recipient_name: str = "Owner"
    business_name: str
    industry: str
    pain_points: str = ""
    business_tone: str = "friendly, consultative"
    business_address: str = ""
    business_email: str = ""
    website_notes: str = ""


@router.post("/pitch/demo-call")
async def start_pitch_demo_call(
    payload: PitchDemoCallRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Start a live WebRTC browser demo call with the AI agent using real business context."""
    import json
    import os
    import uuid
    from datetime import UTC

    tenant = _get_or_create_pitch_tenant(db)
    room_name = f"out-pitch-{uuid.uuid4().hex[:8]}"
    call_id = room_name

    lk_url = str(os.getenv("LIVEKIT_URL") or getattr(settings, "LIVEKIT_URL", ""))
    lk_key = str(os.getenv("LIVEKIT_API_KEY") or getattr(settings, "LIVEKIT_API_KEY", ""))
    lk_secret = str(os.getenv("LIVEKIT_API_SECRET") or getattr(settings, "LIVEKIT_API_SECRET", ""))

    if (not lk_key or not lk_secret) and (os.getenv("PYTEST_CURRENT_TEST") or os.getenv("TESTING")):
        lk_url = lk_url or "wss://test.livekit.invalid"
        lk_key = lk_key or "test-livekit-key"
        lk_secret = lk_secret or "test-livekit-secret-32bytes-minimum!"
    elif not lk_url or not lk_key or not lk_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="LiveKit credentials are not configured.",
        )

    dispatch_meta = {
        "tenant_id": tenant.id,
        "call_id": call_id,
        "direction": "outbound",
        "purpose": "product_pitch",
        "recipient_name": payload.recipient_name.strip() or "Owner",
        "business_name": payload.business_name.strip(),
        "industry": payload.industry.strip(),
        "pain_points": payload.pain_points.strip(),
        "business_tone": payload.business_tone.strip(),
        "business_address": payload.business_address.strip(),
        "business_email": payload.business_email.strip(),
        "website_notes": payload.website_notes.strip(),
        "contact_phone": payload.phone_number.strip(),
    }

    if lk_url and lk_key and lk_secret and not lk_url.startswith("wss://test."):
        try:
            from livekit import api as lk_api

            async with lk_api.LiveKitAPI(lk_url, lk_key, lk_secret) as lk:
                await lk.agent_dispatch.create_dispatch(
                    lk_api.CreateAgentDispatchRequest(
                        agent_name="receptionist",
                        room=room_name,
                        metadata=json.dumps(dispatch_meta),
                    )
                )
        except Exception as e:
            logger.warning("LiveKit demo dispatch warning for %s: %s", room_name, e)

    token = ""
    try:
        from livekit import api as lk_api

        token = (
            lk_api.AccessToken(lk_key, lk_secret)
            .with_identity(f"demo-prospect-{room_name[-6:]}")
            .with_name(f"{payload.recipient_name} ({payload.business_name})")
            .with_grants(
                lk_api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .to_jwt()
        )
    except Exception:
        import jwt as pyjwt

        now_ts = int(datetime.now(UTC).timestamp())
        token = pyjwt.encode(
            {
                "sub": f"demo-prospect-{room_name[-6:]}",
                "name": f"{payload.recipient_name} ({payload.business_name})",
                "iss": lk_key,
                "nbf": now_ts - 5,
                "exp": now_ts + (3600 * 6),
                "video": {
                    "roomJoin": True,
                    "room": room_name,
                    "canPublish": True,
                    "canSubscribe": True,
                    "canPublishData": True,
                },
            },
            lk_secret,
            algorithm="HS256",
        )

    db.add(
        Call(
            tenant_id=tenant.id,
            call_id=call_id,
            caller_number=payload.phone_number.strip() or "+15550198888",
            dialed_number="Veda Voice Demo",
            direction="outbound",
            started_at=datetime.now(UTC),
            outcome="in_progress",
            tags=["product_pitch", "webrtc_demo"],
            message=dispatch_meta,
        )
    )
    db.commit()

    return {
        "status": "ok",
        "token": token,
        "livekit_url": lk_url,
        "room_name": room_name,
        "call_id": call_id,
    }


@router.post("/pitch/calls/{call_id}/end")
def end_pitch_call(call_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Mark an active pitch call as ended."""
    from datetime import UTC

    tenant = _get_or_create_pitch_tenant(db)
    call = db.scalar(
        select(Call).where(
            (Call.id == call_id) | (Call.call_id == call_id),
            Call.tenant_id == tenant.id,
        )
    )
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch call not found")

    if not call.ended_at:
        call.ended_at = datetime.now(UTC)
        if call.outcome == "in_progress":
            call.outcome = "completed"
        db.commit()
    return {"status": "ended", "call_id": call.call_id}


def _resolve_us_timezone(text: str, phone: str = "") -> str:
    """Infer US IANA timezone from business address/state or phone area code."""
    import re

    upper = f" {text.upper()} "
    if any(
        tok in upper
        for tok in (
            " CA ",
            " WA ",
            " OR ",
            " NV ",
            "CALIFORNIA",
            "SEATTLE",
            "LOS ANGELES",
            "SAN DIEGO",
            "SAN FRANCISCO",
            "LAS VEGAS",
            "PORTLAND",
        )
    ):
        return "America/Los_Angeles"
    if any(
        tok in upper for tok in (" CO ", " AZ ", " UT ", " NM ", " DENVER", "PHOENIX", "SALT LAKE")
    ):
        return "America/Denver"
    if any(
        tok in upper
        for tok in (
            " TX ",
            " IL ",
            " MN ",
            " WI ",
            " MO ",
            " TN ",
            " LA ",
            " OK ",
            "TEXAS",
            "DALLAS",
            "BEDFORD",
            "AUSTIN",
            "HOUSTON",
            "CHICAGO",
            "NASHVILLE",
        )
    ):
        return "America/Chicago"
    if any(
        tok in upper
        for tok in (
            " NY ",
            " FL ",
            " GA ",
            " NC ",
            " VA ",
            " MA ",
            " PA ",
            " NJ ",
            "NEW YORK",
            "MIAMI",
            "ATLANTA",
            "BOSTON",
        )
    ):
        return "America/New_York"

    digits = re.sub(r"\D", "", phone)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    area = digits[:3] if len(digits) >= 3 else ""
    if area in {"213", "310", "323", "415", "408", "619", "858", "949", "206", "425", "503", "702"}:
        return "America/Los_Angeles"
    if area in {"303", "720", "602", "480", "801", "505"}:
        return "America/Denver"
    if area in {"214", "469", "972", "817", "512", "713", "281", "210", "312", "615"}:
        return "America/Chicago"
    return "America/New_York"


def _next_us_prime_window(
    tz_name: str, now: datetime | None = None, days_offset: int = 0
) -> datetime:
    """Return the next US business prime calling window (09:30 or 14:00 local Mon-Fri) in UTC."""
    from datetime import UTC, timedelta
    from zoneinfo import ZoneInfo

    ref = now or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    tz = ZoneInfo(tz_name)
    local = (ref + timedelta(days=days_offset)).astimezone(tz)

    # Candidate slots on target day or subsequent days (never weekends, never after hours)
    for d in range(0, 5):
        day = local + timedelta(days=d)
        if day.weekday() >= 5:
            continue
        morning = day.replace(hour=9, minute=30, second=0, microsecond=0)
        afternoon = day.replace(hour=14, minute=0, second=0, microsecond=0)
        if d == 0 and days_offset == 0:
            if local < morning:
                return morning.astimezone(UTC)
            if morning <= local < day.replace(hour=11, minute=30, second=0, microsecond=0):
                return local.astimezone(UTC)
            if local < afternoon:
                return afternoon.astimezone(UTC)
            if afternoon <= local < day.replace(hour=16, minute=30, second=0, microsecond=0):
                return local.astimezone(UTC)
        else:
            return morning.astimezone(UTC)
    return (
        (local + timedelta(days=1))
        .replace(hour=9, minute=30, second=0, microsecond=0)
        .astimezone(UTC)
    )


class PitchExtractWebsiteRequest(BaseModel):
    url: str


class PitchExtractBatchRequest(BaseModel):
    urls: list[str] = Field(default_factory=list)


@router.post("/pitch/extract-website")
async def extract_pitch_website(payload: PitchExtractWebsiteRequest) -> dict[str, Any]:
    """Fetch a prospect website URL and autofill business details (OpenCode Go LLM + HTML fallback).

    In non-production environments, keeps phone_number as a dummy test number (+15550198888)
    and returns extracted_phone separately for when going live.
    """
    import html as html_lib
    import ipaddress
    import json
    import os
    import re
    import socket
    from urllib.parse import urlparse

    import httpx

    raw_url = payload.url.strip()
    if not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"

    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or restricted website URL.",
        )

    try:
        resolved_ip = ipaddress.ip_address(socket.gethostbyname(host))
        if resolved_ip.is_private or resolved_ip.is_loopback or resolved_ip.is_link_local:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Private or loopback URLs are not allowed.",
            )
    except HTTPException:
        raise
    except Exception:
        pass

    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as http_client:
            resp = await http_client.get(
                raw_url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; VedaVoiceBot/1.0)"},
            )
            resp.raise_for_status()
            page_html = resp.text[:150_000]
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not fetch website: {exc}",
        ) from exc

    # Extract title, meta description, tel: links, and clean text
    title_match = re.search(r"<title[^>]*>(.*?)</title>", page_html, re.IGNORECASE | re.DOTALL)
    title_text = (
        html_lib.unescape(re.sub(r"\s+", " ", title_match.group(1)).strip()) if title_match else ""
    )

    desc_match = re.search(
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']',
        page_html,
        re.IGNORECASE | re.DOTALL,
    )
    meta_desc = (
        html_lib.unescape(re.sub(r"\s+", " ", desc_match.group(1)).strip()) if desc_match else ""
    )

    tel_match = re.search(r'href=["\']tel:([^"\']+)["\']', page_html, re.IGNORECASE)
    phone_regex = re.search(r"(\+?\d[\d\s().-]{8,16}\d)", page_html)
    raw_phone = (
        tel_match.group(1) if tel_match else (phone_regex.group(1) if phone_regex else "")
    ).strip()
    digits = re.sub(r"\D", "", raw_phone)
    extracted_phone = f"+{digits}" if len(digits) >= 10 else ""
    if len(digits) == 10:
        extracted_phone = f"+1{digits}"

    clean_text = re.sub(
        r"<(script|style|noscript)[^>]*>.*?</\1>", " ", page_html, flags=re.IGNORECASE | re.DOTALL
    )
    clean_text = re.sub(r"<[^>]+>", " ", clean_text)
    clean_text = html_lib.unescape(re.sub(r"\s+", " ", clean_text)).strip()[:5000]

    og_site_match = re.search(
        r'<meta[^>]+property=["\']og:site_name["\'][^>]+content=["\'](.*?)["\']',
        page_html,
        re.IGNORECASE | re.DOTALL,
    )
    og_site_name = html_lib.unescape(og_site_match.group(1).strip()) if og_site_match else ""

    title_parts = [p.strip() for p in re.split(r"\s*[|\-–—]\s*", title_text) if p.strip()]
    best_name = og_site_name
    if not best_name and title_parts:
        # Prefer the brand segment over generic SEO phrases like "Dentist in Bedford TX"
        non_generic = [
            p
            for p in title_parts
            if not re.search(r"\b(in|near|best|top|home)\b", p, re.IGNORECASE)
        ]
        best_name = (non_generic[0] if non_generic else title_parts[-1])[:120]

    combined_lower = f"{title_text} {meta_desc} {clean_text[:1000]}".lower()
    inferred_industry = "local service business"
    industry_keywords = [
        (("dental", "dentist", "orthodont", "crowns", "teeth"), "dental clinic"),
        (("hvac", "air conditioning", "heating", "furnace"), "HVAC & cooling"),
        (("plumbing", "plumber", "drain", "water heater"), "plumbing"),
        (("salon", "hair", "barber", "spa", "nails"), "hair & beauty salon"),
        (("auto repair", "mechanic", "brake", "tire"), "auto repair"),
        (("law firm", "attorney", "lawyer", "legal"), "law firm"),
        (("veterinary", "vet clinic", "pet care"), "veterinary clinic"),
        (("chiropractic", "chiropractor"), "chiropractic clinic"),
        (("roofing", "roofer"), "roofing"),
    ]
    for kws, label in industry_keywords:
        if any(kw in combined_lower for kw in kws):
            inferred_industry = label
            break

    mailto_match = re.search(r'href=["\']mailto:([^"\'?]+)', page_html, re.IGNORECASE)
    email_regex = re.search(r"([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", clean_text)
    raw_email = (
        mailto_match.group(1) if mailto_match else (email_regex.group(1) if email_regex else "")
    ).strip()
    if raw_email.lower().endswith((".png", ".jpg", ".svg", ".webp", ".css", ".js")):
        raw_email = ""

    extracted: dict[str, str] = {
        "business_name": best_name or host,
        "industry": inferred_industry,
        "pain_points": "missed inbound calls, after-hours inquiries, manual appointment booking",
        "business_tone": "friendly, consultative",
        "business_address": "",
        "business_email": raw_email,
        "website_notes": meta_desc[:400] or clean_text[:300],
        "recipient_name": "Owner",
        "extracted_phone": extracted_phone,
    }

    opencode_key = os.getenv("OPENCODE_GO_API_KEY", "").strip()
    opencode_url = os.getenv(
        "OPENCODE_GO_API_URL", "https://opencode.ai/zen/v1/chat/completions"
    ).strip()
    opencode_model = os.getenv("OPENCODE_GO_MODEL", "kimi-k2.5").strip()

    if opencode_key:
        try:
            prompt_msg = (
                "Extract business details from this website text as strict JSON with keys: "
                "business_name, industry, pain_points, business_tone, business_address, "
                "website_notes, recipient_name, extracted_phone. Keep values concise.\n\n"
                f"URL: {raw_url}\nTITLE: {title_text}\nMETA: {meta_desc}\nTEXT: {clean_text[:3500]}"
            )
            async with httpx.AsyncClient(timeout=20.0) as llm_client:
                llm_resp = await llm_client.post(
                    opencode_url,
                    headers={
                        "Authorization": f"Bearer {opencode_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": opencode_model,
                        "messages": [{"role": "user", "content": prompt_msg}],
                        "temperature": 0.2,
                    },
                )
                if llm_resp.status_code == 200:
                    content = (
                        llm_resp.json()
                        .get("choices", [{}])[0]
                        .get("message", {})
                        .get("content", "")
                    )
                    json_match = re.search(r"\{.*\}", content, re.DOTALL)
                    if json_match:
                        parsed_json = json.loads(json_match.group(0))
                        for k in extracted:
                            if parsed_json.get(k):
                                extracted[k] = str(parsed_json[k]).strip()
        except Exception as exc:
            logger.warning("OpenCode Go extraction fallback to HTML parser: %s", exc)

    env_name = str(
        os.getenv("ENVIRONMENT") or getattr(settings, "ENVIRONMENT", "development") or "development"
    ).lower()
    is_prod = env_name == "production"
    dev_dummy_phone = "+15550198888"

    us_tz = _resolve_us_timezone(
        f"{extracted['business_address']} {extracted['website_notes']}",
        extracted["extracted_phone"],
    )
    sched_utc = _next_us_prime_window(us_tz)
    from zoneinfo import ZoneInfo

    sched_ist = sched_utc.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%b %d, %I:%M %p IST")
    sched_local = sched_utc.astimezone(ZoneInfo(us_tz)).strftime("%b %d, %I:%M %p %Z")

    return {
        **extracted,
        "url": raw_url,
        "us_timezone": us_tz,
        "scheduled_at_utc": sched_utc.isoformat(),
        "scheduled_ist_display": sched_ist,
        "scheduled_local_display": sched_local,
        "phone_number": (extracted["extracted_phone"] or dev_dummy_phone)
        if is_prod
        else dev_dummy_phone,
        "using_dummy_phone": not is_prod,
    }


@router.post("/pitch/extract-batch")
async def extract_pitch_batch(payload: PitchExtractBatchRequest) -> dict[str, Any]:
    """Extract up to 100 prospect websites concurrently with US prime-window auto-scheduling."""
    import asyncio

    urls = [u.strip() for u in payload.urls if u.strip()][:100]
    sem = asyncio.Semaphore(10)

    async def _one(u: str) -> dict[str, Any]:
        async with sem:
            try:
                res = await extract_pitch_website(PitchExtractWebsiteRequest(url=u))
                return {"ok": True, **res}
            except HTTPException as exc:
                return {"ok": False, "url": u, "error": exc.detail}
            except Exception as exc:
                return {"ok": False, "url": u, "error": str(exc)}

    results = await asyncio.gather(*[_one(u) for u in urls])
    succeeded = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    return {
        "total": len(urls),
        "succeeded_count": len(succeeded),
        "failed_count": len(failed),
        "items": succeeded,
        "errors": failed,
    }


@router.get("/pitch/calls-and-leads")
def list_pitch_calls_and_leads(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """Return all internal pitch calls & leads (terminal sims, WebRTC demos, and production calls)."""
    tenant = _get_or_create_pitch_tenant(db)
    calls = db.scalars(
        select(Call).where(Call.tenant_id == tenant.id).order_by(Call.started_at.desc()).limit(100)
    ).all()

    items: list[dict[str, Any]] = []
    for c in calls:
        duration_s = 0
        if c.started_at and c.ended_at:
            duration_s = max(0, int((c.ended_at - c.started_at).total_seconds()))
        msg = c.message if isinstance(c.message, dict) else {}
        tags = c.tags if isinstance(c.tags, list) else []
        source = (
            "terminal_sim"
            if "terminal_sim" in tags
            else ("webrtc_demo" if "webrtc_demo" in tags else "production_outbound")
        )
        items.append(
            {
                "id": c.id,
                "call_id": c.call_id,
                "caller_number": c.caller_number,
                "dialed_number": c.dialed_number,
                "outcome": c.outcome,
                "started_at": c.started_at.isoformat() if c.started_at else None,
                "ended_at": c.ended_at.isoformat() if c.ended_at else None,
                "duration_seconds": duration_s,
                "recording_url": c.recording_url,
                "source": source,
                "business_name": msg.get("business_name") or "Unknown Business",
                "industry": msg.get("industry") or "",
                "recipient_name": msg.get("recipient_name") or "Owner",
                "pain_points": msg.get("pain_points") or "",
                "transcript": c.transcript if isinstance(c.transcript, list) else [],
                "tags": tags,
            }
        )
    return items


@router.get("/pitch/recordings/{call_id}")
def get_pitch_recording(call_id: str) -> Any:
    """Stream a WAV call recording for a superadmin pitch call."""
    from pathlib import Path

    from fastapi.responses import FileResponse

    safe_id = "".join(ch for ch in call_id if ch.isalnum() or ch in ("-", "_"))
    wav_path = Path("data/pitch_recordings") / f"{safe_id}.wav"
    if not wav_path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recording not found.",
        )
    return FileResponse(path=str(wav_path), media_type="audio/wav", filename=f"{safe_id}.wav")


class PitchCallbackScheduleRequest(BaseModel):
    callback_at_iso: str | None = None
    outcome: str = "disconnected_early"


@router.post("/pitch/contacts/{contact_id}/reschedule")
def reschedule_pitch_contact(
    contact_id: str,
    payload: PitchCallbackScheduleRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Schedule exact requested callback time or +1-2 day US prime-window retry on disconnect."""
    from datetime import UTC

    from api.app.models.outbound import CampaignContact
    from api.app.services.campaign_runner import handle_campaign_contact_outcome

    tenant = _get_or_create_pitch_tenant(db)
    contact = db.scalar(
        select(CampaignContact).where(
            CampaignContact.id == contact_id,
            CampaignContact.tenant_id == tenant.id,
        )
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch contact not found")

    if payload.callback_at_iso:
        dt = datetime.fromisoformat(payload.callback_at_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        contact.status = "failed"
        contact.last_outcome = "callback_requested"
        contact.next_attempt_at = dt
        db.commit()
        return {
            "status": "scheduled_callback",
            "contact_id": contact.id,
            "next_attempt_at": dt.isoformat(),
        }

    res = handle_campaign_contact_outcome(db, contact.id, payload.outcome)
    db.refresh(contact)
    return {
        "status": "rescheduled",
        "contact_id": contact.id,
        "next_attempt_at": contact.next_attempt_at.isoformat() if contact.next_attempt_at else None,
        "campaign_result": res,
    }


@router.get("/pitch/stats")
def get_pitch_goal_stats(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Return December conversion goal progress (target: 20 demos) and daily funnel metrics."""
    from datetime import UTC

    from api.app.models.outbound import CampaignContact

    tenant = _get_or_create_pitch_tenant(db)
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    all_calls = db.scalars(select(Call).where(Call.tenant_id == tenant.id)).all()
    today_dials = len(
        [
            c
            for c in all_calls
            if c.started_at
            and (c.started_at.replace(tzinfo=UTC) if c.started_at.tzinfo is None else c.started_at)
            >= today_start
        ]
    )
    demos_booked = sum(
        1 for c in all_calls if c.outcome in ("demo_booked", "answered_booked", "booked")
    )
    live_connects = sum(
        1
        for c in all_calls
        if c.outcome
        in ("demo_booked", "answered_booked", "interested_followup", "info_provided", "completed")
    )
    queued_contacts = (
        db.scalar(
            select(func.count(CampaignContact.id)).where(
                CampaignContact.tenant_id == tenant.id,
                CampaignContact.status.in_(["pending", "failed"]),
            )
        )
        or 0
    )

    return {
        "december_target": 20,
        "demos_booked": demos_booked,
        "today_dials": today_dials,
        "live_connects": live_connects,
        "total_calls": len(all_calls),
        "queued_leads": int(queued_contacts),
    }


@router.delete("/pitch/campaigns/{campaign_id}")
def delete_pitch_campaign(campaign_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Delete an internal pitch campaign and its contacts."""
    from sqlalchemy import delete

    from api.app.models.outbound import CampaignContact, VoiceCampaign

    tenant = _get_or_create_pitch_tenant(db)
    campaign = db.scalar(
        select(VoiceCampaign).where(
            VoiceCampaign.id == campaign_id,
            VoiceCampaign.tenant_id == tenant.id,
        )
    )
    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Pitch campaign not found"
        )

    db.execute(delete(CampaignContact).where(CampaignContact.campaign_id == campaign.id))
    db.delete(campaign)
    db.commit()
    return {"status": "deleted", "campaign_id": campaign_id}


@router.delete("/pitch/calls/{call_id}")
def delete_pitch_call(call_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Delete an internal pitch call record."""
    tenant = _get_or_create_pitch_tenant(db)
    call = db.scalar(
        select(Call).where(
            (Call.id == call_id) | (Call.call_id == call_id),
            Call.tenant_id == tenant.id,
        )
    )
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch call not found")

    db.delete(call)
    db.commit()
    return {"status": "deleted", "call_id": call_id}


@router.get("/pitch/campaigns/{campaign_id}/contacts")
def list_pitch_campaign_contacts(
    campaign_id: str, db: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    """List every contact inside a pitch campaign with US/IST scheduled window."""
    from datetime import UTC
    from zoneinfo import ZoneInfo

    from api.app.models.outbound import CampaignContact, VoiceCampaign

    tenant = _get_or_create_pitch_tenant(db)
    campaign = db.scalar(
        select(VoiceCampaign).where(
            VoiceCampaign.id == campaign_id,
            VoiceCampaign.tenant_id == tenant.id,
        )
    )
    if not campaign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Pitch campaign not found"
        )

    contacts = db.scalars(
        select(CampaignContact)
        .where(CampaignContact.campaign_id == campaign.id)
        .order_by(CampaignContact.next_attempt_at.asc())
    ).all()

    out: list[dict[str, Any]] = []
    for c in contacts:
        meta = c.metadata_json if isinstance(c.metadata_json, dict) else {}
        us_tz = str(meta.get("us_timezone") or "America/New_York")
        local_disp = ""
        ist_disp = ""
        if c.next_attempt_at:
            dt_utc = (
                c.next_attempt_at.replace(tzinfo=UTC)
                if c.next_attempt_at.tzinfo is None
                else c.next_attempt_at
            )
            local_disp = dt_utc.astimezone(ZoneInfo(us_tz)).strftime("%b %d, %I:%M %p %Z")
            ist_disp = dt_utc.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%b %d, %I:%M %p IST")

        out.append(
            {
                "id": c.id,
                "phone_number": c.phone_number,
                "recipient_name": c.recipient_name,
                "business_name": meta.get("business_name") or "Unknown",
                "industry": meta.get("industry") or "",
                "business_email": meta.get("business_email") or "",
                "extracted_phone": meta.get("extracted_phone") or "",
                "us_timezone": us_tz,
                "status": c.status,
                "last_outcome": c.last_outcome,
                "attempts_count": c.attempts_count,
                "next_attempt_at": c.next_attempt_at.isoformat() if c.next_attempt_at else None,
                "scheduled_local_display": local_disp,
                "scheduled_ist_display": ist_disp,
            }
        )
    return out


@router.post("/pitch/contacts/{contact_id}/opt-out")
def opt_out_pitch_contact(contact_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Immediately mark a pitch contact opted-out and add to suppression list."""
    from api.app.models.outbound import CampaignContact
    from api.app.services.campaign_runner import handle_campaign_contact_outcome

    tenant = _get_or_create_pitch_tenant(db)
    contact = db.scalar(
        select(CampaignContact).where(
            CampaignContact.id == contact_id,
            CampaignContact.tenant_id == tenant.id,
        )
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch contact not found")

    res = handle_campaign_contact_outcome(db, contact.id, "answered_opt_out")
    return {"status": "opted_out", "contact_id": contact.id, "result": res}


@router.get("/pitch/calendar/connect")
def connect_pitch_google_calendar(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Generate Google OAuth 2.0 consent URL for the internal Veda Voice pitch calendar."""
    from api.app.routers.calendar import initiate_google_oauth

    tenant = _get_or_create_pitch_tenant(db)
    return dict(initiate_google_oauth(request=request, tenant=tenant))


@router.get("/pitch/calendar/events")
def list_pitch_calendar_events(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fetch real upcoming events from the connected Google Calendar and local pitch bookings."""
    from datetime import UTC, timedelta

    import httpx

    from api.app.models.booking import Booking, TenantIntegration
    from api.app.services.calendar.availability import _get_tenant_calendar_provider
    from api.app.services.calendar.google import GoogleCalendarProvider

    tenant = _get_or_create_pitch_tenant(db)
    integration = db.scalar(
        select(TenantIntegration).where(TenantIntegration.tenant_id == tenant.id)
    )
    now = datetime.now(UTC)
    time_min = now.isoformat().replace("+00:00", "Z")
    time_max = (now + timedelta(days=14)).isoformat().replace("+00:00", "Z")

    google_events: list[dict[str, Any]] = []
    calendar_error: str | None = None
    if integration and integration.status == "connected":
        try:
            provider, cal_id = _get_tenant_calendar_provider(tenant.id, db)
            if isinstance(provider, GoogleCalendarProvider):
                token = provider._ensure_access_token()
                resp = httpx.get(
                    f"https://www.googleapis.com/calendar/v3/calendars/{cal_id or 'primary'}/events",
                    params={
                        "timeMin": time_min,
                        "timeMax": time_max,
                        "singleEvents": "true",
                        "orderBy": "startTime",
                        "maxResults": 30,
                    },
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    for ev in resp.json().get("items", []):
                        start_obj = ev.get("start") or {}
                        end_obj = ev.get("end") or {}
                        google_events.append(
                            {
                                "id": ev.get("id"),
                                "summary": ev.get("summary") or "(Busy)",
                                "start": start_obj.get("dateTime") or start_obj.get("date"),
                                "end": end_obj.get("dateTime") or end_obj.get("date"),
                                "status": ev.get("status") or "confirmed",
                                "html_link": ev.get("htmlLink"),
                                "hangout_link": ev.get("hangoutLink"),
                                "attendees": [
                                    a.get("email")
                                    for a in (ev.get("attendees") or [])
                                    if a.get("email")
                                ],
                                "source": "google_calendar",
                            }
                        )
                else:
                    calendar_error = f"Google Calendar returned HTTP {resp.status_code}"
        except Exception as exc:
            calendar_error = str(exc)

    local_bookings = db.scalars(
        select(Booking)
        .where(Booking.tenant_id == tenant.id, Booking.status.in_(["confirmed", "held"]))
        .order_by(Booking.start_at.asc())
        .limit(30)
    ).all()

    return {
        "connected": bool(integration and integration.status == "connected"),
        "calendar_error": calendar_error,
        "google_events": google_events,
        "local_bookings": [
            {
                "id": b.id,
                "customer_name": b.customer_name,
                "customer_email": b.customer_email,
                "customer_phone": b.customer_phone,
                "service_type": b.service_type,
                "start_at": b.start_at.isoformat() if b.start_at else None,
                "end_at": b.end_at.isoformat() if b.end_at else None,
                "status": b.status,
                "meet_link": b.meet_link,
                "notes": b.notes,
            }
            for b in local_bookings
        ],
    }


class PitchManualBookingRequest(BaseModel):
    customer_name: str
    business_name: str = ""
    customer_email: str
    customer_phone: str = "+15550198888"
    start_at_iso: str
    duration_minutes: int = 30
    notes: str = ""


@router.post("/pitch/calendar/bookings/manual", status_code=status.HTTP_201_CREATED)
def create_pitch_manual_booking(
    payload: PitchManualBookingRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Create a manual demo booking, sync to Google Calendar (anti-double-booking), and send SMTP email."""
    from datetime import UTC, timedelta

    from api.app.models.booking import Booking
    from api.app.services.calendar.booking import SlotUnavailableError, confirm_booking

    tenant = _get_or_create_pitch_tenant(db)
    start_at = datetime.fromisoformat(payload.start_at_iso.replace("Z", "+00:00"))
    if start_at.tzinfo is None:
        start_at = start_at.replace(tzinfo=UTC)
    dur_mins = max(15, min(120, payload.duration_minutes))
    end_at = start_at + timedelta(minutes=dur_mins)

    conflict = db.scalar(
        select(Booking).where(
            Booking.tenant_id == tenant.id,
            Booking.status.in_(["confirmed", "held"]),
            Booking.start_at < end_at,
            Booking.end_at > start_at,
        )
    )
    if conflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Slot conflicts with existing booking ({conflict.customer_name}).",
        )

    service_label = (
        f"Veda Voice Demo — {payload.business_name.strip()}"
        if payload.business_name.strip()
        else "Veda Voice Live Demo"
    )
    try:
        booking = confirm_booking(
            tenant_id=tenant.id,
            slot_start=start_at,
            duration_minutes=dur_mins,
            customer_name=payload.customer_name.strip(),
            customer_phone=payload.customer_phone.strip() or "+15550198888",
            customer_email=payload.customer_email.strip(),
            service_type=service_label,
            notes=payload.notes.strip(),
            db=db,
        )
    except (ValueError, SlotUnavailableError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return {
        "id": booking.id,
        "customer_name": booking.customer_name,
        "customer_email": booking.customer_email,
        "service_type": booking.service_type,
        "start_at": booking.start_at.isoformat(),
        "end_at": booking.end_at.isoformat(),
        "status": booking.status,
        "calendar_event_id": booking.calendar_event_id,
        "meet_link": booking.meet_link,
    }


class PitchCallOutcomeRequest(BaseModel):
    outcome: str


@router.patch("/pitch/calls/{call_id}/outcome")
def update_pitch_call_outcome(
    call_id: str,
    payload: PitchCallOutcomeRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update outcome tag on an internal pitch call (updates conversion goal tracker)."""
    allowed = {
        "demo_booked",
        "interested_followup",
        "completed",
        "answered_opt_out",
        "no_answer",
        "disconnected_early",
    }
    clean_outcome = payload.outcome.strip().lower()
    if clean_outcome not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid outcome. Allowed: {sorted(allowed)}",
        )

    tenant = _get_or_create_pitch_tenant(db)
    call = db.scalar(
        select(Call).where(
            (Call.id == call_id) | (Call.call_id == call_id),
            Call.tenant_id == tenant.id,
        )
    )
    if not call:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pitch call not found")

    call.outcome = clean_outcome
    db.commit()
    return {"status": "updated", "call_id": call.call_id, "outcome": call.outcome}


@router.post("/pitch/campaigns/run-due")
def run_due_pitch_campaigns(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Immediately run due contacts across all running internal pitch campaigns."""
    from api.app.models.outbound import VoiceCampaign
    from api.app.services.campaign_runner import run_campaign_step

    tenant = _get_or_create_pitch_tenant(db)
    running = db.scalars(
        select(VoiceCampaign).where(
            VoiceCampaign.tenant_id == tenant.id,
            VoiceCampaign.status == "running",
        )
    ).all()

    total_dispatched = 0
    total_skipped = 0
    for camp in running:
        res = run_campaign_step(camp.id, db)
        total_dispatched += int(res.get("dispatched", 0) or 0)
        total_skipped += int(res.get("skipped", 0) or 0)

    return {
        "campaigns_checked": len(running),
        "dispatched": total_dispatched,
        "skipped": total_skipped,
    }


@router.get("/pitch/calendar/slots")
def list_pitch_free_slots(
    date_str: str | None = None,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return available 30-min demo slots filtered against Google Calendar & local bookings."""
    from datetime import UTC, timedelta

    from api.app.models.booking import Booking
    from api.app.services.calendar.availability import _get_tenant_calendar_provider

    tenant = _get_or_create_pitch_tenant(db)
    now = datetime.now(UTC)
    if date_str:
        try:
            target_day = datetime.fromisoformat(date_str).replace(tzinfo=UTC)
        except ValueError:
            target_day = now
    else:
        target_day = now

    day_start = target_day.replace(hour=9, minute=0, second=0, microsecond=0)
    day_end = target_day.replace(hour=19, minute=0, second=0, microsecond=0)

    busy_ranges: list[tuple[datetime, datetime]] = []
    local_rows = db.scalars(
        select(Booking).where(
            Booking.tenant_id == tenant.id,
            Booking.status.in_(["confirmed", "held"]),
            Booking.start_at < day_end,
            Booking.end_at > day_start,
        )
    ).all()
    for b in local_rows:
        bs = b.start_at.replace(tzinfo=UTC) if b.start_at.tzinfo is None else b.start_at
        be = b.end_at.replace(tzinfo=UTC) if b.end_at.tzinfo is None else b.end_at
        busy_ranges.append((bs, be))

    try:
        provider, cal_id = _get_tenant_calendar_provider(tenant.id, db)
        if provider is not None:
            for iv in provider.free_busy(cal_id, day_start, day_end):
                bs = iv.start.replace(tzinfo=UTC) if iv.start.tzinfo is None else iv.start
                be = iv.end.replace(tzinfo=UTC) if iv.end.tzinfo is None else iv.end
                busy_ranges.append((bs, be))
    except Exception:
        pass

    slots: list[dict[str, Any]] = []
    cur = day_start
    while cur + timedelta(minutes=30) <= day_end:
        slot_end = cur + timedelta(minutes=30)
        is_busy = any(bs < slot_end and be > cur for bs, be in busy_ranges)
        if cur > now and not is_busy:
            slots.append(
                {
                    "start_iso": cur.isoformat(),
                    "label": cur.strftime("%I:%M %p UTC"),
                }
            )
        cur = slot_end

    return {"date": day_start.date().isoformat(), "slots": slots[:16]}
