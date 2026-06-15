"""Mentor persona handlers: popup (inside an office-hours session) and standalone.

Both inject volatile context (learning brief, active assignment) into the final
user turn via ``with_session_context`` — never the system prompt — so the
persona prefix stays byte-identical across turns and prompt caching keeps
hitting (session 1's L3 fix).
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ...course.active_assignment_policies import render_active_assignment_block
from ...llm.anthropic_client import MaxTokensExceededError
from ...tasks import spawn
from ..prompt_context import with_session_context
from ..streaming import ReplyStream
from ..tools.mentor import (
    MENTOR_POPUP_TOOLS,
    MENTOR_STANDALONE_TOOLS,
    MentorPopupToolExecutor,
    MentorStandaloneToolExecutor,
    mentor_student_name_block,
)
from .base import (
    DispatchContext,
    PersonaHandler,
    finalize_reply,
    notify_too_long,
    persist_preamble,
)

if TYPE_CHECKING:
    from ..chat_service import ChatService

logger = logging.getLogger(__name__)


async def build_mentor_context_parts(
    svc: "ChatService", user_id: int | None, *, brief_error_label: str
) -> list[str]:
    """Volatile per-turn context blocks shared by both mentor handlers.

    Builds the learning brief (for ``user_id``, when known) and the active
    assignment block. Returned parts ride in the final user turn via
    ``with_session_context`` so the cacheable system prefix stays stable.
    """
    parts: list[str] = []
    if user_id and svc._learning_state_service is not None:
        try:
            brief = await svc._learning_state_service.format_learning_brief(
                user_id=user_id
            )
            parts.append(
                "<current_learning_brief>\n"
                f"{brief}\n"
                "</current_learning_brief>"
            )
        except Exception as exc:
            logger.error("%s: %s", brief_error_label, exc)
    active = await svc._active_assignment_for_student()
    if active is not None:
        assignment, is_pre_due = active
        addendum = (
            assignment.pre_due_help_policy if is_pre_due
            else assignment.post_due_help_policy
        ) or None
        parts.append(render_active_assignment_block(
            assignment_slug=assignment.slug,
            due_at=assignment.due_at or "",
            is_pre_due=is_pre_due,
            manager_addendum=addendum,
        ))
    return parts


class MentorPopupHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return MENTOR_POPUP_TOOLS

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        persona = svc._personas.resolve(conv_id)
        transcript = await svc._render_student_transcript(conv_id)
        exercise_context = await svc._build_popup_exercise_context(conv_id)
        system = svc._prompts.render(
            persona.prompt_template,
            student_transcript=transcript,
            exercise_context=exercise_context,
        )
        session = await svc._repo.get_session(conv_id)
        parent_user_id = None
        if session is not None and session.parent_conv_id:
            parent_user_id = await svc._repo.get_session_owner(session.parent_conv_id)
            if parent_user_id is None:
                parent = await svc._repo.get_session(session.parent_conv_id)
                parent_user_id = parent.user_id if parent is not None else None
        context_parts = await build_mentor_context_parts(
            svc, parent_user_id, brief_error_label="Failed to build popup learning brief"
        )
        history = with_session_context(history, context_parts)

        popup_tools = MentorPopupToolExecutor(course_repo=svc._course_repo)
        stream = ReplyStream(svc._broadcast, conv_id, "Mentor")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system, messages=history,
                tools=MENTOR_POPUP_TOOLS,
                tool_executor=popup_tools.execute,
                model=await svc._model_for("mentor_model"),
                cache=True,
                user_id=user_id,
                label="mentor",
                on_delta=stream.on_delta,
                on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Mentor")


class MentorStandaloneHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return MENTOR_STANDALONE_TOOLS

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        persona = svc._personas.resolve(conv_id)
        personality_block = await svc._load_personality_block()
        name_block = mentor_student_name_block(
            svc._session_preferred_name.get(conv_id)
        )
        system = svc._prompts.render(
            persona.prompt_template,
            personality_description=personality_block,
            student_name_block=name_block,
        )
        # The authenticated caller's id (threaded in) keys storage, the daily
        # cap, and auto-title — falling back to the joined owner when the
        # caller is unattributed (e.g. local/test paths without a user).
        if user_id is None:
            user_id = svc._session_uid(conv_id)
        context_parts = await build_mentor_context_parts(
            svc, user_id, brief_error_label="Failed to build mentor learning brief"
        )
        history = with_session_context(history, context_parts)

        standalone_tools = MentorStandaloneToolExecutor(
            conv_id=conv_id,
            user_id=user_id,
            owner_uid=svc._session_uid(conv_id),
            exercise_repo=svc._exercise_repo,
            profile_repo=svc._profile_repo,
            conv_repo=svc._repo,
            user_repo=svc._user_repo,
            evidence_repo=svc._evidence_repo,
            course_repo=svc._course_repo,
            learning_state_service=svc._learning_state_service,
            llm=svc._llm,
            prompts=svc._prompts,
            broadcast=svc._broadcast,
            set_preferred_name=lambda name: svc._session_preferred_name.update(
                {conv_id: name}
            ),
            runner=svc._runner,
        )

        stream = ReplyStream(svc._broadcast, conv_id, "Mentor")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system, messages=history,
                tools=MENTOR_STANDALONE_TOOLS,
                tool_executor=standalone_tools.execute,
                model=await svc._model_for("mentor_model"),
                cache=True,
                user_id=user_id,
                label="mentor_standalone",
                on_delta=stream.on_delta,
                on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Mentor")
        # Fire auto-title after the very first exchange (1 user + 1 assistant message).
        all_messages = await svc._repo.list_messages(conv_id)
        if len(all_messages) == 2:
            spawn(
                svc._generate_auto_title(
                    conv_id, all_messages, user_id=user_id
                )
            )
