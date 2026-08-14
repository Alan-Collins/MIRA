"""Persona-handler protocol and the per-dispatch context.

A handler owns the full turn flow for one persona kind: build the system prompt,
decide the tools, call the LLM with a streaming bridge, and handle the reply.
Handlers are stateless — everything they need comes off the
:class:`DispatchContext`, whose ``svc`` is the ChatService that holds the repos,
LLM client, connection broadcast, and shared helpers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...storage.base import Message
from ...ws.protocol import ServerChatMessage, SystemMessage
from ..streaming import ReplyStream

if TYPE_CHECKING:
    from ..chat_service import ChatService


# Single source for the user-facing notice when a reply hits the output cap.
# Shared by every handler so the wording can't drift between personas.
_TOO_LONG_NOTICE = (
    "The AI response was too long and could not be processed. Please try again."
)


# User-facing copy for the in-chat notice shown each time a persona invokes a
# tool ("using <tool_name> to <description>"). MIRA is deliberately open about
# how it works, so we surface the raw tool name plus a plain-language, second-
# person description. Keep descriptions short — they render in the small
# centred system pill. A tool absent from this map shows no notice.
TOOL_NOTICES: dict[str, str] = {
    # Pair coding / broken code
    "run_hidden_tests": "privately check your current code against the exercise's hidden tests",
    # Mentor (popup + standalone)
    "get_material_section": "pull up the exact wording from a section of your course material",
    # Mentor standalone
    "create_exercise": "build a custom practice exercise for you",
    "get_exercise_authoring_guide": "review the guidelines for designing an exercise",
    "set_student_name": "save your preferred name for future sessions",
    "list_student_exercises": "look up your exercise history",
    "get_exercise_summary": "review the summary of one of your past sessions",
    "get_exercise_code": "retrieve the code you wrote in a past exercise",
    "get_student_learning_brief": "review a brief of your current learning progress",
    "get_objective_history": "review your progress history on a learning objective",
    "get_recent_learning_evidence": "review your recent learning activity",
    "get_objectives_overview": "review the course's objective map and your progress",
    "get_current_course_context": "check the currently available course materials and assignments",
    "get_objective_summary": "review how the course materials teach a specific objective",
    "get_objective_material": "find the course-material sections for a learning objective",
    "get_objective_excerpt": "pull up the exact course-material passages for a learning objective",
    "get_assignment_context": "look up the details of a course assignment",
    "flag_learning_signal": "mark this conversation to be recorded toward your learning profile",
    "list_mentor_sessions": "look up your past mentor conversations",
    "get_session_summary": "review the summary of one of your past sessions",
    "get_session_transcript": "read the transcript of one of your past sessions",
    "list_exercise_sessions": "look up which sessions you have for an exercise",
    "get_exercise_session_detail": "look over what you worked on in that exercise",
}

# Tools deliberately surfaced through their own dedicated UI rather than a
# generic tool-use notice, so they stay out of TOOL_NOTICES on purpose. Listed
# here so the mapping-completeness test can tell "exempt" from "forgotten".
NOTICE_EXEMPT_TOOLS: frozenset[str] = frozenset({
    "unlock_editor",          # drives the EditorUnlocked event + its own UI effect
    "submit_for_assessment",  # drives the AssessmentStatus (running/done) indicator
})


async def notify_tool_use(svc: "ChatService", conv_id: str, tool_name: str) -> None:
    """Broadcast the in-chat "using <tool>" notice for a persona's tool call.

    Looks the tool up in :data:`TOOL_NOTICES`; unmapped tools (including the
    deliberately exempt ones) stay silent rather than leaking a raw name. The
    notice is live-only — broadcast, never persisted — so it does not replay on
    resume, matching the existing "Opened mentor chat" notice.
    """
    description = TOOL_NOTICES.get(tool_name)
    if description is None:
        return
    await svc._broadcast(
        conv_id, SystemMessage(content=f"using {tool_name} to {description}")
    )


@dataclass
class DispatchContext:
    svc: "ChatService"
    conv_id: str
    history: list[dict]
    user_id: int | None


async def notify_too_long(svc: "ChatService", conv_id: str, stream: ReplyStream) -> None:
    """Close a half-streamed bubble and post the standard 'response too long' notice."""
    await stream.end()
    await svc._broadcast(conv_id, SystemMessage(content=_TOO_LONG_NOTICE))


async def persist_preamble(
    svc: "ChatService", conv_id: str, stream: ReplyStream, text: str
) -> None:
    """Finalize and persist a tool-use preamble as its own assistant message.

    Called when a tool-using persona streamed text ("Let me run the tests…")
    before making a tool call: keep that bubble on screen (``commit_segment``)
    and persist it so the user sees what the AI said. Blank preambles are
    ignored. The post-tool reply streams into a fresh bubble afterwards.
    """
    if not text.strip():
        return
    await stream.commit_segment()
    await svc._repo.append_message(conv_id, "assistant", text)


async def persist_tool_cycle(
    svc: "ChatService",
    conv_id: str,
    tool_use_blocks: list,
    tool_results: list,
) -> None:
    """Persist one tool round-trip as structured, hidden rows.

    The assistant ``tool_use`` blocks and the ``tool_result`` blocks are stored
    in ``content_json`` (text stays empty — any visible preamble is its own row
    via :func:`persist_preamble`). They are hidden from the UI/transcripts but
    replayed into the LLM history each turn, so the whole tool exchange stays in
    the cached prompt prefix instead of being rebuilt from scratch.
    """
    await svc._repo.append_message(
        conv_id, "assistant", "", hidden=True,
        content_json=json.dumps(tool_use_blocks),
    )
    await svc._repo.append_message(
        conv_id, "user", "", hidden=True,
        content_json=json.dumps(tool_results),
    )


async def finalize_reply(
    svc: "ChatService", conv_id: str, stream: ReplyStream, reply: str, sender: str
) -> Message:
    """Persist a plain-text assistant reply, falling back to ServerChatMessage.

    For personas whose reply is plain text: append it, and if nothing streamed
    (``stream.end`` returns False) broadcast the legacy ServerChatMessage so the
    client still renders the bubble. Returns the persisted message.
    """
    msg = await svc._repo.append_message(conv_id, "assistant", reply)
    if not await stream.end(ts=msg.ts):
        await svc._broadcast(
            conv_id,
            ServerChatMessage(conv_id=conv_id, sender=sender, content=reply),
        )
    return msg


class PersonaHandler:
    """Strategy object for one persona kind. Stateless; built once at startup."""

    def tool_schemas(self) -> list[dict]:
        """The tool schemas this persona may offer (persona-static, maximal set)."""
        return []

    async def dispatch(self, ctx: DispatchContext) -> None:
        raise NotImplementedError
