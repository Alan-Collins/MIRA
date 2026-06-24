"""Assessor (test-out) tools.

The assessor conducts a strict assessment but never writes the learning profile.
Its one tool, ``submit_for_assessment``, invokes the *independent* extraction
pipeline over the session transcript and reports back the verdict the pipeline
reached — the assessor only relays it."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from ...storage.base import ConversationRepository
from ...storage.course_repository import CourseObjective
from ...storage.evidence_repository import EvidenceRepository
from ...ws.protocol import AssessmentStatus

if TYPE_CHECKING:
    from ...learning.state_service import LearningStateService
    from ...summarization.summarizer import Summarizer

Broadcast = Callable[[str, Any], Awaitable[None]]

logger = logging.getLogger(__name__)


SUBMIT_FOR_ASSESSMENT_TOOL: dict = {
    "name": "submit_for_assessment",
    "description": (
        "Submit the completed assessment for independent grading and get the official "
        "verdict. Call this only after you have probed every success criterion and given "
        "the student a fair chance on each. You do not decide the outcome yourself — this "
        "returns the verdict, which you then relay to the student."
    ),
    "input_schema": {"type": "object", "properties": {}},
}

ASSESSOR_TOOLS: list[dict] = [SUBMIT_FOR_ASSESSMENT_TOOL]


class AssessorToolExecutor:
    """Executes ``submit_for_assessment`` for one test-out session."""

    def __init__(
        self,
        *,
        conv_id: str,
        user_id: int | None,
        objective: CourseObjective | None,
        summarizer: "Summarizer | None",
        conv_repo: ConversationRepository,
        evidence_repo: EvidenceRepository | None,
        state_service: "LearningStateService | None" = None,
        broadcast: Broadcast | None = None,
    ) -> None:
        self._conv_id = conv_id
        self._user_id = user_id
        self._objective = objective
        self._summarizer = summarizer
        self._repo = conv_repo
        self._evidence_repo = evidence_repo
        self._state_service = state_service
        self._broadcast = broadcast

    async def execute(self, tool_name: str, tool_input: dict) -> str:
        if tool_name != "submit_for_assessment":
            return "Error: unknown tool."
        return await self._submit()

    async def _emit_status(self, state: str) -> None:
        if self._broadcast is None:
            return
        await self._broadcast(
            self._conv_id,
            AssessmentStatus(conv_id=self._conv_id, state=state),
        )

    async def _submit(self) -> str:
        if self._summarizer is None or self._evidence_repo is None or self._objective is None:
            return json.dumps({"error": "assessment_unavailable"})
        # Signal that grading has begun so the client shows an "assessing"
        # indicator while the pipeline runs; always cleared in the finally.
        await self._emit_status("running")
        try:
            messages = await self._repo.list_messages(self._conv_id)
            # The independent test-out extraction (kind="testout") scores the
            # transcript against the objective's hidden criteria and writes the
            # evidence event; we only read the verdict back.
            await self._summarizer.run_pipeline(
                self._conv_id, self._user_id, "testout", messages
            )
            # Advance the watermark so the end-of-session pipeline doesn't
            # re-extract the same turns.
            if messages:
                await self._repo.set_last_summarized_message_id(
                    self._conv_id, max(m.id for m in messages)
                )
            # Refresh the student's derived objective state so the just-written
            # evidence (e.g. a `partial` on a non-pass — the criteria they did
            # demonstrate) surfaces in My Skills and the mentor view. The
            # pipeline only appends immutable events; nothing else recomputes
            # `student_objective_states` for a test-out otherwise.
            if self._state_service is not None and self._user_id is not None:
                await self._state_service.derive_for_student(
                    user_id=str(self._user_id),
                    course_run_id=self._objective.course_run_id,
                )
            events = await self._evidence_repo.list_events(conv_id=self._conv_id)
            target = [e for e in events if e.objective_id == self._objective.id]
            latest = target[-1] if target else None
            # Pass iff the objective ROLLS UP to mastered after this session — i.e.
            # every criterion (those proven earlier plus those proven now) is
            # mastered. A single mastered criterion among still-unmastered ones is
            # not a pass, so we read the derived objective state rather than any
            # individual event's status.
            objective_state = (
                await self._evidence_repo.get_objective_state(
                    user_id=str(self._user_id),
                    course_run_id=self._objective.course_run_id,
                    objective_id=self._objective.id,
                )
                if self._user_id is not None
                and self._objective.course_run_id is not None
                else None
            )
            passed = (
                objective_state is not None
                and objective_state.current_status == "mastered"
            )
            return json.dumps(
                {
                    "objective": self._objective.slug,
                    "verdict": "passed" if passed else "not_passed",
                    "status": latest.status if latest is not None else "insufficient_evidence",
                    "detail": (
                        latest.interpretation
                        if latest is not None
                        else "No assessable evidence was extracted from the session."
                    ),
                }
            )
        except Exception as exc:
            logger.error("submit_for_assessment failed for %s: %s", self._conv_id, exc)
            return json.dumps({"error": "assessment_failed"})
        finally:
            await self._emit_status("done")
