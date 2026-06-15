"""Pair-coder persona handler (driver text + navigator JSON, with the
navigator max-tokens truncation retry)."""

from __future__ import annotations

import json

from ...llm.anthropic_client import MaxTokensExceededError
from ...personas.pair_coder import RESPONSE_OUTPUT_CONFIG as PAIR_OUTPUT_CONFIG
from ...personas.pair_coder import build_pair_coder_persona
from ...ws.protocol import SystemMessage
from ..prompt_context import criteria_block, manager_prompt_block
from ..streaming import JsonReplyStream, ReplyStream
from ..tools.pair import RUN_HIDDEN_TESTS_TOOL
from .base import DispatchContext, PersonaHandler, persist_preamble


class PairCoderHandler(PersonaHandler):
    def tool_schemas(self) -> list[dict]:
        return [RUN_HIDDEN_TESTS_TOOL]

    async def dispatch(self, ctx: DispatchContext) -> None:
        svc = ctx.svc
        conv_id = ctx.conv_id
        user_id = ctx.user_id
        history = ctx.history
        exercise = svc._session_exercise.get(conv_id)
        mode = (exercise.mode or "driver") if exercise else "driver"
        focus = (exercise.focus or "medium") if exercise else "medium"
        persona = build_pair_coder_persona(mode)
        system = svc._prompts.render(
            persona.prompt_template,
            focus=focus,
            exercise_description=(exercise.description or "") if exercise else "",
            manager_prompt=manager_prompt_block(
                "\n\n".join(
                    part for part in [
                        exercise.manager_prompt if exercise else "",
                        criteria_block(exercise),
                    ] if part
                )
            ) if exercise else "",
            starter_code=(exercise.starter_code or "") if exercise else "",
        )
        pair_output_config = PAIR_OUTPUT_CONFIG if mode == "navigator" else None
        # Driver replies are plain text and stream directly; navigator
        # replies are structured JSON — only the response_message value
        # streams (extracted from the JSON prefix), code applies on
        # completion as before.
        stream = ReplyStream(svc._broadcast, conv_id, "Pair Coder")
        json_stream = JsonReplyStream(stream) if mode == "navigator" else None
        on_delta = json_stream.on_delta if json_stream else stream.on_delta
        on_reset = json_stream.on_reset if json_stream else stream.on_reset

        async def on_preamble(raw_preamble: str) -> None:
            # A tool-use preamble: finalize and persist it as its own message so
            # the user sees what the coach said before running the tool. For
            # navigator (JSON) mode persist only the response_message — never the
            # code, which applies on the final reply via _handle_pair_reply.
            if json_stream is not None:
                try:
                    parsed = json.loads(raw_preamble)
                    text = str(parsed.get("response_message") or "").strip()
                except (json.JSONDecodeError, TypeError):
                    text = raw_preamble.strip()
                await json_stream.commit_segment()
                if text:
                    await svc._repo.append_message(conv_id, "assistant", text)
            else:
                await persist_preamble(svc, conv_id, stream, raw_preamble)

        try:
            raw = await svc._call_pair_llm(
                system=system,
                messages=history,
                exercise=exercise,
                conv_id=conv_id,
                user_id=user_id,
                output_config=pair_output_config,
                on_delta=on_delta,
                on_preamble=on_preamble,
            )
        except MaxTokensExceededError as exc:
            if mode != "navigator":
                await stream.end()
                await svc._broadcast(conv_id, SystemMessage(
                    content="The AI response was too long and could not be processed. Please try again."
                ))
                return
            # Discard whatever streamed from the truncated attempt before retrying.
            await on_reset()
            retry_messages = history + [
                {"role": "assistant", "content": exc.partial_text},
                {"role": "user", "content": (
                    "Your previous response was truncated because it exceeded the output limit. "
                    "Please provide a shorter version — keep your explanation to 2–3 sentences "
                    "and include only the most essential code changes."
                )},
            ]
            try:
                raw = await svc._call_pair_llm(
                    system=system,
                    messages=retry_messages,
                    exercise=exercise,
                    conv_id=conv_id,
                    user_id=user_id,
                    output_config=pair_output_config,
                    on_delta=on_delta,
                    on_preamble=on_preamble,
                )
            except MaxTokensExceededError:
                await stream.end()
                await svc._broadcast(conv_id, SystemMessage(
                    content="The AI response was too long and could not be parsed. Please ask for a shorter response."
                ))
                return
            except Exception:
                await stream.end()
                raise
        except Exception:
            # Finalize a half-streamed bubble so the socket-level error
            # notice (ws/routes.py) lands after a closed stream; the
            # partial text is never persisted.
            await stream.end()
            raise
        msg = await svc._repo.append_message(conv_id, "assistant", raw)
        await svc._handle_pair_reply(conv_id, mode, raw, stream=stream, ts=msg.ts)
