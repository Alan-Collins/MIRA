"""Manager-assistant persona handler."""

from __future__ import annotations

from ...llm.anthropic_client import MaxTokensExceededError
from ..streaming import ReplyStream
from ..tools.manager import MANAGER_ASSISTANT_TOOLS, ManagerToolExecutor
from .base import (
    DispatchContext,
    PersonaHandler,
    finalize_reply,
    notify_too_long,
    persist_preamble,
    persist_tool_cycle,
)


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
                on_preamble=lambda text: persist_preamble(svc, conv_id, stream, text),
                on_tool_cycle=lambda tu, tr: persist_tool_cycle(svc, conv_id, tu, tr),
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, "Manager Assistant")
