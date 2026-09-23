"""Mentor persona handlers: popup (inside an office-hours session) and standalone.

Both inject volatile context (learning brief, assignment status) into the final
user turn via ``with_session_context`` — never the system prompt — so the
persona prefix stays byte-identical across turns and prompt caching keeps
hitting (session 1's L3 fix). The standalone mentor's assignment *catalogue* is
the exception that proves the rule: it changes only when an assignment is
released or edited, so it belongs in the cached prefix (see
``course/assignment_catalogue.py``).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from ...course.assignment_catalogue import (
    RunAssignments,
    load_released_assignments,
    render_assignment_catalogue,
    render_assignment_status,
)
from ...llm.base import MaxTokensExceededError
from ...personas.sandbox_env import render_sandbox_env_block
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
    notify_tool_use,
    persist_preamble,
    persist_tool_cycle,
)

if TYPE_CHECKING:
    from ..chat_service import ChatService

logger = logging.getLogger(__name__)

# Opening-move sections in mentor_standalone_opening.md, chosen for the auto first
# turn from the conversation's opening state. Exactly one is rendered, into that
# turn's session context — never the system prompt: a section present on the
# greeting and gone afterwards changed the instructions, so turn 1 could not reuse
# the greeting's cache and re-wrote the whole prefix in every conversation.
# Kept in sync with the file via ``declared_sections`` in the handler test.
MENTOR_STANDALONE_OPENING_KEYS = {"first_meeting", "returning", "shared_exercises"}
# The popup persona's sections: the help policy for an exercise that targets no
# objective. Stable for the session, so it may live in the system prompt.
MENTOR_POPUP_SECTION_KEYS = {"untargeted_exercise"}
_SHARED_EXERCISE_MARKER = "[SHARED EXERCISE]"


async def _mentor_standalone_opening_sections(
    svc: "ChatService", conv_id: str, user_id: int | None
) -> set[str]:
    """Pick the opening section for a standalone mentor turn.

    Empty once the conversation has an assistant reply (the opening already
    happened). On the opening turn: ``shared_exercises`` when the conversation was
    seeded from a share, else ``returning`` when the student has prior mentor
    history, else ``first_meeting``. The section is rendered from
    ``mentor_standalone_opening.md`` into that turn's session context, never the
    system prompt (see ``MENTOR_STANDALONE_OPENING_KEYS``).
    """
    stored = await svc._repo.list_messages(conv_id)
    if any(m.role == "assistant" for m in stored):
        return set()
    if any(m.content.startswith(_SHARED_EXERCISE_MARKER) for m in stored):
        return {"shared_exercises"}
    has_history = False
    if user_id is not None:
        try:
            has_history = await svc._repo.has_any_mentor_messages(user_id)
        except Exception as exc:
            logger.error("mentor history lookup failed for %s: %s", conv_id, exc)
    return {"returning"} if has_history else {"first_meeting"}


async def build_mentor_context_parts(
    svc: "ChatService",
    user_id: int | None,
    *,
    brief_error_label: str,
    assignments: list[RunAssignments],
    now: datetime,
) -> list[str]:
    """Volatile per-turn context blocks shared by both mentor handlers.

    Builds the learning brief (for ``user_id``, when known) and the assignment
    status. Returned parts ride in the final user turn via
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
    status = render_assignment_status(assignments, now)
    if status:
        parts.append(status)
    return parts


async def _load_assignments(
    svc: "ChatService", run_slugs: list[str], now: datetime
) -> list[RunAssignments]:
    """The student's released assignments; empty (never raising) on any failure."""
    if svc._course_repo is None:
        return []
    # Without a learning-state service nothing resolved the runs, so the loader
    # applies the same published-else-sole-run rule itself.
    slugs = run_slugs if svc._learning_state_service is not None else None
    try:
        return await load_released_assignments(svc._course_repo, slugs, now)
    except Exception as exc:
        logger.error("Failed to load assignments for the mentor: %s", exc)
        return []


async def _resolve_course_run_slugs(svc: "ChatService", user_id: int | None) -> list[str]:
    """The course-run slug(s) to name in the mentor's ``<course_context>``.

    Uses the *resolving* lookup, not the evidence-only one: a student who has not
    been summarized yet has no evidence, and an empty block left the mentor to
    guess the slug its course tools require. Empty only when no learning-state
    service is wired or the deployment's runs are genuinely ambiguous. Errors are
    swallowed so a lookup hiccup never blocks the turn.
    """
    if not user_id or svc._learning_state_service is None:
        return []
    try:
        return await svc._learning_state_service.resolve_course_run_slugs(
            user_id=str(user_id)
        )
    except Exception as exc:
        logger.error("Failed to resolve course-run slugs: %s", exc)
        return []


def _opening_guidance_block(svc: "ChatService", template: str, sections: set[str]) -> str:
    """The auto first turn's instructions, as a per-turn context part."""
    body = svc._prompts.render(template, sections=sections).strip()
    return "<opening_guidance>\n" + body + "\n</opening_guidance>"


def _course_context_block(slugs: list[str]) -> str:
    """The <course_context> part naming the slug(s) the course tools expect."""
    if not slugs:
        return ""
    if len(slugs) == 1:
        body = (
            f"The student's course run slug is `{slugs[0]}`. Pass it as "
            "`course_run_slug` to the course-lookup tools — do not ask the student "
            "for it."
        )
    else:
        listed = ", ".join(f"`{s}`" for s in slugs)
        body = (
            f"The student is enrolled in these course runs (by slug): {listed}. "
            "Pass the relevant one as `course_run_slug` to the course-lookup tools "
            "— do not ask the student for it."
        )
    return "<course_context>\n" + body + "\n</course_context>"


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
        exercise_context, untargeted = await svc._build_popup_exercise_context(conv_id)
        current_code = svc._render_current_code(conv_id)
        # The "How to start" guidance applies only to the auto first turn (no
        # assistant reply yet). It rides in that turn's context rather than the
        # system prompt, so the prompt is the same before and after it.
        stored = await svc._repo.list_messages(conv_id)
        opening = not any(m.role == "assistant" for m in stored)
        sections: set[str] = set()
        # Stable for the session: it follows the exercise, not the turn.
        if untargeted:
            sections.add("untargeted_exercise")
        system = svc._prompts.render(
            persona.prompt_template,
            sections=sections,
            student_transcript=transcript,
            exercise_context=exercise_context,
            current_code=current_code,
        )
        session = await svc._repo.get_session(conv_id)
        parent_user_id = None
        if session is not None and session.parent_conv_id:
            parent_user_id = await svc._repo.get_session_owner(session.parent_conv_id)
            if parent_user_id is None:
                parent = await svc._repo.get_session(session.parent_conv_id)
                parent_user_id = parent.user_id if parent is not None else None
        now = datetime.now(timezone.utc)
        assignments = await _load_assignments(
            svc, await _resolve_course_run_slugs(svc, parent_user_id), now
        )
        context_parts = await build_mentor_context_parts(
            svc, parent_user_id, brief_error_label="Failed to build popup learning brief",
            assignments=assignments, now=now,
        )
        if opening:
            context_parts.append(_opening_guidance_block(svc, "mentor_popup_opening", set()))
        history = with_session_context(history, context_parts)

        popup_tools = MentorPopupToolExecutor(course_repo=svc._course_repo)
        stream = ReplyStream(svc._broadcast, conv_id, "Mentor")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system, messages=history,
                tools=MENTOR_POPUP_TOOLS,
                tool_executor=popup_tools.execute,
                cache=True,
                user_id=user_id,
                label="mentor",
                conv_id=conv_id,
                on_delta=stream.on_delta,
                on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
                on_tool_cycle=lambda tu, tr: persist_tool_cycle(svc, conv_id, tu, tr),
                on_tool_use=lambda name: notify_tool_use(svc, conv_id, name),
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Mentor")


async def _sandbox_env_block(svc) -> str:
    """Describe the usable sandbox images, for the mentor's system prompt.

    Best-effort: with no image repository wired, or none reachable, the block is
    empty and the prompt simply says nothing about the environment rather than
    failing the turn.
    """
    repo = getattr(svc, "_image_repo", None)
    if repo is None:
        return ""
    try:
        return render_sandbox_env_block(await repo.list_ready())
    except Exception as exc:
        logger.warning("could not build the sandbox environment block: %s", exc)
        return ""


class MentorStandaloneHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return MENTOR_STANDALONE_TOOLS

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        persona = svc._personas.resolve(conv_id)
        personality_block = await svc._load_personality_block(conv_id)
        name_block = mentor_student_name_block(
            svc._session_preferred_name.get(conv_id)
        )
        # The authenticated caller's id (threaded in) keys storage, the daily
        # cap, and auto-title — falling back to the joined owner when the
        # caller is unattributed (e.g. local/test paths without a user).
        if user_id is None:
            user_id = svc._session_uid(conv_id)
        opening = await _mentor_standalone_opening_sections(svc, conv_id, user_id)
        # The standalone session has no exercise binding, so resolve the student's
        # course run(s) from their learning evidence and surface the slug. Without
        # this the mentor has to guess the slug its course tools require (and fails).
        course_slugs = await _resolve_course_run_slugs(svc, user_id)
        now = datetime.now(timezone.utc)
        assignments = await _load_assignments(svc, course_slugs, now)
        # The mentor writes starter_code and before_script, so it must know what
        # the sandbox provides. It is told the manager-authored description and
        # package tags, never the Dockerfile — see personas/sandbox_env.py. The
        # block is session-stable, so it rides in the cached prompt prefix.
        system = svc._prompts.render(
            persona.prompt_template,
            sections=set(),
            personality_description=personality_block,
            student_name_block=name_block,
            sandbox_env_block=await _sandbox_env_block(svc),
            assignment_catalogue=render_assignment_catalogue(assignments),
        )
        context_parts = await build_mentor_context_parts(
            svc, user_id, brief_error_label="Failed to build mentor learning brief",
            assignments=assignments, now=now,
        )
        if opening:
            context_parts.append(
                _opening_guidance_block(svc, "mentor_standalone_opening", opening)
            )
        default_course_run_slug = course_slugs[0] if len(course_slugs) == 1 else None
        course_block = _course_context_block(course_slugs)
        if course_block:
            context_parts.append(course_block)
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
            default_course_run_slug=default_course_run_slug,
            optout_repo=svc._optout_repo,
            config_repo=svc._config_repo,
            image_repo=svc._image_repo,
        )

        stream = ReplyStream(svc._broadcast, conv_id, "Mentor")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system, messages=history,
                tools=MENTOR_STANDALONE_TOOLS,
                tool_executor=standalone_tools.execute,
                cache=True,
                user_id=user_id,
                label="mentor_standalone",
                conv_id=conv_id,
                on_delta=stream.on_delta,
                on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
                on_tool_cycle=lambda tu, tr: persist_tool_cycle(svc, conv_id, tu, tr),
                on_tool_use=lambda name: notify_tool_use(svc, conv_id, name),
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Mentor")
        # Fire auto-title after the very first exchange. Count visible, non-tool
        # user turns so tool_use/tool_result plumbing rows (hidden, content_json)
        # and preamble messages from this turn don't throw off the gate.
        all_messages = await svc._repo.list_messages(conv_id)
        visible_user_turns = [
            m for m in all_messages
            if m.role == "user" and not m.hidden and m.content_json is None
        ]
        if len(visible_user_turns) == 1:
            spawn(
                svc._generate_auto_title(
                    conv_id, all_messages, user_id=user_id
                )
            )
