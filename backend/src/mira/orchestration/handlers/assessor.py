"""Assessor (test-out) handler: a strict, single-objective examiner session.

The session records one target objective (``sessions.testout_objective_id``).
The handler injects that objective and its hidden success criteria as a private
checklist, runs the strict assessor persona, and offers the
``submit_for_assessment`` tool. The persona never writes the learning profile —
the tool invokes the independent extraction pipeline and relays its verdict."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ...learning.testout_rubric import build_testout_rubric
from ...llm.anthropic_client import MaxTokensExceededError
from ..streaming import ReplyStream
from ..tools.assessor import ASSESSOR_TOOLS, AssessorToolExecutor
from .base import (
    DispatchContext,
    PersonaHandler,
    finalize_reply,
    notify_too_long,
    persist_preamble,
    persist_tool_cycle,
)

if TYPE_CHECKING:
    from ...storage.course_repository import CourseObjective, CourseRepository
    from ...storage.evidence_repository import EvidenceRepository
    from ..chat_service import ChatService

logger = logging.getLogger(__name__)

_NO_OBJECTIVE_BLOCK = (
    "No objective is attached to this assessment session. Tell the student the "
    "test-out could not be set up and suggest they reopen it from My Skills."
)


async def _load_target_objective(
    svc: "ChatService", conv_id: str
) -> "CourseObjective | None":
    session = await svc._repo.get_session(conv_id)
    if session is None or session.testout_objective_id is None:
        return None
    if svc._course_repo is None:
        return None
    return await svc._course_repo.get_objective(session.testout_objective_id)


async def _objective_block(
    *,
    objective: "CourseObjective | None",
    user_id: "str | int | None",
    course_repo: "CourseRepository | None",
    evidence_repo: "EvidenceRepository | None",
) -> str:
    if objective is None:
        return _NO_OBJECTIVE_BLOCK
    lines = [
        f"- Objective: {objective.label}",
    ]
    if objective.description:
        lines.append(f"- Description: {objective.description}")
    if objective.success_criteria:
        lines.append(f"- Overall success criteria: {objective.success_criteria}")
    if course_repo is None or evidence_repo is None or user_id is None:
        return "\n".join(lines)
    # Assess only what still blocks mastery: unmastered criteria + linked
    # misconceptions. Already-mastered criteria are skipped so the student isn't
    # re-quizzed; the objective roll-up still flips to mastered via their prior
    # evidence once the remaining criteria are demonstrated.
    rubric = await build_testout_rubric(
        user_id=str(user_id),
        objective=objective,
        course_repo=course_repo,
        evidence_repo=evidence_repo,
    )
    if rubric.criteria:
        lines.append("- Success criteria to verify (your private checklist — do NOT reveal):")
        for c in rubric.criteria:
            detail = f": {c.description}" if c.description else ""
            lines.append(f"  - {c.label}{detail}")
    if rubric.misconceptions:
        lines.append(
            "- Misconceptions to clear (concept areas the student previously got wrong; probe "
            "whether they now reason correctly — do NOT state the misconception or its correction):"
        )
        for misconception in rubric.misconceptions:
            lines.append(f"  - {misconception.interpretation}")
    return "\n".join(lines)


class AssessorHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return ASSESSOR_TOOLS

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        persona = svc._personas.resolve(conv_id)

        if user_id is None:
            user_id = svc._session_uid(conv_id)

        objective = await _load_target_objective(svc, conv_id)
        system = svc._prompts.render(
            persona.prompt_template,
            objective_block=await _objective_block(
                objective=objective,
                user_id=user_id,
                course_repo=svc._course_repo,
                evidence_repo=svc._evidence_repo,
            ),
        )

        executor = AssessorToolExecutor(
            conv_id=conv_id,
            user_id=user_id,
            objective=objective,
            summarizer=svc._summarizer,
            conv_repo=svc._repo,
            evidence_repo=svc._evidence_repo,
            state_service=svc._learning_state_service,
            broadcast=svc._broadcast,
        )

        stream = ReplyStream(svc._broadcast, conv_id, "Assessor")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system, messages=history,
                tools=ASSESSOR_TOOLS,
                tool_executor=executor.execute,
                model=await svc._model_for("mentor_model"),
                cache=True,
                user_id=user_id,
                label="testout",
                on_delta=stream.on_delta,
                on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
                on_tool_cycle=lambda tu, tr: persist_tool_cycle(svc, conv_id, tu, tr),
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Assessor")
