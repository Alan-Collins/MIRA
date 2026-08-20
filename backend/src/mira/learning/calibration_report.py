"""Pure agreement math for the evidence-extractor calibration loop.

No I/O lives here: every function takes a list of :class:`CalibrationRecord`
(one per conv_id x objective unit, pairing the extractor's verdict against a
human label) and returns numbers or Markdown. This is the layer the calibration
report rests on, so it is exhaustively unit-tested with hand-computed fixtures.

The label set is the objective evidence statuses plus ``no_evidence`` — the
verdict assigned when the extractor stayed silent on an objective the exercise
targeted (distinct from an explicit ``not_observed`` event).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

# Objective evidence statuses (see Summarizer._OBJECTIVE_STATUS_ENUM) plus the
# calibration-only ``no_evidence`` bucket for objectives the extractor skipped.
# ``insufficient_evidence`` is retired from the writer but kept here: hand-labelled
# calibration packs and the events that produced them still carry it, and dropping
# the label would drop those rows out of the confusion matrix.
STATUS_LABELS: list[str] = [
    "mastered",
    "partial",
    "misconception",
    "struggling",
    "not_observed",
    "insufficient_evidence",
    "no_evidence",
]

# High-confidence disagreements are the most damning, so they sort first.
_CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2, None: 3}


@dataclass(frozen=True)
class CalibrationRecord:
    conv_id: str
    objective_id: int | None
    objective_slug: str
    exercise_kind: str
    extractor_status: str
    extractor_confidence: str | None
    human_status: str
    evidence_excerpt: str | None = None

    @property
    def agrees(self) -> bool:
        return self.extractor_status == self.human_status


@dataclass(frozen=True)
class AgreementStat:
    agreements: int
    total: int

    @property
    def pct(self) -> float:
        return 100.0 * self.agreements / self.total if self.total else 0.0


def percent_agreement(records: list[CalibrationRecord]) -> float:
    if not records:
        return 0.0
    agreements = sum(1 for r in records if r.agrees)
    return 100.0 * agreements / len(records)


def cohens_kappa(
    records: list[CalibrationRecord], labels: list[str] = STATUS_LABELS
) -> float:
    """Cohen's kappa between the extractor and the human labeller.

    Returns 1.0 for perfect agreement even when chance agreement is also 1.0
    (a single category used everywhere), where the raw formula is undefined.
    """
    total = len(records)
    if total == 0:
        return 0.0
    observed = sum(1 for r in records if r.agrees) / total
    extractor_p = {label: 0.0 for label in labels}
    human_p = {label: 0.0 for label in labels}
    for r in records:
        if r.extractor_status in extractor_p:
            extractor_p[r.extractor_status] += 1 / total
        if r.human_status in human_p:
            human_p[r.human_status] += 1 / total
    expected = sum(extractor_p[label] * human_p[label] for label in labels)
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return (observed - expected) / (1 - expected)


def confusion_matrix(
    records: list[CalibrationRecord], labels: list[str] = STATUS_LABELS
) -> list[list[int]]:
    """Counts indexed ``matrix[extractor_label][human_label]``."""
    index = {label: i for i, label in enumerate(labels)}
    matrix = [[0 for _ in labels] for _ in labels]
    for r in records:
        if r.extractor_status in index and r.human_status in index:
            matrix[index[r.extractor_status]][index[r.human_status]] += 1
    return matrix


def agreement_by_confidence(
    records: list[CalibrationRecord],
) -> dict[str, AgreementStat]:
    """Agreement split by the extractor's confidence bucket.

    Answers the review's specific question: is ``confidence=low`` trustworthy?
    ``no_evidence`` verdicts (no confidence) land in the ``none`` bucket.
    """
    return agreement_breakdown(records, lambda r: r.extractor_confidence or "none")


def agreement_breakdown(
    records: list[CalibrationRecord],
    key_fn: Callable[[CalibrationRecord], str],
) -> dict[str, AgreementStat]:
    agreements: dict[str, int] = {}
    totals: dict[str, int] = {}
    for r in records:
        key = key_fn(r)
        totals[key] = totals.get(key, 0) + 1
        if r.agrees:
            agreements[key] = agreements.get(key, 0) + 1
    return {
        key: AgreementStat(agreements=agreements.get(key, 0), total=totals[key])
        for key in totals
    }


def strongest_disagreements(
    records: list[CalibrationRecord], limit: int = 10
) -> list[CalibrationRecord]:
    """Disagreements ordered by extractor confidence (high first), capped."""
    disagreements = [r for r in records if not r.agrees]
    disagreements.sort(key=lambda r: _CONFIDENCE_RANK.get(r.extractor_confidence, 3))
    return disagreements[:limit]


# ----------------------------------------------------------------------------
# Markdown rendering
# ----------------------------------------------------------------------------


def _confidence_sort_key(bucket: str) -> int:
    order = {"low": 0, "medium": 1, "high": 2, "none": 3}
    return order.get(bucket, 4)


def _present_labels(records: list[CalibrationRecord]) -> list[str]:
    seen = set()
    for r in records:
        seen.add(r.extractor_status)
        seen.add(r.human_status)
    return [label for label in STATUS_LABELS if label in seen]


def render_markdown_report(
    records: list[CalibrationRecord],
    *,
    title: str = "Evidence Calibration Report",
    disagreement_limit: int = 15,
) -> str:
    lines = [f"# {title}", ""]
    if not records:
        lines.append("No labelled records were found for this labeller.")
        lines.append("")
        return "\n".join(lines)

    kappa = cohens_kappa(records)
    lines.extend(
        [
            f"- Labelled units: **{len(records)}**",
            f"- Overall percent agreement: **{percent_agreement(records):.1f}%**",
            f"- Cohen's kappa: **{kappa:.3f}**",
            "",
        ]
    )

    # Confidence breakdown — the headline question.
    lines.append("## Agreement by Extractor Confidence")
    lines.append("")
    lines.append("| Confidence | Agreements | Total | Agreement % |")
    lines.append("| --- | ---: | ---: | ---: |")
    by_conf = agreement_by_confidence(records)
    for bucket in sorted(by_conf, key=_confidence_sort_key):
        stat = by_conf[bucket]
        lines.append(
            f"| {bucket} | {stat.agreements} | {stat.total} | {stat.pct:.1f}% |"
        )
    lines.append("")

    # Confusion matrix over the labels actually used.
    present = _present_labels(records)
    lines.append("## Confusion Matrix (rows = extractor, columns = human)")
    lines.append("")
    header = "| extractor \\ human | " + " | ".join(present) + " |"
    lines.append(header)
    lines.append("| --- | " + " | ".join("---:" for _ in present) + " |")
    full_matrix = confusion_matrix(records)
    idx = {label: i for i, label in enumerate(STATUS_LABELS)}
    for row_label in present:
        cells = [str(full_matrix[idx[row_label]][idx[col]]) for col in present]
        lines.append(f"| {row_label} | " + " | ".join(cells) + " |")
    lines.append("")

    # Per-exercise-kind breakdown.
    lines.append("## Agreement by Exercise Kind")
    lines.append("")
    lines.append("| Kind | Agreements | Total | Agreement % |")
    lines.append("| --- | ---: | ---: | ---: |")
    by_kind = agreement_breakdown(records, lambda r: r.exercise_kind)
    for key in sorted(by_kind):
        stat = by_kind[key]
        lines.append(f"| {key} | {stat.agreements} | {stat.total} | {stat.pct:.1f}% |")
    lines.append("")

    # Per-objective breakdown.
    lines.append("## Agreement by Objective")
    lines.append("")
    lines.append("| Objective | Agreements | Total | Agreement % |")
    lines.append("| --- | ---: | ---: | ---: |")
    by_obj = agreement_breakdown(records, lambda r: r.objective_slug)
    for key in sorted(by_obj):
        stat = by_obj[key]
        lines.append(f"| {key} | {stat.agreements} | {stat.total} | {stat.pct:.1f}% |")
    lines.append("")

    # Strongest disagreements for qualitative review.
    lines.append("## Strongest Disagreements")
    lines.append("")
    disagreements = strongest_disagreements(records, limit=disagreement_limit)
    if not disagreements:
        lines.append("- None — extractor and human agreed on every labelled unit.")
    else:
        for r in disagreements:
            conf = r.extractor_confidence or "none"
            lines.append(
                f"- `{r.objective_slug}` in `{r.conv_id}` "
                f"({r.exercise_kind}): extractor **{r.extractor_status}** "
                f"[{conf}] vs human **{r.human_status}**"
            )
            if r.evidence_excerpt:
                lines.append(f"  - Evidence: {r.evidence_excerpt}")
    lines.append("")
    return "\n".join(lines)
