"""Pair-coder persona: build function, mode/focus variants, output config, registry."""

from __future__ import annotations

from pathlib import Path

from mira.personas.pair_coder import (
    RESPONSE_OUTPUT_CONFIG,
    build_pair_coder_persona,
)
from mira.personas.registry import build_default_registry


# ---------------------------------------------------------------------------
# Driver mode
# ---------------------------------------------------------------------------


def test_driver_persona_has_no_prefill():
    persona = build_pair_coder_persona("driver")
    assert persona.prefill is None


def test_driver_persona_name_and_template():
    persona = build_pair_coder_persona("driver")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_driver_persona"


# ---------------------------------------------------------------------------
# Navigator mode
# ---------------------------------------------------------------------------


def test_navigator_persona_has_no_prefill():
    persona = build_pair_coder_persona("navigator")
    assert persona.prefill is None


def test_navigator_persona_name_and_template():
    persona = build_pair_coder_persona("navigator")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_nav_persona"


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


def test_response_output_config_has_planned_code_property():
    """Navigator can stash code it plans to write without emitting it, so it can
    ask the student to reason about a change before seeing it (note 39)."""
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "planned_code" in schema["properties"]
    assert schema["properties"]["planned_code"]["type"] == "string"


def test_response_output_config_response_message_precedes_code_fields():
    """response_message must stay first so the JSON stream parser can extract it
    as a prefix; the new planned_code field goes after code, not before."""
    keys = list(RESPONSE_OUTPUT_CONFIG["format"]["schema"]["properties"].keys())
    assert keys.index("response_message") == 0
    assert keys.index("planned_code") > keys.index("code")


def test_response_output_config_has_scratchpad_property():
    """The navigator can leave itself free-form private strategy notes (distinct
    from planned_code, which holds withheld code itself)."""
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "scratchpad" in schema["properties"]
    assert schema["properties"]["scratchpad"]["type"] == "string"


def test_response_output_config_scratchpad_is_optional():
    """Optional on purpose (unlike planned_code): emitting a note is a
    deliberate act, not a slot to habitually fill every turn."""
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "scratchpad" not in schema["required"]


def test_response_output_config_scratchpad_ordered_last():
    """Keep scratchpad after response_message so stream prefix extraction is
    unaffected."""
    keys = list(RESPONSE_OUTPUT_CONFIG["format"]["schema"]["properties"].keys())
    assert keys.index("scratchpad") > keys.index("response_message")


# ---------------------------------------------------------------------------
# Prompt templates exist and have required placeholders
# ---------------------------------------------------------------------------


def _prompts_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "prompts" / "exercise_personas"


def test_driver_prompt_template_exists():
    template = _prompts_dir() / "pair_coder_driver_persona.md"
    assert template.exists(), f"Missing prompt template: {template}"


def test_navigator_prompt_template_exists():
    template = _prompts_dir() / "pair_coder_nav_persona.md"
    assert template.exists(), f"Missing prompt template: {template}"


def test_driver_prompt_template_has_required_placeholders():
    content = (_prompts_dir() / "pair_coder_driver_persona.md").read_text()
    for placeholder in ["{focus}", "{exercise_description}", "{manager_prompt}", "{starter_code}"]:
        assert placeholder in content, f"Missing placeholder {placeholder!r} in pair_coder_driver_persona.md"


def test_navigator_prompt_template_has_required_placeholders():
    content = (_prompts_dir() / "pair_coder_nav_persona.md").read_text()
    for placeholder in ["{focus}", "{exercise_description}", "{manager_prompt}", "{starter_code}"]:
        assert placeholder in content, f"Missing placeholder {placeholder!r} in pair_coder_nav_persona.md"


def test_driver_prompt_template_has_no_mode_placeholder():
    content = (_prompts_dir() / "pair_coder_driver_persona.md").read_text()
    assert "{mode}" not in content, "Driver template should not have {mode} placeholder"


def test_navigator_prompt_template_has_no_mode_placeholder():
    content = (_prompts_dir() / "pair_coder_nav_persona.md").read_text()
    assert "{mode}" not in content, "Navigator template should not have {mode} placeholder"


# ---------------------------------------------------------------------------
# Navigator question / execution discipline (notes 37 & 39)
# ---------------------------------------------------------------------------


def test_navigator_prompt_states_code_not_run_until_student_runs():
    content = (_prompts_dir() / "pair_coder_nav_persona.md").read_text().lower()
    assert "not executed" in content or "not run" in content
    assert "run" in content and "predict" in content


def test_navigator_prompt_explains_planned_code_scratch_field():
    content = (_prompts_dir() / "pair_coder_nav_persona.md").read_text()
    assert "planned_code" in content


def test_navigator_prompt_forbids_permission_seeking_questions():
    content = (_prompts_dir() / "pair_coder_nav_persona.md").read_text().lower()
    assert "want me to" in content  # appears in the BAD contrastive example


def test_driver_prompt_forbids_permission_seeking_questions():
    content = (_prompts_dir() / "pair_coder_driver_persona.md").read_text().lower()
    assert "want me to" in content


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
