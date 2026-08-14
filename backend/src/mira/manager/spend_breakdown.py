"""Pure aggregation for the spend-breakdown endpoint.

This module is deliberately I/O-free so it can be unit-tested without a DB.
The route in `stats_routes.py` queries `llm_usage`, builds a list of
`BreakdownRow`s, and passes them here along with the manager's configured
`Prices` — reading those is I/O, so it stays on the route's side.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..llm.pricing import Prices


# ---------------------------------------------------------------------------
# Category mapping
# ---------------------------------------------------------------------------

# Every persona a *student* talks to. `testout` belongs here despite the name:
# it is a student taking a quiz to test out of an objective, and is billed to
# their own account — unrelated to the `test_` prefix below, which marks a
# manager test-driving a draft. Keep this in step with the "Exercises" group in
# `SpendBreakdown.tsx`, which subdivides this category for display.
_LIVE_CONVERSATION_LABELS: frozenset[str] = frozenset({
    "student",
    "pair_coder",
    "broken_code",
    "predict_run",
    "ai_assisted_dev",
    "testout",
    "mentor",
    "mentor_standalone",
})

# Manager-driven work (course objective extraction, exercise drafting). Single
# source of truth: the "Usage by User" summary excludes exactly these labels from
# student rows so its manager bucket matches this category.
MANAGER_ACTIVITY_LABELS: frozenset[str] = frozenset({
    "course_objective_extraction",
    "exercise_draft",
})

_POST_SESSION_PIPELINE_LABELS: frozenset[str] = frozenset({
    "learning_evidence_extraction",
})

_COURSE_SETUP_LABELS: frozenset[str] = frozenset({
    "course_material_indexing",
})

_UTILITY_LABELS: frozenset[str] = frozenset({
    "auto_title",
})


def parse_label(label: str) -> tuple[str, str | None]:
    """Split a `<top>:<sub>` label. Returns (top_label, sub_label or None).

    If the label has no colon, sub_label is None. If it contains multiple
    colons, only the first is used as the separator and the rest is kept as
    a single sub_label string.
    """
    if ":" not in label:
        return label, None
    top, sub = label.split(":", 1)
    return top, sub


def categorize_label(label: str) -> str:
    """Map a top-level label to one of the breakdown categories."""
    # Manager "test exercise" runs are labelled "test_<persona>" so their cost is
    # split out from real student conversations. They run under the manager
    # account, so the per-user summary already folds them into the manager bucket.
    if label.startswith("test_"):
        return "test_runs"
    if label in _LIVE_CONVERSATION_LABELS:
        return "live_conversation"
    if label in MANAGER_ACTIVITY_LABELS:
        return "manager_activities"
    if label in _POST_SESSION_PIPELINE_LABELS:
        return "post_session_pipeline"
    if label in _COURSE_SETUP_LABELS:
        return "course_setup"
    if label in _UTILITY_LABELS:
        return "utility"
    return "other"


# ---------------------------------------------------------------------------
# Data shapes
# ---------------------------------------------------------------------------

@dataclass
class BreakdownRow:
    """A single (label, model, batch) row from llm_usage with summed token counts."""
    label: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    # Batched tokens bill at their own rates, so they are priced separately.
    batch: bool = False


@dataclass
class SubLabelBreakdown:
    sub_label: str
    spend_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


@dataclass
class LabelBreakdown:
    label: str
    spend_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    sub_labels: list[SubLabelBreakdown] = field(default_factory=list)


@dataclass
class CategoryBreakdown:
    category: str
    spend_usd: float = 0.0
    labels: list[LabelBreakdown] = field(default_factory=list)


@dataclass
class SpendBreakdown:
    total_spend_usd: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)
    categories: list[CategoryBreakdown] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _row_spend(row: BreakdownRow, prices: Prices) -> float:
    return prices.spend_usd(
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cache_creation_tokens=row.cache_creation_tokens,
        cache_read_tokens=row.cache_read_tokens,
        batch=row.batch,
    )


def aggregate_spend_breakdown(
    rows: list[BreakdownRow], *, prices: Prices
) -> SpendBreakdown:
    """Roll up raw (label, model, batch) rows into a hierarchical breakdown."""
    # category -> top_label -> LabelBreakdown
    by_category: dict[str, dict[str, LabelBreakdown]] = {}
    # category -> spend total
    category_totals: dict[str, float] = {}
    by_model: dict[str, float] = {}
    total = 0.0

    for row in rows:
        spend = _row_spend(row, prices)
        top_label, sub_label = parse_label(row.label)
        category = categorize_label(top_label)

        total += spend
        by_model[row.model] = by_model.get(row.model, 0.0) + spend
        category_totals[category] = category_totals.get(category, 0.0) + spend

        labels_for_cat = by_category.setdefault(category, {})
        bucket = labels_for_cat.setdefault(top_label, LabelBreakdown(label=top_label))
        bucket.spend_usd += spend
        bucket.input_tokens += row.input_tokens
        bucket.output_tokens += row.output_tokens
        bucket.cache_read_tokens += row.cache_read_tokens
        bucket.cache_creation_tokens += row.cache_creation_tokens

        if sub_label is not None:
            sub_bucket = _find_or_create_sub(bucket, sub_label)
            sub_bucket.spend_usd += spend
            sub_bucket.input_tokens += row.input_tokens
            sub_bucket.output_tokens += row.output_tokens
            sub_bucket.cache_read_tokens += row.cache_read_tokens
            sub_bucket.cache_creation_tokens += row.cache_creation_tokens

    # Build the final ordered structure: categories sorted by spend desc, labels
    # within each category sorted by spend desc, sub_labels likewise.
    categories: list[CategoryBreakdown] = []
    for category, labels_dict in by_category.items():
        labels_sorted = sorted(labels_dict.values(), key=lambda lb: lb.spend_usd, reverse=True)
        for lb in labels_sorted:
            lb.sub_labels.sort(key=lambda s: s.spend_usd, reverse=True)
        categories.append(
            CategoryBreakdown(
                category=category,
                spend_usd=category_totals[category],
                labels=labels_sorted,
            )
        )
    categories.sort(key=lambda c: c.spend_usd, reverse=True)

    return SpendBreakdown(
        total_spend_usd=total,
        by_model=dict(by_model),
        categories=categories,
    )


def _find_or_create_sub(label: LabelBreakdown, sub_label: str) -> SubLabelBreakdown:
    for existing in label.sub_labels:
        if existing.sub_label == sub_label:
            return existing
    new = SubLabelBreakdown(sub_label=sub_label)
    label.sub_labels.append(new)
    return new


# ---------------------------------------------------------------------------
# Daily trend aggregation
# ---------------------------------------------------------------------------


@dataclass
class TrendRow:
    """A single (date, label, model, batch) row from llm_usage with summed token counts."""
    date: str
    label: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    batch: bool = False


@dataclass
class TrendPoint:
    date: str
    spend_usd: float
    effective_input_tokens: int
    by_top_label: dict[str, float]


def aggregate_spend_trend(rows: list[TrendRow], *, prices: Prices) -> list[TrendPoint]:
    """Roll (date, label, model, batch) rows into daily TrendPoints.

    Each point carries the total spend, the effective-input-token total
    (cached tokens restated as their equivalent in uncached input, at the
    configured price ratios), and a `by_top_label` dict
    keyed by the *top* label only (compound suffixes are stripped, so e.g.
    `learning_evidence_extraction:student` and `learning_evidence_extraction:pair_coder`
    both contribute to the `learning_evidence_extraction` entry).
    """
    cache_read_weight, cache_creation_weight = prices.cache_weights()
    # date -> { 'spend', 'input', 'cache_read', 'cache_creation', 'by_top_label' }
    per_day: dict[str, dict] = {}

    for row in rows:
        spend = prices.spend_usd(
            input_tokens=row.input_tokens,
            output_tokens=row.output_tokens,
            cache_creation_tokens=row.cache_creation_tokens,
            cache_read_tokens=row.cache_read_tokens,
            batch=row.batch,
        )
        top_label, _ = parse_label(row.label)
        bucket = per_day.setdefault(
            row.date,
            {
                "spend": 0.0,
                "input": 0,
                "cache_read": 0,
                "cache_creation": 0,
                "by_top_label": {},
            },
        )
        bucket["spend"] += spend
        bucket["input"] += row.input_tokens
        bucket["cache_read"] += row.cache_read_tokens
        bucket["cache_creation"] += row.cache_creation_tokens
        bucket["by_top_label"][top_label] = bucket["by_top_label"].get(top_label, 0.0) + spend

    return [
        TrendPoint(
            date=date,
            spend_usd=b["spend"],
            effective_input_tokens=(
                b["input"]
                + int(round(b["cache_read"] * cache_read_weight))
                + int(round(b["cache_creation"] * cache_creation_weight))
            ),
            by_top_label=dict(b["by_top_label"]),
        )
        for date, b in sorted(per_day.items())
    ]
