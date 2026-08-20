"""Defect 12 — a required field the model has no valid content for.

`evidence_excerpt` was required with `minLength: 1`. When the honest finding is
"there is nothing here", the model still had to supply an excerpt, so it quoted
whatever human turn existed. Five events in the UAT corpus cite the same unrelated
turn — "Can you give me a summary of how I did?" — under interpretations reading
"No learner identification of a flag is present"; another fifteen fill the field
with prose like "No HUMAN USER message appears in the transcript".

Same failure shape as the fabricated criterion uid: a required field with no valid
content is an instruction to invent one.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from mira.summarization.summarizer import (
    LEARNING_EVIDENCE_OUTPUT_CONFIG,
    ExtractedObjectiveEvidence,
)


def _item(**overrides) -> dict:
    base = {
        "objective_slug": "output-redirection",
        "criterion_uid": None,
        "status": "not_observed",
        "evidence_kind": "not_observed",
        "evidence_excerpt": None,
        "interpretation": "The session never reached this criterion.",
        "confidence": "high",
    }
    base.update(overrides)
    return base


def test_not_observed_accepts_a_null_excerpt() -> None:
    item = ExtractedObjectiveEvidence.model_validate(_item())
    assert item.evidence_excerpt is None


def test_mastered_still_requires_an_excerpt() -> None:
    """The field is genuinely required for every status that asserts presence — a
    `mastered` with no quote is the fabrication problem in the other direction."""
    with pytest.raises(ValidationError):
        ExtractedObjectiveEvidence.model_validate(
            _item(status="mastered", evidence_kind="student_statement")
        )


def test_partial_still_requires_an_excerpt() -> None:
    with pytest.raises(ValidationError):
        ExtractedObjectiveEvidence.model_validate(
            _item(status="partial", evidence_kind="student_statement")
        )


def test_an_empty_excerpt_is_rejected_for_a_present_status() -> None:
    """Blank is not a way around the rule."""
    with pytest.raises(ValidationError):
        ExtractedObjectiveEvidence.model_validate(
            _item(status="mastered", evidence_kind="student_statement",
                  evidence_excerpt="   ")
        )


def test_the_output_schema_allows_a_null_excerpt() -> None:
    """The Pydantic model can only see what the schema let through."""
    props = (
        LEARNING_EVIDENCE_OUTPUT_CONFIG["format"]["schema"]["properties"]
        ["objective_evidence"]["items"]["properties"]
    )
    assert props["evidence_excerpt"]["type"] == ["string", "null"]


def test_the_misconception_excerpt_stays_required() -> None:
    """A misconception always asserts that something *is* there, so the model
    always has valid content for it."""
    props = (
        LEARNING_EVIDENCE_OUTPUT_CONFIG["format"]["schema"]["properties"]
        ["misconceptions"]["items"]["properties"]
    )
    assert props["evidence_excerpt"]["type"] == "string"


def test_the_prompt_tells_the_extractor_to_null_an_absent_excerpt() -> None:
    from pathlib import Path

    prompt = (
        Path(__file__).resolve().parents[1]
        / "prompts" / "pipeline_workers" / "extract_learning_evidence.md"
    ).read_text(encoding="utf-8")
    assert "Set\n  `evidence_excerpt` to `null`" in prompt
