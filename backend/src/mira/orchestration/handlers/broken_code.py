"""Broken-code debugging-coach persona handler (plain-text replies, private
hidden-test tool gated on the exercise carrying hidden tests)."""

from __future__ import annotations

from ...llm.anthropic_client import MaxTokensExceededError
from ...ws.protocol import ServerChatMessage, SystemMessage
from ..streaming import ReplyStream
from ..tools.pair import RUN_HIDDEN_TESTS_TOOL
from .base import DispatchContext, PersonaHandler


class BrokenCodeHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return [RUN_HIDDEN_TESTS_TOOL]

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
                    tools=[RUN_HIDDEN_TESTS_TOOL],
                    tool_executor=svc._pair_tool_call(
                        conv_id=conv_id, user_id=user_id, exercise=exercise
                    ),
                    model=await svc._model_for("broken_code_model"),
                    cache=True,
                    user_id=user_id,
                    label="broken_code",
                    on_delta=stream.on_delta,
                    on_stream_reset=stream.on_reset,
                )
            else:
                reply = await svc._llm.complete(
                    system=system, messages=history,
                    model=await svc._model_for("broken_code_model"),
                    cache=True,
                    user_id=user_id,
                    label="broken_code",
                    on_delta=stream.on_delta,
                )
        except MaxTokensExceededError:
            await stream.end()
            await svc._broadcast(conv_id, SystemMessage(
                content="The AI response was too long and could not be processed. Please try again."
            ))
            return
        except Exception:
            await stream.end()
            raise
        msg = await svc._repo.append_message(conv_id, "assistant", reply)
        if not await stream.end(ts=msg.ts):
            await svc._broadcast(
                conv_id,
                ServerChatMessage(conv_id=conv_id, sender="Debugging Coach", content=reply),
            )
