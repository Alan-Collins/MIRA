from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.storage.course_repository import CourseRepository
from mira.storage.module_review_repository import ModuleReviewRepository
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
def repo(sqlite_repo: SqliteRepository) -> ModuleReviewRepository:
    return ModuleReviewRepository(sqlite_repo._conn)


async def _module(course_repo: CourseRepository, *, suffix: str = ""):
    run = await course_repo.create_run(
        run_uid=f"run{suffix}", template_id=None, slug=f"run{suffix}", title="Run"
    )
    module = await course_repo.create_module(
        module_uid=f"mod{suffix}", course_run_id=run.id, slug=f"mod{suffix}", title="Module"
    )
    return run, module


# --- Reviews -------------------------------------------------------------


async def test_create_and_get_review(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(
        course_run_id=run.id, module_id=module.id, model="claude-x", triggered_by_user_id=1
    )
    assert review.review_uid.startswith("rev_")
    assert review.status == "running"
    assert review.check_status == {}
    assert review.model == "claude-x"
    assert review.started_at
    assert review.finished_at is None

    fetched = await repo.get_review(review.id)
    assert fetched == review
    by_uid = await repo.get_review_by_uid(review.review_uid)
    assert by_uid == review


async def test_list_reviews_for_module_most_recent_first(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    first = await repo.create_review(course_run_id=run.id, module_id=module.id)
    second = await repo.create_review(course_run_id=run.id, module_id=module.id)
    third = await repo.create_review(course_run_id=run.id, module_id=module.id)

    reviews = await repo.list_reviews_for_module(module.id)
    assert [r.id for r in reviews] == [third.id, second.id, first.id]


async def test_update_review_status(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)

    updated = await repo.update_review_status(
        review.id, "complete", finished_at="2026-07-05T00:00:00+00:00"
    )
    assert updated.status == "complete"
    assert updated.finished_at == "2026-07-05T00:00:00+00:00"

    failed = await repo.update_review_status(review.id, "failed", error="boom")
    assert failed.status == "failed"
    assert failed.error == "boom"


async def test_record_check_merges_multiple_codes(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)

    await repo.record_check(review.id, "criterion_lint", "succeeded")
    await repo.record_check(review.id, "exercise_evidence", "failed", error="api down")
    merged = await repo.get_review(review.id)
    assert merged.check_status == {
        "criterion_lint": {"status": "succeeded"},
        "exercise_evidence": {"status": "failed", "error": "api down"},
    }

    # re-recording the same code overwrites just that key
    await repo.record_check(review.id, "criterion_lint", "skipped")
    again = await repo.get_review(review.id)
    assert again.check_status["criterion_lint"] == {"status": "skipped"}
    assert again.check_status["exercise_evidence"] == {"status": "failed", "error": "api down"}


async def test_fail_orphaned_running_flips_only_running(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    running = await repo.create_review(course_run_id=run.id, module_id=module.id)
    done = await repo.create_review(course_run_id=run.id, module_id=module.id)
    await repo.update_review_status(done.id, "complete")

    count = await repo.fail_orphaned_running()
    assert count == 1

    flipped = await repo.get_review(running.id)
    assert flipped.status == "failed"
    assert flipped.error == "interrupted by server restart"
    assert (await repo.get_review(done.id)).status == "complete"


# --- Findings ------------------------------------------------------------


async def _finding(repo, review_id, **overrides):
    kwargs = dict(
        review_id=review_id,
        check_code="orphan_criterion",
        source="deterministic",
        severity="high",
        title="Untargeted criterion",
        explanation="why it matters",
        entity_refs=[{"type": "criterion", "uid": "criterion_1", "label": "Do X"}],
        fingerprint="fp1",
    )
    kwargs.update(overrides)
    return await repo.create_finding(**kwargs)


async def test_create_and_list_findings(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)
    f = await _finding(repo, review.id)
    assert f.finding_uid.startswith("find_")
    assert f.state == "open"
    assert f.entity_refs == [{"type": "criterion", "uid": "criterion_1", "label": "Do X"}]
    assert f.fix_payload is None
    assert f.applied_result is None

    assert await repo.get_finding(f.id) == f
    listed = await repo.list_findings_for_review(review.id)
    assert listed == [f]


async def test_create_finding_with_json_payloads(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)
    f = await _finding(
        repo,
        review.id,
        fix_kind="set_criterion_verb",
        fix_payload={"criterion_uid": "criterion_1", "verb": "apply"},
    )
    assert f.fix_kind == "set_criterion_verb"
    assert f.fix_payload == {"criterion_uid": "criterion_1", "verb": "apply"}


async def test_update_finding_state(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)
    f = await _finding(repo, review.id)

    resolved = await repo.update_finding_state(f.id, "resolved")
    assert resolved.state == "resolved"
    assert resolved.applied_result is None

    applied = await repo.update_finding_state(
        f.id, "applied", applied_result={"changed": True}
    )
    assert applied.state == "applied"
    assert applied.applied_result == {"changed": True}


async def test_count_findings_by_severity_and_state(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)
    await _finding(repo, review.id, severity="high", fingerprint="a")
    await _finding(repo, review.id, severity="high", fingerprint="b")
    med = await _finding(repo, review.id, severity="medium", fingerprint="c")
    await _finding(repo, review.id, severity="low", fingerprint="d")
    await repo.update_finding_state(med.id, "resolved")

    counts = await repo.count_findings_for_review(review.id)
    assert counts["severity"] == {"high": 2, "medium": 1, "low": 1}
    assert counts["state"]["open"] == 3
    assert counts["state"]["resolved"] == 1


# --- Suppressions --------------------------------------------------------


async def test_create_suppression_is_idempotent(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    first = await repo.create_suppression(
        module_id=module.id, fingerprint="fp1", check_code="orphan_criterion",
        title="Untargeted", created_by_user_id=1,
    )
    second = await repo.create_suppression(
        module_id=module.id, fingerprint="fp1", check_code="orphan_criterion",
        title="Different title", created_by_user_id=1,
    )
    assert first.id == second.id  # second insert was a no-op
    assert second.title == "Untargeted"

    listed = await repo.list_suppressions_for_module(module.id)
    assert len(listed) == 1
    assert await repo.list_suppression_fingerprints(module.id) == {"fp1"}


async def test_delete_suppression_variants(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    a = await repo.create_suppression(
        module_id=module.id, fingerprint="fpA", check_code="c", title="A"
    )
    await repo.create_suppression(
        module_id=module.id, fingerprint="fpB", check_code="c", title="B"
    )

    await repo.delete_suppression(a.id)
    assert await repo.list_suppression_fingerprints(module.id) == {"fpB"}

    await repo.delete_suppression_by_fingerprint(module.id, "fpB")
    assert await repo.list_suppression_fingerprints(module.id) == set()


# --- Deletion semantics --------------------------------------------------


async def test_delete_review_cascades_findings_leaves_suppressions(course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)
    f = await _finding(repo, review.id)
    await repo.create_suppression(
        module_id=module.id, fingerprint="fp1", check_code="c", title="T"
    )

    await repo.delete_review(review.id)

    assert await repo.get_review(review.id) is None
    assert await repo.get_finding(f.id) is None
    assert await repo.list_suppression_fingerprints(module.id) == {"fp1"}


async def test_delete_module_removes_reviews_findings_suppressions(
    sqlite_repo, course_repo, repo
) -> None:
    run, module_a = await _module(course_repo, suffix="-a")
    module_b = await course_repo.create_module(
        module_uid="mod-b", course_run_id=run.id, slug="mod-b", title="B"
    )
    review_a = await repo.create_review(course_run_id=run.id, module_id=module_a.id)
    finding_a = await _finding(repo, review_a.id)
    await repo.create_suppression(
        module_id=module_a.id, fingerprint="fpA", check_code="c", title="A"
    )
    review_b = await repo.create_review(course_run_id=run.id, module_id=module_b.id)
    finding_b = await _finding(repo, review_b.id)
    await repo.create_suppression(
        module_id=module_b.id, fingerprint="fpB", check_code="c", title="B"
    )

    await course_repo.delete_module(module_a.id)

    assert await repo.get_review(review_a.id) is None
    assert await repo.get_finding(finding_a.id) is None
    assert await repo.list_suppression_fingerprints(module_a.id) == set()
    # module B untouched
    assert await repo.get_review(review_b.id) is not None
    assert await repo.get_finding(finding_b.id) is not None
    assert await repo.list_suppression_fingerprints(module_b.id) == {"fpB"}


async def test_delete_run_removes_module_reviews(sqlite_repo, course_repo, repo) -> None:
    run, module = await _module(course_repo)
    review = await repo.create_review(course_run_id=run.id, module_id=module.id)
    finding = await _finding(repo, review.id)
    await repo.create_suppression(
        module_id=module.id, fingerprint="fp1", check_code="c", title="T"
    )

    await course_repo.delete_run(run.id)

    assert await repo.get_review(review.id) is None
    assert await repo.get_finding(finding.id) is None
    assert await repo.list_suppression_fingerprints(module.id) == set()
