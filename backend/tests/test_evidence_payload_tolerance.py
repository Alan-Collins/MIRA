"""Two near-misses that cost a paid extraction and its retry.

Five of 71 extraction calls in the 21 Sep UAT database were billed in full and
then thrown away on validation, in two shapes:

- `ta_topic_completion[].components[].evidence_excerpt` came back `""` (3 calls).
  Every one carried `status="unresolved"` — the expected answer the student never
  reached, for which there genuinely is no excerpt.
- `exercise_outcome.status` came back `"incomplete"` (2 calls), which is not in
  its enum but *is* the vocabulary of `ExtractedTaTopicCompletion.status` in the
  same payload. Both rationales describe a session that ran and did not finish.

Neither is worth a discarded call. The blank component is dropped, because
`_normalize_ta_topic_completion` rebuilds the list from the exercise's configured
expected answers and re-adds anything missing as `unresolved` with a truthful
placeholder excerpt — so dropping loses nothing and avoids a second, blank
representation of "no evidence" reaching the debrief. The status is coerced, but
only for values with exactly one possible target: guessing between `abandoned`
and `insufficient_evidence` would write a false outcome into a student's profile.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mira.summarization.summarizer import (
    EXERCISE_OUTCOME_ALIASES,
    ExtractedLearningEvidence,
    ExtractedTaTopicComponentCompletion,
    Summarizer,
)


def _payload(**overrides) -> dict:
    payload = {
        "exercise_outcome": {"status": "completed", "rationale": "finished"},
        "objective_evidence": [],
    }
    payload.update(overrides)
    return payload


def _component(status: str, excerpt: str) -> dict:
    return {
        "component": "Name the three standard streams.",
        "status": status,
        "evidence_excerpt": excerpt,
        "interpretation": "The learner did not address this.",
        "confidence": "high",
    }


# ---------------------------------------------------------------------------
# Blank excerpts
# ---------------------------------------------------------------------------


def test_an_unresolved_component_with_no_excerpt_is_dropped() -> None:
    """The observed failure: the model reports what the student never reached."""
    extracted = ExtractedLearningEvidence.model_validate(
        _payload(
            ta_topic_completion=[
                {
                    "topic_uid": "topic-1",
                    "status": "incomplete",
                    "rationale": "not all components addressed",
                    "components": [
                        _component("addressed", "0 is stdin"),
                        _component("unresolved", ""),
                    ],
                }
            ]
        )
    )
    statuses = [c.status for c in extracted.ta_topic_completion[0].components]
    assert statuses == ["addressed"]


def test_a_whitespace_only_excerpt_counts_as_blank() -> None:
    extracted = ExtractedLearningEvidence.model_validate(
        _payload(
            ta_topic_completion=[
                {
                    "topic_uid": "topic-1",
                    "status": "incomplete",
                    "rationale": "r",
                    "components": [_component("unresolved", "   \n ")],
                }
            ]
        )
    )
    assert extracted.ta_topic_completion[0].components == []


def test_a_positive_claim_with_no_excerpt_still_fails() -> None:
    """Dropping an `addressed` component would silently downgrade the student to
    `unresolved`, and inventing a placeholder would fabricate evidence for a
    positive claim. Neither is acceptable, so this keeps failing loudly."""
    for status in ("addressed", "not_known"):
        with pytest.raises(ValidationError):
            ExtractedLearningEvidence.model_validate(
                _payload(
                    ta_topic_completion=[
                        {
                            "topic_uid": "topic-1",
                            "status": "incomplete",
                            "rationale": "r",
                            "components": [_component(status, "")],
                        }
                    ]
                )
            )


def test_dropping_is_what_the_normalizer_would_have_rebuilt_anyway() -> None:
    """The reason dropping is safe: the normalizer fills every configured expected
    answer the model did not supply, with the same status and a real excerpt."""
    extracted = ExtractedLearningEvidence.model_validate(
        _payload(
            ta_topic_completion=[
                {
                    "topic_uid": "topic-1",
                    "status": "complete",
                    "rationale": "r",
                    "components": [_component("unresolved", "")],
                }
            ]
        )
    )
    assert extracted.ta_topic_completion[0].components == []

    Summarizer._normalize_ta_topic_completion(
        extracted,
        {
            "ta_topics": [
                {
                    "uid": "topic-1",
                    "expected_answers": ["Name the three standard streams."],
                }
            ]
        },
    )
    rebuilt = extracted.ta_topic_completion[0].components
    assert [c.status for c in rebuilt] == ["unresolved"]
    assert rebuilt[0].evidence_excerpt.strip(), "the rebuilt excerpt must not be blank"
    # And the topic is still reported as unfinished, not quietly completed.
    assert extracted.ta_topic_completion[0].status == "incomplete"


def test_a_component_model_on_its_own_still_requires_an_excerpt() -> None:
    """The tolerance belongs to the payload, not the component: code constructing
    one directly (the normalizer does) must still supply real evidence text."""
    with pytest.raises(ValidationError):
        ExtractedTaTopicComponentCompletion(
            component="c", status="unresolved", evidence_excerpt="",
            interpretation="i", confidence="high",
        )


# ---------------------------------------------------------------------------
# Outcome-status aliases
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "returned,expected",
    [
        ("incomplete", "in_progress"),   # observed twice, from the topic vocabulary
        ("complete", "completed"),       # the same borrowing, other direction
        ("partial", "in_progress"),      # from the objective vocabulary
        ("n/a", "not_applicable"),
        ("na", "not_applicable"),
        ("In Progress", "in_progress"),  # case and spacing only
        ("in-progress", "in_progress"),
        ("  COMPLETED  ", "completed"),
    ],
)
def test_an_unambiguous_alias_is_coerced(returned: str, expected: str) -> None:
    extracted = ExtractedLearningEvidence.model_validate(
        _payload(exercise_outcome={"status": returned, "rationale": "r"})
    )
    assert extracted.exercise_outcome.status == expected


@pytest.mark.parametrize("returned", ["not_started", "none", "unknown", "not_observed"])
def test_an_ambiguous_value_is_not_guessed(returned: str) -> None:
    """Each could mean `abandoned` or `insufficient_evidence`. Writing the wrong
    one into a student's profile is worse than a failed extraction."""
    with pytest.raises(ValidationError):
        ExtractedLearningEvidence.model_validate(
            _payload(exercise_outcome={"status": returned, "rationale": "r"})
        )


def test_every_alias_target_is_a_real_enum_value() -> None:
    """Guards a typo in the map, which would trade one validation error for
    another that is harder to read."""
    import typing

    from mira.summarization.summarizer import ExtractedExerciseOutcome

    allowed = set(
        typing.get_args(
            ExtractedExerciseOutcome.model_fields["status"].annotation
        )
    )
    assert allowed, "could not read the status enum"
    assert set(EXERCISE_OUTCOME_ALIASES.values()) <= allowed
    # An alias must not shadow a value that is already legal.
    assert not (set(EXERCISE_OUTCOME_ALIASES) & allowed)


def test_a_coercion_is_logged_with_the_original_value(caplog) -> None:
    """A new alias should show up in the logs, not in a cost report."""
    with caplog.at_level("WARNING"):
        ExtractedLearningEvidence.model_validate(
            _payload(exercise_outcome={"status": "incomplete", "rationale": "r"})
        )
    assert any("incomplete" in record.message for record in caplog.records)
