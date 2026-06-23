"""Student (TA office-hours) persona handler."""

from __future__ import annotations

from ...llm.anthropic_client import MaxTokensExceededError
from ...personas.student import RESPONSE_OUTPUT_CONFIG as STUDENT_OUTPUT_CONFIG
from ...personas.student import format_topics
from ..prompt_context import criteria_block, manager_prompt_block
from ..streaming import JsonReplyStream, ReplyStream
from .base import DispatchContext, PersonaHandler, notify_too_long


class StudentHandler(PersonaHandler):
    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        persona = svc._personas.resolve(conv_id)
        exercise = svc._session_exercise.get(conv_id)
        topic_index = svc._session_topic_index.get(conv_id)
        system = svc._prompts.render(persona.prompt_template, topics=format_topics(exercise, topic_index))
        if exercise and exercise.manager_prompt:
            system += "\n\n" + manager_prompt_block(exercise.manager_prompt)
        criteria = criteria_block(exercise)
        if criteria:
            system += "\n\n" + manager_prompt_block(criteria)
        stream = ReplyStream(svc._broadcast, conv_id, "Student")
        json_stream = JsonReplyStream(stream)
        try:
            raw = await svc._llm.complete(
                system=system, messages=history,
                output_config=STUDENT_OUTPUT_CONFIG,
                model=await svc._model_for("student_model"),
                cache=True,
                user_id=user_id,
                label=svc.usage_label(conv_id, "student"),
                on_delta=json_stream.on_delta,
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        msg = await svc._repo.append_message(conv_id, "assistant", raw)
        await svc._handle_student_reply(conv_id, raw, stream=stream, ts=msg.ts)
