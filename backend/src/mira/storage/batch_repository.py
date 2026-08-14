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

# Turnaround histogram bins as (label, exclusive upper bound in seconds); the
# last bin is open-ended. A 1–2–5 progression, finest where the distribution
# actually sits — measured turnaround on a one-session summary batch is minutes,
# so a single "under a minute" bucket would hold most of the sample.
TURNAROUND_BINS: tuple[tuple[str, int | None], ...] = (
    ("<30s", 30),
    ("30–60s", 60),
    ("1–2m", 120),
    ("2–5m", 300),
    ("5–10m", 600),
    ("10–30m", 1800),
    ("30–60m", 3600),
    ("1–2h", 7200),
    ("2–5h", 18000),
    ("5–12h", 43200),
    ("12–24h", 86400),
    ("24h+", None),
)


def _bin_index(seconds: int) -> int:
    for index, (_, upper) in enumerate(TURNAROUND_BINS):
        if upper is None or seconds < upper:
            return index
    return len(TURNAROUND_BINS) - 1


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

    async def _successful_durations(self) -> dict[str, list[int]]:
        """Per-kind turnaround samples for batches that actually produced results.

        A failed or expired batch has a turnaround too — it is how long the
        deployment waited before finding out — but it is not a slow success, and
        blending the two inflated the percentiles and could trip the "approaching
        the 24h window" warning on what was really a fault. `status` cannot
        separate them (the poller marks a dead batch applied as well, since there
        is nothing further to do with it), so `error` is the discriminator.
        """
        async with self._conn.execute(
            "SELECT kind, submitted_at, completed_at, "
            "provider_submitted_at, provider_completed_at "
            "FROM llm_batch_jobs WHERE completed_at IS NOT NULL AND error IS NULL"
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
        return by_kind

    async def turnaround_histogram(self) -> dict[str, dict]:
        """Per kind: the distribution of successful turnarounds, plus a failure count.

        Session summaries are submitted one session per batch, so a bar here is
        a count of students and the shape is "how long a student waits for their
        debrief" — the measurement that decides whether batching is worth having
        on at all. Bins are 1–2–5 across the range, finest at the fast end where
        the real distribution sits: a single `<1m` bucket would swallow most of
        the sample and say nothing.

        Every bin is returned, empty ones included — the gaps are part of the
        shape. Failures are counted, never binned: a long run finished and needs
        nothing, while an expired batch needs resubmitting.
        """
        by_kind = await self._successful_durations()

        async with self._conn.execute(
            "SELECT kind, COUNT(*) FROM llm_batch_jobs"
            " WHERE completed_at IS NOT NULL AND error IS NOT NULL GROUP BY kind"
        ) as cur:
            failed_by_kind = {kind: count for kind, count in await cur.fetchall()}

        result: dict[str, dict] = {}
        for kind in set(by_kind) | set(failed_by_kind):
            samples = by_kind.get(kind, [])
            counts = [0] * len(TURNAROUND_BINS)
            for value in samples:
                counts[_bin_index(value)] += 1
            result[kind] = {
                "completed": len(samples),
                "failed": failed_by_kind.get(kind, 0),
                "bins": [
                    {"label": label, "count": count}
                    for (label, _), count in zip(TURNAROUND_BINS, counts)
                ],
            }
        return result

    async def turnaround_stats(self) -> dict[str, dict[str, int]]:
        """Provider-side turnaround per kind: count, median, p90, max (seconds).

        Percentiles use nearest-rank on the sorted sample, which needs no
        interpolation and returns a real observed value — the right choice for a
        small sample where an interpolated "p90" would be a number that never
        actually happened. Measured over successful batches only; see
        ``_successful_durations``.
        """
        by_kind = await self._successful_durations()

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
