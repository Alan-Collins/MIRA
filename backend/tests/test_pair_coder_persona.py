"""Pair-coder persona: build function, mode/competence variants, output config, registry."""

from __future__ import annotations

from pathlib import Path

from aibil.personas.pair_coder import (
    RESPONSE_OUTPUT_CONFIG,
    build_pair_coder_persona,
)
from aibil.personas.registry import build_default_registry


# ---------------------------------------------------------------------------
# Driver mode
# ---------------------------------------------------------------------------


def test_driver_persona_has_no_prefill():
    persona = build_pair_coder_persona("driver")
    assert persona.prefill is None


def test_driver_persona_name_and_template():
    persona = build_pair_coder_persona("driver")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_persona"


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


# ---------------------------------------------------------------------------
# Response output config (structured outputs schema)
# ---------------------------------------------------------------------------


def test_response_output_config_is_dict():
    assert isinstance(RESPONSE_OUTPUT_CONFIG, dict)


def test_response_output_config_has_json_schema_format():
    fmt = RESPONSE_OUTPUT_CONFIG["format"]
    assert fmt["type"] == "json_schema"
    schema = fmt["schema"]
    assert schema["type"] == "object"


def test_response_output_config_has_response_message_property():
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "response_message" in schema["properties"]
    assert schema["properties"]["response_message"]["type"] == "string"


def test_response_output_config_has_code_property():
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "code" in schema["properties"]
    code_schema = schema["properties"]["code"]
    assert code_schema["type"] == "object"


def test_response_output_config_code_has_language_enum():
    code_schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]["properties"]["code"]
    language = code_schema["properties"]["language"]
    assert "enum" in language
    assert set(language["enum"]) == {"python", "bash", "none"}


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


def test_default_registry_pair_coder_has_no_prefill():
    registry = build_default_registry()
    persona = registry.resolve("pair-abc123")
    assert persona.prefill is None
