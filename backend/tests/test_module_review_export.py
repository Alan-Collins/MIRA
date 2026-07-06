"""Unit tests for the module-review markdown renderer (design §11).

The renderer is pure and deterministic: given a review, its findings, the module/run,
and the module's suppressions, it produces a stable markdown document. These tests pin
the section structure and ordering rather than exact prose."""

from __future__ import annotations

from types import SimpleNamespace

from mira.course.module_review_export import render_review_markdown
from mira.storage.module_review_repository import (
    ModuleReview,
    ModuleReviewFinding,
    ModuleReviewSuppression,
)


def _module(title: str = "Loops", slug: str = "mod-loops") -> SimpleNamespace:
    return SimpleNamespace(title=title, slug=slug)


def _run(title: str = "CS101 Fall", slug: str = "cs101-fall") -> SimpleNamespace:
    return SimpleNamespace(title=title, slug=slug)


def _review(**over) -> ModuleReview:
    base = dict(
        id=1,
        review_uid="rev_abc",
        course_run_id=1,
        module_id=1,
        status="complete",
        check_status={
            "criterion_lint": {"status": "succeeded"},
            "exercise_evidence": {"status": "failed", "error": "boom"},
        },
        model="claude-test",
        error=None,
        triggered_by_user_id=1,
        started_at="2026-07-05T10:00:00+00:00",
        finished_at="2026-07-05T10:02:00+00:00",
        created_at="2026-07-05T10:00:00+00:00",
    )
    base.update(over)
    return ModuleReview(**base)


def _finding(fid: int, **over) -> ModuleReviewFinding:
    base = dict(
        id=fid,
        finding_uid=f"find_{fid}",
        review_id=1,
        check_code="orphan_criterion",
        source="deterministic",
        severity="high",
        title=f"Finding {fid}",
        explanation="Why it matters.",
        entity_refs=[{"type": "criterion", "uid": "criterion_x", "label": "Uses classes"}],
        proposed_resolution="Do the thing.",
        fix_kind=None,
        fix_payload=None,
        fingerprint=f"fp{fid}",
        state="open",
        applied_result=None,
        created_at=f"2026-07-05T10:0{fid}:00+00:00",
        updated_at=f"2026-07-05T10:0{fid}:00+00:00",
    )
    base.update(over)
    return ModuleReviewFinding(**base)


def _suppression(sid: int, title: str) -> ModuleReviewSuppression:
    return ModuleReviewSuppression(
        id=sid,
        module_id=1,
        fingerprint=f"fps{sid}",
        check_code="orphan_criterion",
        title=title,
        source_finding_uid=None,
        created_by_user_id=1,
        created_at="2026-07-05T09:00:00+00:00",
    )


def test_full_review_renders_all_sections_in_order() -> None:
    findings = [
        _finding(1, severity="high"),
        _finding(2, severity="medium", check_code="exercise_evidence", source="ai"),
        _finding(3, severity="low", check_code="criterion_lint"),
    ]
    suppressions = [_suppression(1, "Old accepted finding")]

    md = render_review_markdown(
        _review(), findings, _module(), _run(), suppressions
    )

    # Header identifies module + run.
    assert md.startswith("# Module review — Loops (CS101 Fall)")
    assert "**Status:** complete" in md
    assert "**Model:** claude-test" in md
    assert "2026-07-05T10:00:00+00:00" in md

    # Sections appear in the design §11 order.
    order = [
        "## Check summary",
        "## High severity (1)",
        "## Medium severity (1)",
        "## Low severity (1)",
        "## Suppressed (1)",
    ]
    positions = [md.index(section) for section in order]
    assert positions == sorted(positions)

    # Check-summary table shows the per-check status and error.
    assert "| criterion_lint | succeeded |" in md
    assert "| exercise_evidence | failed | boom |" in md

    # Finding blocks carry title, check_code, state, entities, explanation, resolution.
    assert "### Finding 1 — `orphan_criterion` · open" in md
    assert "criterion: Uses classes" in md
    assert "Why it matters." in md
    assert "Do the thing." in md

    # Suppressed section lists titles only.
    assert "Old accepted finding" in md


def test_findings_within_severity_sorted_by_created_at() -> None:
    findings = [
        _finding(3, severity="high", title="Third", created_at="2026-07-05T10:03:00+00:00"),
        _finding(1, severity="high", title="First", created_at="2026-07-05T10:01:00+00:00"),
        _finding(2, severity="high", title="Second", created_at="2026-07-05T10:02:00+00:00"),
    ]
    md = render_review_markdown(_review(), findings, _module(), _run(), [])
    assert md.index("First") < md.index("Second") < md.index("Third")


def test_applied_result_rendered_when_present() -> None:
    finding = _finding(
        1,
        state="applied",
        fix_kind="set_criterion_verb",
        applied_result={"verb": "apply", "criterion_uid": "criterion_x"},
    )
    md = render_review_markdown(_review(), [finding], _module(), _run(), [])
    assert "· applied" in md
    assert "Applied result" in md
    assert "apply" in md


def test_suppressed_findings_excluded_from_severity_sections() -> None:
    findings = [
        _finding(1, severity="high", state="open", title="Visible finding"),
        _finding(2, severity="high", state="suppressed", title="Hidden finding"),
    ]
    md = render_review_markdown(_review(), findings, _module(), _run(), [])
    assert "## High severity (1)" in md
    assert "Visible finding" in md
    # A suppressed finding is not rendered as a severity block.
    assert "### Hidden finding" not in md


def test_empty_review_renders_sanely() -> None:
    review = _review(
        status="complete",
        check_status={
            "criterion_lint": {"status": "skipped"},
            "exercise_evidence": {"status": "skipped"},
        },
        finished_at="2026-07-05T10:00:05+00:00",
    )
    md = render_review_markdown(review, [], _module(), _run(), [])
    assert "# Module review — Loops (CS101 Fall)" in md
    assert "## High severity (0)" in md
    assert "## Medium severity (0)" in md
    assert "## Low severity (0)" in md
    assert "## Suppressed (0)" in md
    # No crash and each empty section is marked.
    assert md.count("_None._") >= 4


def test_no_check_status_renders_placeholder() -> None:
    md = render_review_markdown(
        _review(check_status={}), [], _module(), _run(), []
    )
    assert "## Check summary" in md
    assert "_No checks recorded._" in md


def test_missing_finished_at_and_model_render_dash() -> None:
    review = _review(finished_at=None, model=None, status="running")
    md = render_review_markdown(review, [], _module(), _run(), [])
    assert "**Finished:** —" in md
    assert "**Model:** —" in md


def test_special_characters_do_not_break_structure() -> None:
    findings = [
        _finding(
            1,
            title="Pipes | and\nnewlines break tables",
            entity_refs=[{"type": "objective", "uid": "o1", "label": "A | B\nC"}],
        )
    ]
    review = _review(
        check_status={"criterion_lint": {"status": "failed", "error": "a | b\nc"}}
    )
    md = render_review_markdown(review, findings, _module(), _run(), [])
    # The finding heading stays on one line (no raw newline inside the ### heading).
    heading_line = next(line for line in md.splitlines() if line.startswith("### "))
    assert "\n" not in heading_line
    assert "Pipes" in heading_line
    # The check-summary table row keeps its 3 columns (pipes in error are escaped, so
    # only the 4 structural pipes remain once the escaped ones are stripped).
    table_row = next(
        line for line in md.splitlines() if line.startswith("| criterion_lint |")
    )
    assert table_row.replace(r"\|", "").count("|") == 4


def test_suppressed_only_review() -> None:
    suppressions = [_suppression(1, "Won't fix A"), _suppression(2, "Won't fix B")]
    md = render_review_markdown(_review(), [], _module(), _run(), suppressions)
    assert "## Suppressed (2)" in md
    assert "Won't fix A" in md
    assert "Won't fix B" in md
