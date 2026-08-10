"""build_run_kwargs + hidden-test forwarding of data files and resource overrides."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.exercise.file_service import ExerciseFileStore, build_run_kwargs
from mira.execution.hidden_tests import HiddenTestExecutor, HiddenTestRequest
from mira.execution.types import RunResult
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.exercise_file_repository import ExerciseFileRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, 1))
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def store(sqlite_repo, tmp_path):
    repo = ExerciseFileRepository(sqlite_repo._conn)
    return ExerciseFileStore(repo, tmp_path / "files")


async def test_build_run_kwargs_empty_for_none_exercise(store):
    assert await build_run_kwargs(None, store) == {}


async def test_build_run_kwargs_includes_files_and_overrides(sqlite_repo, store):
    exercises = ExerciseRepository(sqlite_repo._conn)
    ex = await exercises.create(
        kind="pair_coding",
        title="Heavy",
        before_script="echo hi\n",
        run_mem_limit_mb=512,
        run_timeout_s=30,
    )
    await store.add(exercise_id=ex.id, filename="data.csv", data=b"1,2,3")

    kwargs = await build_run_kwargs(ex, store)
    assert kwargs["before_script"] == "echo hi\n"
    assert kwargs["mem_limit_mb"] == 512
    assert kwargs["timeout_s"] == 30
    assert kwargs["data_files"] == [("data.csv", str(store.path_for(ex.id, "data.csv")))]


async def test_build_run_kwargs_omits_absent_fields(sqlite_repo, store):
    exercises = ExerciseRepository(sqlite_repo._conn)
    ex = await exercises.create(kind="pair_coding", title="Plain")
    assert await build_run_kwargs(ex, store) == {}


async def test_test_draft_mounts_the_source_exercises_files(sqlite_repo, store):
    """A test session runs against the draft row, so it has to see the files the
    exercise it clones was authored against — otherwise the setup script that
    moves them into place fails on a run the manager cannot tell from a student's."""
    exercises = ExerciseRepository(sqlite_repo._conn)
    source = await exercises.create(kind="ai_assisted_dev", title="Source")
    await store.add(exercise_id=source.id, filename="genome.fna", data=b">c\nACGT\n")
    draft = await exercises.create(
        kind="ai_assisted_dev",
        title="Test draft",
        is_test_draft=True,
        test_draft_source_id=source.id,
    )

    kwargs = await build_run_kwargs(draft, store)
    assert kwargs["data_files"] == [
        ("genome.fna", str(store.path_for(source.id, "genome.fna")))
    ]


async def test_test_draft_own_file_shadows_the_sources(sqlite_repo, store):
    """Files staged on the draft belong to the config being tested, so a name it
    holds itself wins over the saved exercise's copy of that name."""
    exercises = ExerciseRepository(sqlite_repo._conn)
    source = await exercises.create(kind="ai_assisted_dev", title="Source")
    await store.add(exercise_id=source.id, filename="in.txt", data=b"saved\n")
    await store.add(exercise_id=source.id, filename="only-saved.txt", data=b"x\n")
    draft = await exercises.create(
        kind="ai_assisted_dev",
        title="Test draft",
        is_test_draft=True,
        test_draft_source_id=source.id,
    )
    await store.add(exercise_id=draft.id, filename="in.txt", data=b"staged\n")

    kwargs = await build_run_kwargs(draft, store)
    assert sorted(kwargs["data_files"]) == sorted(
        [
            ("in.txt", str(store.path_for(draft.id, "in.txt"))),
            ("only-saved.txt", str(store.path_for(source.id, "only-saved.txt"))),
        ]
    )


class _CapturingRunner:
    def __init__(self):
        self.kwargs: dict | None = None

    async def run(self, script, language, args="", **kwargs):
        self.kwargs = kwargs
        return RunResult(stdout="", stderr="", exit_code=0)


class _FakeEvidenceRepo:
    async def create_hidden_test_run(self, **kwargs):
        from mira.storage.evidence_repository import HiddenTestRun
        return HiddenTestRun(
            id=1, run_uid=kwargs["run_uid"], conv_id=kwargs["conv_id"],
            exercise_id=kwargs["exercise_id"], user_id=kwargs["user_id"],
            code_snapshot=kwargs["code_snapshot"], test_code=kwargs["test_code"],
            stdout=kwargs["stdout"], stderr=kwargs["stderr"],
            exit_code=kwargs["exit_code"], status=kwargs["status"], created_at="t",
        )


async def test_hidden_test_executor_forwards_run_options():
    runner = _CapturingRunner()
    executor = HiddenTestExecutor(runner=runner, evidence_repo=_FakeEvidenceRepo())
    await executor.run(
        HiddenTestRequest(
            conv_id="pair-1",
            exercise_id=1,
            user_id="1",
            code_snapshot="x = 1",
            test_code="assert x == 1",
            language="python",
            data_files=[("data.csv", "/tmp/data.csv")],
            mem_limit_mb=256,
            timeout_s=20,
        )
    )
    assert runner.kwargs["data_files"] == [("data.csv", "/tmp/data.csv")]
    assert runner.kwargs["mem_limit_mb"] == 256
    assert runner.kwargs["timeout_s"] == 20


class _FakeConvRepo:
    async def get_code_snapshot(self, conv_id):
        return ("python", "x = 1")


async def test_hidden_tests_in_a_test_session_see_the_source_files(sqlite_repo, store):
    """The coach's private test run is the manager's own exercise under test, so
    it mounts the same files a student's run would — via the draft's source."""
    from mira.orchestration.tools.pair import PairToolExecutor

    exercises = ExerciseRepository(sqlite_repo._conn)
    source = await exercises.create(
        kind="pair_coding", title="Source", hidden_tests="assert x == 1"
    )
    await store.add(exercise_id=source.id, filename="data.csv", data=b"1,2,3")
    draft = await exercises.create(
        kind="pair_coding",
        title="Test draft",
        hidden_tests="assert x == 1",
        is_test_draft=True,
        test_draft_source_id=source.id,
    )

    runner = _CapturingRunner()
    executor = PairToolExecutor(
        runner=runner,
        evidence_repo=_FakeEvidenceRepo(),
        conv_repo=_FakeConvRepo(),
        file_store=store,
    )
    await executor.execute(
        conv_id="pair-1",
        user_id=1,
        exercise=draft,
        code_state_fallback=None,
        tool_name="run_hidden_tests",
        tool_input={},
    )
    assert runner.kwargs["data_files"] == [
        ("data.csv", str(store.path_for(source.id, "data.csv")))
    ]
