"""UsageRepository — per-user LLM token tracking, by local usage date.

``date`` is a **local** calendar date in the deployment's usage timezone (see
``mira/usage/periods.py``), which is what makes a student's day and week roll
over at their own midnight. ``batch`` separates deferred (batch-API) tokens from
live ones, because the two bill at different rates and a single row cannot carry
both.
"""

from __future__ import annotations

from dataclasses import dataclass

import aiosqlite


@dataclass(frozen=True)
class UsageTotals:
    """Summed tokens for one side (standard or batch) of a date window."""

    batch: bool
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int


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
        batch: bool = False,
    ) -> None:
        await self._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, batch, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (user_id, date, model, label, batch) DO UPDATE SET
                   input_tokens = input_tokens + excluded.input_tokens,
                   output_tokens = output_tokens + excluded.output_tokens,
                   cache_read_tokens = cache_read_tokens + excluded.cache_read_tokens,
                   cache_creation_tokens = cache_creation_tokens + excluded.cache_creation_tokens""",
            (user_id, date, model, label, 1 if batch else 0,
             input_tokens, output_tokens, cache_read_tokens, cache_creation_tokens),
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

    async def totals_in_range(
        self, user_id: int, start_date: str, end_date: str
    ) -> list[UsageTotals]:
        """Token totals for one user over an inclusive date window, split by ``batch``.

        Returns at most two rows (standard and batch). Splitting rather than
        summing is the point: the caller prices each side at its own rates.
        """
        async with self._conn.execute(
            """SELECT batch,
                      COALESCE(SUM(input_tokens), 0),
                      COALESCE(SUM(output_tokens), 0),
                      COALESCE(SUM(cache_read_tokens), 0),
                      COALESCE(SUM(cache_creation_tokens), 0)
               FROM llm_usage
               WHERE user_id = ? AND date >= ? AND date <= ?
               GROUP BY batch
               ORDER BY batch""",
            (user_id, start_date, end_date),
        ) as cur:
            rows = await cur.fetchall()
        return [
            UsageTotals(
                batch=bool(row[0]),
                input_tokens=row[1],
                output_tokens=row[2],
                cache_read_tokens=row[3],
                cache_creation_tokens=row[4],
            )
            for row in rows
        ]
