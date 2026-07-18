"""ConfigRepository: get, set, list_all, and default seeding."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.sqlite import SqliteRepository
from mira.storage.config_repository import ConfigRepository, CONFIG_DEFAULTS


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def repo(sqlite_repo: SqliteRepository):
    return ConfigRepository(sqlite_repo._conn)


async def test_defaults_seeded_on_connect(repo: ConfigRepository):
    all_config = await repo.list_all()
    for key in CONFIG_DEFAULTS:
        assert key in all_config
        assert all_config[key] == CONFIG_DEFAULTS[key]


async def test_get_returns_seeded_value(repo: ConfigRepository):
    value = await repo.get("max_tokens")
    assert value == CONFIG_DEFAULTS["max_tokens"]


async def test_get_returns_none_for_missing_key(repo: ConfigRepository):
    value = await repo.get("nonexistent_key")
    assert value is None


async def test_set_updates_existing_key(repo: ConfigRepository):
    await repo.set("max_tokens", "2048")
    value = await repo.get("max_tokens")
    assert value == "2048"


async def test_set_inserts_new_key(repo: ConfigRepository):
    await repo.set("custom_key", "custom_value")
    value = await repo.get("custom_key")
    assert value == "custom_value"


async def test_list_all_returns_all_entries(repo: ConfigRepository):
    all_config = await repo.list_all()
    assert isinstance(all_config, dict)
    assert len(all_config) >= len(CONFIG_DEFAULTS)
    for key in CONFIG_DEFAULTS:
        assert key in all_config


async def test_set_then_list_reflects_change(repo: ConfigRepository):
    await repo.set("mentor_model", "claude-sonnet-4-6")
    all_config = await repo.list_all()
    assert all_config["mentor_model"] == "claude-sonnet-4-6"


async def test_model_tier_defaults_to_balanced(repo: ConfigRepository):
    """Model choice is one deployment-wide quality tier, defaulting to balanced."""
    assert await repo.get("llm_model_tier") == "balanced"


async def test_legacy_per_role_model_keys_are_not_seeded(repo: ConfigRepository):
    """The former per-persona/per-pipeline `*_model` keys were replaced by the
    single `llm_model_tier` and are no longer seeded."""
    for key in (
        "student_model",
        "mentor_model",
        "pair_coder_model",
        "broken_code_model",
        "summarizer_model",
        "objective_extraction_model",
        "material_indexing_model",
        "module_review_model",
    ):
        assert await repo.get(key) is None


async def test_defaults_not_overwritten_on_reconnect(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    repo = ConfigRepository(r._conn)
    await repo.set("max_tokens", "4096")
    await r.close()

    r2 = SqliteRepository(tmp_path / "t.sqlite")
    await r2.connect()
    repo2 = ConfigRepository(r2._conn)
    value = await repo2.get("max_tokens")
    assert value == "4096"
    await r2.close()
