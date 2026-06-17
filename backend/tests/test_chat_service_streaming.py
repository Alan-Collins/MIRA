"""Chat service — token streaming of plain-text persona replies.

Covers the Stage-1 streaming contract (see ws/protocol.py):
- streamed replies broadcast chat_chunk* then chat_done and skip the final
  chat_message; the full reply is persisted exactly as before
- LLM fakes that never call on_delta keep the legacy chat_message behaviour
- tool-iteration preamble is finalized and persisted as its own message
- mid-stream connection failure finalizes the bubble (chat_done), is caught
  (not propagated), and sends a retryable notice so the client can resend
- MaxTokensExceededError after stream end finalizes then sends the notice
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import anthropic
import httpx

from mira.execution.types import RunResult
from mira.llm.anthropic_client import MaxTokensExceededError
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import ConversationRepository, Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeRepo(ConversationRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="2024-01-01T00:00:00",
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id) -> Session | None:
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id) -> list[Message]:
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content, hidden=False) -> Message:
        m = Message(role=role, content=content, ts="2024-01-01T00:00:00", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id) -> None:
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id, language, content) -> None:
        pass

    async def get_code_snapshot(self, conv_id) -> tuple[str, str] | None:
        return None

    async def has_any_mentor_messages(self, user_id) -> bool:
        return True


class FakeExerciseRepo:
    def __init__(self, exercise: Exercise | None) -> None:
        self._exercise = exercise

    async def get(self, exercise_id: int) -> Exercise | None:
        return self._exercise


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class FakeRunner:
    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        return RunResult(stdout="ok", stderr="", exit_code=0)


class StreamingLLM:
    """Fake AnthropicClient that drives on_delta like the streaming path would.

    ``script`` is a list of ("delta", text) / ("preamble", raw_text) actions
    performed before returning ``reply``. A ("preamble", raw_text) entry mimics
    a tool iteration whose preamble text is handed back via on_preamble for the
    caller to finalize and persist. ``raise_after_script`` raises instead of
    returning. Calls without on_delta (greetings) return ``reply`` directly.
    """

    def __init__(self, script, reply: str, raise_after_script: Exception | None = None) -> None:
        self.script = script
        self.reply = reply
        self.raise_after_script = raise_after_script

    async def _run(self, kwargs: dict) -> str:
        on_delta = kwargs.get("on_delta")
        on_preamble = kwargs.get("on_preamble")
        if on_delta is not None:
            for action in self.script:
                if action[0] == "delta":
                    await on_delta(action[1])
                elif action[0] == "preamble" and on_preamble is not None:
                    await on_preamble(action[1])
            if self.raise_after_script is not None:
                raise self.raise_after_script
        return self.reply

    async def complete(self, **kwargs: Any) -> str:
        return await self._run(kwargs)

    async def complete_with_tools(self, **kwargs: Any) -> str:
        return await self._run(kwargs)


def _api_error() -> anthropic.APIStatusError:
    response = httpx.Response(
        529,
        json={"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
    )
    return anthropic.APIStatusError("overloaded", response=response, body=response.json())


def _pair_exercise(**overrides: Any) -> Exercise:
    fields: dict[str, Any] = dict(
        id=1, kind="pair_coding", title="T", description="d", manager_prompt=None,
        topics=None, created_at="2024-01-01T00:00:00", updated_at="2024-01-01T00:00:00",
        mode="driver", focus="medium", starter_code=None,
    )
    fields.update(overrides)
    return Exercise(**fields)


def _make_service(
    llm: Any, exercise: Exercise | None = None, *, evidence_repo: Any | None = None
) -> tuple[ChatService, FakeRepo, FakeWS]:
    prompts_dir = Path(__file__).resolve().parents[2] / "docs" / "prompts"
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=FakeExerciseRepo(exercise),
        evidence_repo=evidence_repo,
    )
    ws = FakeWS()
    return service, repo, ws


async def _join_and_clear(service: ChatService, ws: FakeWS, conv_id: str, exercise_id: int | None = None) -> None:
    await service.on_join(
        conv_id=conv_id, is_popup=False, parent_conv_id=None,
        user=None, ws=ws, exercise_id=exercise_id,
    )
    service._conns.register(conv_id, ws)
    ws.sent.clear()


def _types(ws: FakeWS) -> list[str]:
    return [m["type"] for m in ws.sent]


# ---------------------------------------------------------------------------
# Happy path: chunks then done, no chat_message, full reply persisted
# ---------------------------------------------------------------------------


async def test_driver_streamed_reply_broadcasts_chunks_then_done():
    llm = StreamingLLM([("delta", "Hel"), ("delta", "lo")], "Hello")
    service, repo, ws = _make_service(llm, _pair_exercise(mode="driver"))
    await _join_and_clear(service, ws, "pair-stream", exercise_id=1)

    await service.on_chat_message(conv_id="pair-stream", content="hi")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    assert [c["delta"] for c in chunks] == ["Hel", "lo"]
    assert all(c["sender"] == "Pair Coder" for c in chunks)
    dones = [m for m in ws.sent if m["type"] == "chat_done"]
    assert len(dones) == 1
    assert dones[0]["ts"] == "2024-01-01T00:00:00"
    # Streamed replies must NOT also broadcast the final chat_message.
    assert "chat_message" not in _types(ws)
    # Chunks all precede the done frame.
    assert _types(ws).index("chat_done") > max(
        i for i, t in enumerate(_types(ws)) if t == "chat_chunk"
    )
    # Full reply persisted exactly as before.
    last = (await repo.list_messages("pair-stream"))[-1]
    assert (last.role, last.content) == ("assistant", "Hello")


async def test_manager_assistant_streams_chunks_then_done():
    llm = StreamingLLM([("delta", "Sure"), ("delta", " thing")], "Sure thing")
    service, repo, ws = _make_service(llm)
    await _join_and_clear(service, ws, "manager-assistant-1")

    await service.on_chat_message(conv_id="manager-assistant-1", content="overview?")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    assert [c["delta"] for c in chunks] == ["Sure", " thing"]
    assert all(c["sender"] == "Manager Assistant" for c in chunks)
    assert "chat_done" in _types(ws)
    assert "chat_message" not in _types(ws)
    last = (await repo.list_messages("manager-assistant-1"))[-1]
    assert (last.role, last.content) == ("assistant", "Sure thing")


async def test_mentor_standalone_streams_chunks_then_done():
    llm = StreamingLLM([("delta", "Wel"), ("delta", "come")], "Welcome")
    service, repo, ws = _make_service(llm)
    await _join_and_clear(service, ws, "mentor-standalone:abc")

    await service.on_chat_message(conv_id="mentor-standalone:abc", content="hello")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    assert [c["delta"] for c in chunks] == ["Wel", "come"]
    assert all(c["sender"] == "Mentor" for c in chunks)
    assert "chat_done" in _types(ws)
    assert "chat_message" not in _types(ws)


async def test_broken_code_persists_tool_preamble_as_its_own_message():
    """A tool-iteration preamble stays on screen (finalized) and is persisted as its
    own assistant message; the post-tool reply is a separate bubble/message."""
    llm = StreamingLLM(
        [("delta", "Let me check"), ("preamble", "Let me check"), ("delta", "All"), ("delta", " good")],
        "All good",
    )
    ex = _pair_exercise(kind="broken_code", starter_code="x = 1/0", hidden_tests="assert True")
    # An evidence repo is required for the hidden-test tool (and thus the
    # complete_with_tools path whose tool iterations carry a preamble).
    service, repo, ws = _make_service(llm, ex, evidence_repo=AsyncMock())
    await _join_and_clear(service, ws, "broken-code-1", exercise_id=1)

    await service.on_chat_message(conv_id="broken-code-1", content="[DIAGNOSIS] ...")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    # No reset chunk: the preamble bubble is kept, not discarded.
    assert [(c["delta"], c["reset"]) for c in chunks] == [
        ("Let me check", False),
        ("All", False),
        (" good", False),
    ]
    assert all(c["sender"] == "Debugging Coach" for c in chunks)
    # The preamble bubble is finalized (chat_done) before the post-tool bubble.
    assert _types(ws).count("chat_done") == 2
    assert "chat_message" not in _types(ws)
    # Both the preamble and the final reply persist, in order.
    assistant_msgs = [m for m in await repo.list_messages("broken-code-1") if m.role == "assistant"]
    assert [m.content for m in assistant_msgs] == ["Let me check", "All good"]


async def test_blank_tool_preamble_persists_nothing():
    """A tool iteration whose preamble is blank persists no extra message or bubble."""
    llm = StreamingLLM([("preamble", "   "), ("delta", "Done")], "Done")
    service, repo, ws = _make_service(llm)
    await _join_and_clear(service, ws, "manager-assistant-2")

    await service.on_chat_message(conv_id="manager-assistant-2", content="go")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    assert [(c["delta"], c["reset"]) for c in chunks] == [("Done", False)]
    assert _types(ws).count("chat_done") == 1
    assistant_msgs = [m for m in await repo.list_messages("manager-assistant-2") if m.role == "assistant"]
    assert [m.content for m in assistant_msgs] == ["Done"]


# ---------------------------------------------------------------------------
# Fallback: LLM fakes (or paths) that never stream keep legacy behaviour
# ---------------------------------------------------------------------------


async def test_non_streaming_llm_falls_back_to_chat_message():
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="plain reply")
    service, _, ws = _make_service(llm, _pair_exercise(mode="driver"))
    await _join_and_clear(service, ws, "pair-legacy", exercise_id=1)

    await service.on_chat_message(conv_id="pair-legacy", content="hi")

    assert "chat_chunk" not in _types(ws)
    assert "chat_done" not in _types(ws)
    msgs = [m for m in ws.sent if m["type"] == "chat_message"]
    assert len(msgs) == 1
    assert msgs[0]["content"] == "plain reply"


# ---------------------------------------------------------------------------
# Failure paths
# ---------------------------------------------------------------------------


async def test_mid_stream_failure_finalizes_then_offers_retry():
    llm = StreamingLLM([("delta", "par")], "unused", raise_after_script=_api_error())
    service, repo, ws = _make_service(llm, _pair_exercise(mode="driver"))
    await _join_and_clear(service, ws, "pair-err", exercise_id=1)

    # A mid-stream connection issue is caught (not propagated): the partial
    # bubble is finalized (chat_done) and a retryable notice follows so the
    # client can resend the message verbatim.
    await service.on_chat_message(conv_id="pair-err", content="hi")

    types = _types(ws)
    assert "chat_done" in types
    system = [m for m in ws.sent if m["type"] == "system"]
    assert system and system[-1]["retryable"] is True
    # The bubble is finalized before the notice lands.
    assert types.index("chat_done") < types.index("system")
    # The partial assistant text was not persisted.
    assert not [m for m in await repo.list_messages("pair-err") if m.role == "assistant"]


async def test_max_tokens_after_stream_finalizes_then_notifies():
    llm = StreamingLLM(
        [("delta", "trunc")], "unused",
        raise_after_script=MaxTokensExceededError("trunc"),
    )
    service, repo, ws = _make_service(llm)
    await _join_and_clear(service, ws, "manager-assistant-3")
    before = len(await repo.list_messages("manager-assistant-3"))

    await service.on_chat_message(conv_id="manager-assistant-3", content="hi")

    types = _types(ws)
    assert "chat_done" in types
    assert "system" in types
    assert types.index("chat_done") < types.index("system")
    after = await repo.list_messages("manager-assistant-3")
    assert len(after) == before + 1  # only the user turn


# ---------------------------------------------------------------------------
# Stage 2: JSON personas — stream the response_message field only
# ---------------------------------------------------------------------------


def _json_reply(message: str, code_language: str = "none", code_content: str = "") -> str:
    return json.dumps({
        "response_message": message,
        "code": {"language": code_language, "content": code_content, "args": ""},
    })


def _delta_script(raw: str, chunk: int = 7) -> list[tuple[str, str]]:
    return [("delta", raw[i:i + chunk]) for i in range(0, len(raw), chunk)]


async def test_student_streams_response_message_only():
    raw = _json_reply("Try a loop here", "python", "print(1)")
    llm = StreamingLLM(_delta_script(raw), raw)
    service, repo, ws = _make_service(llm)
    await _join_and_clear(service, ws, "office_hours-x")

    await service.on_chat_message(conv_id="office_hours-x", content="how do I repeat?")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    assert "".join(c["delta"] for c in chunks) == "Try a loop here"
    assert all(c["sender"] == "Student" for c in chunks)
    assert "chat_done" in _types(ws)
    assert "chat_message" not in _types(ws)
    # The code field still lands as a code_update on completion.
    assert "code_update" in _types(ws)
    # The raw JSON is persisted unchanged.
    last = (await repo.list_messages("office_hours-x"))[-1]
    assert (last.role, last.content) == ("assistant", raw)


async def test_navigator_streams_response_message_only():
    raw = _json_reply("Here is the code", "python", "print('hi')")
    llm = StreamingLLM(_delta_script(raw), raw)
    service, repo, ws = _make_service(llm, _pair_exercise(mode="navigator"))
    await _join_and_clear(service, ws, "pair-nav-stream", exercise_id=1)

    await service.on_chat_message(conv_id="pair-nav-stream", content="write it")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    assert "".join(c["delta"] for c in chunks) == "Here is the code"
    assert all(c["sender"] == "Pair Coder" for c in chunks)
    assert "chat_done" in _types(ws)
    assert "chat_message" not in _types(ws)
    assert "code_update" in _types(ws)
    last = (await repo.list_messages("pair-nav-stream"))[-1]
    assert (last.role, last.content) == ("assistant", raw)


async def test_navigator_persists_tool_preamble_response_message_only():
    """A navigator tool-iteration preamble (structured JSON) restarts the extractor
    and persists only its response_message — not the JSON, and never its code."""
    preamble = _json_reply("Running the tests now", "python", "leftover = 1")
    final = _json_reply("All tests pass", "python", "x = 1")
    llm = StreamingLLM(
        _delta_script(preamble) + [("preamble", preamble)] + _delta_script(final),
        final,
    )
    ex = _pair_exercise(mode="navigator", hidden_tests="assert True")
    service, repo, ws = _make_service(llm, ex, evidence_repo=AsyncMock())
    await _join_and_clear(service, ws, "pair-nav-reset", exercise_id=1)

    await service.on_chat_message(conv_id="pair-nav-reset", content="go")

    chunks = [m for m in ws.sent if m["type"] == "chat_chunk"]
    # No reset chunk; the preamble's response_message streamed, then the final one.
    assert not any(c["reset"] for c in chunks)
    # Extractor restarted between segments: the two response_messages stream cleanly.
    assert "".join(c["delta"] for c in chunks) == "Running the tests nowAll tests pass"
    assert _types(ws).count("chat_done") == 2
    assert "chat_message" not in _types(ws)
    assistant_msgs = [m for m in await repo.list_messages("pair-nav-reset") if m.role == "assistant"]
    # Preamble persisted as plain response_message; final persisted as raw JSON.
    assert assistant_msgs[0].content == "Running the tests now"
    assert assistant_msgs[-1].content == final
    # The preamble's code was not applied — only the final reply's code update.
    code_updates = [m for m in ws.sent if m["type"] == "code_update"]
    assert [c["content"] for c in code_updates] == ["x = 1"]


async def test_mid_stream_failure_without_chunks_sends_no_chat_done():
    llm = StreamingLLM([], "unused", raise_after_script=_api_error())
    service, _, ws = _make_service(llm)
    await _join_and_clear(service, ws, "manager-assistant-4")

    # Caught (not propagated); no deltas streamed so no chat_done, but a
    # retryable notice is still sent so the client can resend.
    await service.on_chat_message(conv_id="manager-assistant-4", content="hi")

    assert "chat_done" not in _types(ws)
    system = [m for m in ws.sent if m["type"] == "system"]
    assert system and system[-1]["retryable"] is True
