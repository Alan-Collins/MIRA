"""Tests for run_code frame gating by conversation kind in WSHandler.dispatch."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

from mira.auth.models import UserRef
from mira.ws.connection_manager import ConnectionManager
from mira.ws.handler import WSHandler

RUN_CODE_FRAME = {
    "type": "run_code",
    "code": {"language": "python", "content": "print(1)", "args": ""},
}


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.app = MagicMock()
        self.app.state.summarizer = None

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_handler() -> tuple[WSHandler, AsyncMock]:
    chat_service = MagicMock()
    chat_service.on_run_code = AsyncMock()
    handler = WSHandler(chat_service=chat_service, conn_manager=ConnectionManager())
    return handler, chat_service.on_run_code


async def test_run_code_rejected_in_student_session():
    """run_code frames in student (office_hours) sessions must be rejected."""
    handler, on_run_code = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "office_hours-alice"}, user=UserRef(id=1, username="alice"))

    on_run_code.assert_not_called()


async def test_run_code_rejected_in_mentor_standalone_session():
    """run_code frames in mentor_standalone sessions must be rejected."""
    handler, on_run_code = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "mentor-standalone-alice"}, user=UserRef(id=1, username="alice"))

    on_run_code.assert_not_called()


async def test_run_code_rejected_in_mentor_popup_session():
    """run_code frames in mentor popup sessions must be rejected."""
    handler, on_run_code = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "mentor-alice"}, user=UserRef(id=1, username="alice"))

    on_run_code.assert_not_called()


async def test_run_code_allowed_in_pair_coder_session():
    """run_code frames in pair_coder sessions must be forwarded to on_run_code."""
    handler, on_run_code = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "pair-alice"}, user=UserRef(id=1, username="alice"))

    on_run_code.assert_called_once_with(
        conv_id="pair-alice",
        language="python",
        content="print(1)",
        args="",
        image_slug=None,
        before_script=None,
        mem_limit_mb=None,
        timeout_s=None,
        user=UserRef(id=1, username="alice"),
    )


async def test_run_code_allowed_in_predict_run_session():
    """run_code frames in predict_run sessions must be forwarded to on_run_code."""
    handler, on_run_code = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "predict-run-alice"}, user=UserRef(id=1, username="alice"))

    on_run_code.assert_called_once()


async def test_run_code_allowed_in_playground_session():
    """run_code frames in playground sessions must be forwarded to on_run_code."""
    handler, on_run_code = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "playground-alice"}, user=UserRef(id=1, username="alice"))

    on_run_code.assert_called_once_with(
        conv_id="playground-alice",
        language="python",
        content="print(1)",
        args="",
        image_slug=None,
        before_script=None,
        mem_limit_mb=None,
        timeout_s=None,
        user=UserRef(id=1, username="alice"),
    )


async def test_run_code_sends_system_message_on_rejection():
    """A SystemMessage must be sent back to the client when run_code is rejected."""
    handler, _ = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "office_hours-alice"}, user=UserRef(id=1, username="alice"))

    assert len(ws.sent) == 1
    msg = ws.sent[0]
    assert msg["type"] == "system"
    assert msg["content"] == "Code execution is not available in this session type."


async def test_run_code_no_system_message_when_allowed():
    """No SystemMessage is sent when run_code is allowed (pair_coder session)."""
    handler, _ = _make_handler()
    ws = FakeWS()

    await handler.dispatch(ws, {**RUN_CODE_FRAME, "conv_id": "pair-alice"}, user=UserRef(id=1, username="alice"))

    system_msgs = [m for m in ws.sent if m.get("type") == "system"]
    assert system_msgs == []
