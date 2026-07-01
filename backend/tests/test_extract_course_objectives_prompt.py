"""Prompt-template rendering smoke tests for objective extraction."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.personas.prompt_loader import PromptLoader


PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
def rendered_prompt() -> str:
    loader = PromptLoader(PROMPTS_DIR)
    return loader.render(
        "extract_course_objectives",
        input_json=json.dumps({"module": {"slug": "week-02"}}, indent=2),
    )


def test_prompt_includes_reconciliation_framing(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "step 1" in body and "step 2" in body and "step 3" in body and "step 4" in body
    assert "reconciliation" in body
    assert "added_by_llm" in body
    assert "instructor_objective_unsupported" in body


def test_prompt_describes_criteria_count(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "2" in body and "5" in body
    assert "criteria" in body
    assert "behaviorally" in body or "behavioural" in body or "concrete" in body


def test_prompt_contains_worked_example(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "example" in body
    assert "added_by_llm" in body
    assert "instructor_objective_unsupported" in body


def test_prompt_describes_manager_seed_handling(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    # The seed contract: the input block, provenance stamping, and the unsupported finding.
    assert "seeds" in body
    assert "seed_origin" in body
    assert "seed_unsupported" in body
    # Must-cover + conform (reword/split, not merge/drop).
    assert "must appear" in body
    assert "split" in body
