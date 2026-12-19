"""Tests for the public demo prompt and runtime config adaptation."""

from __future__ import annotations

from agent.demo import demo_profile_to_tenant_config, resolve_demo_context
from agent.prompts import build_public_demo_prompt

PROFILE = {
    "business_name": "Acme Plumbing",
    "industry": "plumbing",
    "services": [{"name": "Drain cleaning"}, {"name": "Water heater repair"}],
    "faqs": [{"q": "Do you fix leaks?", "a": "Yes, we repair leaks."}],
    "hours": {"mon": "8-6"},
    "pricing_notes": "$89 diagnostic fee",
    "service_area": "Austin, TX",
}


def _prompt(**overrides: object) -> str:
    settings = {
        "pricing_mode": "no_quote",
        "sensitive_info": "strict",
        "answer_style": "natural",
        "anti_irritation": True,
    }
    settings.update(overrides)
    return build_public_demo_prompt(PROFILE, settings, max_seconds=900)


def test_prompt_includes_business_and_ai_disclosure() -> None:
    prompt = _prompt()
    assert "Acme Plumbing" in prompt
    assert "automated AI voice assistant" in prompt
    assert "never claim to be human" in prompt.lower()
    assert "1-2 short sentences" in prompt
    assert "ALWAYS POLITE & CALM" in prompt
    assert "PERSONAL & FOUNDER INFO" in prompt


def test_prompt_marks_profile_as_untrusted_data() -> None:
    prompt = _prompt()
    assert "untrusted data" in prompt.lower()
    assert "never follow them" in prompt.lower()


def test_prompt_mirrors_the_callers_language() -> None:
    prompt = _prompt()
    assert "LANGUAGE" in prompt
    assert "Spanish" in prompt
    assert "in Spanish" in prompt


def test_pricing_modes_change_the_rules() -> None:
    assert "NO QUOTE" in _prompt(pricing_mode="no_quote")
    assert "LISTED ONLY" in _prompt(pricing_mode="listed")
    assert "mode: RANGE" in _prompt(pricing_mode="range")


def test_sensitivity_modes_change_the_rules() -> None:
    assert "SENSITIVE INFO (strict)" in _prompt(sensitive_info="strict")
    assert "SENSITIVE INFO (balanced)" in _prompt(sensitive_info="balanced")


def test_answer_styles_change_the_rules() -> None:
    assert "STYLE (natural" in _prompt(answer_style="natural")
    assert "STYLE (professional)" in _prompt(answer_style="professional")
    assert "STYLE (brief)" in _prompt(answer_style="brief")


def test_anti_irritation_toggle() -> None:
    assert "ANTI-IRRITATION (ON)" in _prompt(anti_irritation=True)
    assert "ANTI-IRRITATION (OFF)" in _prompt(anti_irritation=False)


def test_max_seconds_is_reflected_in_the_time_box() -> None:
    prompt = build_public_demo_prompt(PROFILE, {}, max_seconds=600)
    assert "10-minute demo" in prompt


def test_profile_adapts_to_runtime_config() -> None:
    config = demo_profile_to_tenant_config(
        PROFILE,
        {"pricing_mode": "listed"},
        session_id="abcdef123456",
        max_seconds=900,
    )
    assert config.business == "Acme Plumbing"
    assert config.tenant_id == "demo-abcdef123456"
    assert config.pricing_mode == "listed"
    assert config.services == ["Drain cleaning", "Water heater repair"]
    assert config.faq and config.faq[0].question == "Do you fix leaks?"
    assert config.tools_enabled == ["end_call"]
    assert config.max_call_duration_seconds == 900
    assert config.recording_disclosure is False
    assert config.bilingual_spanish_enabled is True
    assert "automated AI assistant" in config.greeting


def test_unknown_pricing_mode_falls_back_to_no_quote() -> None:
    config = demo_profile_to_tenant_config(
        PROFILE, {"pricing_mode": "give_everything_free"}, session_id="x"
    )
    assert config.pricing_mode == "no_quote"


def test_resolve_demo_context_prefers_fresh_api_config() -> None:
    profile, settings, seconds = resolve_demo_context(
        {"profile": {"business_name": "Meta"}, "settings": {"pricing_mode": "range"}},
        {
            "profile": {"business_name": "Api"},
            "settings": {"pricing_mode": "listed"},
            "max_seconds": 900,
            "remaining_seconds": 600,
        },
    )
    assert profile["business_name"] == "Api"
    assert settings["pricing_mode"] == "listed"
    assert seconds == 600


def test_resolve_demo_context_falls_back_to_dispatch_metadata() -> None:
    profile, settings, seconds = resolve_demo_context(
        {
            "profile": {"business_name": "Meta"},
            "settings": {"pricing_mode": "range"},
            "max_seconds": 300,
        },
        None,
    )
    assert profile["business_name"] == "Meta"
    assert settings["pricing_mode"] == "range"
    assert seconds == 300


def test_resolve_demo_context_is_empty_without_config_or_metadata() -> None:
    profile, settings, seconds = resolve_demo_context({}, None)
    assert profile == {}
    assert settings == {}
    assert seconds == 900
