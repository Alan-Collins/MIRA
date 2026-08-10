"""Tests for per-user inter-message rate limiting (Layer A)."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mira.ws.rate_limiter import check_and_update, reset_for_testing


@pytest.fixture(autouse=True)
def _reset():
    reset_for_testing()
    yield
    reset_for_testing()


async def test_rate_limit_too_fast_rejects_second_message():
    """Second message from same user within min_interval must be rejected."""
    allowed1, retry1 = check_and_update(user_id=1, min_interval=3.0)
    allowed2, retry2 = check_and_update(user_id=1, min_interval=3.0)

    assert allowed1 is True
    assert allowed2 is False
    assert 0 < retry2 <= 3.0


async def test_rate_limit_allows_after_interval():
    """Second message is allowed once enough time has elapsed."""
    check_and_update(user_id=1, min_interval=3.0)

    future = time.monotonic() + 4.0
    with patch("mira.ws.rate_limiter.time") as mock_time:
        mock_time.monotonic.return_value = future
        allowed, retry = check_and_update(user_id=1, min_interval=3.0)

    assert allowed is True
    assert retry == 0.0


async def test_different_users_do_not_interfere():
    """Rate limit is per-user — one user's throttle does not affect another."""
    check_and_update(user_id=1, min_interval=3.0)
    allowed, _ = check_and_update(user_id=2, min_interval=3.0)
    assert allowed is True


async def test_chat_and_run_are_metered_separately():
    """Running code and talking to the persona are different resources: a run
    costs a container, a message costs an LLM turn. Sharing one timer made each
    delay the other, which is why probing between messages hit the throttle."""
    allowed_chat, _ = check_and_update(user_id=1, min_interval=3.0)
    allowed_run, retry_run = check_and_update(user_id=1, min_interval=3.0, bucket="run")

    assert allowed_chat is True
    assert allowed_run is True
    assert retry_run == 0.0

    # Each bucket still throttles its own second event.
    assert check_and_update(user_id=1, min_interval=3.0)[0] is False
    assert check_and_update(user_id=1, min_interval=3.0, bucket="run")[0] is False


async def test_lru_cap_evicts_oldest_entry():
    """When the LRU cap is exceeded, the oldest entry is evicted."""
    from mira.ws import rate_limiter

    cap = rate_limiter._LAST_MESSAGE_MAX
    for uid in range(cap):
        check_and_update(user_id=uid, min_interval=0.0)

    assert len(rate_limiter._last_message) == cap

    check_and_update(user_id=cap, min_interval=0.0)
    assert len(rate_limiter._last_message) == cap
    assert 0 not in rate_limiter._last_message


# ---------------------------------------------------------------------------
# Route-level unit test: websocket_endpoint emits rate_limited frame
# ---------------------------------------------------------------------------


class _FakeUser:
    id = 42
    username = "testuser"


class _FakeHeaders:
    def __init__(self, headers: dict[str, str]) -> None:
        self._headers = {k.lower(): v for k, v in headers.items()}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._headers.get(key.lower(), default)


class _FakeWS:
    """Minimal WebSocket stub for testing the route directly."""

    def __init__(self, messages: list[dict]) -> None:
        self._inbox = list(messages)
        self.sent_text: list[str] = []
        self.closed = False
        self.headers = _FakeHeaders({"origin": "http://localhost:5173"})

        app_mock = MagicMock()
        # Config repo returns a 60-second interval so the second message is throttled.
        config_repo = MagicMock()
        config_repo.get = AsyncMock(return_value="60.0")
        app_mock.state.config_repo = config_repo
        app_mock.state.conn_manager = MagicMock()
        app_mock.state.conn_manager.unregister = MagicMock()
        app_mock.state.summarizer = None
        # ws_handler.dispatch never called for the throttled message
        handler_mock = MagicMock()
        handler_mock.dispatch = AsyncMock(return_value=None)
        handler_mock._chat = MagicMock()
        handler_mock._chat.maybe_run_pipeline = AsyncMock()
        app_mock.state.ws_handler = handler_mock
        self.app = app_mock

    async def accept(self) -> None:
        pass

    async def close(self, code: int = 1000) -> None:
        self.closed = True

    async def receive_json(self) -> dict:
        if not self._inbox:
            from fastapi.websockets import WebSocketDisconnect
            raise WebSocketDisconnect()
        return self._inbox.pop(0)

    async def send_text(self, data: str) -> None:
        self.sent_text.append(data)

    async def send_json(self, data: dict) -> None:
        import json
        self.sent_text.append(json.dumps(data))



async def test_ws_route_sends_rate_limited_frame_on_too_fast():
    """websocket_endpoint emits a rate_limited frame for rapid repeated messages."""
    import json
    from mira.config import Settings
    from mira.ws.routes import websocket_endpoint

    messages = [
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "first"},
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "too fast"},
    ]
    ws = _FakeWS(messages)
    settings = Settings(
        ANTHROPIC_API_KEY="test-key",
        MIRA_JWT_SECRET="a" * 32,
        MIRA_ALLOWED_ORIGINS="http://localhost:5173",
    )

    token_user = _FakeUser()
    with patch("mira.ws.routes.get_settings", return_value=settings), \
         patch("mira.ws.routes.consume_ticket", return_value=token_user):
        await websocket_endpoint(ws, ticket="dummy")

    rate_limited_frames = [
        json.loads(t) for t in ws.sent_text
        if "rate_limited" in t
    ]
    assert rate_limited_frames, f"expected rate_limited frame, got: {ws.sent_text}"
    assert rate_limited_frames[0]["reason"] == "too_fast"
    assert rate_limited_frames[0]["retry_after_seconds"] > 0


async def test_ws_route_retry_bypasses_rate_limit():
    """A chat_message flagged is_retry is never throttled — it is dispatched even
    when it arrives within the inter-message interval."""
    import json
    from mira.config import Settings
    from mira.ws.routes import websocket_endpoint

    messages = [
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "first"},
        {"type": "chat_message", "conv_id": "office_hours-u", "content": "retry", "is_retry": True},
    ]
    ws = _FakeWS(messages)
    settings = Settings(
        ANTHROPIC_API_KEY="test-key",
        MIRA_JWT_SECRET="a" * 32,
        MIRA_ALLOWED_ORIGINS="http://localhost:5173",
    )

    token_user = _FakeUser()
    with patch("mira.ws.routes.get_settings", return_value=settings), \
         patch("mira.ws.routes.consume_ticket", return_value=token_user):
        await websocket_endpoint(ws, ticket="dummy")

    rate_limited_frames = [json.loads(t) for t in ws.sent_text if "rate_limited" in t]
    assert not rate_limited_frames, f"retry should not be throttled, got: {ws.sent_text}"
    # Both frames reach the dispatcher (the retry is not dropped).
    assert ws.app.state.ws_handler.dispatch.await_count == 2


async def _run_route(messages: list[dict]) -> "_FakeWS":
    from mira.config import Settings
    from mira.ws.routes import websocket_endpoint

    ws = _FakeWS(messages)
    settings = Settings(
        ANTHROPIC_API_KEY="test-key",
        MIRA_JWT_SECRET="a" * 32,
        MIRA_ALLOWED_ORIGINS="http://localhost:5173",
    )
    with patch("mira.ws.routes.get_settings", return_value=settings), \
         patch("mira.ws.routes.consume_ticket", return_value=_FakeUser()):
        await websocket_endpoint(ws, ticket="dummy")
    return ws


async def test_a_run_right_after_a_message_is_not_throttled():
    """Running the probe is not talking to the persona, so it must not spend the
    conversation's allowance — the two frames go to different buckets."""
    ws = await _run_route([
        {"type": "chat_message", "conv_id": "aidev-u", "content": "build it"},
        {"type": "run_code", "conv_id": "aidev-u",
         "code": {"language": "bash", "content": "seqstat x.fa", "args": ""}},
    ])
    assert not [t for t in ws.sent_text if "rate_limited" in t]
    assert ws.app.state.ws_handler.dispatch.await_count == 2


async def test_a_throttled_run_says_it_was_a_run():
    """The notice lands in the chat panel, so a run that says 'message' reads as
    'your run was sent to the AI' — the one thing it never is."""
    import json

    ws = await _run_route([
        {"type": "run_code", "conv_id": "aidev-u",
         "code": {"language": "bash", "content": "seqstat x.fa", "args": ""}},
        {"type": "run_code", "conv_id": "aidev-u",
         "code": {"language": "bash", "content": "seqstat y.fa", "args": ""}},
    ])
    frames = [json.loads(t) for t in ws.sent_text if "rate_limited" in t]
    assert frames, f"expected a rate_limited frame, got: {ws.sent_text}"
    assert frames[0]["reason"] == "too_fast_run"
    assert frames[0]["retry_after_seconds"] > 0
