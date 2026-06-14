"""Nonce-verified hidden-test harness.

"passed" must require a server-generated sentinel in stdout, not just exit
code 0 — otherwise a solution containing ``exit(0)`` (or ``exit 0`` in bash)
terminates before the tests run and is recorded as passing.
"""

from __future__ import annotations

from mira.execution.hidden_tests import (
    HiddenTestExecutor,
    HiddenTestRequest,
    build_hidden_test_script,
    hidden_test_status,
    sentinel_for,
    strip_sentinel,
)
from mira.execution.types import RunResult


# ---------------------------------------------------------------------------
# Script construction
# ---------------------------------------------------------------------------


def test_python_script_emits_sentinel_after_tests():
    script = build_hidden_test_script("def f(): return 1", "assert f() == 1", "python", nonce="abc123")
    assert "def f(): return 1" in script
    assert "assert f() == 1" in script
    sentinel = sentinel_for("abc123")
    assert sentinel in script
    # The sentinel emission must come after the tests.
    assert script.index("assert f() == 1") < script.index(sentinel)


def test_bash_script_preserves_test_exit_status():
    script = build_hidden_test_script("f() { echo hi; }", '[ "$(f)" = "hi" ]', "bash", nonce="abc123")
    sentinel = sentinel_for("abc123")
    assert sentinel in script
    # The sentinel echo must not mask a failing final test command.
    assert "exit" in script.rsplit(sentinel, 1)[-1], "script must re-raise the test exit status"


# ---------------------------------------------------------------------------
# Status determination
# ---------------------------------------------------------------------------


def test_passed_requires_sentinel_in_stdout():
    nonce = "abc123"
    ok = RunResult(stdout=f"output\n{sentinel_for(nonce)}\n", stderr="", exit_code=0)
    assert hidden_test_status(ok, nonce=nonce) == "passed"


def test_early_exit_zero_without_sentinel_is_failed():
    """exit(0) in the solution skips the tests entirely — must not pass."""
    nonce = "abc123"
    sneaky = RunResult(stdout="looks fine\n", stderr="", exit_code=0)
    assert hidden_test_status(sneaky, nonce=nonce) == "failed"


def test_nonzero_exit_is_failed_even_with_sentinel():
    nonce = "abc123"
    result = RunResult(stdout=sentinel_for(nonce), stderr="boom", exit_code=1)
    assert hidden_test_status(result, nonce=nonce) == "failed"


def test_timeout_and_runner_busy_statuses_preserved():
    nonce = "abc123"
    busy = RunResult(stdout="", stderr="code runner busy — queue full", exit_code=1)
    timed = RunResult(stdout="", stderr="Execution timed out.", exit_code=1)
    assert hidden_test_status(busy, nonce=nonce) == "runner_error"
    assert hidden_test_status(timed, nonce=nonce) == "timeout"


def test_strip_sentinel_removes_only_the_sentinel_line():
    nonce = "abc123"
    stdout = f"line one\n{sentinel_for(nonce)}\nline two\n"
    assert strip_sentinel(stdout, nonce) == "line one\nline two\n"


# ---------------------------------------------------------------------------
# Executor: nonce round-trip + sentinel never persisted
# ---------------------------------------------------------------------------


class FakeRunner:
    """Pretends every test run succeeds: echoes the script's sentinel line."""

    def __init__(self) -> None:
        self.script: str | None = None

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        self.script = script
        sentinel_lines = [line for line in script.splitlines() if "__MIRA_HIDDEN_OK_" in line]
        # Simulate the sentinel actually being printed by a successful run.
        marker = sentinel_lines[-1].split("__MIRA_HIDDEN_OK_")[-1].split("'")[0].split('"')[0]
        return RunResult(stdout=f"test output\n__MIRA_HIDDEN_OK_{marker}\n", stderr="", exit_code=0)


class FakeEvidenceRepo:
    def __init__(self) -> None:
        self.kwargs: dict | None = None

    async def create_hidden_test_run(self, **kwargs):
        self.kwargs = kwargs
        from mira.storage.evidence_repository import HiddenTestRun
        return HiddenTestRun(
            id=1, run_uid=kwargs["run_uid"], conv_id=kwargs["conv_id"],
            exercise_id=kwargs["exercise_id"], user_id=kwargs["user_id"],
            code_snapshot=kwargs["code_snapshot"], test_code=kwargs["test_code"],
            stdout=kwargs["stdout"], stderr=kwargs["stderr"],
            exit_code=kwargs["exit_code"], status=kwargs["status"], created_at="t",
        )


async def test_executor_marks_passed_and_strips_sentinel_from_stored_stdout():
    runner = FakeRunner()
    evidence = FakeEvidenceRepo()
    executor = HiddenTestExecutor(runner=runner, evidence_repo=evidence)

    run = await executor.run(HiddenTestRequest(
        conv_id="pair-x", exercise_id=1, user_id="alice",
        code_snapshot="def f(): return 1", test_code="assert f() == 1",
        language="python",
    ))

    assert run.status == "passed"
    assert "__MIRA_HIDDEN_OK_" not in evidence.kwargs["stdout"], "sentinel must never be persisted"
    assert "test output" in evidence.kwargs["stdout"]


class EarlyExitRunner:
    """Simulates a solution that exits 0 before the tests run."""

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        return RunResult(stdout="student printed something\n", stderr="", exit_code=0)


async def test_executor_marks_early_exit_zero_as_failed():
    executor = HiddenTestExecutor(runner=EarlyExitRunner(), evidence_repo=FakeEvidenceRepo())

    run = await executor.run(HiddenTestRequest(
        conv_id="pair-x", exercise_id=1, user_id="alice",
        code_snapshot="import sys; sys.exit(0)", test_code="assert False",
        language="python",
    ))

    assert run.status == "failed"


class BeforeScriptRecordingRunner:
    """Records before_script and echoes the sentinel for a passing run."""

    def __init__(self) -> None:
        self.before_script: str | None = "unset"

    async def run(self, script, language, args="", before_script=None):
        self.before_script = before_script
        marker = [line for line in script.splitlines() if "__MIRA_HIDDEN_OK_" in line][-1]
        token = marker.split("__MIRA_HIDDEN_OK_")[-1].split("'")[0].split('"')[0]
        return RunResult(stdout=f"__MIRA_HIDDEN_OK_{token}\n", stderr="", exit_code=0)


async def test_executor_threads_before_script_to_runner():
    runner = BeforeScriptRecordingRunner()
    executor = HiddenTestExecutor(runner=runner, evidence_repo=FakeEvidenceRepo())

    await executor.run(HiddenTestRequest(
        conv_id="pair-x", exercise_id=1, user_id="alice",
        code_snapshot="def f(): return 1", test_code="assert f() == 1",
        language="python", before_script="mkdir data\n",
    ))

    assert runner.before_script == "mkdir data\n"


class SetupFailingRunner:
    """Simulates run.sh emitting the setup-failure marker."""

    async def run(self, script, language, args="", before_script=None):
        from mira.execution.types import SETUP_FAILED_MARKER
        return RunResult(stdout="", stderr=f"boom\n{SETUP_FAILED_MARKER}\n", exit_code=3)


async def test_executor_marks_setup_failure_as_setup_error():
    evidence = FakeEvidenceRepo()
    executor = HiddenTestExecutor(runner=SetupFailingRunner(), evidence_repo=evidence)

    run = await executor.run(HiddenTestRequest(
        conv_id="pair-x", exercise_id=1, user_id="alice",
        code_snapshot="def f(): return 1", test_code="assert f() == 1",
        language="python", before_script="exit 3\n",
    ))

    assert run.status == "setup_error"
    # The marker must never be persisted in stored output.
    assert "__MIRA_SETUP_FAILED__" not in evidence.kwargs["stderr"]
