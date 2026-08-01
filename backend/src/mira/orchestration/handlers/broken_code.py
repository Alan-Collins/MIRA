"""Broken-code debugging-coach persona handler (plain-text replies).

Always offers ``unlock_editor`` — it is the only way a session's editor ever
opens. The private ``run_hidden_tests`` tool is gated on the exercise actually
carrying hidden tests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ...llm.base import MaxTokensExceededError
from ..streaming import ReplyStream
from ..tools.pair import RUN_HIDDEN_TESTS_TOOL, UNLOCK_EDITOR_TOOL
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
    from ...storage.exercise_repository import Exercise
    from ..chat_service import ChatService

BROKEN_CODE_TOOLS = [RUN_HIDDEN_TESTS_TOOL, UNLOCK_EDITOR_TOOL]


def tools_for_session(svc: "ChatService", exercise: "Exercise | None") -> list[dict]:
    """The coach's tools for one session.

    Only ``run_hidden_tests`` depends on the exercise carrying hidden tests.
    ``unlock_editor`` is the sole unlock path in the codebase, and the persona
    prompt tells the coach the editor "stays **locked** until you call the
    `unlock_editor` tool" — so gating it on hidden tests made a broken-code
    exercise authored without them impossible to finish: the student diagnoses
    correctly, is told to go ahead, and the editor never opens.
    """
    tools = [UNLOCK_EDITOR_TOOL]
    if svc._has_hidden_test_tool(exercise):
        tools.insert(0, RUN_HIDDEN_TESTS_TOOL)
    return tools


class BrokenCodeHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return list(BROKEN_CODE_TOOLS)

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        exercise = svc._session_exercise.get(conv_id)
        system = svc._render_broken_code_system(conv_id)
        stream = ReplyStream(svc._broadcast, conv_id, "Debugging Coach")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system,
                messages=history,
                tools=tools_for_session(svc, exercise),
                tool_executor=svc._pair_tool_call(
                    conv_id=conv_id, user_id=user_id, exercise=exercise
                ),
                cache=True,
                user_id=user_id,
                label=svc.usage_label(conv_id, "broken_code"),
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
        await finalize_reply(svc, conv_id, stream, reply, "Debugging Coach")
