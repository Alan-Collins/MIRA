"""Manager LLM-provider REST: GET /manager/llm/providers + PATCH validation.

Runs against the shared TestClient app, whose registry has the built-in
``anthropic`` provider configured (conftest sets ANTHROPIC_API_KEY). To exercise
the unconfigured-selection path, a throwaway unconfigured provider is registered
into the app's registry and removed afterward.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import ClassVar

from fastapi.testclient import TestClient

from mira.llm.base import LLMProvider, LLMResponse, LLMUsage


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class _UnconfiguredProvider(LLMProvider):
    name: ClassVar[str] = "unconfigured_test"
    display_name: ClassVar[str] = "Unconfigured Test"
    default_model: ClassVar[str] = "m"

    @classmethod
    def is_configured(cls) -> bool:
        return False

    @classmethod
    def create(cls) -> "LLMProvider":  # pragma: no cover — never selected
        return cls()

    async def generate(self, request, *, on_delta=None):  # pragma: no cover
        return LLMResponse(content=[], stop_reason="end_turn", usage=LLMUsage(0, 0), model="m")


@contextmanager
def _temp_provider(client: TestClient, cls):
    registry = client.app.state.provider_registry
    registry.register(cls)
    try:
        yield
    finally:
        registry._classes.pop(cls.name, None)
        registry._instances.pop(cls.name, None)


# ---------------------------------------------------------------------------
# GET /manager/llm/providers
# ---------------------------------------------------------------------------


def test_list_providers_shape_and_anthropic_active(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/llm/providers", headers=_auth(token))
    assert resp.status_code == 200
    providers = resp.json()["providers"]
    anthropic = next(p for p in providers if p["name"] == "anthropic")
    assert set(anthropic) == {"name", "display_name", "configured", "active"}
    assert anthropic["display_name"] == "Anthropic (Claude)"
    assert anthropic["configured"] is True
    # No llm_provider config set and no env override ⇒ anthropic is the default active.
    assert anthropic["active"] is True


def test_list_providers_includes_builtin_openai(client: TestClient, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    token = _manager_token(client)
    providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
    openai_info = next(p for p in providers if p["name"] == "openai")
    assert openai_info["display_name"] == "OpenAI"
    # Without OPENAI_API_KEY the built-in lists as unconfigured/inactive.
    assert openai_info["configured"] is False
    assert openai_info["active"] is False


def test_list_providers_reflects_configured_selection(client: TestClient):
    token = _manager_token(client)
    # Select anthropic explicitly; it stays active because it is configured.
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_provider": "anthropic"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
    active = [p["name"] for p in providers if p["active"]]
    assert active == ["anthropic"]


def test_list_providers_shows_unconfigured_flag(client: TestClient):
    token = _manager_token(client)
    with _temp_provider(client, _UnconfiguredProvider):
        providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
        unc = next(p for p in providers if p["name"] == "unconfigured_test")
        assert unc["configured"] is False
        assert unc["active"] is False


def test_list_providers_requires_manager(client: TestClient):
    # Create a regular user and confirm they are forbidden.
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "regular_llm", "password": "securepass12345", "role": "user"},
        headers=_auth(mgr),
    )
    user_token = client.post(
        "/auth/login", json={"username": "regular_llm", "password": "securepass12345"}
    ).json()["token"]
    resp = client.get("/manager/llm/providers", headers=_auth(user_token))
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# PATCH /manager/config validation for llm_provider
# ---------------------------------------------------------------------------


def test_patch_config_accepts_configured_provider(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_provider": "anthropic"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json()["config"]["llm_provider"] == "anthropic"


def test_patch_config_rejects_unknown_provider(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_provider": "ghost_provider"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert "ghost_provider" in resp.json()["detail"]
    # The bad value must not have been written.
    cfg = client.get("/manager/config", headers=_auth(token)).json()["config"]
    assert cfg.get("llm_provider") != "ghost_provider"


def test_patch_config_rejects_unconfigured_provider(client: TestClient):
    token = _manager_token(client)
    with _temp_provider(client, _UnconfiguredProvider):
        resp = client.patch(
            "/manager/config",
            json={"updates": {"llm_provider": "unconfigured_test"}},
            headers=_auth(token),
        )
    assert resp.status_code == 400
    assert "unconfigured_test" in resp.json()["detail"]


def test_patch_config_still_writes_other_keys_normally(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"student_banner_text": "hi there"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json()["config"]["student_banner_text"] == "hi there"
