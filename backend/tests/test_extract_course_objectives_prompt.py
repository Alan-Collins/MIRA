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
        verb_evidence_standards=loader.load("verb_evidence_standards"),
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


# --- P2: single-source the verb vocabulary via the shared fragment ---


def test_prompt_references_fragment_placeholder() -> None:
    """The template must carry the shared-fragment placeholder (wiring guard)."""
    body = next(PROMPTS_DIR.glob("**/extract_course_objectives.md")).read_text(
        encoding="utf-8"
    )
    assert "{verb_evidence_standards}" in body


def test_prompt_renders_fragment_no_unresolved_placeholder(rendered_prompt: str) -> None:
    assert "{verb_evidence_standards}" not in rendered_prompt
    # A distinctive line from the fragment made it into the rendered prompt.
    assert "identifies / locates" in rendered_prompt
    assert "the `literal` fallback" in rendered_prompt


def test_prompt_keeps_verb_slug_legend(rendered_prompt: str) -> None:
    # The structured-field slugs must still be enumerated so the model knows what to emit.
    for slug in (
        "states_defines",
        "writes_implements",
        "predicts_traces",
        "identifies_locates",
        "interprets",
        "distinguishes_chooses",
        "explains_justifies",
        "debugs_corrects",
        "literal",
    ):
        assert slug in rendered_prompt


# --- P1: worked example leads every criterion with a controlled verb ---


def test_worked_example_has_no_uncontrolled_lead_verbs(rendered_prompt: str) -> None:
    # The old example modelled the very drift we are trying to remove.
    for drift in (
        "Student prints ",
        "Student invokes ",
        "Student removes ",
        "Student lists ",
        "Student appends ",
        "Student runs a debugger",
        "Student sets a breakpoint",
        "Student inspects ",
    ):
        assert drift not in rendered_prompt, drift


# --- P3: verb-coverage self-check ---


def test_prompt_has_verb_coverage_self_check(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "verb coverage" in body or "operative verb" in body
    # A doing objective must carry a writes-class criterion.
    assert "writes_implements" in rendered_prompt
    assert "counterweight" in body or "collapse rule" in body


# --- P4: error/output material nudge ---


def test_prompt_has_error_material_nudge(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "traceback" in body
    assert "debugs_corrects" in rendered_prompt
    assert "interprets" in rendered_prompt


# --- P5: lead-verb final check ---


def test_prompt_has_lead_verb_final_check(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "lead-verb" in body or "first verb" in body
    # Names the drift verbs it must repair.
    assert "adds" in body and "retrieves" in body


# --- P6: synthesis yes, canon-import no ---


def test_prompt_has_synthesis_and_canon_import_rule(rendered_prompt: str) -> None:
    body = rendered_prompt.lower()
    assert "synthesis" in body or "combine" in body
    assert "canon" in body
    # The apparent-paradox exemplar and the seeds escape hatch.
    assert "s += t" in rendered_prompt
    assert "seed" in body
