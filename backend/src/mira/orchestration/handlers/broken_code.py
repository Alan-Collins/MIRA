"""Broken-code debugging-coach persona handler (plain-text replies, private
hidden-test tool gated on the exercise carrying hidden tests)."""

from __future__ import annotations

from ...llm.anthropic_client import MaxTokensExceededError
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

BROKEN_CODE_TOOLS = [RUN_HIDDEN_TESTS_TOOL, UNLOCK_EDITOR_TOOL]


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
            if svc._has_hidden_test_tool(exercise):
                reply = await svc._llm.complete_with_tools(
                    system=system,
                    messages=history,
                    tools=BROKEN_CODE_TOOLS,
                    tool_executor=svc._pair_tool_call(
                        conv_id=conv_id, user_id=user_id, exercise=exercise
                    ),
                    model=await svc._model_for("broken_code_model"),
                    cache=True,
                    user_id=user_id,
                    label=svc.usage_label(conv_id, "broken_code"),
                    on_delta=stream.on_delta,
                    on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
                    on_tool_cycle=lambda tu, tr: persist_tool_cycle(svc, conv_id, tu, tr),
                    on_tool_use=lambda name: notify_tool_use(svc, conv_id, name),
                )
            else:
                reply = await svc._llm.complete(
                    system=system, messages=history,
                    model=await svc._model_for("broken_code_model"),
                    cache=True,
                    user_id=user_id,
                    label=svc.usage_label(conv_id, "broken_code"),
                    on_delta=stream.on_delta,
                )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Debugging Coach")
