"""ExerciseRepository: CRUD, set_active, get_active."""

from __future__ import annotations

from pathlib import Path

import pytest

from aibil.storage.sqlite import SqliteRepository
from aibil.storage.exercise_repository import ExerciseRepository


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
