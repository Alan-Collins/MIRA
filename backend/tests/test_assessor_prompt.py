"""The assessor (test-out) persona prompt no longer carries a student-name block:
the assessor must not have the name injected nor ask the student for it."""

from __future__ import annotations

from pathlib import Path

from mira.personas.prompt_loader import PromptLoader

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


def test_assessor_prompt_renders_without_name_block() -> None:
    loader = PromptLoader(PROMPTS_DIR)
    # Renders with only the objective block — no ``student_name_block`` kwarg.
    # If the placeholder were still present, ``render`` would raise KeyError.
    rendered = loader.render(
        "assessor_persona",
        objective_block="- Objective: File IO",
    )
    assert "{student_name_block}" not in rendered
    lowered = rendered.lower()
    assert "preferred name" not in lowered
    assert "how they'd like to be addressed" not in lowered
