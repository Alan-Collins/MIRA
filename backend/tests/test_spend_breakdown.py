"""Tests for the spend breakdown aggregator."""

from __future__ import annotations

import pytest

from mira.llm.pricing import DEFAULT_PRICES
from mira.manager.spend_breakdown import (
    MANAGER_ACTIVITY_LABELS,
    BreakdownRow,
    TrendRow,
    aggregate_spend_breakdown,
    aggregate_spend_trend,
    categorize_label,
    parse_label,
)


# The default rate card (input $3, output $15, cache write $3.75, cache read
# $0.30 per MTok). One price set governs every model, so the numbers below are
# the manager's rates, not the row's model's.
PRICES = DEFAULT_PRICES


# ---------------------------------------------------------------------------
# parse_label
# ---------------------------------------------------------------------------


def test_parse_label_flat() -> None:
    assert parse_label("student") == ("student", None)


def test_parse_label_compound() -> None:
    assert parse_label("learning_evidence_extraction:student") == (
        "learning_evidence_extraction",
        "student",
    )


def test_parse_label_only_splits_on_first_colon() -> None:
    """If a label ever contains multiple colons, the rest is treated as one sub_label."""
    assert parse_label("learning_evidence_extraction:pair_coder:driver") == (
        "learning_evidence_extraction",
        "pair_coder:driver",
    )


def test_parse_label_empty_string() -> None:
    assert parse_label("") == ("", None)


# ---------------------------------------------------------------------------
# categorize_label
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "label,expected",
    [
        ("student", "live_conversation"),
        ("pair_coder", "live_conversation"),
        ("broken_code", "live_conversation"),
        ("mentor", "live_conversation"),
        ("mentor_standalone", "live_conversation"),
        # Added after the first three exercise kinds shipped; they were falling
        # through to "other", so a whole exercise kind's cost sat outside the
        # exercises category.
        ("predict_run", "live_conversation"),
        ("ai_assisted_dev", "live_conversation"),
        # A student taking a quiz to test out of an objective — student
        # activity, despite the name's resemblance to the test_* prefix that
        # marks a *manager* test-driving a draft.
        ("testout", "live_conversation"),
        ("learning_evidence_extraction", "post_session_pipeline"),
        ("course_objective_extraction", "manager_activities"),
        # Drafting an exercise is manager work, not uncategorised spend.
        ("exercise_draft", "manager_activities"),
        ("course_material_indexing", "course_setup"),
        ("auto_title", "utility"),
        ("test_student", "test_runs"),
        ("test_pair_coder", "test_runs"),
        ("test_broken_code", "test_runs"),
        ("test_predict_run", "test_runs"),
        ("test_ai_assisted_dev", "test_runs"),
        ("some_future_label", "other"),
        ("", "other"),
    ],
)
def test_categorize_label(label: str, expected: str) -> None:
    assert categorize_label(label) == expected


def test_aggregate_isolates_test_runs_category() -> None:
    rows = [
        BreakdownRow(
            label="test_pair_coder", model="claude-haiku-4-5-20251001",
            input_tokens=1000, output_tokens=500,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    categories = {c.category for c in result.categories}
    assert "test_runs" in categories
    assert "live_conversation" not in categories


# ---------------------------------------------------------------------------
# aggregate_spend_breakdown
# ---------------------------------------------------------------------------


def test_aggregate_empty_returns_zero_total() -> None:
    result = aggregate_spend_breakdown([], prices=PRICES)
    assert result.total_spend_usd == 0.0
    assert result.categories == []


def test_aggregate_single_live_chat_row() -> None:
    """A single Sonnet row with 1M input tokens => $3.00 under live_conversation/student."""
    rows = [
        BreakdownRow(
            label="student", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    assert result.total_spend_usd == pytest.approx(3.00)
    assert len(result.categories) == 1
    cat = result.categories[0]
    assert cat.category == "live_conversation"
    assert cat.spend_usd == pytest.approx(3.00)
    assert len(cat.labels) == 1
    assert cat.labels[0].label == "student"
    assert cat.labels[0].sub_labels == []


def test_aggregate_compound_label_yields_sub_label() -> None:
    """A `learning_evidence_extraction:pair_coder` row populates a sub_label."""
    rows = [
        BreakdownRow(
            label="learning_evidence_extraction:pair_coder", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    assert result.total_spend_usd == pytest.approx(3.00)
    cat = result.categories[0]
    assert cat.category == "post_session_pipeline"
    assert len(cat.labels) == 1
    label = cat.labels[0]
    assert label.label == "learning_evidence_extraction"
    assert label.spend_usd == pytest.approx(3.00)
    assert len(label.sub_labels) == 1
    sub = label.sub_labels[0]
    assert sub.sub_label == "pair_coder"
    assert sub.spend_usd == pytest.approx(3.00)


def test_aggregate_multiple_sub_labels_under_same_parent() -> None:
    """Two different sub_labels for the same parent group correctly and sum into the parent."""
    rows = [
        BreakdownRow(
            label="learning_evidence_extraction:student", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        BreakdownRow(
            label="learning_evidence_extraction:pair_coder", model="claude-sonnet-4-6",
            input_tokens=2_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    cat = result.categories[0]
    label = cat.labels[0]
    assert label.spend_usd == pytest.approx(9.00)  # 1M * $3 + 2M * $3
    sub_by_name = {s.sub_label: s for s in label.sub_labels}
    assert sub_by_name["student"].spend_usd == pytest.approx(3.00)
    assert sub_by_name["pair_coder"].spend_usd == pytest.approx(6.00)


def test_aggregate_prices_every_model_the_same() -> None:
    """One manager-set rate card governs all models; by_model still splits the total."""
    rows = [
        BreakdownRow(
            label="auto_title", model="claude-haiku-4-5-20251001",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        BreakdownRow(
            label="auto_title", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    assert result.total_spend_usd == pytest.approx(6.00)
    assert result.by_model["claude-haiku-4-5-20251001"] == pytest.approx(3.00)
    assert result.by_model["claude-sonnet-4-6"] == pytest.approx(3.00)


def test_aggregate_prices_batch_rows_at_batch_rates() -> None:
    """A batched row is half price on the default card, from the same tokens."""
    rows = [
        BreakdownRow(
            label="learning_evidence_extraction", model="m",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0, batch=True,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    assert result.total_spend_usd == pytest.approx(1.50)


def test_aggregate_trend_prices_batch_rows_at_batch_rates() -> None:
    rows = [
        TrendRow(
            date="2026-05-01", label="learning_evidence_extraction", model="m",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0, batch=True,
        ),
    ]
    assert aggregate_spend_trend(rows, prices=PRICES)[0].spend_usd == pytest.approx(1.50)


def test_aggregate_groups_by_category() -> None:
    """Rows from different categories appear as separate top-level entries."""
    rows = [
        BreakdownRow(
            label="student", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        BreakdownRow(
            label="course_material_indexing", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        BreakdownRow(
            label="auto_title", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    categories = {c.category: c for c in result.categories}
    assert "live_conversation" in categories
    assert "course_setup" in categories
    assert "utility" in categories


def test_aggregate_broken_code_grouped_with_live_conversation() -> None:
    """broken_code is a live-conversation persona, not 'other'."""
    rows = [
        BreakdownRow(
            label="broken_code", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    assert [c.category for c in result.categories] == ["live_conversation"]
    assert result.categories[0].labels[0].label == "broken_code"


def test_aggregate_manager_activity_labels_share_one_category() -> None:
    """All manager-activity labels roll up under a single manager_activities category."""
    rows = [
        BreakdownRow(
            label=label, model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        )
        for label in MANAGER_ACTIVITY_LABELS
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    categories = {c.category: c for c in result.categories}
    assert "manager_activities" in categories
    labels = {lb.label for lb in categories["manager_activities"].labels}
    assert labels == set(MANAGER_ACTIVITY_LABELS)


def test_aggregate_categories_sorted_by_spend_desc() -> None:
    """Categories appear in descending spend order so the top of the table is the biggest item."""
    rows = [
        BreakdownRow(
            label="auto_title", model="claude-sonnet-4-6",
            input_tokens=100_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        BreakdownRow(
            label="student", model="claude-sonnet-4-6",
            input_tokens=10_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        BreakdownRow(
            label="course_material_indexing", model="claude-sonnet-4-6",
            input_tokens=1_000_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    cat_names = [c.category for c in result.categories]
    assert cat_names == ["live_conversation", "course_setup", "utility"]


def test_aggregate_token_counts_preserved() -> None:
    """Per-label rows expose raw token counts for diagnostics."""
    rows = [
        BreakdownRow(
            label="student", model="claude-sonnet-4-6",
            input_tokens=100, output_tokens=50,
            cache_read_tokens=200, cache_creation_tokens=10,
        ),
    ]
    result = aggregate_spend_breakdown(rows, prices=PRICES)
    label = result.categories[0].labels[0]
    assert label.input_tokens == 100
    assert label.output_tokens == 50
    assert label.cache_read_tokens == 200
    assert label.cache_creation_tokens == 10


# ---------------------------------------------------------------------------
# aggregate_spend_trend
# ---------------------------------------------------------------------------


def test_aggregate_trend_empty() -> None:
    assert aggregate_spend_trend([], prices=PRICES) == []


def test_aggregate_trend_one_date_one_label() -> None:
    rows = [
        TrendRow(
            date="2026-05-01", label="student", model="claude-sonnet-4-6",
            input_tokens=100_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    points = aggregate_spend_trend(rows, prices=PRICES)
    assert len(points) == 1
    p = points[0]
    assert p.date == "2026-05-01"
    assert p.spend_usd == pytest.approx(0.30)
    assert p.by_top_label == {"student": pytest.approx(0.30)}


def test_aggregate_trend_compound_labels_roll_up_to_top() -> None:
    """Two compound labels with the same top label collapse into one tooltip entry."""
    rows = [
        TrendRow(
            date="2026-05-01",
            label="learning_evidence_extraction:student",
            model="claude-sonnet-4-6",
            input_tokens=100_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        TrendRow(
            date="2026-05-01",
            label="learning_evidence_extraction:pair_coder",
            model="claude-sonnet-4-6",
            input_tokens=200_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    points = aggregate_spend_trend(rows, prices=PRICES)
    p = points[0]
    assert set(p.by_top_label.keys()) == {"learning_evidence_extraction"}
    assert p.by_top_label["learning_evidence_extraction"] == pytest.approx(0.90)


def test_aggregate_trend_multiple_dates_sorted_chronologically() -> None:
    """Dates appear in ascending order in the returned list."""
    rows = [
        TrendRow(
            date="2026-05-02", label="student", model="claude-sonnet-4-6",
            input_tokens=100_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        TrendRow(
            date="2026-05-01", label="student", model="claude-sonnet-4-6",
            input_tokens=200_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    points = aggregate_spend_trend(rows, prices=PRICES)
    assert [p.date for p in points] == ["2026-05-01", "2026-05-02"]


def test_aggregate_trend_effective_input_uses_weights() -> None:
    """Effective input weights cached tokens by their price ratio: on the default
    card that is 0.30/3.00 for reads and 3.75/3.00 for writes."""
    rows = [
        TrendRow(
            date="2026-05-01", label="student", model="claude-sonnet-4-6",
            input_tokens=100, output_tokens=0,
            cache_read_tokens=2000, cache_creation_tokens=400,
        ),
    ]
    points = aggregate_spend_trend(rows, prices=PRICES)
    # 100 + 2000 * 0.10 + 400 * 1.25 = 100 + 200 + 500 = 800
    assert points[0].effective_input_tokens == 800


def test_aggregate_trend_total_matches_sum_of_top_label_spend() -> None:
    """Sum of by_top_label values equals the day's total spend_usd."""
    rows = [
        TrendRow(
            date="2026-05-01", label="student", model="claude-sonnet-4-6",
            input_tokens=100_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        TrendRow(
            date="2026-05-01",
            label="learning_evidence_extraction:student",
            model="claude-sonnet-4-6",
            input_tokens=50_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
        TrendRow(
            date="2026-05-01", label="auto_title",
            model="claude-haiku-4-5-20251001",
            input_tokens=10_000, output_tokens=0,
            cache_read_tokens=0, cache_creation_tokens=0,
        ),
    ]
    points = aggregate_spend_trend(rows, prices=PRICES)
    p = points[0]
    assert sum(p.by_top_label.values()) == pytest.approx(p.spend_usd)
