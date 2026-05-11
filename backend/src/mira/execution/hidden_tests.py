"""Private hidden-test execution helpers for pair-coding sessions."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from .base import CodeRunner
from .types import RunResult
from ..storage.evidence_repository import EvidenceRepository, HiddenTestRun


def build_python_hidden_test_script(solution_code: str, test_code: str) -> str:
    return (
        "# solution under test\n"
        + solution_code
        + "\n\n# hidden tests\n"
        + test_code
        + "\n"
    )


def build_bash_hidden_test_script(solution_code: str, test_code: str) -> str:
    return (
        "# solution under test\n"
        + solution_code
        + "\n\n# hidden tests\n"
        + test_code
        + "\n"
    )


def build_hidden_test_script(solution_code: str, test_code: str, language: str) -> str:
    if language == "python":
        return build_python_hidden_test_script(solution_code, test_code)
    if language == "bash":
        return build_bash_hidden_test_script(solution_code, test_code)
    raise ValueError(f"Unsupported hidden test language: {language}")


def hidden_test_status(result: RunResult) -> str:
    stderr = result.stderr.lower()
    if result.exit_code == 0:
        return "passed"
    if "code runner busy" in stderr:
        return "runner_error"
    if "timed out" in stderr or "timed out" in result.stdout.lower():
        return "timeout"
    return "failed"


def format_hidden_test_result(run: HiddenTestRun) -> str:
    if run.status == "passed":
        header = "Hidden tests passed."
    elif run.status == "runner_error":
        header = "Hidden tests could not run because the code runner is temporarily busy."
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


class HiddenTestExecutor:
    def __init__(self, *, runner: CodeRunner, evidence_repo: EvidenceRepository) -> None:
        self._runner = runner
        self._evidence_repo = evidence_repo

    async def run(self, request: HiddenTestRequest) -> HiddenTestRun:
        script = build_hidden_test_script(
            request.code_snapshot,
            request.test_code,
            request.language,
        )
        result = await self._runner.run(script, request.language, "")
        return await self._evidence_repo.create_hidden_test_run(
            run_uid=f"htr_{uuid4().hex}",
            conv_id=request.conv_id,
            exercise_id=request.exercise_id,
            user_id=request.user_id,
            code_snapshot=request.code_snapshot,
            test_code=request.test_code,
            stdout=result.stdout,
            stderr=result.stderr,
            exit_code=result.exit_code,
            status=hidden_test_status(result),
        )
