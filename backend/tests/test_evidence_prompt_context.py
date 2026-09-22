"""What the extraction prompt carries, versus what the audit row keeps.

`_build_learning_evidence_context` builds one dict that plays three parts: it is
serialized into the prompt, stored on the audit row, and read back by
`_validate_objective_slugs`. That conflation put the whole rubric in the prompt
twice — `objectives` is the union of `primary_objectives` and
`secondary_objectives`, and no prompt names it.

Measured on the 21 Sep UAT database, one extraction call: `objectives` 29,566
chars, `secondary_objectives` 28,913, transcript 1,576. Seventeen calls for one
student on 18 Sep, every token of them billed at the cache-write rate with
`cache_read = 0`.

So the prompt copy is dropped and the two readers are left alone: the audit row
still carries the full list (the calibration export renders objective
definitions from it — `calibration_service._render_context`), and slug
validation still has every approved slug.
"""

from __future__ import annotations

import json

from mira.summarization.summarizer import (
    PROMPT_OMITTED_CONTEXT_KEYS,
    Summarizer,
    _prompt_context,
)


def _context() -> dict:
    return {
        "conv_id": "pair-abc",
        "transcript": "HUMAN USER: hi",
        "primary_objectives": [{"slug": "streams", "label": "Streams", "criteria": []}],
        "secondary_objectives": [{"slug": "regex", "label": "Regex", "criteria": []}],
        "objectives": [
            {"slug": "streams", "label": "Streams", "criteria": []},
            {"slug": "regex", "label": "Regex", "criteria": []},
        ],
    }


def test_the_duplicate_rubric_is_dropped_from_the_prompt() -> None:
    trimmed = _prompt_context(_context())
    assert "objectives" not in trimmed
    # The two the prompt actually names survive untouched.
    assert trimmed["primary_objectives"] == [
        {"slug": "streams", "label": "Streams", "criteria": []}
    ]
    assert trimmed["secondary_objectives"] == [
        {"slug": "regex", "label": "Regex", "criteria": []}
    ]


def test_trimming_does_not_mutate_the_context_the_audit_row_keeps() -> None:
    """The same dict is stored on the audit row; trimming a copy is the whole
    point, since the calibration export reads `objectives` back out of it."""
    context = _context()
    _prompt_context(context)
    assert "objectives" in context
    assert len(context["objectives"]) == 2


def test_every_omitted_key_is_absent_from_both_prompt_templates() -> None:
    """A key may only be dropped while no prompt names it. If someone starts
    referencing one, this fails rather than the model silently reading `null`."""
    from pathlib import Path

    prompts = Path(__file__).resolve().parents[1] / "prompts" / "pipeline_workers"
    bodies = {
        name: (prompts / name).read_text(encoding="utf-8")
        for name in ("extract_learning_evidence.md", "extract_testout_evidence.md")
    }
    for key in PROMPT_OMITTED_CONTEXT_KEYS:
        for name, body in bodies.items():
            assert f"`{key}`" not in body, f"{name} names the omitted key {key!r}"


def test_slug_validation_still_accepts_every_approved_objective() -> None:
    """The validator reads the untrimmed context, so dropping the prompt copy
    must not turn a legitimate slug into an 'unknown objective' warning."""
    from mira.summarization.summarizer import ExtractedLearningEvidence

    extracted = ExtractedLearningEvidence.model_validate(
        {
            "exercise_outcome": {"status": "completed", "rationale": "finished"},
            "objective_evidence": [
                {
                    "objective_slug": "regex",
                    "status": "partial",
                    "evidence_kind": "student_statement",
                    "evidence_excerpt": "a regex matches patterns",
                    "interpretation": "partial grasp",
                    "confidence": "medium",
                }
            ],
        }
    )
    # Raises or warns only when a slug is unknown; the approved set must include
    # both tiers even though the prompt now sees them separately.
    Summarizer._validate_objective_slugs(extracted, _context())


def test_prompt_json_is_smaller_by_the_dropped_rubric() -> None:
    context = _context()
    full = json.dumps(context, indent=2, sort_keys=True)
    trimmed = json.dumps(_prompt_context(context), indent=2, sort_keys=True)
    assert len(trimmed) < len(full)
    assert '"objectives"' not in trimmed
