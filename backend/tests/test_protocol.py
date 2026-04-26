"""Round-trip each WebSocket message through ws.protocol."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from aibil.ws.protocol import (
    CLIENT_MESSAGE,
    SERVER_MESSAGE,
    ChatCleared,
    ClientChatMessage,
    CodeClear,
    CodeUpdate,
    DiffUpdate,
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
        JoinMessage(conv_id="supervisor-x", is_popup=True, parent_conv_id="office_hours-a"),
        ClientChatMessage(conv_id="office_hours-a", content="hi"),
        ChatCleared(conv_id="office_hours-a"),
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


def test_code_update_requires_language() -> None:
    with pytest.raises(ValidationError):
        SERVER_MESSAGE.validate_python(
            {"type": "code_update", "filename": "q.py", "content": ""}
        )
