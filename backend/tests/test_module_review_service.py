"""Tests for ModuleReviewService lifecycle + deterministic & aggregated checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.course import module_review_service as mrs
from mira.course.module_review_service import (
    ModuleReviewAlreadyRunning,
    ModuleReviewService,
)
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.module_review_repository import ModuleReviewRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "manager-1"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


@pytest.fixture
def review_repo(sqlite_repo: SqliteRepository) -> ModuleReviewRepository:
    return ModuleReviewRepository(sqlite_repo._conn)


@pytest.fixture
def audit_repo(sqlite_repo: SqliteRepository) -> PipelineAuditRepository:
    return PipelineAuditRepository(sqlite_repo._conn)


@pytest.fixture
def service(course_repo, exercise_repo, review_repo, audit_repo) -> ModuleReviewService:
    return ModuleReviewService(
        review_repo=review_repo,
        course_repo=course_repo,
        exercise_repo=exercise_repo,
        audit_repo=audit_repo,
        model="claude-test",
    )


# --- Seed helpers --------------------------------------------------------


async def _run_and_module(course_repo, *, module_window=("2026-01-05", "2026-01-12")):
    run = await course_repo.create_run(
        run_uid="run-1",
        template_id=None,
        slug="run-1",
        title="Run 1",
        starts_at="2026-01-01",
        ends_at="2026-06-01",
    )
    module = await course_repo.create_module(
        module_uid="mod-1",
        course_run_id=run.id,
        slug="mod-1",
        title="Module 1",
        position=1,
        starts_at=module_window[0],
        ends_at=module_window[1],
    )
    return run, module


async def _objective(course_repo, run, module, *, slug, label=None, criteria=()):
    obj = await course_repo.create_objective(
        objective_uid=f"objective_{slug}",
        course_run_id=run.id,
        module_id=module.id,
        slug=slug,
        label=label or slug,
        status="approved",
    )
    crits = []
    for i, (clabel, verb) in enumerate(criteria):
        crits.append(await course_repo.create_criterion(obj.id, position=i, label=clabel, verb=verb))
    return obj, crits


async def _run_review(service, review_repo, run, module):
    review = await review_repo.create_review(course_run_id=run.id, module_id=module.id)
    await service._run_review(
        review_id=review.id,
        key=(run.slug, module.module_uid),
        run=run,
        module=module,
    )
    fresh = await review_repo.get_review(review.id)
    findings = await review_repo.list_findings_for_review(review.id)
    return fresh, findings


def _by_code(findings):
    out: dict[str, list] = {}
    for f in findings:
        out.setdefault(f.check_code, []).append(f)
    return out


# --- Happy path ----------------------------------------------------------


async def test_happy_path_produces_expected_findings(
    service, course_repo, exercise_repo, review_repo
):
    run, module = await _run_and_module(course_repo)

    # Lint hit: verb=literal but label reads like a writes/implements criterion.
    await _objective(
        course_repo, run, module, slug="lint-obj",
        criteria=[("Writes a for loop over a list", "literal")],
    )
    # Orphan criterion: an exercise targets only c1, leaving c2 untargeted.
    _orphan_obj, orphan_crits = await _objective(
        course_repo, run, module, slug="orphan-obj",
        criteria=[("Distinguishes a list", "distinguishes_chooses"),
                  ("Distinguishes a tuple", "distinguishes_chooses")],
    )
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Orphan ex",
        exercise_uid="exercise_orphan", slug="orphan-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["orphan-obj"]',
        objective_criteria_uids_json=(
            '{"orphan-obj": ["%s"]}' % orphan_crits[0].criterion_uid
        ),
    )
    # Verb misfit: a talk-only exercise targeting a writes/implements criterion.
    await _objective(
        course_repo, run, module, slug="writes-obj",
        criteria=[("Writes a function", "writes_implements")],
    )
    await exercise_repo.create(
        kind="ta_office_hours", title="Talk ex",
        exercise_uid="exercise_talk", slug="talk-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["writes-obj"]',
    )
    # Bad date window: material available before the module opens.
    bad_mat = await course_repo.create_material(
        material_uid="material_bad", course_run_id=run.id, module_id=module.id,
        slug="bad-mat", title="Bad material", content_type="markdown", body="x",
        available_from="2026-01-01", available_until="2026-01-12",
    )
    # Unsupported material summary → high material_support finding.
    support_obj, _ = await _objective(
        course_repo, run, module, slug="support-obj",
        criteria=[("States the rule", "states_defines")],
    )
    await course_repo.create_summary(
        objective_id=support_obj.id, criterion_id=None,
        summary_body="Materials do not cover this.",
        source_material_id=bad_mat.id, support_status="unsupported",
    )

    review, findings = await _run_review(service, review_repo, run, module)
    by_code = _by_code(findings)

    # Every check ran; the review completes (findings don't change run status).
    assert {v["status"] for v in review.check_status.values()} == {"succeeded"}
    assert review.status == "complete"
    assert review.finished_at is not None

    lint = by_code["criterion_lint"]
    assert any(f.fix_kind == "set_criterion_verb" for f in lint)
    mismatch = next(f for f in lint if f.fix_kind == "set_criterion_verb")
    assert mismatch.fix_payload["verb"] == "writes_implements"
    assert mismatch.severity == "low"

    orphans = by_code["orphan_criterion"]
    assert len(orphans) == 1
    assert orphans[0].severity == "high"
    assert orphans[0].entity_refs[-1]["uid"] == orphan_crits[1].criterion_uid

    misfits = by_code["verb_kind_fit"]
    assert len(misfits) == 1
    assert misfits[0].severity == "high"

    dates = by_code["date_window"]
    assert any(f.fix_kind == "set_entity_window" for f in dates)
    clamp = next(f for f in dates if f.fix_kind == "set_entity_window")
    assert clamp.fix_payload["proposed_available_from"] == "2026-01-05"

    support = by_code["material_support"]
    assert len(support) == 1
    assert support[0].severity == "high"
    assert "generated by indexing on" in support[0].explanation


# --- Aggregated skip / freshness ----------------------------------------


async def test_material_support_skipped_and_freshness_finding_without_summaries(
    service, course_repo, review_repo
):
    run, module = await _run_and_module(course_repo)
    await _objective(
        course_repo, run, module, slug="obj-a",
        criteria=[("States the rule", "states_defines")],
    )
    await course_repo.create_material(
        material_uid="material_notes", course_run_id=run.id, module_id=module.id,
        slug="notes", title="Notes", content_type="markdown", body="content",
    )

    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["material_support"]["status"] == "skipped"
    assert review.check_status["pipeline_freshness"]["status"] == "succeeded"
    freshness = [f for f in findings if f.check_code == "pipeline_freshness"]
    titles = {f.title for f in freshness}
    assert any("Indexing has never run" in t for t in titles)
    assert any("Objective extraction has never run" in t for t in titles)
    assert all(f.severity == "low" for f in freshness)


# --- Failure isolation ---------------------------------------------------


async def test_failing_check_marks_only_its_code_and_run_partial(
    service, course_repo, exercise_repo, review_repo, monkeypatch
):
    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="orphan-obj",
        criteria=[("Distinguishes a list", "distinguishes_chooses"),
                  ("Distinguishes a tuple", "distinguishes_chooses")],
    )
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Orphan ex",
        exercise_uid="exercise_orphan", slug="orphan-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["orphan-obj"]',
        objective_criteria_uids_json='{"orphan-obj": ["%s"]}' % crits[0].criterion_uid,
    )

    def _boom(*_a, **_k):
        raise RuntimeError("verb fit exploded")

    monkeypatch.setattr(mrs, "evaluate_verb_kind_fit", _boom)

    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["verb_kind_fit"]["status"] == "failed"
    assert "exploded" in review.check_status["verb_kind_fit"]["error"]
    assert review.check_status["orphan_criterion"]["status"] == "succeeded"
    assert review.status == "partial"
    # Other checks' findings still persisted despite the one failure.
    assert any(f.check_code == "orphan_criterion" for f in findings)


# --- In-flight guard -----------------------------------------------------


async def test_second_start_review_while_running_raises(service, course_repo):
    run, module = await _run_and_module(course_repo)
    key = (run.slug, module.module_uid)
    await service._mark_running(key)
    with pytest.raises(ModuleReviewAlreadyRunning):
        await service.start_review(course_run_slug=run.slug, module_id=module.id)


async def test_start_review_spawns_and_completes(service, course_repo, review_repo):
    import asyncio
    from mira import tasks

    run, module = await _run_and_module(course_repo)
    review = await service.start_review(course_run_slug=run.slug, module_id=module.id)
    assert review.status == "running"

    await asyncio.gather(*list(tasks._background_tasks))
    fresh = await review_repo.get_review(review.id)
    assert fresh.status == "complete"
    assert fresh.finished_at is not None


# --- Suppression ---------------------------------------------------------


async def test_suppressed_fingerprint_lands_suppressed(
    service, course_repo, exercise_repo, review_repo
):
    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="orphan-obj",
        criteria=[("Distinguishes a list", "distinguishes_chooses"),
                  ("Distinguishes a tuple", "distinguishes_chooses")],
    )
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Orphan ex",
        exercise_uid="exercise_orphan", slug="orphan-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["orphan-obj"]',
        objective_criteria_uids_json='{"orphan-obj": ["%s"]}' % crits[0].criterion_uid,
    )

    # First review: capture the orphan finding's fingerprint and accept it.
    _first, findings = await _run_review(service, review_repo, run, module)
    orphan = next(f for f in findings if f.check_code == "orphan_criterion")
    assert orphan.state == "open"
    await review_repo.create_suppression(
        module_id=module.id, fingerprint=orphan.fingerprint,
        check_code=orphan.check_code, title=orphan.title,
    )

    # Second review: the same finding is inserted already suppressed.
    _second, findings2 = await _run_review(service, review_repo, run, module)
    orphan2 = next(f for f in findings2 if f.check_code == "orphan_criterion")
    assert orphan2.state == "suppressed"


# --- Empty module --------------------------------------------------------


async def test_empty_module_all_skipped_completes(service, course_repo, review_repo):
    run = await course_repo.create_run(
        run_uid="run-e", template_id=None, slug="run-e", title="Empty run",
    )
    module = await course_repo.create_module(
        module_uid="mod-e", course_run_id=run.id, slug="mod-e", title="Empty", position=1,
    )
    review, findings = await _run_review(service, review_repo, run, module)

    assert findings == []
    assert {v["status"] for v in review.check_status.values()} == {"skipped"}
    assert set(review.check_status) == {
        "criterion_lint", "orphan_criterion", "verb_kind_fit",
        "date_window", "material_support", "pipeline_freshness",
    }
    assert review.status == "complete"
