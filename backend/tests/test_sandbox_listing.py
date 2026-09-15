"""Sandbox working-directory listing: probe script, parsing, and computation."""

from __future__ import annotations

from mira.execution.sandbox_listing import (
    LISTING_MARKER,
    SandboxFile,
    compute_sandbox_listing,
    parse_listing_output,
)
from mira.execution.types import RunResult
from mira.storage.exercise_repository import Exercise


def _exercise(**kwargs) -> Exercise:
    base = dict(
        id=7,
        kind="pair_coding",
        title="T",
        description="d",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
    )
    base.update(kwargs)
    return Exercise(**base)


class FakeRunner:
    """Returns a canned RunResult and records how it was invoked."""

    def __init__(self, result: RunResult) -> None:
        self._result = result
        self.calls: list[tuple[str, str, dict]] = []

    async def run(self, script, language, args="", **kwargs):
        self.calls.append((script, language, kwargs))
        return self._result


class FakeFileStore:
    def __init__(self, pairs: list[tuple[str, str]]) -> None:
        self._pairs = pairs

    async def files_for_run(self, exercise_id: int) -> list[tuple[str, str]]:
        return list(self._pairs)


def _marked(payload: str, *, prefix: str = "") -> str:
    return f"{prefix}{LISTING_MARKER}\n{payload}\n"


# ---- parse_listing_output ------------------------------------------------


def test_parse_listing_output_reads_marked_json():
    out = _marked('[{"name": "data.csv", "size_bytes": 12, "is_dir": false}]')
    assert parse_listing_output(out) == [
        SandboxFile(name="data.csv", size_bytes=12, is_dir=False)
    ]


def test_parse_listing_output_ignores_setup_script_chatter_before_marker():
    """A before_script that prints must not break parsing."""
    out = _marked(
        '[{"name": "seed.txt", "size_bytes": 3, "is_dir": false}]',
        prefix="building fixtures...\ndone\n",
    )
    assert [f.name for f in parse_listing_output(out)] == ["seed.txt"]


def test_parse_listing_output_returns_none_without_marker():
    assert parse_listing_output("Traceback (most recent call last): boom") is None


def test_parse_listing_output_returns_none_on_malformed_json():
    assert parse_listing_output(_marked("not json")) is None


def test_parse_listing_output_accepts_empty_listing():
    assert parse_listing_output(_marked("[]")) == []


def test_parse_listing_output_skips_entries_missing_a_name():
    out = _marked('[{"size_bytes": 1, "is_dir": false}, {"name": "ok", "size_bytes": 2}]')
    assert [f.name for f in parse_listing_output(out)] == ["ok"]


# ---- compute_sandbox_listing --------------------------------------------


async def test_compute_runs_probe_as_python_with_exercise_setup_and_files():
    runner = FakeRunner(RunResult(stdout=_marked("[]"), stderr="", exit_code=0))
    store = FakeFileStore([("data.csv", "/tmp/data.csv")])
    await compute_sandbox_listing(
        runner=runner,
        exercise=_exercise(before_script="echo hi"),
        file_store=store,
    )
    script, language, kwargs = runner.calls[0]
    assert language == "python"
    assert LISTING_MARKER in script
    assert kwargs["before_script"] == "echo hi"
    assert kwargs["data_files"] == [("data.csv", "/tmp/data.csv")]


async def test_compute_returns_files_sorted_directories_first():
    payload = (
        '[{"name": "z.txt", "size_bytes": 1, "is_dir": false},'
        ' {"name": "sub", "size_bytes": 0, "is_dir": true},'
        ' {"name": "a.txt", "size_bytes": 2, "is_dir": false}]'
    )
    runner = FakeRunner(RunResult(stdout=_marked(payload), stderr="", exit_code=0))
    files = await compute_sandbox_listing(
        runner=runner, exercise=_exercise(before_script="x"), file_store=None
    )
    assert [f.name for f in files] == ["sub", "a.txt", "z.txt"]


async def test_compute_returns_none_when_setup_script_fails():
    from mira.execution.types import SETUP_FAILED_MARKER

    runner = FakeRunner(
        RunResult(stdout="", stderr=f"{SETUP_FAILED_MARKER}\nboom", exit_code=1)
    )
    result = await compute_sandbox_listing(
        runner=runner, exercise=_exercise(before_script="exit 1"), file_store=None
    )
    assert result is None


async def test_compute_returns_none_when_runner_output_is_unusable():
    runner = FakeRunner(RunResult(stdout="", stderr="Runner error: no pool", exit_code=1))
    result = await compute_sandbox_listing(
        runner=runner, exercise=_exercise(before_script="x"), file_store=None
    )
    assert result is None


async def test_compute_returns_none_when_runner_raises():
    class Boom:
        async def run(self, *a, **k):
            raise RuntimeError("docker down")

    result = await compute_sandbox_listing(
        runner=Boom(), exercise=_exercise(before_script="x"), file_store=None
    )
    assert result is None


async def test_compute_returns_none_without_a_runner():
    result = await compute_sandbox_listing(
        runner=None, exercise=_exercise(before_script="x"), file_store=None
    )
    assert result is None


async def test_compute_returns_none_when_the_result_is_not_a_run_result():
    """The probe is documented as best-effort and its callers rely on that: a
    failing one must store ``status='unknown'``, never break an exercise save.
    Parsing sat outside the guard, so a runner returning something unexpected —
    a stubbed-out runner, a provider change — raised straight through
    ``refresh_exercise_listing`` and 500'd exercise create/update."""
    from unittest.mock import MagicMock

    class Odd:
        async def run(self, *a, **k):
            return MagicMock()

    result = await compute_sandbox_listing(
        runner=Odd(), exercise=_exercise(before_script="x"), file_store=None
    )
    assert result is None


async def test_compute_returns_none_when_stdout_is_not_text():
    class NoneOut:
        async def run(self, *a, **k):
            return RunResult(stdout=None, stderr="", exit_code=0)  # type: ignore[arg-type]

    result = await compute_sandbox_listing(
        runner=NoneOut(), exercise=_exercise(before_script="x"), file_store=None
    )
    assert result is None
