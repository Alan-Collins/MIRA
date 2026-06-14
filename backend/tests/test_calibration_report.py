"""Unit tests for the pure calibration agreement math (hand-computed fixtures)."""

from __future__ import annotations

import math

from mira.learning.calibration_report import (
    STATUS_LABELS,
    CalibrationRecord,
    agreement_breakdown,
    agreement_by_confidence,
    cohens_kappa,
    confusion_matrix,
    percent_agreement,
    render_markdown_report,
    strongest_disagreements,
)


def _rec(
    extractor: str,
    human: str,
    *,
    confidence: str | None = "high",
    conv_id: str = "c1",
    slug: str = "obj-a",
    kind: str = "pair_coder",
    excerpt: str | None = "excerpt",
    objective_id: int | None = 1,
) -> CalibrationRecord:
    return CalibrationRecord(
        conv_id=conv_id,
        objective_id=objective_id,
        objective_slug=slug,
        exercise_kind=kind,
        extractor_status=extractor,
        extractor_confidence=confidence,
        human_status=human,
        evidence_excerpt=excerpt,
    )


# Shared 4-record fixture, hand-computed below.
#   (mastered, mastered), (mastered, mastered), (partial, partial), (struggling, mastered)
#   agreements = 3, total = 4  -> po = 0.75
#   extractor counts: mastered=2, partial=1, struggling=1
#   human counts:     mastered=3, partial=1
#   pe = (2/4)(3/4) + (1/4)(1/4) + (1/4)(0/4) = 0.375 + 0.0625 = 0.4375
#   kappa = (0.75 - 0.4375) / (1 - 0.4375) = 0.3125 / 0.5625 = 0.55555...
def _fixture() -> list[CalibrationRecord]:
    return [
        _rec("mastered", "mastered"),
        _rec("mastered", "mastered"),
        _rec("partial", "partial"),
        _rec("struggling", "mastered"),
    ]


def test_percent_agreement_hand_computed() -> None:
    assert percent_agreement(_fixture()) == 75.0


def test_percent_agreement_empty_is_zero() -> None:
    assert percent_agreement([]) == 0.0


def test_cohens_kappa_hand_computed() -> None:
    assert math.isclose(cohens_kappa(_fixture()), 0.5555555555, rel_tol=1e-6)


def test_cohens_kappa_perfect_agreement_is_one() -> None:
    records = [_rec("mastered", "mastered"), _rec("partial", "partial")]
    assert cohens_kappa(records) == 1.0


def test_cohens_kappa_single_category_everywhere_is_one() -> None:
    # Every rater picks 'mastered' for everything: pe == 1, but perfect agreement.
    records = [_rec("mastered", "mastered"), _rec("mastered", "mastered")]
    assert cohens_kappa(records) == 1.0


def test_confusion_matrix_counts() -> None:
    matrix = confusion_matrix(_fixture())
    mastered = STATUS_LABELS.index("mastered")
    partial = STATUS_LABELS.index("partial")
    struggling = STATUS_LABELS.index("struggling")
    # rows = extractor, cols = human
    assert matrix[mastered][mastered] == 2
    assert matrix[partial][partial] == 1
    assert matrix[struggling][mastered] == 1
    # everything else zero
    total = sum(sum(row) for row in matrix)
    assert total == 4


def test_agreement_by_confidence_buckets() -> None:
    records = [
        _rec("mastered", "mastered", confidence="low"),
        _rec("partial", "struggling", confidence="low"),
        _rec("mastered", "mastered", confidence="high"),
        _rec("no_evidence", "no_evidence", confidence=None),
    ]
    by_conf = agreement_by_confidence(records)
    assert by_conf["low"].agreements == 1
    assert by_conf["low"].total == 2
    assert by_conf["low"].pct == 50.0
    assert by_conf["high"].agreements == 1
    assert by_conf["high"].total == 1
    assert by_conf["none"].agreements == 1
    assert by_conf["none"].total == 1


def test_agreement_breakdown_by_kind() -> None:
    records = [
        _rec("mastered", "mastered", kind="pair_coder"),
        _rec("partial", "struggling", kind="pair_coder"),
        _rec("mastered", "mastered", kind="student"),
    ]
    breakdown = agreement_breakdown(records, lambda r: r.exercise_kind)
    assert breakdown["pair_coder"].agreements == 1
    assert breakdown["pair_coder"].total == 2
    assert breakdown["student"].total == 1


def test_strongest_disagreements_ordered_by_confidence() -> None:
    records = [
        _rec("mastered", "mastered", confidence="high"),  # agreement, excluded
        _rec("partial", "struggling", confidence="low", slug="lo"),
        _rec("mastered", "struggling", confidence="high", slug="hi"),
        _rec("partial", "mastered", confidence="medium", slug="mid"),
    ]
    disagreements = strongest_disagreements(records, limit=10)
    assert [r.objective_slug for r in disagreements] == ["hi", "mid", "lo"]
    assert all(r.extractor_status != r.human_status for r in disagreements)


def test_strongest_disagreements_respects_limit() -> None:
    records = [
        _rec("mastered", "struggling", confidence="high"),
        _rec("partial", "mastered", confidence="high"),
        _rec("partial", "struggling", confidence="high"),
    ]
    assert len(strongest_disagreements(records, limit=2)) == 2


def test_render_markdown_report_contains_sections() -> None:
    md = render_markdown_report(_fixture(), title="Calibration Report")
    assert "# Calibration Report" in md
    assert "Cohen" in md  # kappa section
    assert "Confusion Matrix" in md
    assert "Agreement by Extractor Confidence" in md
    assert "75.0" in md  # overall percent agreement


def test_render_markdown_report_handles_empty() -> None:
    md = render_markdown_report([], title="Empty")
    assert "# Empty" in md
    assert "No labelled records" in md
