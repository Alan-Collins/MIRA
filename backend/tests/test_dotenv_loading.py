"""The .env file must be loaded into os.environ at startup.

Regression test: LLM providers detect their API keys by reading os.environ
directly (env-only key handling per the plugin contract). pydantic-settings
reads .env only into the Settings object, never the process environment, so
without an explicit load the provider registry sees no configured provider and
startup fails even when .env has valid keys.
"""

from __future__ import annotations

import os

import pytest


@pytest.fixture
def _clean_settings_cache():
    from mira.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_get_settings_populates_os_environ_from_dotenv(
    tmp_path, monkeypatch, _clean_settings_cache
):
    monkeypatch.delenv("MIRA_DISABLE_DOTENV", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "ANTHROPIC_API_KEY=sk-ant-from-dotenv\n"
        "OPENAI_API_KEY=sk-proj-from-dotenv\n"
        f"MIRA_JWT_SECRET={'z' * 40}\n"
    )
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    try:
        from mira.config import get_settings

        get_settings()

        # The provider registry reads these directly off os.environ.
        assert os.environ.get("ANTHROPIC_API_KEY") == "sk-ant-from-dotenv"
        assert os.environ.get("OPENAI_API_KEY") == "sk-proj-from-dotenv"
    finally:
        os.environ.pop("ANTHROPIC_API_KEY", None)
        os.environ.pop("OPENAI_API_KEY", None)


def test_real_os_environ_wins_over_dotenv(
    tmp_path, monkeypatch, _clean_settings_cache
):
    """A key already exported in the environment is not clobbered by .env."""
    monkeypatch.delenv("MIRA_DISABLE_DOTENV", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "ANTHROPIC_API_KEY=sk-ant-from-dotenv\n"
        f"MIRA_JWT_SECRET={'z' * 40}\n"
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-from-real-env")

    from mira.config import get_settings

    get_settings()

    assert os.environ["ANTHROPIC_API_KEY"] == "sk-ant-from-real-env"
