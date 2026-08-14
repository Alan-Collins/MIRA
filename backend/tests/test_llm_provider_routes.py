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
    assert set(anthropic) == {
        "name",
        "display_name",
        "configured",
        "active",
        "tiers",
        "supports_reasoning_effort",
        "supports_batch",
    }
    assert anthropic["display_name"] == "Anthropic (Claude)"
    assert anthropic["configured"] is True
    # No llm_provider config set and no env override ⇒ anthropic is the default active.
    assert anthropic["active"] is True
    # Tier → concrete model map is surfaced for the model-quality selector.
    assert anthropic["tiers"] == {
        "fast": "claude-haiku-4-5",
        "balanced": "claude-sonnet-4-6",
        "best": "claude-opus-4-8",
    }


def test_list_providers_exposes_tier_selection(client: TestClient):
    token = _manager_token(client)
    body = client.get("/manager/llm/providers", headers=_auth(token)).json()
    assert body["model_tier_names"] == ["fast", "balanced", "best"]
    # Default tier is balanced until a manager changes it.
    assert body["model_tier"] == "balanced"


def test_list_providers_exposes_reasoning_effort(client: TestClient):
    token = _manager_token(client)
    body = client.get("/manager/llm/providers", headers=_auth(token)).json()
    # 'minimal' is deliberately absent: gpt-5.6 400s on it.
    assert body["reasoning_effort_levels"] == [
        "default", "none", "low", "medium", "high", "xhigh", "max",
    ]
    # Defaults to the "default" sentinel until a manager changes it.
    assert body["reasoning_effort"] == "default"


def test_list_providers_flags_reasoning_support_per_provider(client: TestClient):
    """Only the Responses provider applies reasoning effort; the UI gates on this.

    Anthropic and the local OpenAI-compatible provider silently ignore
    ``LLMRequest.reasoning_effort``, so they must report it as unsupported
    rather than leaving the manager a live-looking but inert control.
    """
    token = _manager_token(client)
    providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
    support = {p["name"]: p["supports_reasoning_effort"] for p in providers}
    assert support["openai_responses"] is True
    assert support["anthropic"] is False
    assert support["openai"] is False


def test_list_providers_flags_batch_support_per_provider(client: TestClient):
    """The batch toggle in System Configuration gates on this.

    Only the Responses provider implements a batch API, so on any other provider
    the setting is inert — and a live-looking switch that silently does nothing
    is worse than one the manager can see is unavailable.
    """
    token = _manager_token(client)
    providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
    support = {p["name"]: p["supports_batch"] for p in providers}
    assert support["openai_responses"] is True
    assert support["anthropic"] is False
    assert support["openai"] is False


def test_list_providers_defaults_reasoning_support_false_for_plugins(client: TestClient):
    """A provider that never declares the capability is reported unsupported."""
    token = _manager_token(client)
    with _temp_provider(client, _UnconfiguredProvider):
        providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
        unc = next(p for p in providers if p["name"] == "unconfigured_test")
        assert unc["supports_reasoning_effort"] is False


def test_patch_config_accepts_effort_while_unsupported_provider_active(client: TestClient):
    """Effort stays writable regardless of the active provider.

    The stored value must survive a switch to a provider without reasoning
    control and back again, so validation is deliberately provider-blind.
    """
    token = _manager_token(client)
    client.patch(
        "/manager/config",
        json={"updates": {"llm_provider": "anthropic"}},
        headers=_auth(token),
    )
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_reasoning_effort": "medium"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    body = client.get("/manager/llm/providers", headers=_auth(token)).json()
    assert body["reasoning_effort"] == "medium"


def test_patch_config_accepts_valid_reasoning_effort(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_reasoning_effort": "high"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json()["config"]["llm_reasoning_effort"] == "high"
    body = client.get("/manager/llm/providers", headers=_auth(token)).json()
    assert body["reasoning_effort"] == "high"


def test_patch_config_rejects_unknown_reasoning_effort(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_reasoning_effort": "ludicrous"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert "ludicrous" in resp.json()["detail"]
    cfg = client.get("/manager/config", headers=_auth(token)).json()["config"]
    assert cfg.get("llm_reasoning_effort") != "ludicrous"


def test_patch_config_accepts_valid_model_tier(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_model_tier": "best"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json()["config"]["llm_model_tier"] == "best"
    body = client.get("/manager/llm/providers", headers=_auth(token)).json()
    assert body["model_tier"] == "best"


def test_patch_config_rejects_unknown_model_tier(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_model_tier": "turbo"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert "turbo" in resp.json()["detail"]
    cfg = client.get("/manager/config", headers=_auth(token)).json()["config"]
    assert cfg.get("llm_model_tier") != "turbo"


def test_list_providers_includes_builtin_openai(client: TestClient, monkeypatch):
    monkeypatch.delenv("LOCAL_LLM_BASE_URL", raising=False)
    token = _manager_token(client)
    providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
    openai_info = next(p for p in providers if p["name"] == "openai")
    # The Chat Completions provider is scoped to local / OpenAI-compatible
    # servers; the plain "OpenAI" name now belongs to the Responses provider.
    assert openai_info["display_name"] == "OpenAI-compatible (local / self-hosted)"
    # Without LOCAL_LLM_BASE_URL the built-in lists as unconfigured/inactive.
    assert openai_info["configured"] is False
    assert openai_info["active"] is False


def test_list_providers_responses_named_openai(client: TestClient):
    token = _manager_token(client)
    providers = client.get("/manager/llm/providers", headers=_auth(token)).json()["providers"]
    responses_info = next(p for p in providers if p["name"] == "openai_responses")
    # The Responses provider is the one that actually works against real OpenAI,
    # so it owns the plain "OpenAI" display name.
    assert responses_info["display_name"] == "OpenAI"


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


# ---------------------------------------------------------------------------
# Pricing and the student spend limit
# ---------------------------------------------------------------------------


def test_patch_config_accepts_a_price_change(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_price_input": "2.00", "llm_price_batch_output": "6.25"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    cfg = resp.json()["config"]
    assert cfg["llm_price_input"] == "2.00"
    assert cfg["llm_price_batch_output"] == "6.25"


def test_patch_config_accepts_a_zero_price(client: TestClient):
    """Zero is a real rate — OpenAI does not bill cache writes."""
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_price_cache_write": "0"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200


def test_patch_config_rejects_an_unparseable_price(client: TestClient):
    """A price that silently fell back to a default would misprice every limit."""
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_price_input": "$3.00"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    cfg = client.get("/manager/config", headers=_auth(token)).json()["config"]
    assert cfg["llm_price_input"] != "$3.00"


def test_patch_config_rejects_a_negative_price(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"llm_price_output": "-1"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400


def test_patch_config_accepts_a_spend_limit_and_period(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={
            "updates": {
                "student_spend_limit_usd": "12.50",
                "student_spend_limit_period": "week",
            }
        },
        headers=_auth(token),
    )
    assert resp.status_code == 200
    cfg = resp.json()["config"]
    assert cfg["student_spend_limit_usd"] == "12.50"
    assert cfg["student_spend_limit_period"] == "week"


def test_patch_config_rejects_an_unknown_spend_period(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"student_spend_limit_period": "fortnight"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
    assert "fortnight" in resp.json()["detail"]


def test_patch_config_rejects_a_negative_spend_limit(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"student_spend_limit_usd": "-5"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400


def test_patch_config_accepts_a_valid_usage_timezone(client: TestClient):
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"usage_timezone": "Europe/Dublin"}},
        headers=_auth(token),
    )
    assert resp.status_code == 200
    assert resp.json()["config"]["usage_timezone"] == "Europe/Dublin"


def test_patch_config_accepts_a_blank_usage_timezone(client: TestClient):
    """Blank means "use the course run's zone", which is the shipped default."""
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"usage_timezone": ""}},
        headers=_auth(token),
    )
    assert resp.status_code == 200


def test_patch_config_rejects_an_unknown_usage_timezone(client: TestClient):
    """Saved unchecked, it would silently fall back and file usage under the
    wrong day for everyone."""
    token = _manager_token(client)
    resp = client.patch(
        "/manager/config",
        json={"updates": {"usage_timezone": "Mars/Olympus_Mons"}},
        headers=_auth(token),
    )
    assert resp.status_code == 400
