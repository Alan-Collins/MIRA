"""Defect 7 — `insufficient_evidence` retires from the writer, stays in the readers.

The intended scale is: full evidence -> `mastered`, some evidence -> `partial`, no
evidence -> `not_observed`. `insufficient_evidence` has no territory on it, and in
practice the extractor used it as a synonym for `not_observed` — 20 of the 25 in the
corpus quote boilerplate about an absent turn. It was already dead weight in the
state machine, ranked 0 alongside `not_observed`.

The five substantive cases were all "engaged with the behaviour, did not fully
produce it", which is `partial`. What the status destroyed was the reporting
distinction between *the exercise never reached this criterion* (coverage) and *the
student could not show it* (difficulty).

**Forward-only.** `learning_evidence_events.status` has no CHECK constraint, so the
25 existing rows survive untouched — which means every *reader* must keep
understanding the value. Removing it from `NON_DOWNGRADING_STATUSES` would silently
start downgrading derived state built from those rows.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mira.learning.calibration_report import STATUS_LABELS
from mira.learning.state_service import (
    NON_DOWNGRADING_STATUSES,
    _status_rank,
)
from mira.summarization.summarizer import (
    LEARNING_EVIDENCE_OUTPUT_CONFIG,
    ExtractedObjectiveEvidence,
)

_SCHEMA = LEARNING_EVIDENCE_OUTPUT_CONFIG["format"]["schema"]["properties"]


# ---------------------------------------------------------------------------
# Writer: the status can no longer be produced
# ---------------------------------------------------------------------------


def test_the_objective_status_enum_no_longer_offers_it() -> None:
    statuses = _SCHEMA["objective_evidence"]["items"]["properties"]["status"]["enum"]
    assert "insufficient_evidence" not in statuses
    assert {"mastered", "partial", "not_observed"} <= set(statuses)


def test_the_model_rejects_it() -> None:
    with pytest.raises(ValidationError):
        ExtractedObjectiveEvidence.model_validate({
            "objective_slug": "output-redirection",
            "criterion_uid": None,
            "status": "insufficient_evidence",
            "evidence_kind": "not_observed",
            # A real excerpt, so this exercises the status enum rather than the
            # nullable-excerpt validator.
            "evidence_excerpt": "I used paste for that.",
            "interpretation": "Engaged but did not explain the distinction.",
            "confidence": "high",
        })


def test_the_prompt_no_longer_offers_it_as_an_objective_status() -> None:
    from pathlib import Path

    prompt = (
        Path(__file__).resolve().parents[1]
        / "prompts" / "pipeline_workers" / "extract_learning_evidence.md"
    ).read_text(encoding="utf-8")
    allowed = prompt[prompt.index("- Allowed statuses are"):]
    allowed = allowed[:allowed.index("\n\n")]
    assert "insufficient_evidence" not in allowed


# ---------------------------------------------------------------------------
# Separate enums that legitimately keep the value
# ---------------------------------------------------------------------------


def test_exercise_outcome_keeps_it() -> None:
    """A mentor chat has no exercise, so `exercise_outcome` is not meaningful and
    this is the value that says so. Different enum, different question."""
    statuses = _SCHEMA["exercise_outcome"]["properties"]["status"]["enum"]
    assert "insufficient_evidence" in statuses


def test_ta_topic_completion_keeps_it() -> None:
    statuses = _SCHEMA["ta_topic_completion"]["items"]["properties"]["status"]["enum"]
    assert "insufficient_evidence" in statuses


# ---------------------------------------------------------------------------
# Readers: existing rows must behave exactly as before
# ---------------------------------------------------------------------------


def test_the_status_still_ranks_zero() -> None:
    assert _status_rank("insufficient_evidence") == 0


def test_the_status_is_still_non_downgrading() -> None:
    """The 25 legacy rows currently leave derived state alone. Dropping this would
    silently rewrite existing students' mastery."""
    assert "insufficient_evidence" in NON_DOWNGRADING_STATUSES


def test_the_calibration_report_still_labels_it() -> None:
    """The hand-labelled UAT pack contains the value; dropping the label would
    lose those rows from the confusion matrix."""
    assert "insufficient_evidence" in STATUS_LABELS


def test_the_analytics_catch_all_bucket_still_exists() -> None:
    """`counts[status if status in counts else "insufficient_evidence"]` uses it as
    the fallback key. Removing it raises KeyError on any unrecognised status."""
    import inspect

    from mira.manager import analytics_service

    source = inspect.getsource(analytics_service)
    assert 'else "insufficient_evidence"' in source
