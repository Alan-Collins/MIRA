"""ExerciseRepository: CRUD, status/window gating."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from .conftest import seed_users
from mira.storage.sqlite import SqliteRepository
from mira.storage.exercise_repository import ExerciseRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, 1), (2, 2))
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def repo(sqlite_repo: SqliteRepository):
    return ExerciseRepository(sqlite_repo._conn)


# ---------------------------------------------------------------------------
# create / get
# ---------------------------------------------------------------------------

async def test_create_returns_exercise(repo: ExerciseRepository):
    ex = await repo.create(
        kind="ta_office_hours",
        title="Intro Python",
        description="Basic Python topics",
        manager_prompt="Keep it simple.",
        topics="Lists\nTuples",
    )
    assert ex.id is not None
    assert ex.kind == "ta_office_hours"
    assert ex.title == "Intro Python"
    assert ex.description == "Basic Python topics"
    assert ex.manager_prompt == "Keep it simple."
    assert ex.topics == "Lists\nTuples"


async def test_get_returns_exercise(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Bash Basics")
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.id == ex.id
    assert fetched.title == "Bash Basics"


async def test_get_missing_returns_none(repo: ExerciseRepository):
    result = await repo.get(999)
    assert result is None


async def test_create_with_defaults(repo: ExerciseRepository):
    ex = await repo.create(kind="pair_coding", title="Minimal")
    assert ex.description is None
    assert ex.manager_prompt is None
    assert ex.topics is None


async def test_create_auto_assigns_exercise_uid(repo: ExerciseRepository):
    # Every exercise must carry a stable external uid (module review keys
    # suppressions/fixes/audit on it); the main create path never passed one.
    ex = await repo.create(kind="pair_coding", title="Needs a uid")
    assert ex.exercise_uid is not None
    assert ex.exercise_uid.startswith("exercise_")


async def test_create_keeps_explicit_exercise_uid(repo: ExerciseRepository):
    ex = await repo.create(
        kind="pair_coding", title="Imported", exercise_uid="exercise_imported"
    )
    assert ex.exercise_uid == "exercise_imported"


async def test_create_uids_are_unique(repo: ExerciseRepository):
    a = await repo.create(kind="pair_coding", title="A")
    b = await repo.create(kind="pair_coding", title="B")
    assert a.exercise_uid != b.exercise_uid


async def test_create_user_exercise_auto_assigns_uid(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="pair_coding",
        title="Custom",
        created_by_user_id="1",
        target_user_id="2",
    )
    assert ex.exercise_uid is not None
    assert ex.exercise_uid.startswith("exercise_")


# ---------------------------------------------------------------------------
# list_by_kind
# ---------------------------------------------------------------------------

async def test_list_by_kind_returns_matching(repo: ExerciseRepository):
    await repo.create(kind="ta_office_hours", title="Ex1")
    await repo.create(kind="ta_office_hours", title="Ex2")
    await repo.create(kind="pair_coding", title="Other")
    results = await repo.list_by_kind("ta_office_hours")
    titles = {r.title for r in results}
    assert titles == {"Ex1", "Ex2"}


async def test_list_by_kind_empty_when_none(repo: ExerciseRepository):
    results = await repo.list_by_kind("ta_office_hours")
    assert results == []


# ---------------------------------------------------------------------------
# update
# ---------------------------------------------------------------------------

async def test_update_title(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Old Title")
    updated = await repo.update(ex.id, title="New Title")
    assert updated.title == "New Title"


async def test_update_topics(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="T", topics="A\nB")
    updated = await repo.update(ex.id, topics="X\nY\nZ")
    assert updated.topics == "X\nY\nZ"


async def test_update_multiple_fields(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="T", description="old desc")
    updated = await repo.update(ex.id, title="New", description="new desc", manager_prompt="hint")
    assert updated.title == "New"
    assert updated.description == "new desc"
    assert updated.manager_prompt == "hint"


# ---------------------------------------------------------------------------
# delete
# ---------------------------------------------------------------------------

async def test_delete_removes_exercise(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="To Delete")
    await repo.delete(ex.id)
    result = await repo.get(ex.id)
    assert result is None


async def test_delete_nonexistent_is_silent(repo: ExerciseRepository):
    await repo.delete(9999)


# ---------------------------------------------------------------------------
# persona_names field
# ---------------------------------------------------------------------------

async def test_create_with_persona_names(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Ex", topics="A\nB", persona_names="Alex\nJordan")
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.persona_names == "Alex\nJordan"


async def test_update_persona_names(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Ex", topics="A\nB")
    updated = await repo.update(ex.id, persona_names="Alex\nJordan")
    assert updated.persona_names == "Alex\nJordan"
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.persona_names == "Alex\nJordan"


async def test_persona_names_defaults_to_none(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Ex")
    assert ex.persona_names is None


# ---------------------------------------------------------------------------
# User-scoped exercises (create_user_exercise)
# ---------------------------------------------------------------------------

async def test_create_user_exercise_stores_reference_solution(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="pair_coding",
        title="Custom",
        hidden_tests="assert f() == 1\n",
        reference_solution="def f():\n    return 1\n",
        created_by_user_id="1",
        target_user_id="1",
    )
    stored = await repo.get(ex.id)
    assert stored.reference_solution == "def f():\n    return 1\n"


async def test_create_user_exercise_sets_user_fields(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="My Custom Exercise",
        topics="Recursion",
        created_by_user_id=1,
        target_user_id=1,
    )
    assert ex.id is not None
    assert ex.title == "My Custom Exercise"
    assert ex.created_by_user_id == 1
    assert ex.target_user_id == 1


async def test_create_user_exercise_pair_coding(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="pair_coding",
        title="Custom Pair",
        description="Practice recursion",
        mode="driver",
        focus="medium",
        created_by_user_id=2,
        target_user_id=2,
    )
    assert ex.kind == "pair_coding"
    assert ex.mode == "driver"
    assert ex.focus == "medium"
    assert ex.target_user_id == 2


# ---------------------------------------------------------------------------
# list_all_custom_exercises (for manager report)
# ---------------------------------------------------------------------------

async def test_list_all_custom_exercises_returns_user_created(repo: ExerciseRepository):
    await repo.create(kind="ta_office_hours", title="Global")
    custom = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="My Custom",
        created_by_user_id=1,
        target_user_id=1,
    )
    results = await repo.list_all_custom_exercises()
    ids = {r.exercise.id for r in results}
    assert custom.id in ids


async def test_list_all_custom_exercises_excludes_global(repo: ExerciseRepository):
    global_ex = await repo.create(kind="ta_office_hours", title="Global")
    results = await repo.list_all_custom_exercises()
    ids = {r.exercise.id for r in results}
    assert global_ex.id not in ids


async def test_list_all_custom_exercises_interacted_false_when_no_sessions(repo: ExerciseRepository):
    await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Not Started",
        created_by_user_id=1,
        target_user_id=1,
    )
    results = await repo.list_all_custom_exercises()
    assert len(results) == 1
    assert results[0].interacted is False


# ---------------------------------------------------------------------------
# manager_prompt in create_user_exercise
# ---------------------------------------------------------------------------

async def test_create_user_exercise_with_manager_prompt(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Prompt Test",
        manager_prompt="Require explanation of base cases before marking complete.",
        created_by_user_id=1,
        target_user_id=1,
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.manager_prompt == "Require explanation of base cases before marking complete."


async def test_create_user_exercise_manager_prompt_defaults_to_none(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="No Prompt",
        created_by_user_id=1,
        target_user_id=1,
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.manager_prompt is None


# ---------------------------------------------------------------------------
# persona_names in create_user_exercise
# ---------------------------------------------------------------------------

async def test_create_user_exercise_with_ta_topics_assigns_persona_names(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Topic Exercise",
        ta_topics_json=json.dumps([
            {"uid": "recursion", "question": "Recursion?", "objective_references": [], "expected_answers": []},
            {"uid": "sorting", "question": "Sorting?", "objective_references": [], "expected_answers": []},
        ]),
        created_by_user_id=1,
        target_user_id=1,
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.persona_names is not None
    names = fetched.persona_names.split("\n")
    assert len(names) == 2
    assert all(n.strip() for n in names)


async def test_create_user_exercise_single_ta_topic_assigns_one_persona_name(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Single Topic",
        ta_topics_json=json.dumps([
            {"uid": "linked-lists", "question": "Linked lists?", "objective_references": [], "expected_answers": []},
        ]),
        created_by_user_id=1,
        target_user_id=1,
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.persona_names is not None
    names = [n for n in fetched.persona_names.split("\n") if n.strip()]
    assert len(names) == 1


async def test_create_user_exercise_without_topics_leaves_persona_names_none(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="pair_coding",
        title="No Topics",
        created_by_user_id=1,
        target_user_id=1,
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.persona_names is None


# ---------------------------------------------------------------------------
# before_script (sandbox setup) round-trips
# ---------------------------------------------------------------------------

async def test_create_persists_before_script(repo: ExerciseRepository):
    ex = await repo.create(
        kind="pair_coding", title="Setup Test", before_script="mkdir data\n"
    )
    assert ex.before_script == "mkdir data\n"
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.before_script == "mkdir data\n"


async def test_before_script_defaults_to_none(repo: ExerciseRepository):
    ex = await repo.create(kind="pair_coding", title="No Setup")
    assert ex.before_script is None


async def test_update_persists_before_script(repo: ExerciseRepository):
    ex = await repo.create(kind="pair_coding", title="Setup Update")
    updated = await repo.update(ex.id, before_script="echo hi > seed.txt\n")
    assert updated.before_script == "echo hi > seed.txt\n"
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.before_script == "echo hi > seed.txt\n"


async def test_create_user_exercise_persists_before_script(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="pair_coding",
        title="User Setup",
        before_script="touch ready\n",
        created_by_user_id="1",
        target_user_id="1",
    )
    assert ex.before_script == "touch ready\n"


# ---------------------------------------------------------------------------
# starter_code_language in update
# ---------------------------------------------------------------------------

async def test_update_persists_starter_code_language(repo: ExerciseRepository):
    ex = await repo.create(kind="pair_coding", title="Lang Test", starter_code_language="python")
    updated = await repo.update(ex.id, starter_code_language="bash")
    assert updated.starter_code_language == "bash"
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.starter_code_language == "bash"


# ---------------------------------------------------------------------------
# list_by_kind excludes user-scoped exercises (manager config view)
# ---------------------------------------------------------------------------

async def test_list_by_kind_excludes_user_scoped_exercises(repo: ExerciseRepository):
    global_ex = await repo.create(kind="ta_office_hours", title="Global Exercise")
    await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Custom Exercise",
        created_by_user_id=1,
        target_user_id=1,
    )
    results = await repo.list_by_kind("ta_office_hours")
    ids = {r.id for r in results}
    assert global_ex.id in ids
    assert all(r.target_user_id is None for r in results)


# ---------------------------------------------------------------------------
# scheduled exercise fields and visibility preview
# ---------------------------------------------------------------------------

async def test_create_persists_scheduled_exercise_fields(repo: ExerciseRepository):
    ex = await repo.create(
        kind="pair_coding",
        title="Tuples Practice",
        exercise_uid="ex-tuples",
        slug="tuples-practice",
        course_run_id=3,
        module_id=4,
        status="scheduled",
        available_from="2026-05-10T11:00:00+00:00",
        available_until="2026-05-11T11:00:00+00:00",
        objective_ids_json='["tuple-mutability"]',
        completion_criteria="Pass visible checks",
        hidden_tests="assert solve() == 42",
    )

    fetched = await repo.get(ex.id)

    assert fetched is not None
    assert fetched.exercise_uid == "ex-tuples"
    assert fetched.slug == "tuples-practice"
    assert fetched.course_run_id == 3
    assert fetched.module_id == 4
    assert fetched.status == "scheduled"
    assert fetched.objective_ids_json == '["tuple-mutability"]'
    assert fetched.completion_criteria == "Pass visible checks"
    assert fetched.hidden_tests == "assert solve() == 42"


async def test_completion_criterion_uids_round_trip(repo: ExerciseRepository):
    ex = await repo.create(
        kind="pair_coding",
        title="Slice Practice",
        objective_ids_json='["slicing"]',
        completion_criterion_uids_json='["crit-a","crit-b"]',
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.completion_criterion_uids_json == '["crit-a","crit-b"]'

    # Defaults to an empty list when unset (legacy exercises).
    legacy = await repo.create(kind="pair_coding", title="Legacy Ex")
    legacy_fetched = await repo.get(legacy.id)
    assert legacy_fetched is not None
    assert legacy_fetched.completion_criterion_uids_json == "[]"

    updated = await repo.update(ex.id, completion_criterion_uids_json='["crit-a"]')
    assert updated.completion_criterion_uids_json == '["crit-a"]'


async def _insert_module(
    repo: ExerciseRepository,
    *,
    module_id: int,
    course_run_id: int = 1,
    starts_at: str | None = None,
    ends_at: str | None = None,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    await repo._conn.execute(
        "INSERT OR IGNORE INTO course_runs (id, run_uid, slug, title, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (course_run_id, f"run-{course_run_id}", f"run-{course_run_id}", "Run", now, now),
    )
    # A module must belong to a section; reuse one default section per run.
    section_id = course_run_id * 1000
    await repo._conn.execute(
        "INSERT OR IGNORE INTO course_sections"
        " (id, section_uid, course_run_id, slug, title, position, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (section_id, f"sec-{section_id}", course_run_id, f"sec-{section_id}", "Section", 0, now, now),
    )
    await repo._conn.execute(
        "INSERT INTO course_modules"
        " (id, module_uid, course_run_id, section_id, slug, title, position, starts_at, ends_at,"
        "  created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            module_id, f"mod-{module_id}", course_run_id, section_id, f"mod-{module_id}",
            f"Module {module_id}", 0, starts_at, ends_at, now, now,
        ),
    )
    await repo._conn.commit()


async def test_module_dates_gate_exercises_without_own_dates(repo: ExerciseRepository):
    now = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)
    await _insert_module(
        repo, module_id=10,
        starts_at="2026-05-09T00:00:00+00:00",
        ends_at="2026-05-11T00:00:00+00:00",
    )
    inside = await repo.create(kind="pair_coding", title="Inside", status="available", module_id=10)
    await _insert_module(repo, module_id=11, starts_at="2026-05-20T00:00:00+00:00")
    before = await repo.create(kind="pair_coding", title="Before", status="available", module_id=11)
    await _insert_module(repo, module_id=12, ends_at="2026-05-01T00:00:00+00:00")
    after = await repo.create(kind="pair_coding", title="After", status="available", module_id=12)

    by_id = {item.exercise.id: item for item in await repo.list_visibility_by_kind("pair_coding", now=now)}
    assert by_id[inside.id].visible is True
    assert by_id[before.id].visible is False
    assert by_id[before.id].reason == "before_available_from"
    assert by_id[after.id].visible is False
    assert by_id[after.id].reason == "after_available_until"


async def test_exercise_dates_take_priority_over_module_dates(repo: ExerciseRepository):
    now = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)
    # Module would hide it (starts in the future), but the exercise overrides with its own
    # window that is currently open.
    await _insert_module(repo, module_id=20, starts_at="2026-05-20T00:00:00+00:00")
    ex = await repo.create(
        kind="pair_coding", title="Override", status="available", module_id=20,
        available_from="2026-05-09T00:00:00+00:00",
    )
    by_id = {item.exercise.id: item for item in await repo.list_visibility_by_kind("pair_coding", now=now)}
    assert by_id[ex.id].visible is True


async def test_no_module_no_dates_stays_visible(repo: ExerciseRepository):
    now = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)
    ex = await repo.create(kind="pair_coding", title="Plain", status="available")
    by_id = {item.exercise.id: item for item in await repo.list_visibility_by_kind("pair_coding", now=now)}
    assert by_id[ex.id].visible is True


async def test_exercise_visibility_preview_returns_hidden_reasons(repo: ExerciseRepository):
    now = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)
    visible = await repo.create(
        kind="pair_coding",
        title="Visible",
        status="available",
        available_from="2026-05-10T11:00:00+00:00",
    )
    before = await repo.create(
        kind="pair_coding",
        title="Before",
        status="scheduled",
        available_from="2026-05-10T13:00:00+00:00",
    )
    archived = await repo.create(
        kind="pair_coding",
        title="Archived",
        status="available",
        archived_at="2026-05-09T00:00:00+00:00",
    )
    preview = await repo.list_visibility_by_kind("pair_coding", now=now)

    by_id = {item.exercise.id: item for item in preview}
    assert by_id[visible.id].visible is True
    assert by_id[visible.id].reason == "visible"
    assert by_id[before.id].visible is False
    assert by_id[before.id].reason == "before_available_from"
    assert by_id[archived.id].visible is False
    assert by_id[archived.id].reason == "archived"


# ---------------------------------------------------------------------------
# predict_run prediction items
# ---------------------------------------------------------------------------

async def test_prediction_items_round_trip(repo: ExerciseRepository):
    items = [
        {"item_uid": "a1", "language": "python", "code": "print(1 + 1)", "question": "What prints?"},
        {"item_uid": "b2", "language": "bash", "code": "echo hi", "question": ""},
    ]
    ex = await repo.create(
        kind="predict_run",
        title="Trace it",
        prediction_items_json=json.dumps(items),
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert json.loads(fetched.prediction_items_json) == items


async def test_prediction_items_default_empty(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="No items")
    assert ex.prediction_items_json == "[]"


async def test_update_prediction_items(repo: ExerciseRepository):
    ex = await repo.create(kind="predict_run", title="Trace it")
    updated = await repo.update(
        ex.id, prediction_items_json=json.dumps([{"item_uid": "x", "language": "python", "code": "pass", "question": ""}])
    )
    assert json.loads(updated.prediction_items_json)[0]["item_uid"] == "x"


# ---------------------------------------------------------------------------
# evidence scope
# ---------------------------------------------------------------------------

async def test_evidence_scope_round_trips_through_create_and_update(repo: ExerciseRepository):
    ex = await repo.create(kind="ai_assisted_dev", title="Scoped")
    assert ex.evidence_scope_json == "{}"

    scope = json.dumps({"sections": ["bash"], "modules": []})
    created = await repo.create(
        kind="ai_assisted_dev", title="Scoped 2", evidence_scope_json=scope
    )
    assert json.loads(created.evidence_scope_json) == {"sections": ["bash"], "modules": []}

    updated = await repo.update(
        created.id, evidence_scope_json=json.dumps({"modules": ["bash-2"]})
    )
    assert json.loads(updated.evidence_scope_json) == {"modules": ["bash-2"]}

