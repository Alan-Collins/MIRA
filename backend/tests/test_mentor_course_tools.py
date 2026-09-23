"""Tests for mentor course-lookup tools: get_objective_summary, get_objective_material,
get_material_section, plus the trim of get_current_course_context."""

from __future__ import annotations

import json
import pytest
from datetime import datetime, timezone
from pathlib import Path

from mira.learning.mentor_tools import (
    get_assignment_context,
    get_current_course_context,
    get_material_section,
    get_objective_excerpt,
    get_objective_material,
    get_objective_summary,
)
from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _make_run(repo: CourseRepository, *, slug: str = "cs1-spring"):
    return await repo.create_run(
        run_uid=f"run-uid-{slug}",
        template_id=None,
        slug=slug,
        title="CS1 Spring",
    )


async def _make_objective(repo: CourseRepository, run_id: int, *, slug: str = "path-variable"):
    return await repo.create_objective(
        objective_uid=f"uid-{slug}-{run_id}",
        course_run_id=run_id,
        module_id=None,
        slug=slug,
        label="$PATH variable",
        description="Understand how the shell uses $PATH to find executables.",
    )


async def _make_material(
    repo: CourseRepository,
    run_id: int,
    *,
    slug: str = "shell-notes",
    body: str = "# Shell\n\nThe shell looks up commands using `$PATH`.",
):
    return await repo.create_material(
        material_uid=f"mat-{slug}",
        course_run_id=run_id,
        module_id=None,
        slug=slug,
        title="Shell Notes",
        content_type="markdown",
        body=body,
    )


# ---------------------------------------------------------------------------
# get_objective_summary
# ---------------------------------------------------------------------------


async def test_get_objective_summary_returns_objective_criteria_and_summaries(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id)
    c0 = await repo.create_criterion(objective.id, position=0, label="States PATH purpose")
    c1 = await repo.create_criterion(objective.id, position=1, label="Identifies separator")
    c2 = await repo.create_criterion(objective.id, position=2, label="Modifies PATH safely")
    # Overall objective summary (no criterion)
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=None,
        summary_body="The notes explain that PATH is a colon-separated list.",
        source_material_id=material.id,
        source_anchor="shell",
        support_status="supported",
        status="approved",
    )
    for crit, txt in [
        (c0, "Material explains shell command lookup uses PATH."),
        (c1, "Notes state entries are colon-separated."),
        (c2, "Notes mention prepending vs appending."),
    ]:
        await repo.create_summary(
            objective_id=objective.id,
            criterion_id=crit.id,
            summary_body=txt,
            source_material_id=material.id,
            source_anchor=None,
            support_status="supported",
            status="approved",
        )

    result = await get_objective_summary(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug=objective.slug,
    )

    assert result["objective"]["slug"] == "path-variable"
    assert result["objective"]["label"] == "$PATH variable"
    assert len(result["criteria"]) == 3
    positions = [c["position"] for c in result["criteria"]]
    assert positions == [0, 1, 2]
    # All four summaries (1 overall + 3 criterion) returned
    assert len(result["summaries"]) == 4
    overall = [s for s in result["summaries"] if s["criterion_position"] is None]
    assert len(overall) == 1
    assert "colon-separated list" in overall[0]["summary_body"]
    assert overall[0]["source_material_slug"] == "shell-notes"


async def test_get_objective_summary_includes_all_criteria(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id)
    c_first = await repo.create_criterion(objective.id, position=0, label="First")
    c_second = await repo.create_criterion(objective.id, position=1, label="Second")
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=c_first.id,
        summary_body="First summary",
        source_material_id=material.id,
        source_anchor=None,
        support_status="supported",
        status="approved",
    )
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=c_second.id,
        summary_body="Second summary",
        source_material_id=material.id,
        source_anchor=None,
        support_status="supported",
        status="approved",
    )

    result = await get_objective_summary(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug=objective.slug,
    )

    # The visible_to_persona filter was removed — every criterion and its summary surface.
    labels = [c["label"] for c in result["criteria"]]
    assert labels == ["First", "Second"]
    bodies = [s["summary_body"] for s in result["summaries"]]
    assert "First summary" in bodies
    assert "Second summary" in bodies


async def test_get_objective_summary_unknown_slug_returns_error(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    result = await get_objective_summary(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug="not-a-real-slug",
    )
    assert result["error"] == "objective_not_found"
    assert result["objective_slug"] == "not-a-real-slug"


async def test_get_objective_summary_truncates_long_summary_bodies(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id)
    long_body = "The shell uses PATH. " * 200  # ~4000 chars
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=None,
        summary_body=long_body,
        source_material_id=material.id,
        source_anchor=None,
        support_status="supported",
        status="approved",
    )

    result = await get_objective_summary(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug=objective.slug,
    )

    body = result["summaries"][0]["summary_body"]
    assert len(body) <= 600


# ---------------------------------------------------------------------------
# get_objective_excerpt
# ---------------------------------------------------------------------------


_EXCERPT_BODY = (
    "# Shell\n\n"
    "The shell looks up commands using $PATH, a colon-separated list of directories.\n\n"
    "## Editing PATH\n\n"
    "Prepend a directory with export PATH=/new:$PATH so it takes precedence."
)


async def _span_summary(
    repo: CourseRepository,
    objective_id: int,
    material_id: int,
    body: str,
    *,
    criterion_id: int | None,
    start_quote: str,
    end_quote: str,
):
    from mira.course.span_resolver import resolve_span

    summary = await repo.create_summary(
        objective_id=objective_id,
        criterion_id=criterion_id,
        summary_body="x",
        source_material_id=material_id,
        support_status="supported",
        status="approved",
    )
    resolved = resolve_span(body, start_quote, end_quote)
    assert resolved is not None
    await repo.create_span(
        summary_id=summary.id,
        source_material_id=material_id,
        start_quote=start_quote,
        end_quote=end_quote,
        span_start=resolved.start,
        span_end=resolved.end,
        method=resolved.method,
        score=resolved.score,
    )
    return summary


async def test_get_objective_excerpt_returns_exact_slices(repo: CourseRepository) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id, body=_EXCERPT_BODY)
    c0 = await repo.create_criterion(objective.id, position=0, label="Knows lookup")
    await _span_summary(
        repo, objective.id, material.id, _EXCERPT_BODY,
        criterion_id=None,
        start_quote="The shell looks up commands",
        end_quote="colon-separated list of directories",
    )
    await _span_summary(
        repo, objective.id, material.id, _EXCERPT_BODY,
        criterion_id=c0.id,
        start_quote="Prepend a directory",
        end_quote="so it takes precedence",
    )

    result = await get_objective_excerpt(
        course_repo=repo, course_run_slug=run.slug, objective_slug=objective.slug
    )

    assert result["objective_slug"] == objective.slug
    texts = [e["text"] for e in result["excerpts"]]
    assert "The shell looks up commands using $PATH, a colon-separated list of directories" in texts
    assert "Prepend a directory with export PATH=/new:$PATH so it takes precedence" in texts
    assert all(e["source_material_slug"] == "shell-notes" for e in result["excerpts"])


async def test_get_objective_excerpt_includes_all_criteria(repo: CourseRepository) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id, body=_EXCERPT_BODY)
    crit = await repo.create_criterion(objective.id, position=0, label="Path editing")
    await _span_summary(
        repo, objective.id, material.id, _EXCERPT_BODY,
        criterion_id=crit.id,
        start_quote="Prepend a directory",
        end_quote="so it takes precedence",
    )

    result = await get_objective_excerpt(
        course_repo=repo, course_run_slug=run.slug, objective_slug=objective.slug
    )
    # The visible_to_persona filter was removed — the criterion's excerpt surfaces.
    assert [e["criterion_position"] for e in result["excerpts"]] == [0]


async def test_get_objective_excerpt_criterion_index_filters(repo: CourseRepository) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id, body=_EXCERPT_BODY)
    c0 = await repo.create_criterion(objective.id, position=0, label="Lookup")
    c1 = await repo.create_criterion(objective.id, position=1, label="Editing")
    await _span_summary(
        repo, objective.id, material.id, _EXCERPT_BODY,
        criterion_id=c0.id,
        start_quote="The shell looks up commands",
        end_quote="colon-separated list of directories",
    )
    await _span_summary(
        repo, objective.id, material.id, _EXCERPT_BODY,
        criterion_id=c1.id,
        start_quote="Prepend a directory",
        end_quote="so it takes precedence",
    )

    result = await get_objective_excerpt(
        course_repo=repo, course_run_slug=run.slug, objective_slug=objective.slug,
        criterion_index=1,
    )
    positions = {e["criterion_position"] for e in result["excerpts"]}
    assert positions == {1}


async def test_get_objective_excerpt_unknown_objective_returns_error(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    result = await get_objective_excerpt(
        course_repo=repo, course_run_slug=run.slug, objective_slug="nope"
    )
    assert result["error"] == "objective_not_found"


# ---------------------------------------------------------------------------
# get_objective_material
# ---------------------------------------------------------------------------


async def test_get_objective_material_returns_anchors_only(repo: CourseRepository) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id)
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=None,
        summary_body="Don't show me",
        source_material_id=material.id,
        source_anchor="shell",
        support_status="supported",
        status="approved",
    )

    result = await get_objective_material(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug=objective.slug,
    )

    assert len(result["pointers"]) == 1
    pointer = result["pointers"][0]
    assert pointer["source_material_slug"] == "shell-notes"
    assert pointer["source_anchor"] == "shell"
    # No summary body returned
    assert "summary_body" not in pointer


async def test_get_objective_material_with_criterion_index_filters(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id)
    c0 = await repo.create_criterion(objective.id, position=0, label="Crit 0")
    c1 = await repo.create_criterion(objective.id, position=1, label="Crit 1")
    # Overall + per-criterion summaries
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=None,
        summary_body="overall",
        source_material_id=material.id,
        source_anchor="overall",
        support_status="supported",
        status="approved",
    )
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=c0.id,
        summary_body="for c0",
        source_material_id=material.id,
        source_anchor="c0",
        support_status="supported",
        status="approved",
    )
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=c1.id,
        summary_body="for c1",
        source_material_id=material.id,
        source_anchor="c1",
        support_status="supported",
        status="approved",
    )

    result = await get_objective_material(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug=objective.slug,
        criterion_index=1,
    )

    anchors = sorted(p["source_anchor"] for p in result["pointers"])
    # criterion_index=1 -> include c1 plus the overall summary
    assert anchors == ["c1", "overall"]


async def test_get_objective_material_unknown_objective_returns_error(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    result = await get_objective_material(
        course_repo=repo,
        course_run_slug=run.slug,
        objective_slug="not-real",
    )
    assert result["error"] == "objective_not_found"


# ---------------------------------------------------------------------------
# get_material_section
# ---------------------------------------------------------------------------


async def test_get_material_section_resolves_heading_anchor(repo: CourseRepository) -> None:
    run = await _make_run(repo)
    body = (
        "# Intro\n\nSome intro text.\n\n"
        "## Shell Path Lookup\n\nThe shell uses PATH to find executables. "
        "PATH is colon-separated.\n\n"
        "## Wrap Up\n\nThat is all."
    )
    await _make_material(repo, run.id, body=body)

    result = await get_material_section(
        course_repo=repo,
        course_run_slug=run.slug,
        material_slug="shell-notes",
        anchor="shell-path-lookup",
    )

    assert "excerpt" in result
    assert "Shell Path Lookup" in result["excerpt"]
    assert "colon-separated" in result["excerpt"]


async def test_get_material_section_falls_back_to_literal_search(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    body = (
        "# Notes\n\nAt the start.\n\n"
        "The fox jumps over the lazy dog.\n\n"
        "After that line.\n"
    )
    await _make_material(repo, run.id, body=body)

    result = await get_material_section(
        course_repo=repo,
        course_run_slug=run.slug,
        material_slug="shell-notes",
        anchor="fox jumps over",
    )

    assert "fox jumps over the lazy dog" in result["excerpt"]


async def test_get_material_section_returns_anchor_not_found_on_miss(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    await _make_material(repo, run.id, body="# Notes\n\nNothing relevant here.")

    result = await get_material_section(
        course_repo=repo,
        course_run_slug=run.slug,
        material_slug="shell-notes",
        anchor="totally-missing",
    )

    assert result == {
        "error": "anchor_not_found",
        "material_slug": "shell-notes",
        "anchor": "totally-missing",
    }


async def test_get_material_section_excerpt_size_is_capped(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    # ~10k chars of body
    body = "# Header\n\n" + ("All quiet on the western front. " * 400)
    await _make_material(repo, run.id, body=body)

    result = await get_material_section(
        course_repo=repo,
        course_run_slug=run.slug,
        material_slug="shell-notes",
        anchor="header",
    )

    assert len(result["excerpt"]) <= 3000


async def test_get_material_section_unknown_material_returns_error(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    result = await get_material_section(
        course_repo=repo,
        course_run_slug=run.slug,
        material_slug="not-real",
        anchor="anything",
    )
    assert result["error"] == "material_not_found"


# ---------------------------------------------------------------------------
# get_current_course_context trim
# ---------------------------------------------------------------------------


async def test_get_current_course_context_omits_material_body(repo: CourseRepository) -> None:
    run = await _make_run(repo)
    await _make_material(repo, run.id, body="# Heavy content body that should not appear")

    result = await get_current_course_context(
        course_repo=repo,
        course_run_slug=run.slug,
        at=datetime(2026, 5, 13, tzinfo=timezone.utc),
    )

    for material in result["materials"]:
        assert "body" not in material


async def test_get_current_course_context_omits_assignment_prompt_and_solution(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    await repo.create_assignment(
        assignment_uid="asg-1",
        course_run_id=run.id,
        module_id=None,
        slug="hw1",
        title="Homework 1",
        prompt_body="The full prompt that should not appear",
        solution_body="The hidden solution",
        release_at="2026-05-09T12:00:00+00:00",
        due_at="2026-05-20T12:00:00+00:00",
        solution_visible_from="2026-05-21T12:00:00+00:00",
    )

    result = await get_current_course_context(
        course_repo=repo,
        course_run_slug=run.slug,
        at=datetime(2026, 5, 13, tzinfo=timezone.utc),
    )

    for assignment in result["assignments"]:
        assert "prompt_body" not in assignment
        assert "solution_body" not in assignment


async def test_get_current_course_context_includes_withheld_content_summary(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)

    result = await get_current_course_context(
        course_repo=repo,
        course_run_slug=run.slug,
        at=datetime(2026, 5, 13, tzinfo=timezone.utc),
    )

    assert "withheld_content_summary" in result
    assert "get_objective_summary" in result["withheld_content_summary"]
    assert "get_assignment_context" in result["withheld_content_summary"]


async def test_get_current_course_context_payload_is_compact(
    repo: CourseRepository,
) -> None:
    """A typical 1-material-1-assignment payload should be well under 2 KB."""
    run = await _make_run(repo)
    await _make_material(repo, run.id, body="x" * 50_000)
    await repo.create_assignment(
        assignment_uid="asg-1",
        course_run_id=run.id,
        module_id=None,
        slug="hw1",
        title="Homework 1",
        prompt_body="y" * 50_000,
        solution_body="z" * 50_000,
    )

    result = await get_current_course_context(
        course_repo=repo,
        course_run_slug=run.slug,
        at=datetime(2026, 5, 13, tzinfo=timezone.utc),
    )

    encoded = json.dumps(result)
    assert len(encoded) < 2000


# ---------------------------------------------------------------------------
# get_assignment_context (digest-aware)
# ---------------------------------------------------------------------------


_NOW = datetime(2026, 5, 13, tzinfo=timezone.utc)


async def _make_assignment(repo: CourseRepository, run_id: int, **kw):
    return await repo.create_assignment(
        assignment_uid=kw.pop("uid", "asg-1"),
        course_run_id=run_id,
        module_id=None,
        slug=kw.pop("slug", "hw1"),
        title="Homework 1",
        prompt_body=kw.pop("prompt_body", "Background prose. Task: implement X."),
        solution_body=kw.pop("solution_body", "Full solution prose."),
        **kw,
    )


async def test_get_assignment_context_serves_prompt_digest_when_present(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    assignment = await _make_assignment(repo, run.id)
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt",
        overview="Implement X.", assessed_objective_slugs=["obj-a"],
        sections=[
            {"heading": "Background", "treatment": "summarize", "content": "Topics named."},
            {"heading": "Task", "treatment": "verbatim", "content": "implement X."},
        ],
    )

    result = await get_assignment_context(
        course_repo=repo, course_run_slug=run.slug, assignment_slug="hw1", at=_NOW
    )

    assert "prompt_body" not in result  # raw body replaced by digest
    assert result["prompt_digest"]["overview"] == "Implement X."
    assert result["prompt_digest"]["assessed_objective_slugs"] == ["obj-a"]
    assert result["prompt_digest"]["sections"][1]["treatment"] == "verbatim"


async def test_get_assignment_context_falls_back_to_raw_prompt_without_digest(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    await _make_assignment(repo, run.id, prompt_body="Raw verbatim prompt.")

    result = await get_assignment_context(
        course_repo=repo, course_run_slug=run.slug, assignment_slug="hw1", at=_NOW
    )
    assert result["prompt_body"] == "Raw verbatim prompt."
    assert "prompt_digest" not in result


async def test_get_assignment_context_serves_solution_digest_only_when_unlocked(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    # Solution locked: visible_from in the future.
    assignment = await _make_assignment(
        repo, run.id, solution_visible_from="2099-01-01T00:00:00+00:00"
    )
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="solution",
        overview="Solution.", assessed_objective_slugs=[],
        sections=[{"heading": "Steps", "treatment": "verbatim", "content": "Step 1."}],
    )

    locked = await get_assignment_context(
        course_repo=repo, course_run_slug=run.slug, assignment_slug="hw1", at=_NOW
    )
    assert locked.get("solution_digest") is None
    assert locked["solution_body"] is None
    assert any(w["field"] == "solution_body" for w in locked["withheld_content"])

    # Now past the visibility date.
    unlocked = await get_assignment_context(
        course_repo=repo, course_run_slug=run.slug, assignment_slug="hw1",
        at=datetime(2099, 6, 1, tzinfo=timezone.utc),
    )
    assert unlocked["solution_digest"]["sections"][0]["content"] == "Step 1."


async def test_get_current_course_context_survives_an_unparseable_assignment_date(
    repo: CourseRepository,
) -> None:
    """A legacy row with a free-text date is reported as withheld, not a crash."""
    from mira.learning.mentor_tools import get_current_course_context

    run = await _make_run(repo)
    await _make_assignment(repo, run.id, release_at="9/23/2026 06:00")

    ctx = await get_current_course_context(
        course_repo=repo, course_run_slug=run.slug, at=_NOW
    )

    [item] = ctx["assignments"]
    assert item["visible"] is False
    assert item["lock_reason"] == "invalid_date"


async def test_get_assignment_context_unknown_slug_lists_released_assignments(
    repo: CourseRepository,
) -> None:
    """A guessed slug ('current') fails with the real choices, so the next call can
    recover; an unreleased assignment is never named."""
    from mira.learning.mentor_tools import get_assignment_context

    run = await _make_run(repo)
    await _make_assignment(
        repo, run.id, slug="homolog-identify", uid="a1",
        release_at="2026-05-01T00:00:00+00:00", synopsis="Find HK-domain genes",
        aliases=("Exercise 4",),
    )
    await _make_assignment(
        repo, run.id, slug="future-hw", uid="a2", release_at="2026-06-01T00:00:00+00:00"
    )

    with pytest.raises(ValueError) as exc:
        await get_assignment_context(
            course_repo=repo, course_run_slug=run.slug, assignment_slug="current", at=_NOW
        )

    message = str(exc.value)
    assert "assignment not found: current" in message
    assert "`homolog-identify`" in message
    assert "Exercise 4" in message
    assert "future-hw" not in message


async def test_mentor_reads_a_locked_solution_marked_never_to_show(
    repo: CourseRepository,
) -> None:
    """Before solution_visible_from the mentor still gets the model solution, to guide
    the student toward the intended approach, but labelled as never to be shown."""
    from mira.learning.mentor_tools import get_assignment_context

    run = await _make_run(repo)
    assignment = await _make_assignment(
        repo, run.id, release_at="2026-05-01T00:00:00+00:00",
        solution_visible_from="2099-01-01T00:00:00+00:00",
    )
    await repo.create_assignment_digest(
        assignment_id=assignment.id, target="solution",
        overview="Solution.", assessed_objective_slugs=[],
        sections=[{"heading": "Steps", "treatment": "verbatim", "content": "Step 1."}],
    )

    ctx = await get_assignment_context(
        course_repo=repo, course_run_slug=run.slug, assignment_slug="hw1", at=_NOW,
        for_mentor=True,
    )

    assert ctx["solution_body"] is None
    assert ctx["solution_digest"] is None
    assert ctx["mentor_only_solution"]["digest"]["sections"][0]["content"] == "Step 1."
    note = ctx["mentor_only_solution_note"].lower()
    assert "do not show" in note
    assert "2099" in ctx["mentor_only_solution_note"]


async def test_mentor_gets_no_solution_for_an_unreleased_assignment(
    repo: CourseRepository,
) -> None:
    from mira.learning.mentor_tools import get_assignment_context

    run = await _make_run(repo)
    await _make_assignment(
        repo, run.id, release_at="2099-01-01T00:00:00+00:00",
        solution_visible_from="2099-02-01T00:00:00+00:00",
    )

    ctx = await get_assignment_context(
        course_repo=repo, course_run_slug=run.slug, assignment_slug="hw1", at=_NOW,
        for_mentor=True,
    )

    assert "mentor_only_solution" not in ctx


async def test_mentor_tool_executor_requests_the_mentor_view(repo: CourseRepository) -> None:
    import json
    from unittest.mock import AsyncMock

    from mira.orchestration.tools.mentor import MentorStandaloneToolExecutor

    run = await _make_run(repo)
    await _make_assignment(
        repo, run.id, release_at="2026-05-01T00:00:00+00:00",
        solution_visible_from="2099-01-01T00:00:00+00:00",
    )
    executor = MentorStandaloneToolExecutor(
        conv_id="mentor-standalone-x", user_id=2, owner_uid=2, exercise_repo=None,
        profile_repo=None, conv_repo=None, user_repo=None, evidence_repo=None,
        course_repo=repo, learning_state_service=None, llm=AsyncMock(), prompts=None,
        broadcast=AsyncMock(), set_preferred_name=lambda name: None,
        default_course_run_slug=run.slug,
    )

    out = json.loads(await executor.execute("get_assignment_context", {"assignment_slug": "hw1"}))

    assert out["mentor_only_solution"] == {"body": "Full solution prose."}
