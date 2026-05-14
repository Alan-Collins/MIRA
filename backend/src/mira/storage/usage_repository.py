"""UsageRepository — per-user daily LLM token tracking."""

from __future__ import annotations

import aiosqlite


class UsageRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def increment_usage(
        self,
        user_id: int,
        date: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cache_read_tokens: int = 0,
        cache_creation_tokens: int = 0,
        label: str = "",
    ) -> None:
        await self._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (user_id, date, model, label) DO UPDATE SET
                   input_tokens = input_tokens + excluded.input_tokens,
                   output_tokens = output_tokens + excluded.output_tokens,
                   cache_read_tokens = cache_read_tokens + excluded.cache_read_tokens,
                   cache_creation_tokens = cache_creation_tokens + excluded.cache_creation_tokens""",
            (user_id, date, model, label, input_tokens, output_tokens,
             cache_read_tokens, cache_creation_tokens),
        )
        await self._conn.commit()

    async def get_usage(self, user_id: int, date: str) -> tuple[int, int]:
        """Returns (input_tokens, output_tokens) summed across all models for the given day."""
        async with self._conn.execute(
            """SELECT COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0)
               FROM llm_usage WHERE user_id = ? AND date = ?""",
            (user_id, date),
        ) as cur:
            row = await cur.fetchone()
        return (row[0], row[1]) if row else (0, 0)

    async def get_effective_input_usage(
        self,
        user_id: int,
        date: str,
        *,
        cache_read_weight: float = 0.10,
        cache_creation_weight: float = 1.25,
    ) -> tuple[int, int]:
        """Returns (effective_input_tokens, output_tokens) for the given user-day.

        effective_input = input + cache_creation_weight * cache_creation_tokens
                                + cache_read_weight * cache_read_tokens

        Default weights match Sonnet pricing ratios: cache reads are 0.10× base
        input, cache writes are 1.25× base input.
        """
        async with self._conn.execute(
            """SELECT COALESCE(SUM(input_tokens), 0),
                      COALESCE(SUM(output_tokens), 0),
                      COALESCE(SUM(cache_read_tokens), 0),
                      COALESCE(SUM(cache_creation_tokens), 0)
               FROM llm_usage WHERE user_id = ? AND date = ?""",
            (user_id, date),
        ) as cur:
            row = await cur.fetchone()
        inp, out, cache_read, cache_creation = row if row else (0, 0, 0, 0)
        effective = (
            inp
            + int(round(cache_read * cache_read_weight))
            + int(round(cache_creation * cache_creation_weight))
        )
        return (effective, out)
