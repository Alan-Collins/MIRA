"""ExerciseRepository: CRUD, set_active, get_active."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from mira.storage.sqlite import SqliteRepository
from mira.storage.exercise_repository import ExerciseRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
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
    assert ex.is_active is False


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
    assert ex.is_active is False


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
# set_active / get_active
# ---------------------------------------------------------------------------

async def test_get_active_returns_none_when_none_active(repo: ExerciseRepository):
    await repo.create(kind="ta_office_hours", title="Inactive")
    result = await repo.get_active("ta_office_hours")
    assert result is None


async def test_set_active_makes_exercise_active(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Ex")
    await repo.set_active(ex.id, "ta_office_hours")
    active = await repo.get_active("ta_office_hours")
    assert active is not None
    assert active.id == ex.id
    assert active.is_active is True


async def test_set_active_deactivates_others_of_same_kind(repo: ExerciseRepository):
    ex1 = await repo.create(kind="ta_office_hours", title="Ex1")
    ex2 = await repo.create(kind="ta_office_hours", title="Ex2")
    await repo.set_active(ex1.id, "ta_office_hours")
    await repo.set_active(ex2.id, "ta_office_hours")
    active = await repo.get_active("ta_office_hours")
    assert active is not None
    assert active.id == ex2.id
    ex1_fetched = await repo.get(ex1.id)
    assert ex1_fetched is not None
    assert ex1_fetched.is_active is False


async def test_set_active_does_not_affect_other_kinds(repo: ExerciseRepository):
    ta_ex = await repo.create(kind="ta_office_hours", title="TA Ex")
    pc_ex = await repo.create(kind="pair_coding", title="PC Ex")
    await repo.set_active(ta_ex.id, "ta_office_hours")
    await repo.set_active(pc_ex.id, "pair_coding")
    ta_active = await repo.get_active("ta_office_hours")
    pc_active = await repo.get_active("pair_coding")
    assert ta_active is not None and ta_active.id == ta_ex.id
    assert pc_active is not None and pc_active.id == pc_ex.id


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
# activate / list_active_by_kind (multi-active support)
# ---------------------------------------------------------------------------

async def test_activate_makes_exercise_active(repo: ExerciseRepository):
    ex = await repo.create(kind="ta_office_hours", title="Ex")
    await repo.activate(ex.id)
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.is_active is True


async def test_activate_does_not_deactivate_others(repo: ExerciseRepository):
    ex1 = await repo.create(kind="ta_office_hours", title="Ex1")
    ex2 = await repo.create(kind="ta_office_hours", title="Ex2")
    await repo.activate(ex1.id)
    await repo.activate(ex2.id)
    ex1_fetched = await repo.get(ex1.id)
    ex2_fetched = await repo.get(ex2.id)
    assert ex1_fetched is not None and ex1_fetched.is_active is True
    assert ex2_fetched is not None and ex2_fetched.is_active is True


async def test_list_active_by_kind_returns_multiple(repo: ExerciseRepository):
    ex1 = await repo.create(kind="ta_office_hours", title="Ex1")
    ex2 = await repo.create(kind="ta_office_hours", title="Ex2")
    ex3 = await repo.create(kind="ta_office_hours", title="Ex3")
    await repo.activate(ex1.id)
    await repo.activate(ex2.id)
    results = await repo.list_active_by_kind("ta_office_hours")
    ids = {r.id for r in results}
    assert ex1.id in ids
    assert ex2.id in ids
    assert ex3.id not in ids


async def test_list_active_by_kind_excludes_other_kinds(repo: ExerciseRepository):
    ta = await repo.create(kind="ta_office_hours", title="TA")
    pc = await repo.create(kind="pair_coding", title="PC")
    await repo.activate(ta.id)
    await repo.activate(pc.id)
    results = await repo.list_active_by_kind("ta_office_hours")
    ids = {r.id for r in results}
    assert ta.id in ids
    assert pc.id not in ids


async def test_list_active_by_kind_empty_when_none_active(repo: ExerciseRepository):
    await repo.create(kind="ta_office_hours", title="Inactive")
    results = await repo.list_active_by_kind("ta_office_hours")
    assert results == []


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
# User-scoped exercises (create_user_exercise, list_active_by_kind with user_id)
# ---------------------------------------------------------------------------

async def test_create_user_exercise_sets_user_fields(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="My Custom Exercise",
        topics="Recursion",
        created_by_user_id="alice",
        target_user_id="alice",
    )
    assert ex.id is not None
    assert ex.title == "My Custom Exercise"
    assert ex.created_by_user_id == "alice"
    assert ex.target_user_id == "alice"
    assert ex.is_active is True


async def test_create_user_exercise_pair_coding(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="pair_coding",
        title="Custom Pair",
        description="Practice recursion",
        mode="driver",
        focus="medium",
        created_by_user_id="bob",
        target_user_id="bob",
    )
    assert ex.kind == "pair_coding"
    assert ex.mode == "driver"
    assert ex.focus == "medium"
    assert ex.target_user_id == "bob"
    assert ex.is_active is True


async def test_list_active_by_kind_includes_user_scoped(repo: ExerciseRepository):
    global_ex = await repo.create(kind="ta_office_hours", title="Global")
    await repo.activate(global_ex.id)
    user_ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Custom",
        created_by_user_id="alice",
        target_user_id="alice",
    )
    results = await repo.list_active_by_kind("ta_office_hours", user_id="alice")
    ids = {r.id for r in results}
    assert global_ex.id in ids
    assert user_ex.id in ids


async def test_list_active_by_kind_excludes_other_users_custom(repo: ExerciseRepository):
    user_ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Alice Custom",
        created_by_user_id="alice",
        target_user_id="alice",
    )
    results = await repo.list_active_by_kind("ta_office_hours", user_id="bob")
    ids = {r.id for r in results}
    assert user_ex.id not in ids


async def test_list_active_by_kind_excludes_inactive_global(repo: ExerciseRepository):
    inactive = await repo.create(kind="ta_office_hours", title="Inactive")
    results = await repo.list_active_by_kind("ta_office_hours", user_id="alice")
    ids = {r.id for r in results}
    assert inactive.id not in ids


async def test_list_active_by_kind_user_id_optional_for_globals(repo: ExerciseRepository):
    global_ex = await repo.create(kind="ta_office_hours", title="Global")
    await repo.activate(global_ex.id)
    # No user_id — only global exercises visible
    results = await repo.list_active_by_kind("ta_office_hours")
    ids = {r.id for r in results}
    assert global_ex.id in ids


# ---------------------------------------------------------------------------
# list_all_custom_exercises (for manager report)
# ---------------------------------------------------------------------------

async def test_list_all_custom_exercises_returns_user_created(repo: ExerciseRepository):
    await repo.create(kind="ta_office_hours", title="Global")
    custom = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="My Custom",
        created_by_user_id="alice",
        target_user_id="alice",
    )
    results = await repo.list_all_custom_exercises()
    ids = {r.exercise.id for r in results}
    assert custom.id in ids


async def test_list_all_custom_exercises_excludes_global(repo: ExerciseRepository):
    global_ex = await repo.create(kind="ta_office_hours", title="Global")
    await repo.activate(global_ex.id)
    results = await repo.list_all_custom_exercises()
    ids = {r.exercise.id for r in results}
    assert global_ex.id not in ids


async def test_list_all_custom_exercises_interacted_false_when_no_sessions(repo: ExerciseRepository):
    await repo.create_user_exercise(
        kind="ta_office_hours",
        title="Not Started",
        created_by_user_id="alice",
        target_user_id="alice",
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
        created_by_user_id="alice",
        target_user_id="alice",
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.manager_prompt == "Require explanation of base cases before marking complete."


async def test_create_user_exercise_manager_prompt_defaults_to_none(repo: ExerciseRepository):
    ex = await repo.create_user_exercise(
        kind="ta_office_hours",
        title="No Prompt",
        created_by_user_id="alice",
        target_user_id="alice",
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
            {"uid": "recursion", "question": "Recursion?", "expected_components": []},
            {"uid": "sorting", "question": "Sorting?", "expected_components": []},
        ]),
        created_by_user_id="alice",
        target_user_id="alice",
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
            {"uid": "linked-lists", "question": "Linked lists?", "expected_components": []},
        ]),
        created_by_user_id="alice",
        target_user_id="alice",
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
        created_by_user_id="alice",
        target_user_id="alice",
    )
    fetched = await repo.get(ex.id)
    assert fetched is not None
    assert fetched.persona_names is None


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
        created_by_user_id="alice",
        target_user_id="alice",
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
        objective_success_criteria_json='{"tuple-mutability":["predict TypeError"]}',
        completion_criteria="Pass visible checks",
        hidden_tests="assert solve() == 42",
        hidden_test_language="python",
    )

    fetched = await repo.get(ex.id)

    assert fetched is not None
    assert fetched.exercise_uid == "ex-tuples"
    assert fetched.slug == "tuples-practice"
    assert fetched.course_run_id == 3
    assert fetched.module_id == 4
    assert fetched.status == "scheduled"
    assert fetched.objective_ids_json == '["tuple-mutability"]'
    assert fetched.objective_success_criteria_json == '{"tuple-mutability":["predict TypeError"]}'
    assert fetched.completion_criteria == "Pass visible checks"
    assert fetched.hidden_tests == "assert solve() == 42"
    assert fetched.hidden_test_language == "python"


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
    await repo.activate(visible.id)
    await repo.activate(before.id)
    await repo.activate(archived.id)

    preview = await repo.list_visibility_by_kind("pair_coding", now=now)

    by_id = {item.exercise.id: item for item in preview}
    assert by_id[visible.id].visible is True
    assert by_id[visible.id].reason == "visible"
    assert by_id[before.id].visible is False
    assert by_id[before.id].reason == "before_available_from"
    assert by_id[archived.id].visible is False
    assert by_id[archived.id].reason == "archived"
