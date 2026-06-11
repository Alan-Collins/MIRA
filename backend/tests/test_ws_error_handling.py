"""Per-frame error handling on the /ws endpoint.

A transient LLM/API failure during one frame must not tear down the socket:
the user gets a friendly system message and the receive loop keeps serving
subsequent frames. Previously any exception escaping ``handler.dispatch``
ended the connection silently.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from anthropic import APIError

from mira.config import Settings


class _FakeUser:
    id = 42
    username = "testuser"


class _FakeHeaders:
    def __init__(self, headers: dict[str, str]) -> None:
        self._headers = {k.lower(): v for k, v in headers.items()}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._headers.get(key.lower(), default)


class _FakeWS:
    """Minimal WebSocket stub; dispatch behavior is injected per test."""

    def __init__(self, messages: list[dict], dispatch_side_effects: list) -> None:
        self._inbox = list(messages)
        self.sent_text: list[str] = []
        self.closed = False
        self.headers = _FakeHeaders({"origin": "http://localhost:5173"})

        app_mock = MagicMock()
        config_repo = MagicMock()
        config_repo.get = AsyncMock(return_value="0.0")  # no throttling
        app_mock.state.config_repo = config_repo
        app_mock.state.conn_manager = MagicMock()
        app_mock.state.conn_manager.unregister = MagicMock()
        app_mock.state.conn_manager.connections = MagicMock(return_value=set())
        app_mock.state.summarizer = None
        handler_mock = MagicMock()
        handler_mock.dispatch = AsyncMock(side_effect=dispatch_side_effects)
        handler_mock._chat = MagicMock()
        handler_mock._chat.maybe_run_pipeline = AsyncMock()
        handler_mock._chat.clear_session_state = MagicMock()
        app_mock.state.ws_handler = handler_mock
        self.app = app_mock
        self.handler_mock = handler_mock

    async def accept(self) -> None:
        pass

    async def close(self, code: int = 1000) -> None:
        self.closed = True

    async def receive_json(self) -> dict:
        if not self._inbox:
            from fastapi.websockets import WebSocketDisconnect
            raise WebSocketDisconnect()
        item = self._inbox.pop(0)
        if item is _MALFORMED:
            raise json.JSONDecodeError("bad", "{", 0)
        return item

    async def send_text(self, data: str) -> None:
        self.sent_text.append(data)

    async def send_json(self, data: dict) -> None:
        self.sent_text.append(json.dumps(data))


_MALFORMED = object()

_SETTINGS = dict(
    ANTHROPIC_API_KEY="test-key",
    MIRA_JWT_SECRET="a" * 32,
    MIRA_ALLOWED_ORIGINS="http://localhost:5173",
)


async def _run_endpoint(ws: _FakeWS) -> None:
    from mira.ws.routes import websocket_endpoint

    settings = Settings(**_SETTINGS)
    with patch("mira.ws.routes.get_settings", return_value=settings), \
         patch("mira.ws.routes.decode_access_token", new=AsyncMock(return_value=_FakeUser())):
        await websocket_endpoint(ws, token="dummy")


def _system_frames(ws: _FakeWS) -> list[dict]:
    return [json.loads(t) for t in ws.sent_text if '"system"' in t]


async def test_api_error_sends_notice_and_keeps_socket_alive():
    api_error = APIError(
        "overloaded", request=httpx.Request("POST", "https://api.anthropic.com"), body=None
    )
    messages = [
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "first"},
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "second"},
    ]
    ws = _FakeWS(messages, dispatch_side_effects=[api_error, None])

    await _run_endpoint(ws)

    assert ws.handler_mock.dispatch.await_count == 2, "loop must continue after an APIError"
    notices = _system_frames(ws)
    assert notices, f"expected a system notice, got: {ws.sent_text}"
    assert "try again" in notices[0]["content"].lower()


async def test_unexpected_error_sends_notice_and_keeps_socket_alive():
    messages = [
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "first"},
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "second"},
    ]
    ws = _FakeWS(messages, dispatch_side_effects=[ValueError("boom"), None])

    await _run_endpoint(ws)

    assert ws.handler_mock.dispatch.await_count == 2
    assert _system_frames(ws)


async def test_malformed_json_frame_is_skipped():
    messages = [
        _MALFORMED,
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "after"},
    ]
    ws = _FakeWS(messages, dispatch_side_effects=[None])

    await _run_endpoint(ws)

    assert ws.handler_mock.dispatch.await_count == 1, "valid frame after malformed one still served"


# ---------------------------------------------------------------------------
# spawn(): background tasks must hold a strong reference until done
# ---------------------------------------------------------------------------


async def test_spawn_holds_reference_until_done():
    import asyncio

    from mira.tasks import _background_tasks, spawn

    started = asyncio.Event()
    release = asyncio.Event()

    async def work():
        started.set()
        await release.wait()

    task = spawn(work())
    await started.wait()
    assert task in _background_tasks

    release.set()
    await task
    await asyncio.sleep(0)
    assert task not in _background_tasks


async def test_disconnect_clears_session_state_when_last_socket_leaves():
    """Per-conversation in-memory state must be released when the last socket
    for the conversation disconnects."""
    messages = [
        {"type": "join", "conv_id": "office_hours-u"},
    ]
    ws = _FakeWS(messages, dispatch_side_effects=["office_hours-u"])

    await _run_endpoint(ws)

    ws.handler_mock._chat.clear_session_state.assert_called_once_with("office_hours-u")
