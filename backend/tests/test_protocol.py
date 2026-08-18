"""Round-trip each WebSocket message through ws.protocol."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from unittest.mock import MagicMock

from mira.ws.handler import WSHandler

from mira.ws.protocol import (
    CLIENT_MESSAGE,
    MAX_CHAT_CODE_CHARS,
    MAX_CHAT_CONTENT_CHARS,
    MAX_TERMINAL_ATTACHMENT_CHARS,
    MAX_TERMINAL_FRAME_CHARS,
    SERVER_MESSAGE,
    ChatChunk,
    ChatCleared,
    ChatDone,
    ClientChatMessage,
    CodeClear,
    CodePayload,
    CodeUpdate,
    DiffUpdate,
    EndSession,
    HistoryMessage,
    HistorySnapshot,
    JoinMessage,
    ServerChatMessage,
    SystemMessage,
    TerminalClear,
    TerminalLine,
    TerminalOutput,
)


@pytest.mark.parametrize(
    "model",
    [
        JoinMessage(conv_id="office_hours-a", is_popup=False),
        JoinMessage(conv_id="mentor-x", is_popup=True, parent_conv_id="office_hours-a"),
        JoinMessage(
            conv_id="mentor-x",
            is_popup=True,
            parent_conv_id="pair-a",
            parent_code="print('hi')",
            parent_code_language="python",
        ),
        ClientChatMessage(conv_id="office_hours-a", content="hi"),
        ChatCleared(conv_id="office_hours-a"),
        EndSession(conv_id="office_hours-a"),
        EndSession(conv_id="office_hours-a", status="in_progress"),
    ],
)
def test_client_messages_round_trip(model) -> None:
    raw = model.model_dump()
    parsed = CLIENT_MESSAGE.validate_python(raw)
    assert parsed == model


@pytest.mark.parametrize(
    "model",
    [
        HistorySnapshot(
            conv_id="office_hours-a",
            messages=[HistoryMessage(role="user", content="hi", ts="2026-04-17T00:00:00+00:00")],
        ),
        ServerChatMessage(conv_id="office_hours-a", sender="Student", content="hello"),
        ChatChunk(conv_id="mentor-a", sender="Mentor", delta="Hel"),
        ChatChunk(conv_id="mentor-a", sender="Mentor", delta="", reset=True),
        ChatDone(conv_id="mentor-a", ts="2026-06-12T00:00:00+00:00"),
        CodeUpdate(filename="question.py", language="python", content="print('ok')"),
        DiffUpdate(
            filename="question.py",
            language="python",
            old_content="print('a')",
            new_content="print('b')",
        ),
        TerminalOutput(lines=[TerminalLine(stream="stdout", text="ok")]),
        TerminalClear(),
        CodeClear(),
        SystemMessage(content="connected"),
    ],
)
def test_server_messages_round_trip(model) -> None:
    raw = model.model_dump()
    parsed = SERVER_MESSAGE.validate_python(raw)
    assert parsed == model


def test_unknown_client_type_rejected() -> None:
    with pytest.raises(ValidationError):
        CLIENT_MESSAGE.validate_python({"type": "nope", "conv_id": "x"})


def test_end_session_defaults_to_finished_status() -> None:
    parsed = CLIENT_MESSAGE.validate_python(
        {"type": "end_session", "conv_id": "office_hours-a"}
    )
    assert isinstance(parsed, EndSession)
    assert parsed.status == "finished"


def test_end_session_rejects_unknown_status() -> None:
    with pytest.raises(ValidationError):
        CLIENT_MESSAGE.validate_python(
            {
                "type": "end_session",
                "conv_id": "office_hours-a",
                "status": "not_started",
            }
        )


def test_chat_chunk_reset_defaults_false() -> None:
    parsed = SERVER_MESSAGE.validate_python(
        {"type": "chat_chunk", "conv_id": "mentor-a", "sender": "Mentor", "delta": "hi"}
    )
    assert isinstance(parsed, ChatChunk)
    assert parsed.reset is False


def test_chat_done_requires_ts() -> None:
    with pytest.raises(ValidationError):
        SERVER_MESSAGE.validate_python({"type": "chat_done", "conv_id": "mentor-a"})


def test_code_update_requires_language() -> None:
    with pytest.raises(ValidationError):
        SERVER_MESSAGE.validate_python(
            {"type": "code_update", "filename": "q.py", "content": ""}
        )


# ---------------------------------------------------------------------------
# max_length constraints
# ---------------------------------------------------------------------------


def test_chat_message_max_length_accepted() -> None:
    msg = ClientChatMessage(conv_id="office_hours-a", content="x" * 2000)
    assert len(msg.content) == 2000


def test_chat_message_too_long_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientChatMessage(conv_id="office_hours-a", content="x" * 2001)


def test_code_payload_max_length_accepted() -> None:
    payload = CodePayload(language="python", content="x" * 32000)
    assert len(payload.content) == 32000


def test_code_payload_too_long_rejected() -> None:
    with pytest.raises(ValidationError):
        CodePayload(language="python", content="x" * 32001)


def test_args_max_length_rejected() -> None:
    with pytest.raises(ValidationError):
        CodePayload(language="python", content="", args="x" * 501)


# ---------------------------------------------------------------------------
# Handler ValidationError → SystemMessage
# ---------------------------------------------------------------------------


class _MinimalWS:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)


async def test_handler_sends_system_message_on_oversized_chat() -> None:
    handler = WSHandler(chat_service=MagicMock(), conn_manager=MagicMock())
    ws = _MinimalWS()
    raw = {"type": "chat_message", "conv_id": "office_hours-u", "content": "x" * 2001}
    await handler.dispatch(ws, raw)
    assert ws.sent, "expected a system frame"
    assert ws.sent[0]["type"] == "system"
    assert "2,000" in ws.sent[0]["content"]


# ---------------------------------------------------------------------------
# Chat attachments: code and terminal output carry their own budgets
# ---------------------------------------------------------------------------


def test_chat_message_attachments_round_trip() -> None:
    model = ClientChatMessage(
        conv_id="pair-a",
        content="what do you think?",
        code="x = 1",
        code_language="python",
        terminal_output="Traceback…",
    )
    assert CLIENT_MESSAGE.validate_python(model.model_dump()) == model


def test_chat_message_attachments_default_to_none() -> None:
    msg = ClientChatMessage(conv_id="pair-a", content="hi")
    assert msg.code is None
    assert msg.code_language is None
    assert msg.terminal_output is None


def test_chat_code_attachment_max_length_accepted() -> None:
    msg = ClientChatMessage(
        conv_id="pair-a", content="hi", code="x" * MAX_CHAT_CODE_CHARS, code_language="python"
    )
    assert len(msg.code or "") == MAX_CHAT_CODE_CHARS


def test_chat_code_attachment_too_long_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientChatMessage(
            conv_id="pair-a",
            content="hi",
            code="x" * (MAX_CHAT_CODE_CHARS + 1),
            code_language="python",
        )


def test_full_length_chat_body_and_code_attachment_coexist() -> None:
    """The regression that started this: a full message plus code is legal now."""
    msg = ClientChatMessage(
        conv_id="pair-a",
        content="x" * MAX_CHAT_CONTENT_CHARS,
        code="y" * MAX_CHAT_CODE_CHARS,
        code_language="python",
        terminal_output="z" * MAX_TERMINAL_ATTACHMENT_CHARS,
    )
    assert len(msg.content) == MAX_CHAT_CONTENT_CHARS


def test_chat_terminal_attachment_beyond_frame_guard_rejected() -> None:
    with pytest.raises(ValidationError):
        ClientChatMessage(
            conv_id="pair-a", content="hi", terminal_output="z" * (MAX_TERMINAL_FRAME_CHARS + 1)
        )


def test_chat_code_language_rejects_unknown_language() -> None:
    with pytest.raises(ValidationError):
        ClientChatMessage(conv_id="pair-a", content="hi", code="x", code_language="ruby")


async def test_handler_oversized_code_attachment_names_the_code_limit() -> None:
    handler = WSHandler(chat_service=MagicMock(), conn_manager=MagicMock())
    ws = _MinimalWS()
    raw = {
        "type": "chat_message",
        "conv_id": "pair-u",
        "content": "hi",
        "code": "x" * (MAX_CHAT_CODE_CHARS + 1),
        "code_language": "python",
    }
    await handler.dispatch(ws, raw)
    assert ws.sent[0]["type"] == "system"
    assert "3,000" in ws.sent[0]["content"]
    assert "code" in ws.sent[0]["content"].lower()
