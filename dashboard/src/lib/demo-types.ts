/** Shared types for the public /demo experience. */

export type DemoPricingMode = "no_quote" | "listed" | "range";
export type DemoSensitivity = "strict" | "balanced";
export type DemoAnswerStyle = "natural" | "professional" | "brief";

export interface DemoSettings {
  pricing_mode: DemoPricingMode;
  sensitive_info: DemoSensitivity;
  answer_style: DemoAnswerStyle;
  anti_irritation: boolean;
}

export const DEFAULT_DEMO_SETTINGS: DemoSettings = {
  pricing_mode: "no_quote",
  sensitive_info: "strict",
  answer_style: "natural",
  anti_irritation: true,
};

export interface DemoService {
  name: string;
  description: string;
  price_hint: string;
}

export interface DemoFaq {
  q: string;
  a: string;
}

export interface DemoBusinessProfile {
  business_name: string;
  industry: string;
  tagline: string;
  services: DemoService[];
  hours: Record<string, string>;
  service_area: string;
  address: string;
  phone: string;
  email: string;
  faqs: DemoFaq[];
  pricing_notes: string;
  emergency_services: boolean;
  emergency_notes: string;
  tone: string;
  sensitive_notes: string;
  confidence: Record<string, number>;
  missing_fields: string[];
}

export interface DemoAnalysis {
  analysis_id: string;
  url: string;
  profile: DemoBusinessProfile;
  source_pages: string[];
  cached: boolean;
}

export interface DemoPublicConfig {
  enabled: boolean;
  access_mode: "open" | "captcha" | "email" | string;
  turnstile_site_key: string;
  max_seconds: number;
}

export interface DemoSession {
  public_token: string;
  livekit_url: string;
  livekit_token: string;
  room_name: string;
  started_at: string;
  ends_at: string;
  max_seconds: number;
}

export interface DemoSessionStatus {
  status: string;
  remaining_seconds: number;
  end_reason: string;
  max_seconds: number;
}
