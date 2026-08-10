"""Pair-coding / broken-code hidden-test tool.

The ``run_hidden_tests`` tool privately runs the exercise's hidden functional
tests against the current code snapshot. It is offered to ``pair_coder`` and
``broken_code`` sessions whose exercise carries ``hidden_tests`` (and only when
evidence persistence is wired).
"""

from __future__ import annotations

import logging

from ...execution.base import CodeRunner
from ...execution.hidden_tests import (
    HiddenTestExecutor,
    HiddenTestRequest,
    format_hidden_test_result,
)
from ...storage.base import ConversationRepository
from ...exercise.file_service import build_run_kwargs, resolved_data_files
from ...storage.evidence_repository import EvidenceRepository
from ...storage.exercise_repository import Exercise

logger = logging.getLogger(__name__)

# Hidden breadcrumb message appended when the coach unlocks the broken-code
# editor. It is the persistent source of truth for the unlocked state (survives
# reconnects/restarts) but is kept out of the chat display and the LLM context.
EDITOR_UNLOCKED_MARKER = "[EDITOR UNLOCKED]"

RUN_HIDDEN_TESTS_TOOL: dict = {
    "name": "run_hidden_tests",
    "description": (
        "Privately run the exercise's hidden functional tests against the current code snapshot. "
        "Use this only when you need a private correctness signal to guide the student. "
        "Do not quote hidden test code or raw hidden output to the student; use the result to "
        "decide what hint, debugging question, or encouragement to give next."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}

UNLOCK_EDITOR_TOOL: dict = {
    "name": "unlock_editor",
    "description": (
        "Broken-code only. Grant the student edit/run access to the code. The editor stays "
        "locked until you call this, so the student cannot change or run the code beforehand. "
        "Call it only once their diagnosis is sound — intended behavior and bug correct and a "
        "plausible fix that follows from them. Do not call it for a vague, partial, or wrong "
        "diagnosis. This is irreversible for the session."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}


def has_hidden_test_tool(
    exercise: Exercise | None, *, evidence_repo: EvidenceRepository | None
) -> bool:
    """True when the session should offer ``run_hidden_tests``."""
    return (
        exercise is not None
        and exercise.kind in ("pair_coding", "broken_code")
        and bool(exercise.hidden_tests)
        and evidence_repo is not None
    )


class PairToolExecutor:
    """Runs ``run_hidden_tests`` for pair_coding / broken_code sessions."""

    def __init__(
        self,
        *,
        runner: CodeRunner,
        evidence_repo: EvidenceRepository | None,
        conv_repo: ConversationRepository,
        file_store=None,
        image_repo=None,
    ) -> None:
        self._runner = runner
        self._evidence_repo = evidence_repo
        self._repo = conv_repo
        self._file_store = file_store
        self._image_repo = image_repo

    async def execute(
        self,
        *,
        conv_id: str,
        user_id: int | None,
        exercise: Exercise | None,
        code_state_fallback: tuple[str, str] | None,
        tool_name: str,
        tool_input: dict,
    ) -> str:
        if tool_name != "run_hidden_tests":
            return "Error: unknown tool."
        if not has_hidden_test_tool(exercise, evidence_repo=self._evidence_repo) or exercise is None:
            return "Error: hidden tests are not available for this session."
        if self._evidence_repo is None:
            return "Error: hidden test persistence is not available."

        language = exercise.starter_code_language or "python"
        if language not in ("python", "bash"):
            return f"Error: unsupported hidden test language: {language}."

        snapshot = await self._repo.get_code_snapshot(conv_id)
        if snapshot is None:
            snapshot = code_state_fallback
        if snapshot is not None and snapshot[0] != language:
            return (
                "Error: current code language does not match the hidden test language "
                f"({snapshot[0]} vs {language})."
            )
        code_snapshot = snapshot[1] if snapshot is not None else (exercise.starter_code or "")
        if not code_snapshot.strip():
            return "Error: no code snapshot is available to test yet."

        data_files = (
            await resolved_data_files(exercise, self._file_store)
            if self._file_store is not None
            else None
        )
        # Same sandbox as the student's own runs, so a test that imports one of
        # the image's packages passes or fails for the right reason.
        run_kwargs = await build_run_kwargs(exercise, None, self._image_repo)
        try:
            run = await HiddenTestExecutor(
                runner=self._runner,
                evidence_repo=self._evidence_repo,
            ).run(
                HiddenTestRequest(
                    conv_id=conv_id,
                    exercise_id=exercise.id,
                    user_id=user_id,
                    code_snapshot=code_snapshot,
                    test_code=exercise.hidden_tests or "",
                    language=language,
                    before_script=exercise.before_script,
                    data_files=data_files or None,
                    mem_limit_mb=run_kwargs.get("mem_limit_mb"),
                    timeout_s=exercise.run_timeout_s,
                    image=run_kwargs.get("image"),
                )
            )
        except Exception as exc:
            logger.exception("hidden test tool failed for %s", conv_id)
            return f"Error: failed to run hidden tests — {exc}"
        return format_hidden_test_result(run)
