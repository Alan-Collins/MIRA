"""Tests for Settings startup validation."""

from __future__ import annotations

import os

import pytest
from pydantic import ValidationError


def _make_settings(**overrides):
    """Instantiate Settings with required fields, applying overrides."""
    from mira.config import Settings

    env = {
        "ANTHROPIC_API_KEY": "test-api-key",
        "MIRA_JWT_SECRET": "a" * 32,
        **overrides,
    }
    return Settings(**{Settings.model_fields[k].alias or k: v for k, v in env.items()})


def _make_settings_from_env(**env_vars):
    """Instantiate Settings by patching os.environ (exercises the alias path)."""
    original = {k: os.environ.get(k) for k in env_vars}
    for k, v in env_vars.items():
        os.environ[k] = v
    try:
        from mira.config import Settings
        return Settings()  # type: ignore[call-arg]
    finally:
        for k, orig in original.items():
            if orig is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = orig


class TestJwtSecretValidation:
    def test_jwt_secret_default_rejected(self):
        with pytest.raises(ValidationError) as exc_info:
            _make_settings_from_env(
                ANTHROPIC_API_KEY="test-api-key",
                MIRA_JWT_SECRET="change-me-in-production",
            )
        assert "MIRA_JWT_SECRET" in str(exc_info.value)

    def test_jwt_secret_too_short_rejected(self):
        with pytest.raises(ValidationError) as exc_info:
            _make_settings_from_env(
                ANTHROPIC_API_KEY="test-api-key",
                MIRA_JWT_SECRET="a" * 31,
            )
        assert "MIRA_JWT_SECRET" in str(exc_info.value)

    def test_jwt_secret_exactly_32_chars_accepted(self):
        settings = _make_settings_from_env(
            ANTHROPIC_API_KEY="test-api-key",
            MIRA_JWT_SECRET="a" * 32,
        )
        assert settings.jwt_secret == "a" * 32

    def test_jwt_secret_longer_than_32_accepted(self):
        secret = "x" * 64
        settings = _make_settings_from_env(
            ANTHROPIC_API_KEY="test-api-key",
            MIRA_JWT_SECRET=secret,
        )
        assert settings.jwt_secret == secret

    def test_jwt_secret_empty_rejected(self):
        with pytest.raises(ValidationError) as exc_info:
            _make_settings_from_env(
                ANTHROPIC_API_KEY="test-api-key",
                MIRA_JWT_SECRET="",
            )
        assert "MIRA_JWT_SECRET" in str(exc_info.value)
