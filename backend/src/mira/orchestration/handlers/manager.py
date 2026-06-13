"""Manager-assistant persona handler."""

from __future__ import annotations

from ...llm.anthropic_client import MaxTokensExceededError
from ...ws.protocol import ServerChatMessage, SystemMessage
from ..streaming import ReplyStream
from ..tools.manager import MANAGER_ASSISTANT_TOOLS, ManagerToolExecutor
from .base import DispatchContext, PersonaHandler


class ManagerAssistantHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return MANAGER_ASSISTANT_TOOLS

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        persona = svc._personas.resolve(conv_id)
        system = svc._prompts.render(persona.prompt_template)

        manager_tools = ManagerToolExecutor(
            analytics_service=svc._manager_analytics_service,
            course_repo=svc._course_repo,
            objective_extraction_service=svc._objective_extraction_service,
            user_repo=svc._user_repo,
        )
        stream = ReplyStream(svc._broadcast, conv_id, "Manager Assistant")
        try:
            reply = await svc._llm.complete_with_tools(
                system=system,
                messages=history,
                tools=MANAGER_ASSISTANT_TOOLS,
                tool_executor=manager_tools.execute,
                model=await svc._model_for("mentor_model"),
                cache=True,
                user_id=user_id,
                label="manager_assistant",
                on_delta=stream.on_delta,
                on_stream_reset=stream.on_reset,
            )
        except MaxTokensExceededError:
            await stream.end()
            await svc._broadcast(
                conv_id,
                SystemMessage(
                    content="The AI response was too long and could not be processed. Please try again."
                ),
            )
            return
        except Exception:
            await stream.end()
            raise
        msg = await svc._repo.append_message(conv_id, "assistant", reply)
        if not await stream.end(ts=msg.ts):
            await svc._broadcast(
                conv_id,
                ServerChatMessage(conv_id=conv_id, sender="Manager Assistant", content=reply),
            )
