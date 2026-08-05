"""Private hidden-test execution helpers for pair-coding sessions.

A "passed" verdict requires a server-generated sentinel in stdout in addition
to exit code 0. The sentinel is emitted only after the test code has run
successfully, so a solution that exits 0 before the tests (``sys.exit(0)`` /
``exit 0``) cannot fake a pass. The nonce is generated per run and never shown
to the student or the persona, and the sentinel line is stripped from stored
stdout. (A student who reads the running script from inside the sandbox can
still extract the nonce — accepted residual risk for a practice tool.)
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from uuid import uuid4

from .base import CodeRunner
from .types import RunResult, is_setup_failure, strip_setup_marker
from ..storage.evidence_repository import EvidenceRepository, HiddenTestRun

_SENTINEL_PREFIX = "__MIRA_HIDDEN_OK_"


def generate_nonce() -> str:
    return secrets.token_hex(16)


def sentinel_for(nonce: str) -> str:
    return f"{_SENTINEL_PREFIX}{nonce}"


def strip_sentinel(text: str, nonce: str) -> str:
    sentinel = sentinel_for(nonce)
    lines = [line for line in text.splitlines(keepends=True) if sentinel not in line]
    return "".join(lines)


def build_python_hidden_test_script(solution_code: str, test_code: str, nonce: str) -> str:
    return (
        "# solution under test\n"
        + solution_code
        + "\n\n# hidden tests\n"
        + test_code
        + f"\n\nprint({sentinel_for(nonce)!r})\n"
    )


def build_bash_hidden_test_script(solution_code: str, test_code: str, nonce: str) -> str:
    # Capture the test section's exit status before emitting the sentinel so
    # the echo cannot mask a failing final test command, then re-raise it.
    return (
        "# solution under test\n"
        + solution_code
        + "\n\n# hidden tests\n"
        + test_code
        + "\n__mira_status=$?\n"
        + f'if [ "$__mira_status" -eq 0 ]; then echo {sentinel_for(nonce)!r}; fi\n'
        + "exit $__mira_status\n"
    )


def build_hidden_test_script(solution_code: str, test_code: str, language: str, *, nonce: str) -> str:
    if language == "python":
        return build_python_hidden_test_script(solution_code, test_code, nonce)
    if language == "bash":
        return build_bash_hidden_test_script(solution_code, test_code, nonce)
    raise ValueError(f"Unsupported hidden test language: {language}")


def hidden_test_status(result: RunResult, *, nonce: str) -> str:
    stderr = result.stderr.lower()
    if "code runner busy" in stderr:
        return "runner_error"
    if is_setup_failure(result):
        return "setup_error"
    if "timed out" in stderr or "timed out" in result.stdout.lower():
        return "timeout"
    if result.exit_code == 0 and sentinel_for(nonce) in result.stdout:
        return "passed"
    return "failed"


def format_hidden_test_result(run: HiddenTestRun) -> str:
    if run.status == "passed":
        header = "Hidden tests passed."
    elif run.status == "runner_error":
        header = "Hidden tests could not run because the code runner is temporarily busy."
    elif run.status == "setup_error":
        header = (
            "Hidden tests could not run because the exercise's sandbox setup failed. "
            "This is an exercise configuration problem, not a fault in the student's code."
        )
    elif run.status == "timeout":
        header = "Hidden tests timed out."
    else:
        header = "Hidden tests failed."
    parts = [header, f"Exit code: {run.exit_code}"]
    if run.stdout:
        parts.append("Stdout:\n" + run.stdout)
    if run.stderr:
        parts.append("Stderr:\n" + run.stderr)
    return "\n\n".join(parts)


@dataclass(frozen=True)
class HiddenTestRequest:
    conv_id: str
    exercise_id: int
    user_id: str | None
    code_snapshot: str
    test_code: str
    language: str
    before_script: str | None = None
    data_files: list[tuple[str, str]] | None = None
    mem_limit_mb: int | None = None
    timeout_s: int | None = None
    # Tag of the exercise's sandbox image. Hidden tests must run in the same
    # environment as the student's code, or a test importing a package the
    # image provides would fail for the wrong reason.
    image: str | None = None


class HiddenTestExecutor:
    def __init__(self, *, runner: CodeRunner, evidence_repo: EvidenceRepository) -> None:
        self._runner = runner
        self._evidence_repo = evidence_repo

    async def run(self, request: HiddenTestRequest) -> HiddenTestRun:
        nonce = generate_nonce()
        script = build_hidden_test_script(
            request.code_snapshot,
            request.test_code,
            request.language,
            nonce=nonce,
        )
        run_kwargs: dict = {}
        if request.before_script:
            run_kwargs["before_script"] = request.before_script
        if request.data_files:
            run_kwargs["data_files"] = request.data_files
        if request.mem_limit_mb is not None:
            run_kwargs["mem_limit_mb"] = request.mem_limit_mb
        if request.timeout_s is not None:
            run_kwargs["timeout_s"] = request.timeout_s
        if request.image:
            run_kwargs["image"] = request.image
        result = await self._runner.run(script, request.language, "", **run_kwargs)
        return await self._evidence_repo.create_hidden_test_run(
            run_uid=f"htr_{uuid4().hex}",
            conv_id=request.conv_id,
            exercise_id=request.exercise_id,
            user_id=request.user_id,
            code_snapshot=request.code_snapshot,
            test_code=request.test_code,
            stdout=strip_setup_marker(strip_sentinel(result.stdout, nonce)),
            stderr=strip_setup_marker(strip_sentinel(result.stderr, nonce)),
            exit_code=result.exit_code,
            status=hidden_test_status(result, nonce=nonce),
        )
