"""LtiRegistrationRepository: CRUD, lookups, and idempotent env-seeding."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.storage.lti_registration_repository import (
    LtiRegistrationRepository,
    parse_registration_env,
)
from mira.storage.sqlite import SqliteRepository


SEED = {
    "issuer": "https://canvas.instructure.com",
    "client_id": "10000000000001",
    "deployment_id": "1:abc123",
    "auth_login_url": "https://canvas.instructure.com/api/lti/authorize_redirect",
    "token_url": "https://canvas.instructure.com/login/oauth2/token",
    "key_set_url": "https://canvas.instructure.com/api/lti/security/jwks",
}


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
    return LtiRegistrationRepository(sqlite_repo._conn)


async def test_create_and_get_by_issuer_client(repo: LtiRegistrationRepository):
    created = await repo.create(**SEED, audience="aud-x", context_id="ctx-1")
    assert created.id > 0
    fetched = await repo.get_by_issuer_client(SEED["issuer"], SEED["client_id"])
    assert fetched is not None
    assert fetched.deployment_id == SEED["deployment_id"]
    assert fetched.audience == "aud-x"
    assert fetched.context_id == "ctx-1"


async def test_get_by_issuer_client_missing_returns_none(repo: LtiRegistrationRepository):
    assert await repo.get_by_issuer_client("https://nope", "nobody") is None


async def test_get_by_issuer_returns_all_clients(repo: LtiRegistrationRepository):
    await repo.create(**SEED)
    await repo.create(**{**SEED, "client_id": "20000000000002"})
    regs = await repo.get_by_issuer(SEED["issuer"])
    assert {r.client_id for r in regs} == {"10000000000001", "20000000000002"}


async def test_ensure_seeded_inserts_once_and_is_idempotent(
    repo: LtiRegistrationRepository,
):
    data = parse_registration_env(json.dumps(SEED))
    first = await repo.ensure_seeded(data)
    # Second call on "restart" must not create a duplicate row.
    second = await repo.ensure_seeded(data)
    assert first.id == second.id
    assert len(await repo.list_all()) == 1


async def test_parse_registration_env_rejects_missing_field():
    incomplete = {k: v for k, v in SEED.items() if k != "token_url"}
    with pytest.raises(ValueError, match="token_url"):
        parse_registration_env(json.dumps(incomplete))


async def test_parse_registration_env_rejects_bad_json():
    with pytest.raises(ValueError, match="valid JSON"):
        parse_registration_env("{not json")


async def test_parse_registration_env_normalizes_optionals():
    parsed = parse_registration_env(json.dumps(SEED))
    assert parsed["audience"] is None
    assert parsed["context_id"] is None
