"""Tests for WebSocket Origin validation (CSWSH prevention)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch



# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class _FakeHeaders:
    def __init__(self, headers: dict[str, str]) -> None:
        self._headers = {k.lower(): v for k, v in headers.items()}

    def get(self, key: str, default: str | None = None) -> str | None:
        return self._headers.get(key.lower(), default)


class _FakeWS:
    """Minimal WebSocket stub for testing origin validation."""

    def __init__(self, origin: str | None = None) -> None:
        raw_headers = {"origin": origin} if origin is not None else {}
        self.headers = _FakeHeaders(raw_headers)
        self.close_code: int | None = None
        self.accepted = False
        self.sent_text: list[str] = []

        app_mock = MagicMock()
        config_repo = MagicMock()
        config_repo.get = AsyncMock(return_value=None)
        app_mock.state.config_repo = config_repo
        app_mock.state.conn_manager = MagicMock()
        app_mock.state.conn_manager.unregister = MagicMock()
        app_mock.state.summarizer = None
        handler_mock = MagicMock()
        handler_mock.dispatch = AsyncMock(return_value=None)
        handler_mock._chat = MagicMock()
        handler_mock._chat.maybe_run_pipeline = AsyncMock()
        app_mock.state.ws_handler = handler_mock
        self.app = app_mock

    async def accept(self) -> None:
        self.accepted = True

    async def close(self, code: int = 1000) -> None:
        self.close_code = code

    async def receive_json(self) -> dict:
        from fastapi.websockets import WebSocketDisconnect
        raise WebSocketDisconnect()

    async def send_text(self, data: str) -> None:
        self.sent_text.append(data)


def _make_settings(allowed_origins: str = "http://localhost:5173,http://localhost:8765"):
    from mira.config import Settings
    return Settings(
        ANTHROPIC_API_KEY="test-key",
        MIRA_JWT_SECRET="a" * 32,
        MIRA_ALLOWED_ORIGINS=allowed_origins,
    )


class _FakeUser:
    id = 1
    username = "testuser"


# ---------------------------------------------------------------------------
# Route-level origin tests
# ---------------------------------------------------------------------------


async def test_ws_rejects_unknown_origin():
    """A connection from an unrecognised origin must be closed with code 4003."""
    from mira.ws.routes import websocket_endpoint

    ws = _FakeWS(origin="https://evil.example.com")
    settings = _make_settings()

    with patch("mira.ws.routes.get_settings", return_value=settings):
        await websocket_endpoint(ws, token="dummy")

    assert ws.close_code == 4003
    assert not ws.accepted


async def test_ws_rejects_missing_origin():
    """A connection with no Origin header must be closed with code 4003."""
    from mira.ws.routes import websocket_endpoint

    ws = _FakeWS(origin=None)
    settings = _make_settings()

    with patch("mira.ws.routes.get_settings", return_value=settings):
        await websocket_endpoint(ws, token="dummy")

    assert ws.close_code == 4003
    assert not ws.accepted


async def test_ws_accepts_allowed_origin():
    """A connection from an allowlisted origin must proceed to authentication."""
    from mira.ws.routes import websocket_endpoint

    ws = _FakeWS(origin="http://localhost:5173")
    settings = _make_settings()
    fake_user = _FakeUser()

    with patch("mira.ws.routes.get_settings", return_value=settings), \
         patch("mira.ws.routes.decode_access_token", new=AsyncMock(return_value=fake_user)):
        await websocket_endpoint(ws, token="dummy")

    assert ws.accepted
    assert ws.close_code != 4003


async def test_ws_accepts_second_allowed_origin():
    """Both origins in the default allowlist are accepted."""
    from mira.ws.routes import websocket_endpoint

    ws = _FakeWS(origin="http://localhost:8765")
    settings = _make_settings()
    fake_user = _FakeUser()

    with patch("mira.ws.routes.get_settings", return_value=settings), \
         patch("mira.ws.routes.decode_access_token", new=AsyncMock(return_value=fake_user)):
        await websocket_endpoint(ws, token="dummy")

    assert ws.accepted
    assert ws.close_code != 4003


# ---------------------------------------------------------------------------
# Settings unit tests
# ---------------------------------------------------------------------------


class TestAllowedOriginsParsing:
    def test_parses_comma_separated_origins(self):
        settings = _make_settings("http://localhost:5173,http://localhost:8765")
        assert settings.allowed_origins_set == frozenset({
            "http://localhost:5173",
            "http://localhost:8765",
        })

    def test_handles_extra_whitespace(self):
        settings = _make_settings("http://localhost:5173 , http://localhost:8765 ")
        assert "http://localhost:5173" in settings.allowed_origins_set
        assert "http://localhost:8765" in settings.allowed_origins_set

    def test_ignores_empty_segments(self):
        settings = _make_settings("http://localhost:5173,,http://localhost:8765,")
        result = settings.allowed_origins_set
        assert "" not in result
        assert len(result) == 2

    def test_single_origin(self):
        settings = _make_settings("https://mira.example.com")
        assert settings.allowed_origins_set == frozenset({"https://mira.example.com"})

    def test_returns_frozenset(self):
        settings = _make_settings("http://localhost:5173")
        assert isinstance(settings.allowed_origins_set, frozenset)
