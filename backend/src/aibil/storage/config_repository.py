"""aiosqlite-backed ConfigRepository for system-wide settings."""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


CONFIG_DEFAULTS: dict[str, str] = {
    "supervisor_model": "claude-haiku-4-5",
    "student_model": "claude-haiku-4-5",
    "pair_coder_model": "claude-haiku-4-5",
    "max_tokens": "1024",
    "allow_registration": "false",
    "supervisor_personality": "warm",
}


class ConfigRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get(self, key: str) -> str | None:
        async with self._conn.execute(
            "SELECT value FROM system_config WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def set(self, key: str, value: str) -> None:
        await self._conn.execute(
            "INSERT INTO system_config (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, _now_iso()),
        )
        await self._conn.commit()

    async def list_all(self) -> dict[str, str]:
        async with self._conn.execute(
            "SELECT key, value FROM system_config ORDER BY key"
        ) as cur:
            rows = await cur.fetchall()
        return {r[0]: r[1] for r in rows}
