"""aiosqlite-backed repository for Canvas LTI 1.3 platform registrations.

One row per Canvas deployment (issuer + client_id + deployment_id). Session 03's
launch flow looks a registration up by ``(issuer, client_id)`` to validate an
incoming launch and to build outbound URLs. For the single-course MVP the row is
seeded from env on startup (see ``ensure_seeded`` / ``parse_registration_env``),
mirroring the admin-account seed in ``UserRepository.initialize``; multi-registration
CRUD UI is out of scope.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import aiosqlite

# Fields accepted from the env seed / required to build a registration row.
_REQUIRED_SEED_FIELDS = (
    "issuer",
    "client_id",
    "deployment_id",
    "auth_login_url",
    "token_url",
    "key_set_url",
)
_OPTIONAL_SEED_FIELDS = ("audience", "context_id")

_COLUMNS = (
    "id, issuer, client_id, deployment_id, auth_login_url, token_url, "
    "key_set_url, audience, context_id, created_at"
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class LtiRegistration:
    id: int
    issuer: str
    client_id: str
    deployment_id: str
    auth_login_url: str
    token_url: str
    key_set_url: str
    audience: str | None
    context_id: str | None
    created_at: str


def _row_to_registration(row: tuple) -> LtiRegistration:
    return LtiRegistration(
        id=row[0],
        issuer=row[1],
        client_id=row[2],
        deployment_id=row[3],
        auth_login_url=row[4],
        token_url=row[5],
        key_set_url=row[6],
        audience=row[7],
        context_id=row[8],
        created_at=row[9],
    )


def parse_registration_env(raw_json: str) -> dict[str, Any]:
    """Parse and validate a ``MIRA_LTI_REGISTRATION_JSON`` seed blob.

    Raises ``ValueError`` on invalid JSON or missing required fields so a
    misconfigured seed fails startup loudly rather than silently skipping LTI.
    """
    import json

    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValueError(f"MIRA_LTI_REGISTRATION_JSON is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("MIRA_LTI_REGISTRATION_JSON must be a JSON object")
    missing = [f for f in _REQUIRED_SEED_FIELDS if not data.get(f)]
    if missing:
        raise ValueError(
            f"MIRA_LTI_REGISTRATION_JSON is missing required field(s): {', '.join(missing)}"
        )
    cleaned: dict[str, Any] = {f: str(data[f]) for f in _REQUIRED_SEED_FIELDS}
    for f in _OPTIONAL_SEED_FIELDS:
        value = data.get(f)
        cleaned[f] = str(value) if value else None
    return cleaned


class LtiRegistrationRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        issuer: str,
        client_id: str,
        deployment_id: str,
        auth_login_url: str,
        token_url: str,
        key_set_url: str,
        audience: str | None = None,
        context_id: str | None = None,
    ) -> LtiRegistration:
        created_at = _now_iso()
        async with self._conn.execute(
            "INSERT INTO lti_registrations "
            "(issuer, client_id, deployment_id, auth_login_url, token_url, "
            " key_set_url, audience, context_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                issuer, client_id, deployment_id, auth_login_url, token_url,
                key_set_url, audience, context_id, created_at,
            ),
        ) as cur:
            reg_id = cur.lastrowid
        await self._conn.commit()
        return LtiRegistration(
            id=reg_id or 0,
            issuer=issuer,
            client_id=client_id,
            deployment_id=deployment_id,
            auth_login_url=auth_login_url,
            token_url=token_url,
            key_set_url=key_set_url,
            audience=audience,
            context_id=context_id,
            created_at=created_at,
        )

    async def get_by_issuer_client(
        self, issuer: str, client_id: str
    ) -> LtiRegistration | None:
        """Return the (lowest-id) registration for an issuer+client_id, or None.

        The single-course MVP has one deployment per client_id, so the first match
        is the launch's registration.
        """
        async with self._conn.execute(
            f"SELECT {_COLUMNS} FROM lti_registrations "
            "WHERE issuer = ? AND client_id = ? ORDER BY id LIMIT 1",
            (issuer, client_id),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_registration(row) if row is not None else None

    async def set_context_id(self, reg_id: int, context_id: str) -> None:
        """Pin the Canvas course (``context_id``) onto a registration (review V1).

        Called on the first successful launch. Fences JIT provisioning to the one
        registered course: subsequent launches whose ``context_id`` differs are
        rejected by the launch flow even if the Developer Key is enabled
        account-wide. Idempotent — writing the same value again is a no-op.
        """
        await self._conn.execute(
            "UPDATE lti_registrations SET context_id = ? WHERE id = ?",
            (context_id, reg_id),
        )
        await self._conn.commit()

    async def get_by_issuer(self, issuer: str) -> list[LtiRegistration]:
        """All registrations for an issuer (Canvas cloud shares one issuer)."""
        async with self._conn.execute(
            f"SELECT {_COLUMNS} FROM lti_registrations WHERE issuer = ? ORDER BY id",
            (issuer,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_registration(r) for r in rows]

    async def _get_by_triple(
        self, issuer: str, client_id: str, deployment_id: str
    ) -> LtiRegistration | None:
        async with self._conn.execute(
            f"SELECT {_COLUMNS} FROM lti_registrations "
            "WHERE issuer = ? AND client_id = ? AND deployment_id = ?",
            (issuer, client_id, deployment_id),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_registration(row) if row is not None else None

    async def list_all(self) -> list[LtiRegistration]:
        async with self._conn.execute(
            f"SELECT {_COLUMNS} FROM lti_registrations ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_registration(r) for r in rows]

    async def ensure_seeded(self, data: dict[str, Any]) -> LtiRegistration:
        """Insert the seed row if no registration matches its issuer/client/deployment.

        Idempotent across restarts (the unique triple would reject a duplicate anyway;
        this returns the existing row instead of raising). ``data`` must already be
        validated by ``parse_registration_env``.
        """
        existing = await self._get_by_triple(
            data["issuer"], data["client_id"], data["deployment_id"]
        )
        if existing is not None:
            return existing
        return await self.create(
            issuer=data["issuer"],
            client_id=data["client_id"],
            deployment_id=data["deployment_id"],
            auth_login_url=data["auth_login_url"],
            token_url=data["token_url"],
            key_set_url=data["key_set_url"],
            audience=data.get("audience"),
            context_id=data.get("context_id"),
        )
