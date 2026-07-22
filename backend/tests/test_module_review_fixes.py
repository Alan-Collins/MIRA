"""Unit tests for the module-review fix handlers (design §7).

Each handler re-resolves its entities by uid and must refuse (``FixPreconditionError``)
when the module drifted from the precondition snapshot, mutating nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.course.module_review_fixes import (
    FIX_HANDLERS,
    FixContext,
    FixPreconditionError,
)
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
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
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


async def _run_and_module(course_repo: CourseRepository):
    run = await course_repo.create_run(
        run_uid="run1", template_id=None, slug="run1", title="Run"
    )
    module = await course_repo.create_module(
        module_uid="mod1", course_run_id=run.id, slug="mod1", title="Module",
        starts_at="2026-01-01T00:00:00+00:00", ends_at="2026-01-31T00:00:00+00:00",
    )
    return run, module


def _ctx(course_repo, exercise_repo, run, module) -> FixContext:
    return FixContext(
        course_repo=course_repo, exercise_repo=exercise_repo,
        run=run, module=module, user_id=1,
    )


# --- set_criterion_verb ---------------------------------------------------


async def _objective_with_criterion(course_repo, run, *, slug, label, verb="literal"):
    obj = await course_repo.create_objective(
        objective_uid=f"objective_{slug}", course_run_id=run.id, module_id=None,
        slug=slug, label=label,
    )
    crit = await course_repo.create_criterion(
        obj.id, position=0, label=label, verb=verb
    )
    return obj, crit


async def test_set_criterion_verb_applies_when_precondition_holds(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    _obj, crit = await _objective_with_criterion(
        course_repo, run, slug="o1", label="Explain recursion", verb="literal"
    )
    handler = FIX_HANDLERS["set_criterion_verb"]
    payload = {
        "criterion_uid": crit.criterion_uid, "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "Explain recursion",
    }
    result = await handler(_ctx(course_repo, exercise_repo, run, module), payload)

    assert result == {"criterion_uid": crit.criterion_uid, "verb": "explains_justifies"}
    reloaded = await course_repo.get_criterion_by_uid(crit.criterion_uid)
    assert reloaded.verb == "explains_justifies"


async def test_set_criterion_verb_refuses_when_verb_already_changed(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    _obj, crit = await _objective_with_criterion(
        course_repo, run, slug="o1", label="Explain recursion", verb="explains_justifies"
    )
    handler = FIX_HANDLERS["set_criterion_verb"]
    payload = {
        "criterion_uid": crit.criterion_uid, "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "Explain recursion",
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)
    # No mutation: verb stays as it was.
    assert (await course_repo.get_criterion_by_uid(crit.criterion_uid)).verb == "explains_justifies"


async def test_set_criterion_verb_applies_when_snapshot_verb_is_a_vocabulary_class(
    course_repo, exercise_repo
) -> None:
    # The verb_label_conflict lint flags real-class-vs-real-class disagreement, so the
    # fix must apply against a snapshot verb that is not the literal fallback.
    run, module = await _run_and_module(course_repo)
    _obj, crit = await _objective_with_criterion(
        course_repo, run, slug="o1", label="Predicts the loop output",
        verb="states_defines",
    )
    handler = FIX_HANDLERS["set_criterion_verb"]
    payload = {
        "criterion_uid": crit.criterion_uid, "verb": "predicts_traces",
        "expected_verb": "states_defines", "expected_label": "Predicts the loop output",
    }
    result = await handler(_ctx(course_repo, exercise_repo, run, module), payload)

    assert result == {"criterion_uid": crit.criterion_uid, "verb": "predicts_traces"}
    reloaded = await course_repo.get_criterion_by_uid(crit.criterion_uid)
    assert reloaded.verb == "predicts_traces"


async def test_set_criterion_verb_refuses_when_already_at_the_target_verb(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    _obj, crit = await _objective_with_criterion(
        course_repo, run, slug="o1", label="Predicts the loop output",
        verb="predicts_traces",
    )
    handler = FIX_HANDLERS["set_criterion_verb"]
    payload = {
        "criterion_uid": crit.criterion_uid, "verb": "predicts_traces",
        "expected_verb": "states_defines", "expected_label": "Predicts the loop output",
    }
    with pytest.raises(FixPreconditionError, match="already"):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)


async def test_set_criterion_verb_refuses_when_label_edited(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    _obj, crit = await _objective_with_criterion(
        course_repo, run, slug="o1", label="Explain recursion", verb="literal"
    )
    handler = FIX_HANDLERS["set_criterion_verb"]
    payload = {
        "criterion_uid": crit.criterion_uid, "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "A different label",
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)
    assert (await course_repo.get_criterion_by_uid(crit.criterion_uid)).verb == "literal"


async def test_set_criterion_verb_refuses_when_criterion_deleted(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    handler = FIX_HANDLERS["set_criterion_verb"]
    payload = {
        "criterion_uid": "crit_gone", "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "Explain recursion",
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)


# --- update_exercise_targeting -------------------------------------------


async def test_update_exercise_targeting_add_and_remove_in_one_payload(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    obj = await course_repo.create_objective(
        objective_uid="objective_o1", course_run_id=run.id, module_id=None,
        slug="o1", label="Objective",
    )
    c0 = await course_repo.create_criterion(obj.id, position=0, label="C0")
    c1 = await course_repo.create_criterion(obj.id, position=1, label="C1")
    await course_repo.create_criterion(obj.id, position=2, label="C2")
    # Targets only c0 explicitly; c1/c2 are addable.
    await exercise_repo.create(
        kind="pair_coding", title="Ex", exercise_uid="ex1", slug="ex1",
        course_run_id=run.id,
        objective_ids_json=json.dumps(["o1"]),
        objective_criteria_uids_json=json.dumps({"o1": [c0.criterion_uid]}),
    )
    handler = FIX_HANDLERS["update_exercise_targeting"]
    payload = {
        "exercise_uid": "ex1",
        "add_criterion_uids": [c1.criterion_uid],
        "remove_criterion_uids": [c0.criterion_uid],
        "expected_criteria_uids_json": json.dumps({"o1": [c0.criterion_uid]}),
    }
    result = await handler(_ctx(course_repo, exercise_repo, run, module), payload)

    reloaded = await exercise_repo.get_by_uid("ex1")
    assert json.loads(reloaded.objective_criteria_uids_json) == {"o1": [c1.criterion_uid]}
    assert json.loads(result["objective_criteria_uids_json"]) == {"o1": [c1.criterion_uid]}


async def test_update_exercise_targeting_remove_from_implicit_all_materializes(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    obj = await course_repo.create_objective(
        objective_uid="objective_o1", course_run_id=run.id, module_id=None,
        slug="o1", label="Objective",
    )
    c0 = await course_repo.create_criterion(obj.id, position=0, label="C0")
    c1 = await course_repo.create_criterion(obj.id, position=1, label="C1")
    # Empty subset == all criteria targeted implicitly.
    await exercise_repo.create(
        kind="pair_coding", title="Ex", exercise_uid="ex1", slug="ex1",
        course_run_id=run.id,
        objective_ids_json=json.dumps(["o1"]),
        objective_criteria_uids_json=json.dumps({}),
    )
    handler = FIX_HANDLERS["update_exercise_targeting"]
    payload = {
        "exercise_uid": "ex1",
        "add_criterion_uids": [],
        "remove_criterion_uids": [c1.criterion_uid],
        "expected_criteria_uids_json": json.dumps({}),
    }
    await handler(_ctx(course_repo, exercise_repo, run, module), payload)

    reloaded = await exercise_repo.get_by_uid("ex1")
    # Implicit-all materialized to explicit list minus the removed uid.
    assert json.loads(reloaded.objective_criteria_uids_json) == {"o1": [c0.criterion_uid]}


async def test_update_exercise_targeting_refuses_when_targeting_changed(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    obj = await course_repo.create_objective(
        objective_uid="objective_o1", course_run_id=run.id, module_id=None,
        slug="o1", label="Objective",
    )
    c0 = await course_repo.create_criterion(obj.id, position=0, label="C0")
    c1 = await course_repo.create_criterion(obj.id, position=1, label="C1")
    await exercise_repo.create(
        kind="pair_coding", title="Ex", exercise_uid="ex1", slug="ex1",
        course_run_id=run.id,
        objective_ids_json=json.dumps(["o1"]),
        objective_criteria_uids_json=json.dumps({"o1": [c1.criterion_uid]}),
    )
    handler = FIX_HANDLERS["update_exercise_targeting"]
    payload = {
        "exercise_uid": "ex1",
        "add_criterion_uids": [c1.criterion_uid],
        "remove_criterion_uids": [c0.criterion_uid],
        # Snapshot expected only c0 — but the exercise now targets c1.
        "expected_criteria_uids_json": json.dumps({"o1": [c0.criterion_uid]}),
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)
    reloaded = await exercise_repo.get_by_uid("ex1")
    assert json.loads(reloaded.objective_criteria_uids_json) == {"o1": [c1.criterion_uid]}


async def test_update_exercise_targeting_refuses_when_exercise_deleted(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    handler = FIX_HANDLERS["update_exercise_targeting"]
    payload = {
        "exercise_uid": "ex_gone", "add_criterion_uids": [], "remove_criterion_uids": [],
        "expected_criteria_uids_json": json.dumps({}),
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)


# --- set_entity_window ----------------------------------------------------


async def test_set_entity_window_applies_to_material(course_repo, exercise_repo) -> None:
    run, module = await _run_and_module(course_repo)
    await course_repo.create_material(
        material_uid="mat1", course_run_id=run.id, module_id=module.id, slug="m1",
        title="M1", content_type="markdown", body="x",
        available_from="2025-12-01T00:00:00+00:00",
        available_until="2026-02-15T00:00:00+00:00",
    )
    handler = FIX_HANDLERS["set_entity_window"]
    payload = {
        "entity_type": "material", "entity_uid": "mat1",
        "expected_available_from": "2025-12-01T00:00:00+00:00",
        "expected_available_until": "2026-02-15T00:00:00+00:00",
        "proposed_available_from": "2026-01-01T00:00:00+00:00",
        "proposed_available_until": "2026-01-31T00:00:00+00:00",
    }
    result = await handler(_ctx(course_repo, exercise_repo, run, module), payload)

    reloaded = await course_repo.get_material_by_uid("mat1")
    assert reloaded.available_from == "2026-01-01T00:00:00+00:00"
    assert reloaded.available_until == "2026-01-31T00:00:00+00:00"
    assert result["available_from"] == "2026-01-01T00:00:00+00:00"


async def test_set_entity_window_applies_to_exercise(course_repo, exercise_repo) -> None:
    run, module = await _run_and_module(course_repo)
    await exercise_repo.create(
        kind="pair_coding", title="Ex", exercise_uid="ex1", slug="ex1",
        course_run_id=run.id, module_id=module.id,
        available_from="2025-12-01T00:00:00+00:00",
        available_until=None,
    )
    handler = FIX_HANDLERS["set_entity_window"]
    payload = {
        "entity_type": "exercise", "entity_uid": "ex1",
        "expected_available_from": "2025-12-01T00:00:00+00:00",
        "expected_available_until": None,
        "proposed_available_from": "2026-01-01T00:00:00+00:00",
        "proposed_available_until": None,
    }
    await handler(_ctx(course_repo, exercise_repo, run, module), payload)

    reloaded = await exercise_repo.get_by_uid("ex1")
    assert reloaded.available_from == "2026-01-01T00:00:00+00:00"


async def test_set_entity_window_refuses_when_window_moved(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    await course_repo.create_material(
        material_uid="mat1", course_run_id=run.id, module_id=module.id, slug="m1",
        title="M1", content_type="markdown", body="x",
        available_from="2025-11-01T00:00:00+00:00",
        available_until="2026-02-15T00:00:00+00:00",
    )
    handler = FIX_HANDLERS["set_entity_window"]
    payload = {
        "entity_type": "material", "entity_uid": "mat1",
        # Snapshot disagrees with the current available_from — someone moved it.
        "expected_available_from": "2025-12-01T00:00:00+00:00",
        "expected_available_until": "2026-02-15T00:00:00+00:00",
        "proposed_available_from": "2026-01-01T00:00:00+00:00",
        "proposed_available_until": "2026-01-31T00:00:00+00:00",
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)
    reloaded = await course_repo.get_material_by_uid("mat1")
    assert reloaded.available_from == "2025-11-01T00:00:00+00:00"


async def test_set_entity_window_refuses_when_entity_deleted(
    course_repo, exercise_repo
) -> None:
    run, module = await _run_and_module(course_repo)
    handler = FIX_HANDLERS["set_entity_window"]
    payload = {
        "entity_type": "material", "entity_uid": "mat_gone",
        "expected_available_from": None, "expected_available_until": None,
        "proposed_available_from": "2026-01-01T00:00:00+00:00",
        "proposed_available_until": None,
    }
    with pytest.raises(FixPreconditionError):
        await handler(_ctx(course_repo, exercise_repo, run, module), payload)
