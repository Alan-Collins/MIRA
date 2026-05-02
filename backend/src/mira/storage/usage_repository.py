"""UsageRepository — per-user daily LLM token tracking."""

from __future__ import annotations

import aiosqlite


class UsageRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def increment_usage(
        self, user_id: int, date: str, input_tokens: int, output_tokens: int
    ) -> None:
        await self._conn.execute(
            """INSERT INTO llm_usage (user_id, date, input_tokens, output_tokens)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (user_id, date) DO UPDATE SET
                   input_tokens = input_tokens + excluded.input_tokens,
                   output_tokens = output_tokens + excluded.output_tokens""",
            (user_id, date, input_tokens, output_tokens),
        )
        await self._conn.commit()

    async def get_usage(self, user_id: int, date: str) -> tuple[int, int]:
        """Returns (input_tokens, output_tokens) for the given day, or (0, 0)."""
        async with self._conn.execute(
            "SELECT input_tokens, output_tokens FROM llm_usage WHERE user_id = ? AND date = ?",
            (user_id, date),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return (0, 0)
        return (row[0], row[1])
