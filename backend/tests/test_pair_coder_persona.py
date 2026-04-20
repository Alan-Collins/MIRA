"""Pair-coder persona: build function, mode/competence variants, schema hint."""

from __future__ import annotations

from pathlib import Path

from aibil.personas.pair_coder import (
    RESPONSE_SCHEMA_HINT,
    build_pair_coder_persona,
)
from aibil.storage.exercise_repository import Exercise


def _make_exercise(**kwargs) -> Exercise:
    defaults = dict(
        id=1,
        kind="pair_coding",
        title="Test Exercise",
        description="Build a linked list",
        manager_prompt="Keep it clean",
        topics=None,
        is_active=True,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode="driver",
        competence="medium",
        starter_code="# starter",
    )
    defaults.update(kwargs)
    return Exercise(**defaults)


# ---------------------------------------------------------------------------
# Driver mode
# ---------------------------------------------------------------------------


def test_driver_persona_has_prefill():
    ex = _make_exercise(mode="driver")
    persona = build_pair_coder_persona(ex, mode="driver", competence="medium")
    assert persona.prefill == "{"


def test_driver_persona_name_and_template():
    ex = _make_exercise(mode="driver")
    persona = build_pair_coder_persona(ex, mode="driver", competence="high")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_persona"


def test_driver_low_competence_persona_has_prefill():
    ex = _make_exercise(mode="driver")
    persona = build_pair_coder_persona(ex, mode="driver", competence="low")
    assert persona.prefill == "{"


# ---------------------------------------------------------------------------
# Navigator mode
# ---------------------------------------------------------------------------


def test_navigator_persona_has_no_prefill():
    ex = _make_exercise(mode="navigator")
    persona = build_pair_coder_persona(ex, mode="navigator", competence="medium")
    assert persona.prefill is None


def test_navigator_persona_name_and_template():
    ex = _make_exercise(mode="navigator")
    persona = build_pair_coder_persona(ex, mode="navigator", competence="low")
    assert persona.name == "pair_coder"
    assert persona.prompt_template == "pair_coder_persona"


def test_navigator_high_competence_persona_has_no_prefill():
    ex = _make_exercise(mode="navigator")
    persona = build_pair_coder_persona(ex, mode="navigator", competence="high")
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
