"""Predict-then-run "prediction coach" persona handler.

Plain-text replies, no tools. The deterministic gate (which item may be run,
completion) lives server-side in ChatService — the persona only coaches. Each
turn it sees the full transcript, including the student's ``[PREDICTION item-N]``
commitments and the ``[RUN OUTPUT item-N]`` reveals, and responds accordingly.
"""

from __future__ import annotations

from ...llm.anthropic_client import MaxTokensExceededError
from ..streaming import ReplyStream
from .base import DispatchContext, PersonaHandler, finalize_reply, notify_too_long

SENDER = "Prediction Coach"


class PredictRunHandler(PersonaHandler):
    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        system = svc._render_predict_run_system(conv_id)
        stream = ReplyStream(svc._broadcast, conv_id, SENDER)
        try:
            reply = await svc._llm.complete(
                system=system,
                messages=ctx.history,
                model=await svc._model_for("predict_run_model"),
                cache=True,
                user_id=user_id,
                label=svc.usage_label(conv_id, "predict_run"),
                on_delta=stream.on_delta,
            )
        except MaxTokensExceededError:
            await notify_too_long(svc, conv_id, stream)
            return
        except Exception:
            await stream.end()
            raise
        await finalize_reply(svc, conv_id, stream, reply, SENDER)
