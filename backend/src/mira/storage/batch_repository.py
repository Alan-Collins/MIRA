"""BatchJobRepository — durable record of deferred (batch) LLM work.

One row per submitted batch. The provider's own batch id is the handle, so
polling survives a server restart; an in-process handle would strand the job and
the work would never be applied.

Turnaround statistics live here rather than in the stats route because they are
a property of the job table: a batch's turnaround is ``completed_at -
submitted_at``, measured only on jobs that actually finished.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

import aiosqlite

# Statuses that mean the provider is done with the batch, whatever the outcome.
TERMINAL_STATUSES = ("completed", "failed", "expired", "cancelled")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class BatchJob:
    batch_id: str
    provider: str
    kind: str
    status: str
    payload: dict
    item_count: int
    error: str | None
    submitted_at: str
    completed_at: str | None
    applied_at: str | None
    provider_submitted_at: int | None = None
    provider_completed_at: int | None = None
    # Per-item billing attribution ({custom_id: {"user_id", "label"}}), written
    # at submit time because a result's tokens are only known hours later, when
    # the caller's own context is long gone.
    item_meta: dict = field(default_factory=dict)


def _row_to_job(row) -> BatchJob:
    return BatchJob(
        batch_id=row[0],
        provider=row[1],
        kind=row[2],
        status=row[3],
        payload=json.loads(row[4] or "{}"),
        item_count=row[5],
        error=row[6],
        submitted_at=row[7],
        completed_at=row[8],
        applied_at=row[9],
        provider_submitted_at=row[10],
        provider_completed_at=row[11],
        item_meta=json.loads(row[12] or "{}"),
    )


_COLUMNS = (
    "batch_id, provider, kind, status, payload_json, item_count, "
    "error, submitted_at, completed_at, applied_at, "
    "provider_submitted_at, provider_completed_at, item_meta_json"
)


class BatchJobRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        batch_id: str,
        provider: str,
        kind: str,
        payload: dict,
        item_count: int,
        item_meta: dict | None = None,
    ) -> None:
        now = _now()
        await self._conn.execute(
            """INSERT INTO llm_batch_jobs
               (batch_id, provider, kind, status, payload_json, item_count,
                item_meta_json, submitted_at, created_at)
               VALUES (?, ?, ?, 'submitted', ?, ?, ?, ?, ?)""",
            (batch_id, provider, kind, json.dumps(payload), item_count,
             json.dumps(item_meta or {}), now, now),
        )
        await self._conn.commit()

    async def get(self, batch_id: str) -> BatchJob | None:
        async with self._conn.execute(
            f"SELECT {_COLUMNS} FROM llm_batch_jobs WHERE batch_id = ?", (batch_id,)
        ) as cur:
            row = await cur.fetchone()
        return _row_to_job(row) if row else None

    async def open_jobs(self) -> list[BatchJob]:
        """Jobs the poller still has work to do on.

        A job stays open until its results are *applied*, not merely until the
        provider finishes: a completed batch whose results were never written
        back still needs the poller's attention.
        """
        async with self._conn.execute(
            f"SELECT {_COLUMNS} FROM llm_batch_jobs "
            "WHERE applied_at IS NULL AND status != 'applied' "
            "ORDER BY submitted_at",
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_job(row) for row in rows]

    async def mark_status(self, batch_id: str, status: str) -> None:
        """Record a non-terminal status change (e.g. submitted → in_progress)."""
        await self._conn.execute(
            "UPDATE llm_batch_jobs SET status = ? WHERE batch_id = ?", (status, batch_id)
        )
        await self._conn.commit()

    async def mark_terminal(
        self,
        batch_id: str,
        *,
        status: str,
        error: str | None = None,
        provider_submitted_at: int | None = None,
        provider_completed_at: int | None = None,
    ) -> None:
        """Record a terminal status, stamping the completion clocks exactly once.

        ``provider_*`` are the provider's own epoch-second timestamps and are
        what turnaround is measured from; our local ``completed_at`` only says
        when the poller noticed, so it lags by up to one poll interval. Every
        stamp is COALESCE'd so re-polling a terminal job cannot move the clock.
        """
        await self._conn.execute(
            """UPDATE llm_batch_jobs
               SET status = ?,
                   error = COALESCE(?, error),
                   completed_at = COALESCE(completed_at, ?),
                   provider_submitted_at = COALESCE(provider_submitted_at, ?),
                   provider_completed_at = COALESCE(provider_completed_at, ?)
               WHERE batch_id = ?""",
            (status, error, _now(), provider_submitted_at, provider_completed_at, batch_id),
        )
        await self._conn.commit()

    async def mark_applied(self, batch_id: str) -> None:
        """Results have been written back; the poller can forget this job."""
        await self._conn.execute(
            "UPDATE llm_batch_jobs SET status = 'applied', applied_at = ? WHERE batch_id = ?",
            (_now(), batch_id),
        )
        await self._conn.commit()

    async def pending_item_counts(self) -> dict[str, int]:
        """Items still awaiting results, per kind.

        Counts *items*, not batches — "3 sessions awaiting summarisation" is the
        number a manager or student can act on.
        """
        async with self._conn.execute(
            "SELECT kind, COALESCE(SUM(item_count), 0) FROM llm_batch_jobs "
            "WHERE applied_at IS NULL AND status != 'applied' GROUP BY kind"
        ) as cur:
            rows = await cur.fetchall()
        return {row[0]: row[1] for row in rows}

    async def turnaround_stats(self) -> dict[str, dict[str, int]]:
        """Provider-side turnaround per kind: count, median, p90, max (seconds).

        Percentiles use nearest-rank on the sorted sample, which needs no
        interpolation and returns a real observed value — the right choice for a
        small sample where an interpolated "p90" would be a number that never
        actually happened.
        """
        async with self._conn.execute(
            "SELECT kind, submitted_at, completed_at, "
            "provider_submitted_at, provider_completed_at "
            "FROM llm_batch_jobs WHERE completed_at IS NOT NULL"
        ) as cur:
            rows = await cur.fetchall()

        by_kind: dict[str, list[int]] = {}
        for kind, submitted_at, completed_at, prov_start, prov_end in rows:
            delta = _turnaround_seconds(
                submitted_at, completed_at, prov_start, prov_end
            )
            if delta is None:
                continue
            by_kind.setdefault(kind, []).append(delta)

        stats: dict[str, dict[str, int]] = {}
        for kind, samples in by_kind.items():
            samples.sort()
            stats[kind] = {
                "count": len(samples),
                "median_seconds": _nearest_rank(samples, 0.5),
                "p90_seconds": _nearest_rank(samples, 0.9),
                "max_seconds": samples[-1],
            }
        return stats


def _turnaround_seconds(
    submitted_at: str,
    completed_at: str,
    provider_submitted_at: int | None,
    provider_completed_at: int | None,
) -> int | None:
    """Seconds the provider took, preferring its own clock over ours.

    Both provider stamps are needed for a usable span — one alone cannot be
    paired with a local stamp, since the two clocks measure different events.
    """
    if provider_submitted_at is not None and provider_completed_at is not None:
        return max(0, int(provider_completed_at - provider_submitted_at))
    try:
        delta = (
            datetime.fromisoformat(completed_at) - datetime.fromisoformat(submitted_at)
        ).total_seconds()
    except (TypeError, ValueError):
        return None
    return int(delta)


def _nearest_rank(sorted_samples: list[int], quantile: float) -> int:
    """Nearest-rank quantile: the ``ceil(q*n)``-th smallest observed value."""
    rank = max(1, math.ceil(quantile * len(sorted_samples)))
    return sorted_samples[rank - 1]
