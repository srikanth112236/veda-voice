/**
 * Typed API client for VedaVoice FastAPI backend.
 */

import type {
  DemoAnalysis,
  DemoPublicConfig,
  DemoSession,
  DemoSessionStatus,
  DemoSettings,
} from "./demo-types";

const API_BASE = ""; // Relative path to use Next.js rewrites to http://localhost:8000

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: "platform_admin" | "tenant_owner" | "tenant_manager" | "tenant_staff";
  tenant_id: string | null;
  tenant_name: string | null;
  is_impersonated?: boolean;
  impersonator_id?: string | null;
  impersonator_email?: string | null;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface TestCallSessionResponse {
  room_name: string;
  livekit_url: string;
  token: string;
  playground_url: string;
  call_id: string;
}

export interface CallListItem {
  id: string;
  call_id: string;
  caller_number: string;
  dialed_number: string;
  started_at: string;
  duration_s: number;
  outcome: string;
  urgency: string;
  turn_count: number;
  latency_p50_ms: number;
  caller_name: string | null;
  service_address: string | null;
  summary?: string | null;
  service_requested?: string | null;
  is_followed_up?: boolean;
  sentiment_label?: string;
  lead_score?: number;
  lost_reason?: string | null;
  qa_score?: number;
  qa_flags?: string[];
  csat_score?: number;
  contact_id?: string | null;
}

export interface CallDetail {
  id: string;
  contact_id?: string | null;
  call_id: string;
  caller_number: string;
  dialed_number: string;
  started_at: string;
  ended_at: string | null;
  duration_s: number;
  outcome: string;
  urgency: string;
  turn_count: number;
  latency_p50_ms: number;
  latency_p95_ms: number;
  eou_p50_ms?: number;
  eou_p95_ms?: number;
  ttft_p50_ms?: number;
  ttft_p95_ms?: number;
  ttfb_p50_ms?: number;
  ttfb_p95_ms?: number;
  turn_latencies_ms: number[];
  transcript: Array<{ role: string; text: string; time: string; interrupted?: boolean; latency_ms?: number }>;
  message: {
    name?: string;
    phone?: string;
    message?: string;
    urgency?: string;
    address?: string;
    phone_confirmed?: boolean;
  } | null;
  summary?: string | null;
  service_requested?: string | null;
  is_followed_up?: boolean;
  tags: string[];
  recording_url?: string | null;
  sentiment_score?: number;
  sentiment_label?: string;
  lead_score?: number;
  lost_reason?: string | null;
  key_objections?: string[];
  supervisor_whispers?: Array<{
    timestamp: string;
    supervisor_email: string;
    instruction: string;
  }>;
  barge_in_active?: boolean;
  takeover_active?: boolean;
  transfer_to_number?: string | null;
  transferred_at?: string | null;
  whisper_briefing?: string | null;
  emergency_alert_dispatched?: boolean;
  emergency_recipient_phone?: string | null;
  qa_score?: number;
  qa_rubric?: Record<string, any>;
  qa_flags?: string[];
  csat_score?: number;
  csat_rationale?: string | null;
  qa_reviewed_by?: string | null;
  qa_reviewed_at?: string | null;
}

export interface QAScorecard {
  call_id: string;
  qa_score: number;
  qa_status: "passed" | "satisfactory" | "needs_review" | "failed";
  qa_flags: string[];
  is_critical_failure: boolean;
  csat_score: number;
  csat_rationale?: string | null;
  rubric_breakdown: Record<string, any>;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
}

export interface TenantQAAnalytics {
  total_evaluated_calls: number;
  average_qa_score: number;
  average_csat_score: number;
  qa_pass_rate_pct: number;
  critical_failures_count: number;
  top_flags: Array<{ flag: string; count: number; percentage: number }>;
}

export interface LiveActiveCallItem {
  id: string;
  call_id: string;
  caller_number: string;
  dialed_number: string;
  started_at: string;
  elapsed_duration_s: number;
  outcome: string;
  urgency: string;
  turn_count: number;
  latest_user_utterance: string | null;
  latest_agent_utterance: string | null;
  whisper_count: number;
  supervisor_whispers: Array<{
    timestamp: string;
    supervisor_email: string;
    instruction: string;
  }>;
  barge_in_active?: boolean;
  takeover_active?: boolean;
}

export interface SubscriptionCurrent {
  id: string;
  tenant_id: string;
  tier: "trial" | "starter" | "growth" | "pro" | "scale" | "enterprise" | "agency" | string;
  status: "trialing" | "active" | "past_due" | "canceled";
  monthly_included_minutes: number;
  bonus_rollover_minutes: number;
  used_minutes_this_cycle: number;
  total_limit_minutes: number;
  remaining_minutes: number;
  overage_rate_usd: number;
  allow_overage: boolean;
  billing_increment?: "minute" | "second";
  is_trial: boolean;
  trial_days: number;
  trial_ends_at: string | null;
  trial_expired: boolean;
  trial_minutes_allocated: number;
  trial_minutes_used: number;
  cycle_start_date: string;
  cycle_end_date: string;
  auto_renew?: boolean;
  is_cycle_locked?: boolean;
  cycle_change_locked_until?: string | null;
  pending_tier?: string | null;
  pending_effective_at?: string | null;
  applied_coupon_code: string | null;
  topup_minutes_balance?: number;
  onboarding_fee_usd?: number;
  onboarding_fee_paid?: boolean;
  onboarding_fee_waived?: boolean;
  refund_status?: string | null;
  current_cycle_usage_pct?: number;
  refund_eligible?: boolean;
  available_plans: Array<{
    tier: string;
    name: string;
    minutes: number;
    price_usd: number;
    overage_usd: number;
    locations_max?: number;
  }>;
}

export interface TenantInvoiceRecord {
  id: string;
  invoice_number?: string;
  amount_usd: number;
  status: string;
  created_at: string;
  pdf_url?: string;
  description?: string;
}

export interface BillingQuoteResponse {
  tier: string;
  plan_name: string;
  included_minutes: number;
  base_price_usd: number;
  is_first_time_payment: boolean;
  onboarding_fee_usd: number;
  onboarding_fee_waived: boolean;
  discount_amount_usd: number;
  coupon_bonus_minutes: number;
  total_due_today_usd: number;
  recurring_monthly_usd: number;
  trial_minutes_rolled_over: number;
}

export interface RefundEligibilityResponse {
  eligible: boolean;
  reason: string;
  used_minutes_this_cycle: number;
  monthly_included_minutes: number;
  usage_pct: number;
  refund_status: string;
  estimated_refund_usd?: number;
  policy_terms?: string;
}

export interface AdminRefundRequestRecord {
  id: string;
  tenant_id: string;
  tenant_name: string;
  tier: string;
  cycle_included_minutes: number;
  minutes_used: number;
  usage_percentage: number;
  eligible_under_50pct_rule: boolean;
  amount_usd: number;
  reason: string;
  status: "pending" | "approved" | "rejected";
  decision_notes?: string;
  admin_notes?: string;
  created_at?: string;
  resolved_at?: string;
}

export interface AdminTopupOrderRecord {
  id: string;
  tenant_id: string;
  tenant_name: string;
  pack_id: string;
  pack_name: string;
  minutes: number;
  price_usd: number;
  rate_per_min: number;
  status: string;
  payment_intent_id?: string;
  created_at?: string;
}

export interface AdminSubscriptionRecord {
  tenant_id: string;
  tenant_name: string;
  tier: string;
  pending_tier?: string;
  status: string;
  monthly_included_minutes: number;
  bonus_rollover_minutes: number;
  topup_minutes_balance: number;
  total_available_minutes: number;
  used_minutes_this_cycle: number;
  onboarding_fee_usd: number;
  onboarding_fee_paid: boolean;
  onboarding_fee_waived: boolean;
  refund_status?: string;
  refund_requested_usage_pct?: number;
  refund_requested_amount_usd?: number;
  cycle_end_date?: string;
  is_cycle_locked?: boolean;
}

export interface LeadFormField {
  name: string;
  label: string;
  type: "text" | "tel" | "email" | "select" | "textarea";
  required: boolean;
  options?: string[];
  placeholder?: string;
}

export interface LeadFormItem {
  id: string;
  tenant_id: string;
  title: string;
  description: string;
  fields: LeadFormField[];
  submit_action: "call_triage" | "log_only";
  is_active: boolean;
  total_leads_captured: number;
  created_at: string;
}

export interface CapturedLead {
  id: string;
  form_id: string | null;
  caller_name: string;
  caller_phone: string;
  urgency: string;
  service_requested: string | null;
  service_address: string | null;
  custom_data: Record<string, any>;
  status: "pending" | "contacted" | "dispatched" | "converted";
  outbound_call_triggered: boolean;
  created_at: string;
}

export interface TenantDashboardStats {
  total_calls: number;
  emergency_calls: number;
  messages_taken: number;
  median_latency_ms: number;
  tenant_name: string;
  phone_numbers: string[];
}

export interface PhoneticEntry {
  term: string;
  spoken_as: string;
  note?: string;
}

export interface FAQItem {
  id?: string;
  question: string;
  answer: string;
  category?: string;
  alternate_phrasings?: string[];
}

export interface PriceItem {
  service: string;
  amount: string;
  type?: "fixed" | "range";
  conditions?: string;
}

export interface IntakeQuestionItem {
  id: string;
  label: string;
  required: boolean;
  category?: string;
  hint?: string;
}

export interface TrunkDiagnosticItem {
  phone_id: string;
  e164: string;
  provider: string;
  label: string;
  status: string;
  trunk_id: string;
  sip_tls_encrypted: boolean;
  stir_shaken_attestation: string;
  round_trip_ms: number;
  health_status: string;
}

export interface CarrierDiagnosticsResponse {
  carrier_status: string;
  default_provider: string;
  total_trunks: number;
  active_inbound_lines: number;
  stir_shaken_ready: boolean;
  emergency_e911_registered: boolean;
  trunks: TrunkDiagnosticItem[];
}

export interface AgentProfile {
  business_name: string;
  agent_name?: string;
  timezone: string;
  hours: string;
  greeting: string;
  tone: string;
  voice_id?: string;
  recording_disclosure?: boolean;
  phonetic_glossary?: PhoneticEntry[];
  services: string[];
  pricing_policy: string;
  pricing_mode?: "no_quote" | "listed" | "range";
  price_items?: (string | PriceItem)[];
  pricing_details?: Record<string, any>;
  faq: FAQItem[];
  emergency_mode?: "priority_message" | "live_transfer" | "hybrid";
  emergency_keywords: string[];
  emergency_advice: string;
  approved_safety_script?: string;
  transfer_number: string;
  service_area?: string;
  service_cities?: string[];
  after_hours_policy?: "take_message_all" | "emergency_only" | "informational_only";
  out_of_area_policy?: "polite_decline" | "strict_decline" | "travel_surcharge";
  notification_email?: string;
  notification_phone?: string;
  notify_on_all_calls?: boolean;
  notify_sms_on_emergency?: boolean;
  bilingual_spanish_enabled?: boolean;
  patience_cadence?: "urgent_fast" | "balanced" | "relaxed_elderly" | string;
  silence_timeout_ms?: number;
  speech_barge_in?: boolean;
  adaptive_empathy?: boolean;
  background_ambience?: "studio_clean" | "subtle_office" | "hvac_field" | string;
  barred_phrases?: string[];
  intake_questions?: IntakeQuestionItem[];
  office_override_mode?: "normal" | "weather_closure" | "holiday_after_hours" | string;
  office_override_announcement?: string;
  vip_returning_caller_enabled?: boolean;
  vip_returning_greeting?: string;
  mid_call_sms_enabled?: boolean;
  disconnect_recovery_sms_enabled?: boolean;
  disconnect_recovery_sms_text?: string;
  auto_sms_reminders_enabled?: boolean;
  reminder_lead_hours?: number;
  custom_reminder_template?: string;
  custom_instructions?: string;
  do_rules?: string[];
  dont_rules?: string[];
  objection_handlers?: { trigger: string; response: string; action?: string }[];
  strict_grounding?: boolean;
  unknown_fallback_script?: string;
  escalation_rules?: { condition: string; target_number: string; label?: string }[];
  post_call_auto_quote_enabled?: boolean;
  post_call_followup_sms_enabled?: boolean;
}

export interface PublicBookingDetails {
  booking_id: string;
  reschedule_token: string;
  customer_name: string;
  customer_phone: string;
  customer_email?: string | null;
  service_type: string;
  service_label: string;
  status: string;
  start_at: string;
  end_at: string;
  duration_minutes: number;
  timezone: string;
  business_name: string;
  business_phone: string;
  formatted_time: string;
  formatted_date: string;
  is_arrival_window?: boolean;
  arrival_window_start?: string | null;
  arrival_window_end?: string | null;
}

export interface PublicRescheduleSlot {
  start_iso: string;
  end_iso: string;
  display_time: string;
  is_available: boolean;
  is_arrival_window?: boolean;
  window_start_iso?: string | null;
  window_end_iso?: string | null;
  buffer_minutes?: number;
}

export interface PublicAvailableSlotsResponse {
  tenant_id: string;
  target_date: string;
  timezone: string;
  slots: PublicRescheduleSlot[];
  available_count: number;
}

export interface PublicRescheduleResult {
  success: boolean;
  booking_id: string;
  status: string;
  new_start_at: string;
  new_end_at: string;
  formatted_date: string;
  formatted_time: string;
  message: string;
}

export interface AvailableNumberItem {
  e164: string;
  formatted: string;
  region: string;
  locality: string;
  provider: string;
  monthly_cost_usd: number;
  capabilities: string[];
  source: "carrier_api" | "agency_pool";
}

export interface TelnyxNumberItem {
  phone_number: string;
  national_format: string;
  region_information: string;
  locality: string;
  country_code: string;
  cost_monthly_usd: number;
  cost_upfront_usd: number;
  features: string[];
  provider: string;
}

export interface CarrierTrunkHealth {
  provider: string;
  status: string;
  latency_ms: number;
  jitter_ms: number;
  mos_score: number;
  cps_current: number;
  cps_limit: number;
  packet_loss_pct: number;
  codecs: string[];
}

export interface PhoneNumberRecord {
  id: string;
  tenant_id: string | null;
  tenant_name: string | null;
  e164: string;
  formatted: string;
  provider: string;
  purpose: string;
  label: string;
  locality: string;
  region: string;
  trunk_id: string;
  status: "active" | "pool" | "released";
  monthly_cost_usd: number;
  created_at: string;
}

export interface SipTrunkTelemetry {
  inbound_trunk_id: string;
  outbound_trunk_id: string;
  dispatch_rule_name: string;
  room_prefix: string;
  agent_name: string;
  total_bound_numbers: number;
  active_tenant_numbers: number;
  pool_available_numbers: number;
  primary_carrier: CarrierTrunkHealth;
  standby_carrier: CarrierTrunkHealth;
  sync_status: string;
  last_synced_at: string;
}

export interface SyncTrunkResult {
  synced: boolean;
  dispatch_rule: string;
  inbound_trunk_id: string;
  total_numbers_bound: number;
  bindings: string[];
  message: string;
}

export interface InferenceCostMetrics {
  cost_livekit_per_min: number;
  cost_deepgram_per_min: number;
  cost_gemini_per_min: number;
  cost_tts_per_min: number;
  total_cogs_per_min: number;
  total_billable_minutes: number;
  est_telephony_cost_usd: number;
  tenant_subscription_fee_usd: number;
  est_monthly_revenue_usd: number;
  gross_margin_pct: number;
}

export interface PlatformStats {
  total_tenants: number;
  total_calls: number;
  emergency_calls: number;
  avg_latency_p50_ms: number;
  active_phone_numbers: number;
  // Concurrency Telemetry
  scale_plan_limit?: number;
  warn_threshold_concurrency?: number;
  critical_threshold_concurrency?: number;
  concurrency_alert_level?: "normal" | "warning_60" | "critical_80";
  concurrency_alert_message?: string;
  global_max_concurrent: number;
  active_inbound_calls: number;
  inbound_saturation_pct: number;
  global_max_outbound: number;
  active_outbound_calls: number;
  outbound_saturation_pct: number;
  // Carrier SIP Trunk Health
  carrier_health?: CarrierTrunkHealth;
  // Cost & Margin Intelligence
  cost_metrics?: InferenceCostMetrics;
}

export interface TenantSummary {
  id: string;
  name: string;
  timezone: string;
  hours: string;
  status: string;
  created_at: string;
  phone_numbers: string[];
  call_count: number;
  emergency_count: number;
  max_concurrent_inbound?: number;
  max_concurrent_outbound?: number;
  monthly_minute_quota?: number;
  minutes_used?: number;
  health_status?: string;
  plan_code?: string;
  monthly_revenue_usd?: number;
  monthly_cogs_usd?: number;
  gross_margin_pct?: number;
  applied_pack_slug?: string | null;
  applied_pack_version?: string | null;
}

export interface ContactItem {
  id: string;
  name: string;
  phone: string;
  email: string | null;
  source: string;
  stage: string;
  tags: string[];
  lead_score: number;
  is_callable?: boolean;
  last_contact_at: string;
  call_count: number;
}

export interface ContactsListResponse {
  total: number;
  limit: number;
  offset: number;
  contacts: ContactItem[];
}

export interface ContactCallSummary {
  call_id: string;
  direction: string;
  duration_s: number;
  billable_minutes: number;
  outcome: string;
  urgency: string;
  sentiment_label: string;
  sentiment_score: number;
  recording_url: string | null;
  summary: string;
  transcript: Array<{ role: string; text: string; time?: string }>;
  ai_voice_disclosed?: boolean;
  recording_disclosed?: boolean;
  started_at: string;
}

export interface ContactTimelineEvent {
  id: string;
  event_type: string;
  title: string;
  description: string;
  payload: Record<string, any>;
  created_at: string;
}

export interface ContactDetail {
  id: string;
  name: string;
  phone: string;
  email: string | null;
  source: string;
  stage: string;
  tags: string[];
  lead_score: number;
  notes: string;
  is_callable?: boolean;
  custom_fields: Record<string, any>;
  first_contact_at: string;
  last_contact_at: string;
  calls: ContactCallSummary[];
  timeline: ContactTimelineEvent[];
}

export interface PipelineStageDefinition {
  id: string;
  stage_key: string;
  label: string;
  color: string;
  order_index: number;
  is_system: boolean;
}

export interface PipelineStagesResponse {
  stages: Record<string, ContactItem[]>;
  stage_definitions?: PipelineStageDefinition[];
  counts: Record<string, number>;
  total: number;
}

export interface ConsentAuditItem {
  id: string;
  category: string;
  method: string;
  ai_voice_disclosed: boolean;
  seller_name: string;
  form_url: string | null;
  ip: string | null;
  created_at: string;
  retention_until: string | null;
  is_revoked: boolean;
  revoked_at: string | null;
  revoked_via: string | null;
}

export interface ContactConsentAudit {
  contact_id: string;
  phone: string;
  is_callable: boolean;
  tenant_suppressed: boolean;
  platform_suppressed: boolean;
  suppression_reason: string | null;
  consents: ConsentAuditItem[];
  audit_export_url: string;
}

export interface DuplicateContactGroup {
  match_type: "email" | "phone";
  match_value: string;
  contacts: ContactItem[];
}

export interface RevenueRecoveredAnalytics {
  average_deal_value: number;
  booked_count: number;
  won_count: number;
  total_conversions: number;
  ai_booked_calls: number;
  total_revenue_recovered: number;
  pipeline_breakdown: Record<string, { label: string; count: number; estimated_value: number }>;
}

export interface EmailCampaignItem {
  id: string;
  name: string;
  subject: string;
  body_html: string;
  trigger_event: string;
  target_stage: string | null;
  status: string;
  sent_count: number;
  created_at: string;
}

export interface CRMIntegrationItem {
  id: string;
  provider: "hubspot" | "zoho" | "gohighlevel" | "pipedrive" | string;
  is_active?: boolean;
  status?: string;
  type?: "oauth2" | "api_key";
  account_id?: string;
  sync_contacts?: boolean;
  sync_calls?: boolean;
  last_synced_at?: string | null;
  last_sync_at?: string | null;
  last_error?: string | null;
  key_fingerprint?: string | null;
  credentials_masked?: Record<string, string>;
  created_at: string;
}

export interface WebhookSubscriptionItem {
  id: string;
  target_url: string;
  event_type: string;
  is_active: boolean;
  secret_masked: string;
  created_at: string;
}

export interface CSVUploadResult {
  success: boolean;
  total_rows: number;
  imported_contacts: number;
  suppressed_skipped: number;
  invalid_phone_skipped: number;
  duplicate_skipped: number;
  outbound_calls_queued: number;
  sample_imported: Array<{ name: string; phone: string }>;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = {
    "Content-Type": "application/json",
    ...options.headers,
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers,
  });

  if (!res.ok) {
    let errorDetail = `Request failed: ${res.status} ${res.statusText}`;
    try {
      const errJson = await res.json();
      if (Array.isArray(errJson.detail)) {
        errorDetail = errJson.detail.map((e: { msg?: string }) => e.msg || JSON.stringify(e)).join(", ");
      } else if (typeof errJson.detail === "string") {
        errorDetail = errJson.detail;
      } else if (errJson.message) {
        errorDetail = errJson.message;
      }
    } catch {
      // ignore
    }
    throw new Error(errorDetail);
  }

  return res.json() as Promise<T>;
}

export const api = {
  // Auth
  login: (data: { email: string; password: string }) =>
    request<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  registerTenant: (data: {
    business_name: string;
    owner_name: string;
    email: string;
    password?: string;
    google_token?: string;
    timezone?: string;
    hours?: string;
    niche?: string;
    phone_number?: string;
    voice_id?: string;
    agent_name?: string;
    greeting?: string;
    tone?: string;
    recording_disclosure?: boolean;
    pricing_policy?: string;
    diagnostic_fee?: string;
    services?: string[];
    emergency_advice?: string;
    emergency_keywords?: string[];
    faq?: Array<{ question: string; answer: string }>;
    address_line1?: string;
    city?: string;
    state?: string;
    postal_code?: string;
    service_territory_zips?: string[];
    niche_pack_slug?: string;
  }) =>
    request<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getMe: () => request<UserProfile>("/api/v1/auth/me"),

  // Tenant Portal
  getPortalDashboard: () => request<TenantDashboardStats>("/api/v1/portal/dashboard"),

  getPortalCalls: (params?: { urgency?: string; outcome?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.urgency) q.append("urgency", params.urgency);
    if (params?.outcome) q.append("outcome", params.outcome);
    if (params?.limit) q.append("limit", params.limit.toString());
    const queryStr = q.toString() ? `?${q.toString()}` : "";
    return request<CallListItem[]>(`/api/v1/portal/calls${queryStr}`);
  },

  getPortalCallDetail: (callId: string) =>
    request<CallDetail>(`/api/v1/portal/calls/${callId}`),

  updateCallFollowup: (callId: string, isFollowedUp: boolean) =>
    request<{ id: string; call_id: string; is_followed_up: boolean }>(
      `/api/v1/portal/calls/${callId}/followup`,
      {
        method: "PATCH",
        body: JSON.stringify({ is_followed_up: isFollowedUp }),
      }
    ),

  createTestCallSession: () =>
    request<TestCallSessionResponse>("/api/v1/portal/calls/test-session", {
      method: "POST",
    }),

  getPortalProfile: () => request<AgentProfile>("/api/v1/portal/profile"),

  updatePortalProfile: (data: Partial<AgentProfile>) =>
    request<AgentProfile>("/api/v1/portal/profile", {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  triggerAgentTestCall: (phoneNumber: string) =>
    request<{
      status: string;
      call_id: string | null;
      compliance_passed: boolean;
      reason: string | null;
      phone_dialed: string;
      message: string;
    }>("/api/v1/portal/profile/test-call", {
      method: "POST",
      body: JSON.stringify({ phone_number: phoneNumber }),
    }),

  simulateAnswer: (callerText: string) =>
    request<{
      matched_source: string;
      matched_label: string;
      suggested_reply: string;
      strict_grounding: boolean;
      barred_phrase_hits: string[];
    }>("/api/v1/portal/simulate-answer", {
      method: "POST",
      body: JSON.stringify({ caller_text: callerText }),
    }),

  previewVoicePronunciation: (text: string, voiceId?: string) =>
    request<{
      voice_id: string;
      spoken_text: string;
      applied_glossary_terms: string[];
    }>("/api/v1/portal/voice-preview", {
      method: "POST",
      body: JSON.stringify({ text, voice_id: voiceId }),
    }),

  runAiQaSuite: () =>
    request<{
      overall_score: number;
      passed_count: number;
      total_count: number;
      scenarios: Array<{
        id: string;
        title: string;
        caller_input: string;
        expected_behavior: string;
        ai_response: string;
        passed: boolean;
        source: string;
      }>;
    }>("/api/v1/portal/simulate-suite", {
      method: "POST",
    }),

  getCarrierDiagnostics: () =>
    request<CarrierDiagnosticsResponse>("/api/v1/portal/profile/carrier-diagnostics"),

  // Platform Admin
  getAdminStats: () => request<PlatformStats>("/api/v1/admin/stats"),

  getAdminTenants: () => request<TenantSummary[]>("/api/v1/admin/tenants"),

  searchAvailableNumbers: (areaCode?: string, mode?: "carrier_search" | "agency_pool") => {
    const q = new URLSearchParams();
    if (areaCode) q.append("area_code", areaCode);
    if (mode) q.append("mode", mode);
    const queryStr = q.toString() ? `?${q.toString()}` : "";
    return request<AvailableNumberItem[]>(`/api/v1/numbers/search${queryStr}`);
  },

  searchTelnyxNumbers: (areaCode?: string, locality?: string, countryCode = "US", limit = 8) => {
    const q = new URLSearchParams();
    if (areaCode) q.append("area_code", areaCode);
    if (locality) q.append("locality", locality);
    q.append("country_code", countryCode);
    q.append("limit", limit.toString());
    return request<TelnyxNumberItem[]>(`/api/v1/numbers/carrier/telnyx/search?${q.toString()}`);
  },

  orderTelnyxNumber: (data: {
    phone_number: string;
    tenant_id?: string;
    label?: string;
    locality?: string;
    region?: string;
  }) =>
    request<PhoneNumberRecord>("/api/v1/numbers/carrier/telnyx/order", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  sendTelnyxSMS: (data: { from_number: string; to_number: string; text: string }) =>
    request<{ message_id: string; status: string; parts: number; cost_usd: number }>(
      "/api/v1/numbers/carrier/telnyx/sms",
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    ),

  createAdminTenant: (data: {
    name: string;
    owner_name: string;
    owner_email: string;
    owner_password: string;
    timezone?: string;
    hours?: string;
    phone_number?: string;
    voice_id?: string;
    recording_disclosure?: boolean;
    greeting?: string;
    tone?: string;
    pricing_policy?: string;
    services?: string[];
    emergency_keywords?: string[];
    emergency_advice?: string;
  }) =>
    request<TenantSummary>("/api/v1/admin/tenants", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Automated Phone Number Inventory & SIP Trunk Binding
  getNumbers: (params?: { status?: string; provider?: string; tenant_id?: string }) => {
    const q = new URLSearchParams();
    if (params?.status) q.append("status", params.status);
    if (params?.provider) q.append("provider", params.provider);
    if (params?.tenant_id) q.append("tenant_id", params.tenant_id);
    const queryStr = q.toString() ? `?${q.toString()}` : "";
    return request<PhoneNumberRecord[]>(`/api/v1/numbers${queryStr}`);
  },

  provisionNumber: (data: {
    e164: string;
    provider?: string;
    purpose?: string;
    label?: string;
    locality?: string;
    region?: string;
    tenant_id?: string;
    trunk_id?: string;
  }) =>
    request<PhoneNumberRecord>("/api/v1/numbers", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  attachNumber: (numberId: string, data: { tenant_id?: string; label?: string; trunk_id?: string }) =>
    request<PhoneNumberRecord>(`/api/v1/numbers/${numberId}/attach`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  detachNumber: (numberId: string, releaseToPool = true) =>
    request<PhoneNumberRecord>(`/api/v1/numbers/${numberId}/detach?release_to_pool=${releaseToPool}`, {
      method: "POST",
    }),

  getSipTrunkTelemetry: () => request<SipTrunkTelemetry>("/api/v1/numbers/trunks"),

  syncSipTrunkDispatchRules: () =>
    request<SyncTrunkResult>("/api/v1/numbers/trunks/sync", {
      method: "POST",
    }),

  // Minute-Based Stripe Subscriptions & Rollovers
  getSubscriptionCurrent: () => request<SubscriptionCurrent>("/api/v1/subscriptions/current"),

  upgradeSubscription: (tier: string, coupon_code?: string, immediate_downgrade = false) =>
    request<any>("/api/v1/subscriptions/upgrade", {
      method: "POST",
      body: JSON.stringify({ tier, coupon_code, immediate_downgrade }),
    }),

  getSubscriptionQuote: (tier: string, coupon_code?: string) =>
    request<BillingQuoteResponse>(
      `/api/v1/subscriptions/quote?tier=${encodeURIComponent(tier)}${
        coupon_code ? `&coupon_code=${encodeURIComponent(coupon_code)}` : ""
      }`
    ),

  getRefundEligibility: () =>
    request<RefundEligibilityResponse>("/api/v1/subscriptions/refund-eligibility"),

  requestRefund: (reason: string) =>
    request<{ success: boolean; message: string; refund_status: string }>(
      "/api/v1/subscriptions/request-refund",
      {
        method: "POST",
        body: JSON.stringify({ reason }),
      }
    ),

  getTopupPacks: () =>
    request<Array<{ code: string; name: string; minutes: number; price_usd: number; rate_per_min: number }>>(
      "/api/v1/subscriptions/topup-packs"
    ),

  purchaseTopupPack: (pack: string, payment_method_id?: string) =>
    request<{ success: boolean; message: string; minutes_credited: number; new_topup_balance: number }>(
      "/api/v1/subscriptions/topup",
      {
        method: "POST",
        body: JSON.stringify({ pack, payment_method_id }),
      }
    ),

  checkSubscriptionDowngrade: (targetTier: string) =>
    request<{
      allowed: boolean;
      target_plan: string;
      excess_resources: Array<{
        resource: string;
        current: number;
        target_max: number;
        message: string;
      }>;
    }>(`/api/v1/subscriptions/check-downgrade?target_tier=${encodeURIComponent(targetTier)}`),

  updateBillingMode: (billing_increment: "minute" | "second") =>
    request<any>("/api/v1/subscriptions/billing-mode", {
      method: "PATCH",
      body: JSON.stringify({ billing_increment }),
    }),

  validateCoupon: (code: string) =>
    request<{ valid: boolean; code: string; discount_percent: number; bonus_minutes: number }>(
      `/api/v1/subscriptions/coupons/validate?code=${encodeURIComponent(code)}`,
      { method: "POST" }
    ),

  cycleRenewSubscription: () =>
    request<any>("/api/v1/subscriptions/cycle-renew", {
      method: "POST",
    }),

  getStripeCustomerPortalUrl: () =>
    request<{ url: string; message: string }>("/api/v1/subscriptions/customer-portal", {
      method: "POST",
    }),

  getTenantInvoices: () => request<TenantInvoiceRecord[]>("/api/v1/subscriptions/invoices"),

  // Multi-Tenant Lead Form Builder & Leads Inbox
  getLeadForms: () => request<LeadFormItem[]>("/api/v1/forms"),

  createLeadForm: (data: {
    title: string;
    description: string;
    fields: LeadFormField[];
    submit_action?: string;
  }) =>
    request<LeadFormItem>("/api/v1/forms", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  deleteLeadForm: (formId: string) =>
    request<{ success: boolean; message: string }>(`/api/v1/forms/${formId}`, {
      method: "DELETE",
    }),

  getCapturedLeads: () => request<CapturedLead[]>("/api/v1/forms/leads/all"),

  updateLeadStatus: (leadId: string, status: string) =>
    request<{ success: boolean; lead_id: string; status: string }>(
      `/api/v1/forms/leads/${leadId}/status`,
      {
        method: "POST",
        body: JSON.stringify({ status }),
      }
    ),

  // Platform Admin Subscriptions & Coupons
  getAdminSubscriptions: () => request<AdminSubscriptionRecord[]>("/api/v1/admin/subscriptions"),
  getAdminCoupons: () => request<any[]>("/api/v1/admin/coupons"),
  createAdminCoupon: (data: {
    code: string;
    discount_percent: number;
    bonus_minutes: number;
    max_uses?: number;
  }) =>
    request<any>("/api/v1/admin/coupons", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  grantAdminMinutes: (
    tenantId: string,
    minutes: number,
    reason = "Promotional Bonus",
    creditTo: "rollover" | "topup" = "rollover"
  ) =>
    request<any>(
      `/api/v1/admin/subscriptions/${tenantId}/grant-minutes?minutes=${minutes}&reason=${encodeURIComponent(
        reason
      )}&credit_to=${creditTo}`,
      {
        method: "POST",
        body: JSON.stringify({
          bonus_minutes: minutes,
          reason,
          credit_to: creditTo,
        }),
      }
    ),
  updateAdminSubscriptionTier: (
    tenantId: string,
    tier: string,
    customMinutes?: number,
    resetUsage = false
  ) =>
    request<any>(`/api/v1/admin/subscriptions/${tenantId}/tier`, {
      method: "PUT",
      body: JSON.stringify({ tier, custom_minutes: customMinutes, reset_usage: resetUsage }),
    }),
  updateAdminSubscriptionStatus: (tenantId: string, status: string, reason?: string) =>
    request<any>(`/api/v1/admin/subscriptions/${tenantId}/status`, {
      method: "PUT",
      body: JSON.stringify({ status, reason }),
    }),
  updateAdminSubscriptionLimits: (
    tenantId: string,
    monthlyIncludedMinutes: number,
    overageRateUsd = 0.2,
    allowOverage = true
  ) =>
    request<any>(`/api/v1/admin/subscriptions/${tenantId}/limits`, {
      method: "PUT",
      body: JSON.stringify({
        monthly_included_minutes: monthlyIncludedMinutes,
        overage_rate_usd: overageRateUsd,
        allow_overage: allowOverage,
      }),
    }),
  getAdminRefunds: () => request<AdminRefundRequestRecord[]>("/api/v1/admin/refunds"),
  resolveAdminRefund: (
    requestId: string,
    action: "approve" | "reject",
    notes?: string,
    refundAmountUsd?: number
  ) =>
    request<{ success: boolean; request_id: string; status: string; message: string }>(
      `/api/v1/admin/refunds/${requestId}/resolve`,
      {
        method: "POST",
        body: JSON.stringify({
          action,
          admin_notes:
            notes || (action === "approve" ? "Approved by platform superadmin" : "Rejected by platform superadmin"),
          refund_amount_usd: refundAmountUsd,
        }),
      }
    ),
  getAdminTopupOrders: () => request<AdminTopupOrderRecord[]>("/api/v1/admin/topup-orders"),
  updateAdminOnboardingFee: (
    tenantId: string,
    data: { action?: string; waived?: boolean; paid?: boolean; custom_fee_usd?: number; fee_usd?: number }
  ) =>
    request<{
      success: boolean;
      tenant_id: string;
      onboarding_fee_waived: boolean;
      onboarding_fee_usd: number;
      onboarding_fee_paid: boolean;
      message: string;
    }>(`/api/v1/admin/subscriptions/${tenantId}/onboarding-fee`, {
      method: "POST",
      body: JSON.stringify({
        waived: !!data.waived,
        paid: data.paid,
        custom_fee_usd: data.custom_fee_usd ?? data.fee_usd,
      }),
    }),

  // Native CRM & Visual Pipeline Board
  getCRMContacts: (stage?: string, search?: string) => {
    const params = new URLSearchParams();
    if (stage) params.set("stage", stage);
    if (search) params.set("search", search);
    const query = params.toString() ? `?${params.toString()}` : "";
    return request<ContactsListResponse>(`/api/v1/crm/contacts${query}`);
  },

  getCRMPipeline: () => request<PipelineStagesResponse>("/api/v1/crm/pipeline"),

  getCRMContactDetail: (id: string) => request<ContactDetail>(`/api/v1/crm/contacts/${id}`),

  createCRMContact: (data: {
    name: string;
    phone: string;
    email?: string;
    source?: string;
    stage?: string;
    tags?: string[];
    notes?: string;
    custom_fields?: Record<string, any>;
  }) =>
    request<{ success: boolean; id: string; name: string; phone: string }>("/api/v1/crm/contacts", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateCRMContact: (
    id: string,
    data: {
      name?: string;
      phone?: string;
      email?: string;
      stage?: string;
      tags?: string[];
      notes?: string;
      lead_score?: number;
      custom_fields?: Record<string, any>;
    }
  ) =>
    request<{ success: boolean; id: string; stage?: string; tags?: string[] }>(
      `/api/v1/crm/contacts/${id}`,
      {
        method: "PATCH",
        body: JSON.stringify(data),
      }
    ),

  deleteCRMContact: (id: string) =>
    request<{ success: boolean; message: string }>(`/api/v1/crm/contacts/${id}`, {
      method: "DELETE",
    }),

  // FR-CRM-11: Configurable Pipeline Stages
  getCRMStages: () => request<PipelineStageDefinition[]>("/api/v1/crm/stages"),

  createCRMStage: (data: {
    stage_key: string;
    label: string;
    color?: string;
    order_index?: number;
  }) =>
    request<PipelineStageDefinition>("/api/v1/crm/stages", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  reorderCRMStages: (stage_keys: string[]) =>
    request<PipelineStageDefinition[]>("/api/v1/crm/stages/reorder", {
      method: "PUT",
      body: JSON.stringify({ stage_keys }),
    }),

  deleteCRMStage: (stage_key: string, reassign_to?: string) =>
    request<{ success: boolean; message: string }>(
      reassign_to
        ? `/api/v1/crm/stages/${stage_key}?reassign_to=${encodeURIComponent(reassign_to)}`
        : `/api/v1/crm/stages/${stage_key}`,
      {
        method: "DELETE",
      }
    ),

  // FR-CRM-13: Contact Deduplication & Merge
  getCRMDuplicates: () => request<DuplicateContactGroup[]>("/api/v1/crm/contacts/duplicates"),

  mergeCRMContacts: (
    target_id: string,
    data: {
      source_id: string;
      preferred_name?: string;
      preferred_email?: string;
      preferred_notes?: string;
    }
  ) =>
    request<{
      success: boolean;
      survivor_id: string;
      name: string;
      phone: string;
      tags: string[];
      calls_reassigned: number;
      events_reassigned: number;
    }>(`/api/v1/crm/contacts/${target_id}/merge`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // FR-CRM-14: Consent Evidentiary Audit Panel
  getCRMConsentAudit: (contact_id: string) =>
    request<ContactConsentAudit>(`/api/v1/crm/contacts/${contact_id}/consent-audit`),

  // FR-CRM-16: CSV Import with Consent Attestation
  importCRMContactsCSV: (data: {
    rows: any[];
    consent_attestation: boolean;
    default_category?: string;
    source?: string;
  }) =>
    request<{
      success: boolean;
      imported: number;
      callable: number;
      non_callable: number;
      errors: string[];
    }>("/api/v1/crm/contacts/import-csv", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // FR-CRM-18: Revenue Recovered Analytics & Configuration
  getCRMRevenueAnalytics: () =>
    request<RevenueRecoveredAnalytics>("/api/v1/crm/analytics/revenue-recovered"),

  updateCRMRevenueSettings: (average_deal_value: number) =>
    request<{ success: boolean; average_deal_value: number; message: string }>(
      "/api/v1/crm/settings/revenue",
      {
        method: "PATCH",
        body: JSON.stringify({ average_deal_value }),
      }
    ),

  // Email Campaigns & Sequences
  getCRMCampaigns: () => request<EmailCampaignItem[]>("/api/v1/crm/campaigns"),

  createCRMCampaign: (data: {
    name: string;
    subject: string;
    body_html: string;
    trigger_event?: string;
    target_stage?: string;
  }) =>
    request<{ success: boolean; id: string; name: string; subject: string }>(
      "/api/v1/crm/campaigns",
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    ),

  sendCRMCampaign: (campaignId: string) =>
    request<{ success: boolean; campaign_id: string; sent_count: number; message: string }>(
      `/api/v1/crm/campaigns/${campaignId}/send`,
      {
        method: "POST",
      }
    ),

  // Outbound CRM Integrations & Webhooks
  getCRMIntegrations: () => request<CRMIntegrationItem[]>("/api/v1/integrations/crm"),

  getHubSpotAuthUrl: () =>
    request<{ success: boolean; provider: string; authorization_url: string }>(
      "/api/v1/integrations/hubspot/connect"
    ),

  getGHLAuthUrl: () =>
    request<{ success: boolean; provider: string; authorization_url: string }>(
      "/api/v1/integrations/gohighlevel/connect"
    ),

  getPipedriveAuthUrl: () =>
    request<{ success: boolean; provider: string; authorization_url: string }>(
      "/api/v1/integrations/pipedrive/connect"
    ),

  getOutboxDashboard: () =>
    request<{
      counts: { queued: number; in_progress: number; done: number; failed: number; dead: number };
      recent_jobs: Array<{
        id: string;
        entity: string;
        op: string;
        status: string;
        attempt: number;
        last_error: string | null;
        created_at: string;
      }>;
    }>("/api/v1/integrations/outbox"),

  retryDeadLetterJobs: () =>
    request<{ success: boolean; requeued_count: number; message: string }>(
      "/api/v1/integrations/outbox/retry-dead",
      { method: "POST" }
    ),

  triggerOutboxBatch: () =>
    request<{ success: boolean; results: any }>("/api/v1/integrations/outbox/process", {
      method: "POST",
    }),

  testCRMSync: (provider: string) =>
    request<{ success: boolean; message: string }>(
      `/api/v1/integrations/crm/${provider}/test-sync`,
      { method: "POST" }
    ),

  connectCRM: (data: {
    provider: string;
    credentials: Record<string, string>;
    sync_contacts?: boolean;
    sync_calls?: boolean;
  }) =>
    request<{ success: boolean; provider: string; message: string }>(
      "/api/v1/integrations/crm/connect",
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    ),

  disconnectCRM: (provider: string) =>
    request<{ success: boolean; message: string }>(`/api/v1/integrations/crm/${provider}`, {
      method: "DELETE",
    }),

  getWebhooks: () => request<WebhookSubscriptionItem[]>("/api/v1/integrations/webhooks"),

  createWebhook: (data: { target_url: string; secret: string; event_type?: string }) =>
    request<{ success: boolean; id: string; target_url: string }>(
      "/api/v1/integrations/webhooks",
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    ),

  deleteWebhook: (webhookId: string) =>
    request<{ success: boolean; message: string }>(`/api/v1/integrations/webhooks/${webhookId}`, {
      method: "DELETE",
    }),

  testWebhook: (webhookId: string) =>
    request<{
      success: boolean;
      delivery_result: {
        status: string;
        status_code?: number;
        error?: string;
        event: string;
      };
    }>(`/api/v1/integrations/webhooks/${webhookId}/test`, {
      method: "POST",
    }),

  uploadLeadsCSV: (csvText: string, autoDial = false) =>
    request<CSVUploadResult>(`/api/v1/leads/csv-upload?auto_dial=${autoDial}`, {
      method: "POST",
      headers: {
        "Content-Type": "text/csv",
      },
      body: csvText,
    }),

  // Supervisor Copilot Real-Time Monitoring & Whispers
  getLiveActiveCalls: () => request<LiveActiveCallItem[]>("/api/v1/portal/copilot/active-calls"),

  sendSupervisorWhisper: (callId: string, instruction: string) =>
    request<{
      status: string;
      call_id: string;
      whisper: { timestamp: string; supervisor_email: string; instruction: string };
      total_whispers: number;
    }>(`/api/v1/portal/calls/${callId}/whisper`, {
      method: "POST",
      body: JSON.stringify({ instruction }),
    }),

  getSupervisionToken: (callId: string) =>
    request<{
      status: string;
      token: string;
      livekit_url: string;
      room_name: string;
      identity: string;
    }>(`/api/v1/portal/calls/${callId}/supervision-token`, {
      method: "POST",
    }),

  bargeInCall: (callId: string, active?: boolean) =>
    request<{
      status: string;
      action: string;
      data: any;
    }>(`/api/v1/portal/calls/${callId}/barge-in`, {
      method: "POST",
      body: JSON.stringify(active !== undefined ? { active } : {}),
    }),

  takeoverCall: (callId: string) =>
    request<{
      status: string;
      action: string;
      data: any;
    }>(`/api/v1/portal/calls/${callId}/takeover`, {
      method: "POST",
    }),

  transferCall: (callId: string, transfer_to: string, reason = "supervisor_manual_transfer") =>
    request<{
      status: string;
      action: string;
      data: any;
    }>(`/api/v1/portal/calls/${callId}/transfer`, {
      method: "POST",
      body: JSON.stringify({ transfer_to, reason }),
    }),

  endCall: (callId: string) =>
    request<{
      status: string;
      call_id: string;
      message: string;
    }>(`/api/v1/portal/calls/${callId}/end`, {
      method: "POST",
    }),

  // Automated Post-Call QA & Call Scoring (Milestone M7b)
  getCallQAScorecard: (callId: string) =>
    request<QAScorecard>(`/api/v1/portal/calls/${callId}/qa`),

  overrideCallQAScore: (
    callId: string,
    payload: { qa_score: number; csat_score?: number; review_note?: string; resolve_flags?: boolean }
  ) =>
    request<{
      status: string;
      call_id: string;
      qa_score: number;
      csat_score: number;
      qa_reviewed_by: string;
      qa_reviewed_at: string;
    }>(`/api/v1/portal/calls/${callId}/qa/override`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTenantQAAnalytics: () =>
    request<TenantQAAnalytics>("/api/v1/portal/analytics/qa"),

  // Agency Sub-Accounts & Impersonation (Milestone M8b)
  getAgencySubAccounts: () =>
    request<AgencySubAccount[]>("/api/v1/agency/sub-accounts"),

  getAgencySubAccountSummary: (tenantId: string) =>
    request<AgencySubAccount>(`/api/v1/agency/sub-accounts/${tenantId}/summary`),

  impersonateSubAccount: async (tenantId: string, reason = "support_troubleshooting") => {
    return request<ImpersonationResponse>(
      `/api/v1/agency/sub-accounts/${tenantId}/impersonate`,
      {
        method: "POST",
        body: JSON.stringify({ reason }),
      }
    );
  },

  exitImpersonation: async () => {
    try {
      await request<{ status: string }>("/api/v1/agency/sub-accounts/impersonate/exit", {
        method: "POST",
      });
    } catch {
      // Ignore exit error if session already expired
    }
  },

  getAgencyAuditLogs: (params?: {
    tenant_id?: string;
    actor_id?: string;
    action?: string;
    is_impersonated?: boolean;
    limit?: number;
    offset?: number;
  }) => {
    const query = new URLSearchParams();
    if (params?.tenant_id) query.set("tenant_id", params.tenant_id);
    if (params?.actor_id) query.set("actor_id", params.actor_id);
    if (params?.action) query.set("action", params.action);
    if (params?.is_impersonated !== undefined) query.set("is_impersonated", String(params.is_impersonated));
    if (params?.limit) query.set("limit", String(params.limit));
    if (params?.offset) query.set("offset", String(params.offset));
    const qs = query.toString();
    return request<{
      total: number;
      items: AgencyAuditLog[];
      limit: number;
      offset: number;
    }>(`/api/v1/agency/audit-logs${qs ? `?${qs}` : ""}`);
  },

  // Knowledge Base Document RAG & FAQ Ingestion (Milestone M10a)
  listKnowledgeDocuments: () =>
    request<KnowledgeDocument[]>("/api/v1/portal/knowledge/documents"),

  getKnowledgeDocument: (docId: string) =>
    request<{
      document: KnowledgeDocument;
      chunks: Array<{ id: string; chunk_index: number; content: string; token_count: number }>;
    }>(`/api/v1/portal/knowledge/documents/${docId}`),

  uploadKnowledgeDocument: async (file: File) => {
    const formData = new FormData();
    formData.append("file", file);

    const res = await fetch("/api/v1/portal/knowledge/upload", {
      method: "POST",
      credentials: "include",
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || "Upload failed");
    }
    return res.json() as Promise<KnowledgeDocument>;
  },

  deleteKnowledgeDocument: (docId: string) =>
    request<{ status: string; document_id: string }>(
      `/api/v1/portal/knowledge/documents/${docId}`,
      { method: "DELETE" }
    ),

  testRAGQuery: (query: string, top_k = 3, confidence_threshold = 0.30) =>
    request<RAGQueryResponse>("/api/v1/portal/knowledge/query", {
      method: "POST",
      body: JSON.stringify({ query, top_k, confidence_threshold }),
    }),

  listDirectFAQs: () =>
    request<FAQItem[]>("/api/v1/portal/knowledge/faqs"),

  createDirectFAQ: (data: { question: string; answer: string; category?: string; alternate_phrasings?: string[] }) =>
    request<FAQItem>("/api/v1/portal/knowledge/faqs", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  deleteDirectFAQ: (faqId: string) =>
    request<{ status: string; faq_id: string }>(`/api/v1/portal/knowledge/faqs/${encodeURIComponent(faqId)}`, {
      method: "DELETE",
    }),

  // Multi-Staff Calendar Scheduling & Round-Robin Dispatch (Milestone M10b)
  listStaffMembers: (includeInactive = false) =>
    request<StaffMember[]>(`/api/v1/portal/calendar/staff${includeInactive ? "?include_inactive=true" : ""}`),

  createStaffMember: (data: Partial<StaffMember>) =>
    request<StaffMember>("/api/v1/portal/calendar/staff", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateStaffMember: (staffId: string, data: Partial<StaffMember>) =>
    request<StaffMember>(`/api/v1/portal/calendar/staff/${staffId}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  deleteStaffMember: (staffId: string) =>
    request<{ success: boolean; message: string }>(`/api/v1/portal/calendar/staff/${staffId}`, {
      method: "DELETE",
    }),

  previewDispatchRouting: (data: { service_type?: string; postal_code?: string; slot_time?: string }) =>
    request<DispatchPreviewResult>("/api/v1/portal/calendar/dispatch/preview", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getRosterSchedule: (targetDate?: string) =>
    request<RosterSchedule[]>(
      `/api/v1/portal/calendar/roster${targetDate ? `?target_date=${encodeURIComponent(targetDate)}` : ""}`
    ),

  // Google Calendar Two-Way Synchronization (Milestone Phase 3)
  getCalendarStatus: () =>
    request<CalendarIntegrationStatus>("/api/v1/portal/calendar/status"),

  connectGoogleCalendar: () =>
    request<{
      auth_url: string;
      state: string;
      is_configured?: boolean;
      sandbox_connect_url?: string;
      redirect_uri?: string;
      message?: string;
    }>("/api/v1/portal/calendar/connect"),

  connectSandboxCalendar: () =>
    request<{ status: string; tenant_id: string; provider: string; calendar_id: string }>(
      "/api/v1/portal/calendar/connect-sandbox",
      {
        method: "POST",
      }
    ),

  disconnectGoogleCalendar: () =>
    request<{ status: string; tenant_id: string }>("/api/v1/portal/calendar/disconnect", {
      method: "POST",
    }),

  testCalendarSync: () =>
    request<CalendarSyncTestResult>("/api/v1/portal/calendar/sync-test", {
      method: "POST",
    }),

  listCalendarBookings: (limit = 50) =>
    request<CalendarBookingItem[]>(`/api/v1/portal/calendar/bookings?limit=${limit}`),

  createManualBooking: (payload: {
    customer_name: string;
    customer_phone: string;
    customer_email?: string | null;
    service_type?: string;
    start_at: string;
    end_at?: string | null;
    notes?: string | null;
    staff_id?: string | null;
    is_arrival_window?: boolean;
    arrival_window_start?: string | null;
    arrival_window_end?: string | null;
    bypass_buffer?: boolean;
  }) =>
    request<CalendarBookingItem>("/api/v1/portal/calendar/bookings/manual", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getCalendarSettings: () =>
    request<CalendarSettingsResponse>("/api/v1/portal/calendar/settings"),

  updateCalendarSettings: (payload: UpdateCalendarSettingsRequest) =>
    request<CalendarSettingsResponse>("/api/v1/portal/calendar/settings", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  cancelCalendarBooking: (bookingId: string) =>
    request<{ success: boolean; booking_id: string; status: string; calendar_event_deleted: boolean }>(
      `/api/v1/portal/calendar/bookings/${bookingId}/cancel`,
      { method: "POST" }
    ),

  // Calendly & Self-Serve In-Call SMS Booking (Milestone Phase 4)
  getCalendlyConfig: () =>
    request<CalendlyConfigResponse>("/api/v1/portal/calendar/calendly"),

  updateCalendlyConfig: (data: { calendly_url: string; webhook_secret?: string }) =>
    request<CalendlyConfigResponse>("/api/v1/portal/calendar/calendly", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  sendCalendlyTestSMS: (data: { phone_number: string; customer_name?: string }) =>
    request<{ success: boolean; phone_number: string; booking_url: string; message: string }>(
      "/api/v1/portal/calendar/calendly/test-sms",
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    ),

  // Public Dynamic Onboarding Industry Packs
  getPublicIndustryPacks: () =>
    request<PublicIndustryPackItem[]>("/api/v1/auth/industry-packs"),

  // Platform Admin Industry Packs Management (Phase 1/3)
  listIndustryPacksAdmin: () =>
    request<AdminIndustryPackDetail[]>("/api/v1/admin/industry-packs"),

  createIndustryPackAdmin: (data: CreateIndustryPackAdminRequest) =>
    request<{ success: boolean; id: string; slug: string; name: string; message: string }>(
      "/api/v1/admin/industry-packs",
      {
        method: "POST",
        body: JSON.stringify(data),
      }
    ),

  updateIndustryPackAdmin: (packId: string, data: UpdateIndustryPackAdminRequest) =>
    request<{
      success: boolean;
      id: string;
      slug: string;
      name: string;
      is_active: boolean;
      message: string;
    }>(`/api/v1/admin/industry-packs/${packId}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  publishPackVersionAdmin: (packId: string, data: PublishPackVersionAdminRequest) =>
    request<{
      success: boolean;
      id: string;
      pack_id: string;
      version_semver: string;
      status: string;
      message: string;
    }>(`/api/v1/admin/industry-packs/${packId}/versions`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  assignTenantPackAdmin: (tenantId: string, data: AdminAssignTenantPackRequest) =>
    request<{
      success: boolean;
      tenant_id: string;
      pack_id: string;
      version_id: string;
      message: string;
    }>(`/api/v1/admin/tenants/${tenantId}/pack`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Superadmin-Only Internal Veda Voice Pitch
  getAdminPitchSetup: () =>
    request<{
      tenant_id: string;
      business_name: string;
      numbers: Array<{ id: string; e164: string; provider: string; status: string }>;
      campaigns_count: number;
      active_calls_count: number;
      calendar_connected: boolean;
    }>("/api/v1/admin/pitch/setup"),

  registerAdminPitchNumber: (data: { e164: string; friendly_name?: string }) =>
    request<{ id: string; e164: string; status: string }>("/api/v1/admin/pitch/setup/number", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  listAdminPitchCampaigns: () =>
    request<
      Array<{
        id: string;
        name: string;
        purpose: string;
        status: string;
        caller_id: string;
        total_contacts: number;
        completed_contacts: number;
        successful_contacts: number;
        created_at: string;
      }>
    >("/api/v1/admin/pitch/campaigns"),

  createAdminPitchCampaign: (data: {
    name: string;
    caller_id_e164?: string;
    contacts: Array<{
      phone_number: string;
      recipient_name: string;
      business_name: string;
      industry: string;
      pain_points?: string;
      business_tone?: string;
      business_address?: string;
      business_email?: string;
      us_timezone?: string;
      website_notes?: string;
      extracted_phone?: string;
      consented: boolean;
    }>;
  }) =>
    request<{
      id: string;
      name: string;
      purpose: string;
      status: string;
      caller_id: string;
      total_contacts: number;
    }>("/api/v1/admin/pitch/campaigns", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  startAdminPitchCampaign: (campaignId: string) =>
    request<{ status: string; dispatch_result: Record<string, any> }>(
      `/api/v1/admin/pitch/campaigns/${campaignId}/start`,
      { method: "POST" }
    ),

  pauseAdminPitchCampaign: (campaignId: string) =>
    request<{ status: string; campaign_id: string }>(
      `/api/v1/admin/pitch/campaigns/${campaignId}/pause`,
      { method: "POST" }
    ),

  listAdminPitchActiveCalls: () =>
    request<{
      active: Array<{
        id: string;
        call_id: string;
        caller_number: string;
        dialed_number: string;
        outcome: string | null;
        started_at: string | null;
        transcript: string | null;
        summary: string | null;
        message: Record<string, any> | null;
      }>;
      recent: Array<{
        id: string;
        call_id: string;
        caller_number: string;
        dialed_number: string;
        outcome: string | null;
        started_at: string | null;
        ended_at: string | null;
        transcript: string | null;
        summary: string | null;
        message: Record<string, any> | null;
      }>;
    }>("/api/v1/admin/pitch/calls/active"),

  getAdminPitchSupervisionToken: (callId: string) =>
    request<{
      status: string;
      token: string;
      livekit_url: string;
      room_name: string;
      identity: string;
    }>(`/api/v1/admin/pitch/calls/${callId}/supervision-token`, { method: "POST" }),

  whisperAdminPitchCall: (callId: string, instruction: string) =>
    request<{ status: string; call_id: string; instruction: string }>(
      `/api/v1/admin/pitch/calls/${callId}/whisper`,
      {
        method: "POST",
        body: JSON.stringify({ instruction }),
      }
    ),

  startAdminPitchDemoCall: (data: {
    phone_number?: string;
    recipient_name: string;
    business_name: string;
    industry: string;
    pain_points?: string;
    business_tone?: string;
    business_address?: string;
    business_email?: string;
    website_notes?: string;
  }) =>
    request<{
      status: string;
      token: string;
      livekit_url: string;
      room_name: string;
      call_id: string;
    }>("/api/v1/admin/pitch/demo-call", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  endAdminPitchCall: (callId: string) =>
    request<{ status: string; call_id: string }>(`/api/v1/admin/pitch/calls/${callId}/end`, {
      method: "POST",
    }),

  extractAdminPitchWebsite: (url: string) =>
    request<{
      url: string;
      business_name: string;
      industry: string;
      pain_points: string;
      business_tone: string;
      business_address: string;
      business_email: string;
      us_timezone: string;
      scheduled_at_utc: string;
      scheduled_ist_display: string;
      scheduled_local_display: string;
      website_notes: string;
      recipient_name: string;
      extracted_phone: string;
      phone_number: string;
      using_dummy_phone: boolean;
    }>("/api/v1/admin/pitch/extract-website", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),

  extractAdminPitchBatch: (urls: string[]) =>
    request<{
      total: number;
      succeeded_count: number;
      failed_count: number;
      items: Array<{
        url: string;
        business_name: string;
        industry: string;
        pain_points: string;
        business_tone: string;
        business_address: string;
        business_email: string;
        us_timezone: string;
        scheduled_ist_display: string;
        scheduled_local_display: string;
        website_notes: string;
        recipient_name: string;
        extracted_phone: string;
        phone_number: string;
      }>;
      errors: Array<{ url: string; error: string }>;
    }>("/api/v1/admin/pitch/extract-batch", {
      method: "POST",
      body: JSON.stringify({ urls }),
    }),

  getAdminPitchStats: () =>
    request<{
      december_target: number;
      demos_booked: number;
      today_dials: number;
      live_connects: number;
      total_calls: number;
      queued_leads: number;
    }>("/api/v1/admin/pitch/stats"),

  deleteAdminPitchCampaign: (campaignId: string) =>
    request<{ status: string; campaign_id: string }>(
      `/api/v1/admin/pitch/campaigns/${campaignId}`,
      { method: "DELETE" }
    ),

  deleteAdminPitchCall: (callId: string) =>
    request<{ status: string; call_id: string }>(`/api/v1/admin/pitch/calls/${callId}`, {
      method: "DELETE",
    }),

  listAdminPitchCampaignContacts: (campaignId: string) =>
    request<
      Array<{
        id: string;
        phone_number: string;
        recipient_name: string;
        business_name: string;
        industry: string;
        business_email: string;
        extracted_phone: string;
        us_timezone: string;
        status: string;
        last_outcome: string | null;
        attempts_count: number;
        next_attempt_at: string | null;
        scheduled_local_display: string;
        scheduled_ist_display: string;
      }>
    >(`/api/v1/admin/pitch/campaigns/${campaignId}/contacts`),

  rescheduleAdminPitchContact: (contactId: string, outcome = "disconnected_early") =>
    request<{ status: string; contact_id: string; next_attempt_at: string | null }>(
      `/api/v1/admin/pitch/contacts/${contactId}/reschedule`,
      {
        method: "POST",
        body: JSON.stringify({ outcome }),
      }
    ),

  optOutAdminPitchContact: (contactId: string) =>
    request<{ status: string; contact_id: string }>(
      `/api/v1/admin/pitch/contacts/${contactId}/opt-out`,
      { method: "POST" }
    ),

  getAdminPitchCalendarAuthUrl: () =>
    request<{
      auth_url: string;
      is_configured: boolean;
      sandbox_connect_url: string;
      message: string;
    }>("/api/v1/admin/pitch/calendar/connect"),

  getAdminPitchCalendarEvents: () =>
    request<{
      connected: boolean;
      calendar_error: string | null;
      google_events: Array<{
        id: string;
        summary: string;
        start: string | null;
        end: string | null;
        status: string;
        html_link?: string | null;
        hangout_link?: string | null;
        attendees: string[];
        source: string;
      }>;
      local_bookings: Array<{
        id: string;
        customer_name: string;
        customer_email: string | null;
        customer_phone: string;
        service_type: string;
        start_at: string | null;
        end_at: string | null;
        status: string;
        meet_link: string | null;
        notes: string | null;
      }>;
    }>("/api/v1/admin/pitch/calendar/events"),

  createAdminPitchManualBooking: (data: {
    customer_name: string;
    business_name?: string;
    customer_email: string;
    customer_phone?: string;
    start_at_iso: string;
    duration_minutes?: number;
    notes?: string;
  }) =>
    request<{
      id: string;
      customer_name: string;
      customer_email: string;
      service_type: string;
      start_at: string;
      end_at: string;
      status: string;
      calendar_event_id: string | null;
      meet_link: string | null;
    }>("/api/v1/admin/pitch/calendar/bookings/manual", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateAdminPitchCallOutcome: (callId: string, outcome: string) =>
    request<{ status: string; call_id: string; outcome: string }>(
      `/api/v1/admin/pitch/calls/${callId}/outcome`,
      {
        method: "PATCH",
        body: JSON.stringify({ outcome }),
      }
    ),

  runDueAdminPitchCampaigns: () =>
    request<{ campaigns_checked: number; dispatched: number; skipped: number }>(
      "/api/v1/admin/pitch/campaigns/run-due",
      { method: "POST" }
    ),

  getAdminPitchFreeSlots: (dateStr?: string) =>
    request<{
      date: string;
      slots: Array<{ start_iso: string; label: string }>;
    }>(
      `/api/v1/admin/pitch/calendar/slots${dateStr ? `?date_str=${encodeURIComponent(dateStr)}` : ""}`
    ),

  listAdminPitchCallsAndLeads: () =>
    request<
      Array<{
        id: string;
        call_id: string;
        caller_number: string;
        dialed_number: string;
        outcome: string | null;
        started_at: string | null;
        ended_at: string | null;
        duration_seconds: number;
        recording_url: string | null;
        source: string;
        business_name: string;
        industry: string;
        recipient_name: string;
        pain_points: string;
        transcript: Array<{ role: string; text: string; time?: string }>;
        tags: string[];
      }>
    >("/api/v1/admin/pitch/calls-and-leads"),

  // Industry Packs Engine (Milestone M4c)
  listIndustryPacks: () =>
    request<IndustryPackSummary[]>("/api/v1/portal/industry-packs"),

  getIndustryPackDetails: (slug: string) =>
    request<IndustryPackDetail>(`/api/v1/portal/industry-packs/${slug}`),

  getCurrentAppliedPack: () =>
    request<Record<string, any>>("/api/v1/portal/industry-packs/current"),

  applyIndustryPack: (data: {
    pack_slug: string;
    version_semver?: string;
    overrides?: Record<string, any>;
  }) =>
    request<{ success: boolean; message: string }>("/api/v1/portal/industry-packs/apply", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updatePackOverrides: (data: {
    vars?: Record<string, any>;
    emergency_keywords?: string[];
    custom_safety_script?: string;
  }) =>
    request<{ success: boolean; overrides: Record<string, any> }>(
      "/api/v1/portal/industry-packs/overrides",
      {
        method: "PUT",
        body: JSON.stringify(data),
      }
    ),

  runPackTestScenarios: () =>
    request<{
      tenant_id: string;
      pack_slug: string;
      version_semver: string;
      total_scenarios: number;
      passed_scenarios: number;
      score_pct: number;
      status: string;
      scenarios: Array<{ id: string; name: string; passed: boolean; rationale: string }>;
    }>("/api/v1/portal/industry-packs/test", {
      method: "POST",
    }),

  previewPackPrompt: (data: {
    pack_slug: string;
    vars?: Record<string, any>;
    emergency_keywords?: string[];
    custom_safety_script?: string;
    custom_intake_schema?: Record<string, any>;
  }) =>
    request<{
      pack_slug: string;
      compiled_prompt: string;
      substitutions: Record<string, string>;
      emergency_triggers: string[];
      safety_advice: string;
      intake_tree_active: boolean;
      fields_count: number;
    }>("/api/v1/portal/industry-packs/preview-prompt", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  simulateSandboxTurn: (data: {
    pack_slug: string;
    message: string;
    history?: Array<{ role: string; text: string }>;
    vars?: Record<string, any>;
    emergency_keywords?: string[];
    custom_safety_script?: string;
    custom_intake_schema?: Record<string, any>;
  }) =>
    request<{
      reply: string;
      role: string;
      detected_emergency: boolean;
      emergency_trigger?: string;
      safety_advice?: string;
      escalated_to?: string;
      extracted_intake: Record<string, any>;
      turn_count: number;
      cited_source?: string;
      cited_snippet?: string;
      cited_score?: number;
    }>("/api/v1/portal/industry-packs/sandbox/turn", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Multi-Location Tenant Architecture (Milestone M11, FR-LOC-1 to 6)
  listLocations: (includeInactive = false) =>
    request<TenantLocation[]>(
      `/api/v1/portal/locations${includeInactive ? "?include_inactive=true" : ""}`
    ),

  getLocationDetails: (locationId: string) =>
    request<TenantLocation>(`/api/v1/portal/locations/${locationId}`),

  createLocation: (data: Partial<TenantLocation>) =>
    request<TenantLocation>("/api/v1/portal/locations", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateLocation: (locationId: string, data: Partial<TenantLocation>) =>
    request<TenantLocation>(`/api/v1/portal/locations/${locationId}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),

  deleteLocation: (locationId: string) =>
    request<{ success: boolean; message: string }>(`/api/v1/portal/locations/${locationId}`, {
      method: "DELETE",
    }),

  listLocationStaff: (locationId: string) =>
    request<LocationStaffMember[]>(`/api/v1/portal/locations/${locationId}/staff`),

  createLocationStaff: (locationId: string, data: Partial<LocationStaffMember>) =>
    request<LocationStaffMember>(`/api/v1/portal/locations/${locationId}/staff`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  updateStaffDutyStatus: (locationId: string, staffId: string, status: string) =>
    request<{ success: boolean; staff_id: string; duty_status: string }>(
      `/api/v1/portal/locations/${locationId}/staff/${staffId}/status`,
      {
        method: "PATCH",
        body: JSON.stringify({ duty_status: status }),
      }
    ),

  getLocationAvailability: (locationId: string, targetDate: string, serviceType?: string) =>
    request<{ slots: Array<any>; available_count: number }>(
      `/api/v1/portal/locations/${locationId}/availability?target_date=${targetDate}${
        serviceType ? `&service_type=${serviceType}` : ""
      }`
    ),

  resolveLocation: (data: { dialed_number?: string; postal_code?: string; spoken_city?: string }) =>
    request<{
      resolved: boolean;
      message?: string;
      location: Partial<TenantLocation> | null;
    }>("/api/v1/portal/locations/resolve", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  getLocationOverrides: (locationId: string) =>
    request<LocationOverrides>(`/api/v1/portal/locations/${locationId}/overrides`),

  updateLocationOverrides: (locationId: string, data: Partial<LocationOverrides>) =>
    request<LocationOverrides>(`/api/v1/portal/locations/${locationId}/overrides`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  getLocationGeofence: (locationId: string) =>
    request<LocationGeofence>(`/api/v1/portal/locations/${locationId}/geofence`),

  updateLocationGeofence: (locationId: string, data: Partial<LocationGeofence>) =>
    request<LocationGeofence>(`/api/v1/portal/locations/${locationId}/geofence`, {
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  getUnservedDemand: (limit: number = 50) =>
    request<UnservedDemandResponse>(`/api/v1/portal/locations/unserved-demand?limit=${limit}`),

  // Public Customer 1-Tap Reschedule
  getPublicBooking: (token: string) =>
    request<PublicBookingDetails>(`/api/v1/public/reschedule/${token}`),

  getPublicRescheduleSlots: (token: string, targetDate?: string) =>
    request<PublicAvailableSlotsResponse>(
      `/api/v1/public/reschedule/${token}/slots${targetDate ? `?target_date=${targetDate}` : ""}`
    ),

  executePublicReschedule: (token: string, data: { slot_start: string; notes?: string }) =>
    request<PublicRescheduleResult>(`/api/v1/public/reschedule/${token}`, {
      method: "POST",
      body: JSON.stringify(data),
    }),

  // Outbound Voice Campaigns & Dialer
  getVoiceCampaigns: () =>
    request<VoiceCampaignSummary[]>("/api/v1/portal/campaigns"),

  getVoiceCampaign: (campaignId: string) =>
    request<VoiceCampaignDetail>(`/api/v1/portal/campaigns/${campaignId}`),

  createVoiceCampaign: (data: CreateVoiceCampaignInput) =>
    request<VoiceCampaignSummary>("/api/v1/portal/campaigns", {
      method: "POST",
      body: JSON.stringify(data),
    }),

  pauseVoiceCampaign: (campaignId: string) =>
    request<{ id: string; status: string; message: string }>(
      `/api/v1/portal/campaigns/${campaignId}/pause`,
      { method: "POST" }
    ),

  resumeVoiceCampaign: (campaignId: string) =>
    request<{ id: string; status: string; message: string }>(
      `/api/v1/portal/campaigns/${campaignId}/resume`,
      { method: "POST" }
    ),

  runVoiceCampaign: (campaignId: string) =>
    request<{
      campaign_id: string;
      eligible_contacts_found: number;
      dispatches_attempted: number;
      dispatches_succeeded: number;
      dispatches_skipped: number;
      contacts_completed: number;
    }>(`/api/v1/portal/campaigns/${campaignId}/run`, {
      method: "POST",
    }),

  // Customer Quotes & Invoices
  listPortalQuotes: (statusFilter?: string) =>
    request<CustomerQuoteRecord[]>(
      `/api/v1/portal/quotes${statusFilter && statusFilter !== "all" ? `?status=${encodeURIComponent(statusFilter)}` : ""}`
    ),

  createPortalQuote: (payload: QuoteCreatePayload) =>
    request<CustomerQuoteRecord>("/api/v1/portal/quotes", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePortalQuote: (quoteId: string, payload: Partial<QuoteCreatePayload>) =>
    request<CustomerQuoteRecord>(`/api/v1/portal/quotes/${quoteId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),

  sendPortalQuote: (quoteId: string) =>
    request<CustomerQuoteRecord>(`/api/v1/portal/quotes/${quoteId}/send`, {
      method: "POST",
    }),

  convertQuoteToInvoice: (quoteId: string) =>
    request<CustomerInvoiceRecord>(`/api/v1/portal/quotes/${quoteId}/convert-to-invoice`, {
      method: "POST",
    }),

  convertQuoteToBooking: (
    quoteId: string,
    payload: { start_at: string; duration_minutes?: number; service_type?: string; notes?: string }
  ) =>
    request<{ booking_id: string; quote_id: string; status: string; start_at: string }>(
      `/api/v1/portal/quotes/${quoteId}/convert-to-booking`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),

  listPortalInvoices: (statusFilter?: string) =>
    request<CustomerInvoiceRecord[]>(
      `/api/v1/portal/invoices${statusFilter && statusFilter !== "all" ? `?status=${encodeURIComponent(statusFilter)}` : ""}`
    ),

  createPortalInvoice: (payload: InvoiceCreatePayload) =>
    request<CustomerInvoiceRecord>("/api/v1/portal/invoices", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  issuePortalInvoice: (invoiceId: string) =>
    request<CustomerInvoiceRecord>(`/api/v1/portal/invoices/${invoiceId}/issue`, {
      method: "POST",
    }),

  markPortalInvoicePaid: (invoiceId: string) =>
    request<CustomerInvoiceRecord>(`/api/v1/portal/invoices/${invoiceId}/mark-paid`, {
      method: "POST",
    }),

  voidPortalInvoice: (invoiceId: string) =>
    request<CustomerInvoiceRecord>(`/api/v1/portal/invoices/${invoiceId}/void`, {
      method: "POST",
    }),

  // Public Self-Service Endpoints (No Auth Required)
  getPublicQuote: (token: string) =>
    request<{ business_name: string; quote: CustomerQuoteRecord }>(
      `/api/v1/public/quote/${encodeURIComponent(token)}`
    ),

  respondPublicQuote: (token: string, decision: "approve" | "decline") =>
    request<CustomerQuoteRecord>(
      `/api/v1/public/quote/${encodeURIComponent(token)}/respond`,
      {
        method: "POST",
        body: JSON.stringify({ decision }),
      }
    ),

  getPublicInvoice: (token: string) =>
    request<{ business_name: string; invoice: CustomerInvoiceRecord }>(
      `/api/v1/public/invoice/${encodeURIComponent(token)}`
    ),

  getPublicBookingAvailability: (slug: string, targetDate?: string) =>
    request<{
      business_name: string;
      timezone: string;
      availability: {
        slots?: Array<{ start: string; end: string; label?: string; available?: boolean }>;
        available_slots?: Array<{ start: string; end: string; label?: string }>;
        message?: string;
      };
    }>(
      `/api/v1/public/booking/${encodeURIComponent(slug)}/availability${
        targetDate ? `?target_date=${encodeURIComponent(targetDate)}` : ""
      }`
    ),

  createPublicBooking: (
    slug: string,
    payload: {
      customer_name: string;
      customer_phone: string;
      customer_email?: string | null;
      service_type?: string;
      slot_start: string;
      duration_minutes?: number;
      notes?: string;
    }
  ) =>
    request<{
      booking_id: string;
      business_name: string;
      status: string;
      start_at: string;
      end_at: string;
      reschedule_token: string;
    }>(`/api/v1/public/booking/${encodeURIComponent(slug)}`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Public Demo (/demo)
  getPublicDemoConfig: () => request<DemoPublicConfig>("/api/v1/public/demo/config"),

  analyzeDemoWebsite: (url: string) =>
    request<DemoAnalysis>("/api/v1/public/demo/analyze", {
      method: "POST",
      body: JSON.stringify({ url }),
    }),

  createDemoSession: (payload: {
    url: string;
    settings: DemoSettings;
    email?: string;
    consent?: boolean;
    turnstile_token?: string;
  }) =>
    request<DemoSession>("/api/v1/public/demo/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getDemoSessionStatus: (publicToken: string) =>
    request<DemoSessionStatus>(
      `/api/v1/public/demo/sessions/${encodeURIComponent(publicToken)}`
    ),

  endDemoSession: (publicToken: string) =>
    request<DemoSessionStatus>(
      `/api/v1/public/demo/sessions/${encodeURIComponent(publicToken)}/end`,
      { method: "POST" }
    ),
};

export interface KnowledgeDocument {
  id: string;
  tenant_id: string;
  filename: string;
  file_size_bytes: number;
  mime_type: string;
  status: string;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface RAGQueryResponse {
  out_of_scope: boolean;
  confidence_score: number;
  latency_ms: number;
  top_matches: Array<{
    chunk_id: string;
    document_id: string;
    filename: string;
    chunk_index: number;
    score: number;
    content: string;
    token_count: number;
  }>;
  grounding_prompt: string;
}

export interface AgencySubAccount {
  id: string;
  name: string;
  timezone: string;
  status: string;
  created_at: string;
  plan_tier: string;
  monthly_minute_quota: number;
  minutes_used: number;
  usage_pct: number;
  total_calls: number;
  active_calls: number;
  emergency_calls: number;
  qa_avg_score: number;
  csat_avg_score: number;
  phone_numbers: string[];
  last_call_at: string | null;
}

export interface AgencyAuditLog {
  id: string;
  tenant_id: string | null;
  actor_id: string;
  actor_email: string;
  actor_role: string;
  is_impersonated: boolean;
  impersonator_id: string | null;
  impersonator_email: string | null;
  session_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  details: Record<string, any>;
  ip_address: string | null;
  created_at: string;
}

export interface ImpersonationResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  session_id: string;
  tenant: {
    id: string;
    name: string;
    timezone: string;
    status: string;
  };
  impersonator: {
    id: string;
    email: string;
    full_name: string;
  };
}

export interface StaffMember {
  id: string;
  tenant_id: string;
  name: string;
  email: string;
  phone: string;
  role: string;
  skills: string[];
  service_territory_zips: string[];
  calendar_provider: string;
  calendar_id: string;
  priority_weight: number;
  is_active: boolean;
  working_hours: Record<string, any> | null;
  last_assigned_at: string | null;
  notes: string | null;
  today_bookings_count: number;
  created_at: string;
  updated_at: string;
}

export interface DispatchPreviewResult {
  service_type: string | null;
  postal_code: string | null;
  eligible_technicians_count: number;
  eligible_technicians: Array<{
    id: string;
    name: string;
    role: string;
    skills: string[];
    territories: string[];
    priority_weight: number;
    last_assigned_at: string | null;
  }>;
  chosen_technician: {
    id: string;
    name: string;
    role: string;
    email: string;
    phone: string;
  } | null;
  routing_strategy: string;
}

export interface RosterSchedule {
  technician_id: string;
  technician_name: string;
  role: string;
  skills: string[];
  bookings: Array<{
    id: string;
    customer_name: string;
    customer_phone: string;
    service_type: string;
    postal_code: string | null;
    start_at: string;
    end_at: string;
    status: string;
  }>;
}

export interface CalendarIntegrationStatus {
  is_connected: boolean;
  provider: string;
  status: string;
  calendar_id: string;
  token_expires_at: string | null;
}

export interface CalendarBookingItem {
  id: string;
  customer_name: string;
  customer_phone: string;
  customer_email: string | null;
  service_type: string;
  start_at: string;
  end_at: string;
  status: string;
  meet_link: string | null;
  calendar_event_id: string | null;
  staff_id: string | null;
  call_id?: string | null;
  contact_id?: string | null;
  notes: string | null;
  is_arrival_window?: boolean;
  arrival_window_start?: string | null;
  arrival_window_end?: string | null;
  timezone?: string;
}

export interface CalendarSettingsResponse {
  scheduling_mode: "exact_time" | "arrival_window";
  arrival_window_hours: number;
  calendar_buffer_minutes: number;
  calendar_buffer_mode: "after" | "both";
  calendar_buffer_reason: string;
  timezone?: string;
}

export interface UpdateCalendarSettingsRequest {
  scheduling_mode?: "exact_time" | "arrival_window";
  arrival_window_hours?: number;
  calendar_buffer_minutes?: number;
  calendar_buffer_mode?: "after" | "both";
  calendar_buffer_reason?: string;
}

export interface CalendarSyncTestResult {
  success: boolean;
  status: string;
  calendar_id: string;
  provider: string;
  busy_blocks_found: number;
  meet_link_generated: string | null;
  message: string;
}

export interface CalendlyConfigResponse {
  is_configured: boolean;
  calendly_url: string | null;
  webhook_endpoint: string;
}

export interface AdminIndustryPackVersionItem {
  id: string;
  pack_id: string;
  version_semver: string;
  status: string;
  validation_status: string;
  validation_errors: string[];
  is_system_default: boolean;
  requires_hipaa_baa: boolean;
  allowed_outbound_categories: string[];
  created_at: string;
  prompt_base: string;
  prompt_vars_schema: Record<string, any>;
  intake_questions: Array<{ id?: string; question?: string; required?: boolean }>;
  intake_schema: Record<string, any>;
  emergency_rules: { keywords?: string[]; safety_advice?: string };
  appointment_types: Array<{ id: string; title: string; duration_minutes?: number; fee?: string }>;
  faq_seed: Array<{ q: string; a: string }>;
  pipeline_stages: string[];
  outbound_scripts: Record<string, any>;
  test_scenarios: Array<{ id?: string; name?: string; caller_message?: string }>;
  tenant_adoption_count: number;
}

export interface AdminIndustryPackDetail {
  id: string;
  slug: string;
  name: string;
  description: string;
  category: string;
  icon: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  total_tenants_applied: number;
  latest_version: string;
  versions: AdminIndustryPackVersionItem[];
}

export interface CreateIndustryPackAdminRequest {
  slug: string;
  name: string;
  description?: string;
  category?: string;
  icon?: string;
  is_active?: boolean;
  initial_version_semver?: string;
  prompt_base: string;
  prompt_vars_schema?: Record<string, any>;
  intake_questions?: Array<Record<string, any>>;
  intake_schema?: Record<string, any>;
  emergency_rules?: { keywords?: string[]; safety_advice?: string };
  appointment_types?: Array<Record<string, any>>;
  faq_seed?: Array<{ q: string; a: string }>;
  pipeline_stages?: string[];
  outbound_scripts?: Record<string, any>;
  test_scenarios?: Array<Record<string, any>>;
  allowed_outbound_categories?: string[];
  requires_hipaa_baa?: boolean;
}

export interface UpdateIndustryPackAdminRequest {
  name?: string;
  description?: string;
  category?: string;
  icon?: string;
  is_active?: boolean;
}

export interface PublishPackVersionAdminRequest {
  version_semver: string;
  prompt_base: string;
  prompt_vars_schema?: Record<string, any>;
  intake_questions?: Array<Record<string, any>>;
  intake_schema?: Record<string, any>;
  emergency_rules?: { keywords?: string[]; safety_advice?: string };
  appointment_types?: Array<Record<string, any>>;
  faq_seed?: Array<{ q: string; a: string }>;
  pipeline_stages?: string[];
  outbound_scripts?: Record<string, any>;
  test_scenarios?: Array<Record<string, any>>;
  allowed_outbound_categories?: string[];
  requires_hipaa_baa?: boolean;
  status?: string;
}

export interface AdminAssignTenantPackRequest {
  pack_slug: string;
  version_semver?: string;
  overrides?: Record<string, any>;
}

export interface PublicIndustryPackItem {
  id: string;
  slug: string;
  name: string;
  description: string;
  category: string;
  icon: string;
  latest_version: string;
  requires_hipaa_baa: boolean;
  allowed_outbound_categories: string[];
  default_prompt_vars: Record<string, any>;
  prompt_vars_schema: Record<string, any>;
  emergency_keywords: string[];
  emergency_advice: string;
  services: string[];
  greeting: string;
  faq: Array<{ question: string; answer: string }>;
  intake_schema: Record<string, any>;
}

export interface IndustryPackSummary {
  id: string;
  slug: string;
  name: string;
  category: string;
  icon: string;
  description: string;
  badge?: string;
  latest_version?: string;
  active_version?: string;
  is_applied?: boolean;
  requires_hipaa_baa?: boolean;
  validation_status?: "valid" | "incomplete" | "draft";
  validation_errors?: string[];
  allowed_outbound_categories?: string[];
  permitted_outbound_categories?: string[];
}

export interface IndustryPackDetail extends IndustryPackSummary {
  version_semver?: string;
  prompt_base?: string;
  system_prompt_template?: string;
  prompt_vars_schema?: Record<string, any>;
  faq_seed?: Array<{ q: string; a: string }>;
  intake_schema?: Record<string, any>;
  intake_questions?: Array<{ id: string; question: string; required: boolean }>;
  pipeline_stages?: string[];
  appointment_types?: Array<{
    id: string;
    title?: string;
    name?: string;
    duration_minutes?: number;
    duration_min?: number;
    fee?: string;
    description?: string;
    deposit_required?: boolean;
    prep_instructions?: string;
  }>;
  emergency_rules?: {
    keywords?: string[];
    safety_advice?: string;
    escalation_mode?: string;
  };
  emergency_protocol?: {
    triggers?: string[];
    immediate_action?: string;
    script?: string;
  };
  outbound_scripts?: Record<string, string>;
  test_scenarios?: Array<{ id: string; name: string }>;
  sample_scenarios?: Array<{
    id: string;
    name: string;
    user_utterance: string;
    expected_action: string;
    expected_urgency: string;
  }>;
}

export interface TenantLocation {
  id: string;
  tenant_id: string;
  name: string;
  code: string;
  address_line1: string;
  address_line2: string;
  city: string;
  state: string;
  postal_code: string;
  country: string;
  phone: string;
  email: string;
  timezone: string;
  hours: string;
  service_territory_zips: string[];
  service_neighborhoods?: string[];
  service_cities?: string[];
  allows_out_of_area_dispatch?: boolean;
  extended_dispatch_surcharge?: string;
  parking_directions?: string;
  diagnostic_fee?: string;
  regional_license_number?: string;
  faq_overrides?: Array<{ question: string; answer: string }>;
  custom_policies?: Record<string, any>;
  transfer_number: string;
  emergency_phone: string;
  calendar_provider: string;
  calendar_id: string;
  is_primary: boolean;
  is_active: boolean;
  notes?: string | null;
  created_at: string;
  updated_at: string;
  metrics?: {
    staff_count: number;
    phone_count: number;
    total_calls: number;
    total_bookings: number;
  };
}

export interface LocationStaffMember {
  id: string;
  tenant_id: string;
  location_id: string | null;
  name: string;
  email: string;
  phone: string;
  role: string;
  skills: string[];
  service_territory_zips: string[];
  calendar_provider: string;
  calendar_id: string;
  is_active: boolean;
  duty_status: "on_duty" | "busy" | "on_break" | "off_duty";
  priority_weight: number;
  last_assigned_at: string | null;
  notes: string | null;
}

export interface LocationOverrides {
  location_id: string;
  parking_directions: string;
  diagnostic_fee: string;
  regional_license_number: string;
  faq_overrides: Array<{ question: string; answer: string }>;
  custom_policies: Record<string, any>;
  greeting_override?: string;
  custom_instructions_override?: string;
  pricing_mode_override?: string;
  services_override?: string[];
}

export interface LocationGeofence {
  location_id: string;
  service_territory_zips: string[];
  service_neighborhoods: string[];
  service_cities: string[];
  allows_out_of_area_dispatch: boolean;
  extended_dispatch_surcharge: string;
}

export interface UnservedDemandItem {
  id: string;
  caller_phone: string;
  requested_location_raw: string;
  postal_code: string;
  notes: string | null;
  created_at: string;
}

export interface UnservedDemandResponse {
  total: number;
  items: UnservedDemandItem[];
}

export interface VoiceCampaignSummary {
  id: string;
  name: string;
  purpose: "appointment_reminder" | "callback_scheduled" | "speed_to_lead" | "reactivation";
  status: "draft" | "scheduled" | "running" | "paused" | "completed";
  caller_id: string;
  total_contacts: number;
  completed_contacts: number;
  successful_contacts: number;
  created_at: string;
  updated_at: string;
}

export interface VoiceCampaignContact {
  id: string;
  phone_number: string;
  recipient_name: string;
  status: "pending" | "calling" | "completed" | "skipped" | "failed";
  attempts_count: number;
  last_outcome?: string | null;
  skip_reason?: string | null;
  next_attempt_at?: string | null;
}

export interface VoiceCampaignDetail extends VoiceCampaignSummary {
  contacts: VoiceCampaignContact[];
}

export interface CreateVoiceCampaignInput {
  name: string;
  purpose?: string;
  prompt_variant?: string;
  caller_id_e164?: string;
  schedule_window_start?: string;
  schedule_window_end?: string;
  max_attempts_per_contact?: number;
  retry_interval_hours?: number;
  contacts: Array<{
    phone_number: string;
    recipient_name?: string;
    contact_id?: string;
    metadata_json?: Record<string, any>;
  }>;
}

export interface LineItemInput {
  description: string;
  qty: number;
  unit_price_cents: number;
  line_total_cents?: number;
  category?: string;
}

export interface CustomerQuoteRecord {
  id: string;
  tenant_id: string;
  contact_id: string | null;
  booking_id: string | null;
  quote_number: string;
  title: string;
  customer_name: string;
  customer_phone: string;
  customer_email: string | null;
  line_items: LineItemInput[];
  subtotal_cents: number;
  tax_rate_bps: number;
  tax_cents: number;
  total_cents: number;
  currency: string;
  status: "draft" | "sent" | "approved" | "declined" | "expired" | "converted";
  public_token: string;
  notes: string;
  valid_until: string | null;
  sent_at: string | null;
  approved_at: string | null;
  declined_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CustomerInvoiceRecord {
  id: string;
  tenant_id: string;
  contact_id: string | null;
  quote_id: string | null;
  booking_id: string | null;
  invoice_number: string;
  title: string;
  customer_name: string;
  customer_phone: string;
  customer_email: string | null;
  line_items: LineItemInput[];
  subtotal_cents: number;
  tax_rate_bps: number;
  tax_cents: number;
  total_cents: number;
  amount_paid_cents: number;
  currency: string;
  status: "draft" | "issued" | "paid" | "overdue" | "void";
  public_token: string;
  payment_link_url: string | null;
  notes: string;
  due_at: string | null;
  issued_at: string | null;
  paid_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface QuoteCreatePayload {
  contact_id?: string | null;
  booking_id?: string | null;
  title: string;
  customer_name: string;
  customer_phone?: string;
  customer_email?: string | null;
  line_items: LineItemInput[];
  tax_rate_bps?: number;
  currency?: string;
  notes?: string;
  valid_until?: string | null;
}

export interface InvoiceCreatePayload {
  contact_id?: string | null;
  quote_id?: string | null;
  booking_id?: string | null;
  title: string;
  customer_name: string;
  customer_phone?: string;
  customer_email?: string | null;
  line_items: LineItemInput[];
  tax_rate_bps?: number;
  currency?: string;
  payment_link_url?: string | null;
  notes?: string;
  due_at?: string | null;
}

