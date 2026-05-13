"""Tests for mentor course-lookup tools: get_objective_summary, get_objective_material,
get_material_section, plus the trim of get_current_course_context."""

from __future__ import annotations

import json
import pytest
from datetime import datetime, timezone
from pathlib import Path

from mira.learning.mentor_tools import (
    get_current_course_context,
    get_material_section,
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


async def test_get_objective_summary_filters_hidden_criteria(
    repo: CourseRepository,
) -> None:
    run = await _make_run(repo)
    objective = await _make_objective(repo, run.id)
    material = await _make_material(repo, run.id)
    c_visible = await repo.create_criterion(objective.id, position=0, label="Visible")
    c_hidden = await repo.create_criterion(
        objective.id, position=1, label="Hidden", visible_to_persona=False
    )
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=c_visible.id,
        summary_body="Visible summary",
        source_material_id=material.id,
        source_anchor=None,
        support_status="supported",
        status="approved",
    )
    await repo.create_summary(
        objective_id=objective.id,
        criterion_id=c_hidden.id,
        summary_body="Hidden summary should NOT appear",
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

    labels = [c["label"] for c in result["criteria"]]
    assert "Visible" in labels
    assert "Hidden" not in labels
    bodies = [s["summary_body"] for s in result["summaries"]]
    assert "Visible summary" in bodies
    assert "Hidden summary should NOT appear" not in bodies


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
