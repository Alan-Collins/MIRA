"""Tests for ModuleReviewService lifecycle + deterministic & aggregated checks."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .conftest import seed_users
from mira.course import module_review_service as mrs
from mira.course.module_review_service import (
    EXERCISE_EVIDENCE_OUTPUT_CONFIG,
    ModuleReviewAlreadyRunning,
    ModuleReviewService,
)
from mira.course.module_review_fingerprint import compute_fingerprint
from mira.personas.prompt_loader import PromptLoader
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.module_review_repository import ModuleReviewRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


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

    # Every check ran (sandbox_setup is skipped — no runner wired on this fixture); the
    # review completes (findings don't change run status).
    assert {v["status"] for v in review.check_status.values()} == {"succeeded", "skipped"}
    assert review.check_status["sandbox_setup"]["status"] == "skipped"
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
    # The lint message already states the remedy, so no duplicate "proposed resolution".
    assert misfits[0].proposed_resolution is None

    dates = by_code["date_window"]
    assert any(f.fix_kind == "set_entity_window" for f in dates)
    clamp = next(f for f in dates if f.fix_kind == "set_entity_window")
    assert clamp.fix_payload["proposed_available_from"] == "2026-01-05"

    support = by_code["material_support"]
    assert len(support) == 1
    assert support[0].severity == "high"
    assert "generated by indexing on" in support[0].explanation


async def test_practice_excluded_objective_skips_lint_but_keeps_material_support(
    service, course_repo, exercise_repo, review_repo
):
    """A practice-excluded objective is reference-only: criterion_lint must not nag about
    its labels, but material_support still runs (indexed material support is the whole
    reason such an objective is kept in MIRA)."""
    run, module = await _run_and_module(course_repo)
    # A linty criterion (verb=literal, label reads like writes/implements) on an excluded
    # objective — would normally fire a verb_label_mismatch lint.
    excluded_obj, _ = await _objective(
        course_repo, run, module, slug="ref-obj",
        criteria=[("Writes an extended glob pattern", "literal")],
    )
    await course_repo.update_objective(excluded_obj.id, practice_excluded=True)
    mat = await course_repo.create_material(
        material_uid="material_ref", course_run_id=run.id, module_id=module.id,
        slug="ref-mat", title="Ref material", content_type="markdown", body="x",
    )
    await course_repo.create_summary(
        objective_id=excluded_obj.id, criterion_id=None,
        summary_body="Materials do not cover this.",
        source_material_id=mat.id, support_status="unsupported",
    )

    _review, findings = await _run_review(service, review_repo, run, module)
    by_code = _by_code(findings)

    excluded_uid = excluded_obj.objective_uid
    lint_uids = {
        ref["uid"] for f in by_code.get("criterion_lint", []) for ref in f.entity_refs
    }
    assert excluded_uid not in lint_uids

    support = by_code.get("material_support", [])
    assert any(
        any(ref["uid"] == excluded_uid for ref in f.entity_refs) for f in support
    ), "material_support should still evaluate a practice-excluded objective"


async def test_dangling_reference_flags_unknown_slug_and_uid(
    service, course_repo, exercise_repo, review_repo
):
    """An exercise whose targeting/completion points at a deleted objective or a
    regenerated criterion uid gets a high-severity dangling_reference finding."""
    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="real-obj", label="Real Obj",
        criteria=[("Writes a loop", "writes_implements")],
    )
    good_uid = crits[0].criterion_uid
    ghost_uid = "crit_" + "f" * 32
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Mis-wired ex",
        exercise_uid="exercise_stale", slug="stale-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["real-obj", "deleted-obj"]',
        objective_criteria_uids_json=json.dumps({"real-obj": [good_uid, ghost_uid]}),
        completion_criterion_uids_json=json.dumps([good_uid]),
    )

    _review, findings = await _run_review(service, review_repo, run, module)
    dangling = [f for f in findings if f.check_code == "dangling_reference"]
    assert len(dangling) == 1
    f = dangling[0]
    assert f.severity == "high"
    assert f.entity_refs[0]["uid"] == "exercise_stale"
    assert "deleted-obj" in f.explanation
    assert f.fix_kind is None
    # No bare uid leaks into the message.
    assert ghost_uid not in f.explanation


async def test_untargeted_exercise_is_reported_for_information(
    service, course_repo, exercise_repo, review_repo
):
    """An exercise may target no objective on purpose, so this is never more than
    low severity — but it is also what lost targeting looks like, and the
    evidence checks have nothing to say about it, so the review names it."""
    run, module = await _run_and_module(course_repo)
    await _objective(
        course_repo, run, module, slug="real-obj",
        criteria=[("Writes a loop", "writes_implements")],
    )
    await exercise_repo.create(
        kind="ai_assisted_dev", title="Probe the tool",
        exercise_uid="exercise_untargeted", slug="probe-tool",
        course_run_id=run.id, module_id=module.id,
    )
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Targeted ex",
        exercise_uid="exercise_targeted", slug="targeted-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["real-obj"]',
    )

    review, findings = await _run_review(service, review_repo, run, module)

    untargeted = [f for f in findings if f.check_code == "untargeted_exercise"]
    assert len(untargeted) == 1
    finding = untargeted[0]
    assert finding.severity == "low"
    assert finding.entity_refs[0]["uid"] == "exercise_untargeted"
    assert "only on what" in finding.explanation
    assert review.check_status["untargeted_exercise"]["status"] == "succeeded"


async def test_dangling_reference_flags_untargeted_completion_criterion(
    service, course_repo, exercise_repo, review_repo
):
    """A completion criterion the exercise does not target is flagged medium: no evidence
    is gathered for it, so completion may never trigger."""
    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="obj-x", label="Obj X",
        criteria=[("Writes a function", "writes_implements"),
                  ("Explains recursion", "explains_justifies")],
    )
    targeted_uid = crits[0].criterion_uid
    untargeted_uid = crits[1].criterion_uid  # valid, but not targeted by the exercise
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Completion mismatch",
        exercise_uid="exercise_cm", slug="cm-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["obj-x"]',
        objective_criteria_uids_json=json.dumps({"obj-x": [targeted_uid]}),
        completion_criterion_uids_json=json.dumps([targeted_uid, untargeted_uid]),
    )

    _review, findings = await _run_review(service, review_repo, run, module)
    dangling = [f for f in findings if f.check_code == "dangling_reference"]
    assert len(dangling) == 1
    f = dangling[0]
    assert f.severity == "medium"
    assert "Explains recursion" in f.explanation
    assert untargeted_uid not in f.explanation


async def test_dangling_reference_clean_exercise_no_finding(
    service, course_repo, exercise_repo, review_repo
):
    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="obj-ok", label="Obj OK",
        criteria=[("Writes a loop", "writes_implements")],
    )
    uid = crits[0].criterion_uid
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Clean ex",
        exercise_uid="exercise_ok", slug="ok-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["obj-ok"]',
        objective_criteria_uids_json=json.dumps({"obj-ok": [uid]}),
        completion_criterion_uids_json=json.dumps([uid]),
    )

    review, findings = await _run_review(service, review_repo, run, module)
    assert review.check_status["dangling_reference"]["status"] == "succeeded"
    assert [f for f in findings if f.check_code == "dangling_reference"] == []


async def test_verb_label_conflict_carries_a_set_criterion_verb_fix(
    service, course_repo, review_repo
):
    # A criterion whose label was rewritten to a different vocabulary verb than its
    # stored verb: the one-click fix must snapshot the *current* verb, not literal.
    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="obj-a",
        criteria=[("Student predicts the loop output before running it.", "states_defines")],
    )

    _review, findings = await _run_review(service, review_repo, run, module)

    lint = [f for f in findings if f.check_code == "criterion_lint"]
    conflict = next(f for f in lint if f.fix_kind == "set_criterion_verb")
    assert conflict.fix_payload["criterion_uid"] == crits[0].criterion_uid
    assert conflict.fix_payload["verb"] == "predicts_traces"
    assert conflict.fix_payload["expected_verb"] == "states_defines"


async def test_fixless_lint_has_no_duplicate_proposed_resolution(
    service, course_repo, review_repo
):
    # A compound criterion trips a lint whose message already states the fix and which
    # has no one-click fix: the finding must not repeat that text as a proposed resolution.
    run, module = await _run_and_module(course_repo)
    await _objective(
        course_repo, run, module, slug="obj-a",
        criteria=[("Reads a file and writes its length to stdout.", "writes_implements")],
    )

    _review, findings = await _run_review(service, review_repo, run, module)

    lint = [f for f in findings if f.check_code == "criterion_lint"]
    compound = [f for f in lint if f.fix_kind is None and "compound" in f.title]
    assert compound, "expected a fix-less compound lint finding"
    assert all(f.proposed_resolution is None for f in compound)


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
    # No LLM wired on this fixture, so the AI check is not part of the run at all.
    assert set(review.check_status) == {
        "criterion_lint", "orphan_criterion", "dangling_reference", "untargeted_exercise",
        "sandbox_setup", "verb_kind_fit", "date_window", "material_support",
        "pipeline_freshness",
    }
    assert review.status == "complete"


# --- AI check: exercise_evidence -----------------------------------------


class FakeLLM:
    """Canned ``complete`` responses, consumed in call order (last one repeats).

    Each response is a JSON string or a ``BaseException`` to raise for that call.
    """

    def __init__(self, responses) -> None:
        self.responses = responses if isinstance(responses, list) else [responses]
        self.calls: list[dict] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        idx = min(len(self.calls) - 1, len(self.responses) - 1)
        response = self.responses[idx]
        if isinstance(response, BaseException):
            raise response
        return response


def _ai_service(
    course_repo, exercise_repo, review_repo, audit_repo, llm, runner=None, file_store=None
) -> ModuleReviewService:
    return ModuleReviewService(
        review_repo=review_repo,
        course_repo=course_repo,
        exercise_repo=exercise_repo,
        audit_repo=audit_repo,
        llm=llm,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
        runner=runner,
        file_store=file_store,
    )


class FakeRunner:
    """A CodeRunner stub: returns a canned RunResult and records the scripts it ran."""

    def __init__(self, result) -> None:
        from mira.execution.types import RunResult

        self._result = result if not isinstance(result, str) else RunResult(result, "", 0)
        self.calls: list[dict] = []

    async def run(self, script, language, args="", **kwargs):
        self.calls.append({"script": script, "language": language, "kwargs": kwargs})
        return self._result


def _evidence_response(
    *, verdict="adequate", per_criterion=(), suggested_changes=(),
    add=(), remove=(), explanation="",
) -> str:
    return json.dumps(
        {
            "verdict": verdict,
            "explanation": explanation,
            "per_criterion": [
                {"criterion_uid": uid, "outlook": outlook, "note": note}
                for uid, outlook, note in per_criterion
            ],
            "suggested_changes": list(suggested_changes),
            "add_criterion_uids": list(add),
            "remove_criterion_uids": list(remove),
        }
    )


async def _ai_exercise(course_repo, exercise_repo, run, module, *, subset=None):
    """One writes-objective + a pair_coding exercise targeting it. Returns (crits, ex)."""
    _obj, crits = await _objective(
        course_repo, run, module, slug="cls-obj", label="Python classes",
        criteria=[("Writes a class definition", "writes_implements"),
                  ("Explains why a method needs self", "explains_justifies")],
    )
    criteria_json = "{}" if subset is None else json.dumps({"cls-obj": subset})
    ex = await exercise_repo.create(
        kind="pair_coding", mode="driver", title="If/else script",
        exercise_uid="exercise_cls", slug="cls-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["cls-obj"]',
        objective_criteria_uids_json=criteria_json,
    )
    return crits, ex


async def test_exercise_evidence_emits_finding_with_fix_and_audit(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)

    llm = FakeLLM(
        _evidence_response(
            verdict="weak",
            explanation="The task only writes an if/else script, never a class.",
            per_criterion=[
                (crits[0].criterion_uid, "unlikely", "No class is authored."),
                (crits[1].criterion_uid, "clear", ""),
            ],
            suggested_changes=["Ask the student to author a class with a method."],
            remove=[crits[0].criterion_uid],
        )
    )
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["exercise_evidence"]["status"] == "succeeded"
    assert review.status == "complete"

    # One small, uncached, structured-output call with the runaway max_tokens guard.
    assert len(llm.calls) == 1
    kwargs = llm.calls[0]["kwargs"]
    assert kwargs.get("cache", False) is False
    assert kwargs["max_tokens"] == 16384
    assert kwargs["output_config"] is EXERCISE_EVIDENCE_OUTPUT_CONFIG
    assert kwargs["user_id"] is None
    # Both injected fragments and the resolved criteria reached the prompt.
    system = llm.calls[0]["system"]
    assert "writes / implements" in system  # from verb_evidence_standards
    assert "Verb × kind fit" in system  # from exercise_kind_evidence
    assert crits[0].criterion_uid in system

    evidence = [f for f in findings if f.check_code == "exercise_evidence"]
    assert len(evidence) == 1
    finding = evidence[0]
    assert finding.source == "ai"
    assert finding.severity == "medium"
    # Exercise ref + the affected (unlikely) criterion ref.
    assert finding.entity_refs[0]["uid"] == "exercise_cls"
    assert any(r["uid"] == crits[0].criterion_uid for r in finding.entity_refs)
    assert finding.proposed_resolution == "- Ask the student to author a class with a method."
    assert finding.fix_kind == "update_exercise_targeting"
    assert finding.fix_payload["remove_criterion_uids"] == [crits[0].criterion_uid]
    assert finding.fix_payload["expected_criteria_uids_json"] == "{}"
    assert finding.fix_payload["exercise_uid"] == "exercise_cls"

    logs = await audit_repo.list_logs(pipeline_name="module_review")
    assert len(logs) == 1
    assert logs[0].status == "succeeded"
    assert logs[0].entity_id == f"{run.slug}/{module.slug}/exercise:exercise_cls"
    assert logs[0].label == "exercise_evidence"


def test_substitute_criterion_labels_rewrites_known_uids_only() -> None:
    uid = "crit_" + "a" * 32
    other = "crit_" + "b" * 32
    labels = {uid: "Student writes an rm command"}
    text = f"The {uid} criterion is fine but `{uid}` and {other} differ."
    out = mrs._substitute_criterion_labels(text, labels)
    assert uid not in out
    assert "“Student writes an rm command”" in out
    # Backtick-wrapped uid is replaced whole (no leftover backticks around it).
    assert "`crit_" not in out
    # Unknown uid is left untouched (recover, don't discard).
    assert other in out
    assert mrs._substitute_criterion_labels(None, labels) is None


async def test_exercise_evidence_rewrites_leaked_uid_to_label(
    course_repo, exercise_repo, review_repo, audit_repo
):
    """A raw crit_<hash> the model leaks into explanation/resolution is rewritten to the
    quoted criterion label before the finding is persisted (managers never see hashes)."""
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    leaked = crits[0].criterion_uid

    llm = FakeLLM(
        _evidence_response(
            verdict="weak",
            explanation=f"The criterion {leaked} is never demonstrated.",
            per_criterion=[
                (leaked, "unlikely", ""),
                (crits[1].criterion_uid, "clear", ""),
            ],
            suggested_changes=[f"Add a step that elicits {leaked}."],
        )
    )
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    _review, findings = await _run_review(service, review_repo, run, module)

    finding = next(f for f in findings if f.check_code == "exercise_evidence")
    assert leaked not in finding.explanation
    assert leaked not in (finding.proposed_resolution or "")
    assert "“Writes a class definition”" in finding.explanation
    assert "“Writes a class definition”" in finding.proposed_resolution


async def test_sandbox_setup_flags_failing_before_script(
    course_repo, exercise_repo, review_repo, audit_repo
):
    """An exercise whose before-script exits nonzero (marker in stderr) gets a high
    sandbox_setup finding; the check succeeds (it ran)."""
    from mira.execution.types import RunResult, SETUP_FAILED_MARKER

    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="cls-obj", label="Classes",
        criteria=[("Writes a class", "writes_implements")],
    )
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Broken setup",
        exercise_uid="exercise_bs", slug="bs-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["cls-obj"]',
        objective_criteria_uids_json=json.dumps({"cls-obj": [crits[0].criterion_uid]}),
        before_script="cp /nope/missing .",
    )
    runner = FakeRunner(RunResult("", f"cp: cannot stat\n{SETUP_FAILED_MARKER}", 1))
    service = _ai_service(
        course_repo, exercise_repo, review_repo, audit_repo, llm=None, runner=runner
    )
    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["sandbox_setup"]["status"] == "succeeded"
    setup = [f for f in findings if f.check_code == "sandbox_setup"]
    assert len(setup) == 1
    assert setup[0].severity == "high"
    assert setup[0].entity_refs[0]["uid"] == "exercise_bs"
    assert "cannot stat" in setup[0].explanation
    assert SETUP_FAILED_MARKER not in setup[0].explanation


async def test_sandbox_snapshot_feeds_ai_input_file_tree(
    course_repo, exercise_repo, review_repo, audit_repo
):
    """A successful snapshot's file tree reaches the AI reviewer's prompt."""
    from mira.execution.types import RunResult

    run, module = await _run_and_module(course_repo)
    _obj, crits = await _objective(
        course_repo, run, module, slug="cls-obj", label="Classes",
        criteria=[("Writes a class", "writes_implements")],
    )
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="With data",
        exercise_uid="exercise_wd", slug="wd-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["cls-obj"]',
        objective_criteria_uids_json=json.dumps({"cls-obj": [crits[0].criterion_uid]}),
        before_script="mkdir -p data/seqs",
    )
    runner = FakeRunner(RunResult("./data/\n./data/seqs/\n./data/seqs/a.fasta\n", "", 0))
    llm = FakeLLM(_evidence_response(verdict="adequate"))
    service = _ai_service(
        course_repo, exercise_repo, review_repo, audit_repo, llm=llm, runner=runner
    )
    review, _findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["sandbox_setup"]["status"] == "succeeded"
    # The snapshot ran once; its tree is embedded in the AI prompt input.
    assert len(runner.calls) == 1
    assert len(llm.calls) == 1
    system = llm.calls[0]["system"]
    assert "data/seqs/a.fasta" in system


async def test_sandbox_setup_skipped_without_before_script_or_data(
    course_repo, exercise_repo, review_repo, audit_repo
):
    """An exercise with no before-script and no data files seeds nothing, so the sandbox
    check is skipped and the runner is never invoked."""
    from mira.execution.types import RunResult

    run, module = await _run_and_module(course_repo)
    _crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    runner = FakeRunner(RunResult("", "", 0))
    service = _ai_service(
        course_repo, exercise_repo, review_repo, audit_repo, llm=None, runner=runner
    )
    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["sandbox_setup"]["status"] == "skipped"
    assert runner.calls == []
    assert [f for f in findings if f.check_code == "sandbox_setup"] == []


async def test_exercise_evidence_all_clear_produces_no_finding(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    llm = FakeLLM(
        _evidence_response(
            verdict="strong",
            per_criterion=[
                (crits[0].criterion_uid, "clear", ""),
                (crits[1].criterion_uid, "clear", ""),
            ],
        )
    )
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["exercise_evidence"]["status"] == "succeeded"
    assert [f for f in findings if f.check_code == "exercise_evidence"] == []
    logs = await audit_repo.list_logs(pipeline_name="module_review")
    assert logs[0].status == "succeeded"


async def test_exercise_evidence_ignores_test_draft_clones(
    course_repo, exercise_repo, review_repo, audit_repo
):
    """A manager test-run clone must not be reviewed as a second exercise."""
    run, module = await _run_and_module(course_repo)
    crits, ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="If/else script",
        exercise_uid="exercise_cls_draft", slug="cls-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["cls-obj"]',
        is_test_draft=True, test_draft_source_id=ex.id,
    )
    llm = FakeLLM(
        _evidence_response(
            verdict="strong",
            per_criterion=[
                (crits[0].criterion_uid, "clear", ""),
                (crits[1].criterion_uid, "clear", ""),
            ],
        )
    )
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    review, _findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["exercise_evidence"]["status"] == "succeeded"
    # One call for the source exercise only — the clone is not a separate exercise.
    assert len(llm.calls) == 1


async def test_exercise_evidence_drops_unknown_criterion_uids(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    # The only 'unlikely' is a hallucinated uid; the add is also bogus. Both are dropped,
    # so no genuine problem remains and no finding fires.
    llm = FakeLLM(
        _evidence_response(
            verdict="adequate",
            per_criterion=[
                (crits[0].criterion_uid, "clear", ""),
                ("criterion_hallucinated", "unlikely", "made up"),
            ],
            add=["criterion_also_bogus"],
        )
    )
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["exercise_evidence"]["status"] == "succeeded"
    assert [f for f in findings if f.check_code == "exercise_evidence"] == []


async def test_exercise_evidence_no_subset_sends_all_criteria(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)  # subset=None
    llm = FakeLLM(_evidence_response(verdict="adequate"))
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    await _run_review(service, review_repo, run, module)

    system = llm.calls[0]["system"]
    # An empty subset means all of the objective's criteria are in scope.
    assert crits[0].criterion_uid in system
    assert crits[1].criterion_uid in system


async def test_exercise_evidence_subset_sends_only_selected_criteria(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(
        course_repo, exercise_repo, run, module, subset=None
    )
    # A second exercise with an explicit subset targeting only the first criterion.
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Subset ex",
        exercise_uid="exercise_subset", slug="subset-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["cls-obj"]',
        objective_criteria_uids_json=json.dumps({"cls-obj": [crits[0].criterion_uid]}),
    )
    llm = FakeLLM(_evidence_response(verdict="adequate"))
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    await _run_review(service, review_repo, run, module)

    # Two exercises → two calls; find the subset exercise's prompt (by its title).
    subset_call = next(c for c in llm.calls if "Subset ex" in c["system"])
    assert crits[0].criterion_uid in subset_call["system"]
    assert crits[1].criterion_uid not in subset_call["system"]


async def test_one_failing_ai_call_leaves_other_findings_and_marks_partial(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    # Second exercise on the same objective, so the review loops over two calls.
    await exercise_repo.create(
        kind="pair_coding", mode="driver", title="Second ex",
        exercise_uid="exercise_two", slug="second-ex",
        course_run_id=run.id, module_id=module.id,
        objective_ids_json='["cls-obj"]',
    )
    good = _evidence_response(
        verdict="weak",
        per_criterion=[(crits[0].criterion_uid, "unlikely", "no class")],
        suggested_changes=["Have the student write the class."],
    )
    # First call returns invalid output (verdict outside the enum) → ValidationError.
    bad = json.dumps({"verdict": "bogus", "explanation": "", "per_criterion": [],
                      "suggested_changes": [], "add_criterion_uids": [],
                      "remove_criterion_uids": []})
    llm = FakeLLM([bad, good])
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    review, findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["exercise_evidence"]["status"] == "failed"
    assert review.status == "partial"
    # The second exercise's finding still landed.
    evidence = [f for f in findings if f.check_code == "exercise_evidence"]
    assert len(evidence) == 1
    # Both calls wrote an audit row; the first is failed with a validation error.
    logs = await audit_repo.list_logs(pipeline_name="module_review")
    assert {log.status for log in logs} == {"failed", "succeeded"}
    failed = next(log for log in logs if log.status == "failed")
    assert failed.validation_error


async def test_exercise_evidence_suppressed_fingerprint_lands_suppressed(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    crits, _ex = await _ai_exercise(course_repo, exercise_repo, run, module)
    response = _evidence_response(
        verdict="weak",
        per_criterion=[(crits[0].criterion_uid, "unlikely", "no class")],
    )
    # Pre-accept the finding: fingerprint keys on the exercise uid alone (design §4).
    fingerprint = compute_fingerprint("exercise_evidence", ["exercise_cls"], "")
    await review_repo.create_suppression(
        module_id=module.id, fingerprint=fingerprint,
        check_code="exercise_evidence", title="accepted",
    )
    llm = FakeLLM(response)
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    _review, findings = await _run_review(service, review_repo, run, module)

    evidence = next(f for f in findings if f.check_code == "exercise_evidence")
    assert evidence.state == "suppressed"


async def test_exercise_evidence_skipped_when_no_exercises(
    course_repo, exercise_repo, review_repo, audit_repo
):
    run, module = await _run_and_module(course_repo)
    await _objective(
        course_repo, run, module, slug="obj-a",
        criteria=[("States the rule", "states_defines")],
    )
    llm = FakeLLM(_evidence_response())
    service = _ai_service(course_repo, exercise_repo, review_repo, audit_repo, llm)
    review, _findings = await _run_review(service, review_repo, run, module)

    assert review.check_status["exercise_evidence"]["status"] == "skipped"
    assert llm.calls == []
