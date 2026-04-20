"""Pair-coder persona: build function, mode/competence variants, schema hint, registry."""

from __future__ import annotations

from pathlib import Path

from aibil.personas.pair_coder import (
    RESPONSE_SCHEMA_HINT,
    build_pair_coder_persona,
)
from aibil.personas.registry import build_default_registry


# ---------------------------------------------------------------------------
# Driver mode
# ---------------------------------------------------------------------------


def test_driver_persona_has_prefill():
    persona = build_pair_coder_persona("driver")
    assert persona.prefill == "{"


def test_driver_persona_name_and_template():
    persona = build_pair_coder_persona("driver")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_persona"


def test_driver_low_competence_persona_has_prefill():
    persona = build_pair_coder_persona("driver")
    assert persona.prefill == "{"


# ---------------------------------------------------------------------------
# Navigator mode
# ---------------------------------------------------------------------------


def test_navigator_persona_has_no_prefill():
    persona = build_pair_coder_persona("navigator")
    assert persona.prefill is None


def test_navigator_persona_name_and_template():
    persona = build_pair_coder_persona("navigator")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_persona"


def test_navigator_high_competence_persona_has_no_prefill():
    persona = build_pair_coder_persona("navigator")
    assert persona.prefill is None


# ---------------------------------------------------------------------------
# Response schema hint
# ---------------------------------------------------------------------------


def test_response_schema_hint_is_non_empty_string():
    assert isinstance(RESPONSE_SCHEMA_HINT, str)
    assert len(RESPONSE_SCHEMA_HINT) > 0


def test_response_schema_hint_contains_code_field():
    assert '"code"' in RESPONSE_SCHEMA_HINT


def test_response_schema_hint_contains_response_message():
    assert "response_message" in RESPONSE_SCHEMA_HINT


# ---------------------------------------------------------------------------
# Prompt template exists
# ---------------------------------------------------------------------------


def test_pair_coder_prompt_template_exists():
    prompts_dir = Path(__file__).resolve().parents[2] / "docs" / "prompts"
    template = prompts_dir / "pair_coder_persona.md"
    assert template.exists(), f"Missing prompt template: {template}"


def test_pair_coder_prompt_template_has_required_placeholders():
    prompts_dir = Path(__file__).resolve().parents[2] / "docs" / "prompts"
    content = (prompts_dir / "pair_coder_persona.md").read_text()
    for placeholder in ["{mode}", "{competence}", "{exercise_description}", "{manager_prompt}", "{starter_code}"]:
        assert placeholder in content, f"Missing placeholder {placeholder!r} in pair_coder_persona.md"


# ---------------------------------------------------------------------------
# Default registry includes pair_coder
# ---------------------------------------------------------------------------


def test_default_registry_resolves_pair_conv_id():
    registry = build_default_registry()
    persona = registry.resolve("pair-abc123")
    assert persona.name == "pair_coder"


def test_default_registry_pair_coder_has_driver_prefill():
    registry = build_default_registry()
    persona = registry.resolve("pair-abc123")
    assert persona.prefill == "{"
