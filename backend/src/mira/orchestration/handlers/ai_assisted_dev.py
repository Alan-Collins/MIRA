"""AI-assisted-development persona handler.

Structurally close to pair coding's navigator (a JSON reply whose
``response_message`` streams while the rest is handled on completion), with one
decisive difference: the ``code`` field is never broadcast. It is kept
server-side, compiled inside the sandbox, and reachable by the student only
through the tool's observable behaviour.

The persona is also given no tools. A ``run_hidden_tests`` equivalent would let
it discover the specification it is deliberately not told, which is the one
thing this kind cannot allow.
"""

from __future__ import annotations

from ...llm.base import MaxTokensExceededError
from ...personas.ai_assisted_dev import RESPONSE_OUTPUT_CONFIG
from ..streaming import JsonReplyStream, ReplyStream
from .base import DispatchContext, PersonaHandler, notify_too_long


class AiAssistedDevHandler(PersonaHandler):
    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        exercise = svc._session_exercise.get(conv_id)
        system = svc._render_ai_assisted_dev_system(conv_id)

        stream = ReplyStream(svc._broadcast, conv_id, "AI Coder")
        json_stream = JsonReplyStream(stream)

        try:
            raw = await svc._llm.complete(
                system=system,
                messages=ctx.history,
                output_config=RESPONSE_OUTPUT_CONFIG,
                cache=True,
                user_id=svc._session_uid(conv_id),
                label=svc.usage_label(conv_id, "ai_assisted_dev"),
                conv_id=conv_id,
                on_delta=json_stream.on_delta,
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            # Finalize a half-streamed bubble so the socket-level error notice
            # lands after a closed stream; partial text is never persisted.
            await stream.end()
            raise

        msg = await svc._repo.append_message(conv_id, "assistant", raw)
        await svc._handle_ai_assisted_dev_reply(
            conv_id, raw, stream=stream, ts=msg.ts, exercise=exercise
        )
