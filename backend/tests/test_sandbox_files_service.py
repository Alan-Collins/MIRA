"""Refresh policy for an exercise's sandbox file listing."""

from __future__ import annotations

import pytest

from mira.exercise.sandbox_files_service import (
    listing_fingerprint,
    refresh_exercise_listing,
)
from mira.execution.sandbox_listing import LISTING_MARKER
from mira.execution.types import RunResult
from mira.storage.exercise_repository import Exercise
from mira.storage.exercise_sandbox_repository import ExerciseSandboxRepository
from mira.storage.sqlite import SqliteRepository


def _exercise(**kwargs) -> Exercise:
    base = dict(
        id=1,
        kind="pair_coding",
        title="T",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
    )
    base.update(kwargs)
    return Exercise(**base)


class FakeFileStore:
    """Minimal stand-in exposing the two methods the service uses."""

    def __init__(self, files: list[tuple[str, str, str]] | None = None) -> None:
        # (filename, sha, host_path)
        self._files = files or []

    async def list(self, exercise_id):
        from types import SimpleNamespace
        return [
            SimpleNamespace(filename=name, content_sha256=sha, size_bytes=len(sha))
            for name, sha, _ in self._files
        ]

    async def files_for_run(self, exercise_id):
        return [(name, path) for name, _, path in self._files]


class CountingRunner:
    def __init__(self, payload: str = "[]") -> None:
        self.runs = 0
        self._payload = payload

    async def run(self, script, language, args="", **kwargs):
        self.runs += 1
        return RunResult(
            stdout=f"{LISTING_MARKER}\n{self._payload}\n", stderr="", exit_code=0
        )


@pytest.fixture
async def sandbox_repo(tmp_path):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    await store._conn.execute(
        "INSERT INTO exercises (id, kind, title, created_at, updated_at)"
        " VALUES (1, 'pair_coding', 'T', '2024-01-01', '2024-01-01')"
    )
    await store._conn.commit()
    yield ExerciseSandboxRepository(store._conn)
    await store.close()


# ---- fingerprint ---------------------------------------------------------


async def test_fingerprint_changes_with_the_setup_script():
    a = await listing_fingerprint(_exercise(before_script="one"), None)
    b = await listing_fingerprint(_exercise(before_script="two"), None)
    assert a != b


async def test_fingerprint_changes_with_data_file_contents():
    store_a = FakeFileStore([("d.csv", "sha-a", "/tmp/d")])
    store_b = FakeFileStore([("d.csv", "sha-b", "/tmp/d")])
    a = await listing_fingerprint(_exercise(), store_a)
    b = await listing_fingerprint(_exercise(), store_b)
    assert a != b


async def test_fingerprint_is_stable_for_unchanged_inputs():
    store = FakeFileStore([("d.csv", "sha", "/tmp/d")])
    a = await listing_fingerprint(_exercise(before_script="x"), store)
    b = await listing_fingerprint(_exercise(before_script="x"), store)
    assert a == b


# ---- refresh -------------------------------------------------------------


async def test_refresh_without_setup_script_derives_from_data_files_without_running(
    sandbox_repo,
):
    """No before_script means the working directory *is* the uploaded files."""
    runner = CountingRunner()
    store = FakeFileStore([("orders.csv", "sha", "/tmp/orders.csv")])
    listing = await refresh_exercise_listing(
        exercise=_exercise(),
        runner=runner,
        file_store=store,
        sandbox_repo=sandbox_repo,
    )
    assert runner.runs == 0
    assert [f.name for f in listing.files] == ["orders.csv"]
    assert listing.known


async def test_refresh_with_setup_script_runs_the_probe(sandbox_repo):
    runner = CountingRunner('[{"name": "seed.txt", "size_bytes": 4, "is_dir": false}]')
    listing = await refresh_exercise_listing(
        exercise=_exercise(before_script="touch seed.txt"),
        runner=runner,
        file_store=None,
        sandbox_repo=sandbox_repo,
    )
    assert runner.runs == 1
    assert [f.name for f in listing.files] == ["seed.txt"]


async def test_refresh_skips_the_probe_when_inputs_are_unchanged(sandbox_repo):
    runner = CountingRunner()
    exercise = _exercise(before_script="touch seed.txt")
    await refresh_exercise_listing(
        exercise=exercise, runner=runner, file_store=None, sandbox_repo=sandbox_repo
    )
    await refresh_exercise_listing(
        exercise=exercise, runner=runner, file_store=None, sandbox_repo=sandbox_repo
    )
    assert runner.runs == 1


async def test_refresh_reruns_when_the_setup_script_changes(sandbox_repo):
    runner = CountingRunner()
    await refresh_exercise_listing(
        exercise=_exercise(before_script="one"),
        runner=runner,
        file_store=None,
        sandbox_repo=sandbox_repo,
    )
    await refresh_exercise_listing(
        exercise=_exercise(before_script="two"),
        runner=runner,
        file_store=None,
        sandbox_repo=sandbox_repo,
    )
    assert runner.runs == 2


async def test_refresh_force_reruns_unchanged_inputs(sandbox_repo):
    runner = CountingRunner()
    exercise = _exercise(before_script="one")
    await refresh_exercise_listing(
        exercise=exercise, runner=runner, file_store=None, sandbox_repo=sandbox_repo
    )
    await refresh_exercise_listing(
        exercise=exercise,
        runner=runner,
        file_store=None,
        sandbox_repo=sandbox_repo,
        force=True,
    )
    assert runner.runs == 2


async def test_refresh_retries_after_a_failed_probe(sandbox_repo):
    """An unknown listing is not a cacheable answer — the next save tries again."""

    class FailingThenOk:
        def __init__(self) -> None:
            self.runs = 0

        async def run(self, script, language, args="", **kwargs):
            self.runs += 1
            if self.runs == 1:
                return RunResult(stdout="", stderr="Runner error", exit_code=1)
            return RunResult(stdout=f"{LISTING_MARKER}\n[]\n", stderr="", exit_code=0)

    runner = FailingThenOk()
    exercise = _exercise(before_script="one")
    first = await refresh_exercise_listing(
        exercise=exercise, runner=runner, file_store=None, sandbox_repo=sandbox_repo
    )
    assert not first.known
    second = await refresh_exercise_listing(
        exercise=exercise, runner=runner, file_store=None, sandbox_repo=sandbox_repo
    )
    assert runner.runs == 2
    assert second.known


async def test_refresh_keeps_notes_across_recomputes(sandbox_repo):
    runner = CountingRunner('[{"name": "seed.txt", "size_bytes": 1, "is_dir": false}]')
    exercise = _exercise(before_script="one")
    await refresh_exercise_listing(
        exercise=exercise, runner=runner, file_store=None, sandbox_repo=sandbox_repo
    )
    await sandbox_repo.set_notes(1, {"seed.txt": "the fixture"})
    listing = await refresh_exercise_listing(
        exercise=_exercise(before_script="two"),
        runner=runner,
        file_store=None,
        sandbox_repo=sandbox_repo,
    )
    assert listing.notes == {"seed.txt": "the fixture"}


async def test_refresh_is_a_noop_without_a_sandbox_repo():
    assert (
        await refresh_exercise_listing(
            exercise=_exercise(), runner=CountingRunner(), file_store=None, sandbox_repo=None
        )
        is None
    )


async def test_refresh_is_a_noop_without_an_exercise():
    assert (
        await refresh_exercise_listing(
            exercise=None,
            runner=CountingRunner(),
            file_store=None,
            sandbox_repo=object(),
        )
        is None
    )
