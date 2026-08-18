"""Pre-bucketed latency counters for the manager's responsiveness report.

Why counters and not one row per call: a bin incremented in place costs a single
UPSERT and never grows, however busy the deployment gets. The price is real and
worth stating — **bucket edges and dimensions are frozen at write time**. The raw
values are not kept, so a distribution that turns out to sit inside one bar
cannot be re-cut afterwards, and a slice nobody thought to key on is
unrecoverable. (The batch turnaround histogram does not have this problem
because it bins at query time from timestamps `llm_batch_jobs` keeps anyway.)

`count`, `total_ms` and `max_ms` live in the same row for exactly that reason.
Count and sum give an exact mean; max gives the exact worst case. Both survive
edges that turn out wrong, when the bins alone would not.

Two shapes are stored:

* **measurements** — something took a length of time (`record`), binned.
* **events** — something happened and there is nothing to time (`record_event`),
  such as a student turned away because the runner queue was full. A tally, not
  a distribution, so it gets no bins.
"""

from __future__ import annotations

from typing import Any

import aiosqlite


# Per-metric ladders. A two-second container start is a problem where a
# two-second model reply is not, so they cannot share one ladder without both
# landing in the same bar and saying nothing about either. Upper edge is
# exclusive; the final `None` is the overflow bin.
_LLM_BINS: tuple[tuple[str, int | None], ...] = (
    ("<250ms", 250),
    ("250-500ms", 500),
    ("500ms-1s", 1000),
    ("1-2s", 2000),
    ("2-4s", 4000),
    ("4-8s", 8000),
    ("8-15s", 15000),
    ("15-30s", 30000),
    ("30s+", None),
)

_RUN_BINS: tuple[tuple[str, int | None], ...] = (
    ("<50ms", 50),
    ("50-100ms", 100),
    ("100-200ms", 200),
    ("200-400ms", 400),
    ("400-800ms", 800),
    ("800ms-1.6s", 1600),
    ("1.6-3.2s", 3200),
    ("3.2-6.4s", 6400),
    ("6.4s+", None),
)

LATENCY_BINS: dict[str, tuple[tuple[str, int | None], ...]] = {
    # Model latency — tracks the provider, not the host.
    "llm_ttft": _LLM_BINS,
    "llm_total": _LLM_BINS,
    # Code runs — these are what move when the box is under pressure.
    "run_queue_wait": _RUN_BINS,
    "run_container": _RUN_BINS,
    "run_exec": _RUN_BINS,
    "run_total": _RUN_BINS,
}

# Tallies with no duration to bin.
EVENT_METRICS: frozenset[str] = frozenset({"runner_busy", "run_timeout", "run_oom"})


def bin_index(metric: str, value_ms: int) -> int:
    """Which bin ``value_ms`` falls in, for ``metric``'s ladder."""
    bins = LATENCY_BINS[metric]
    for index, (_, upper) in enumerate(bins):
        if upper is None or value_ms < upper:
            return index
    return len(bins) - 1


class LatencyRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def record(
        self, metric: str, value_ms: int, *, dimension: str, date: str
    ) -> None:
        """Add one measurement to ``metric``'s counters for this date/dimension.

        A negative value is clamped to zero rather than dropped: monotonic clocks
        make it near-impossible, but silently discarding a sample understates the
        count that everything else is computed against.
        """
        if metric not in LATENCY_BINS:
            raise ValueError(f"unknown latency metric: {metric}")
        value = max(0, int(value_ms))
        index = bin_index(metric, value)
        await self._conn.execute(
            "INSERT INTO latency_counters"
            " (metric, date, dimension, bin_index, count, total_ms, max_ms)"
            " VALUES (?, ?, ?, ?, 1, ?, ?)"
            " ON CONFLICT(metric, date, dimension, bin_index) DO UPDATE SET"
            "   count = count + 1,"
            "   total_ms = total_ms + excluded.total_ms,"
            "   max_ms = MAX(max_ms, excluded.max_ms)",
            (metric, date, dimension, index, value, value),
        )
        await self._conn.commit()

    async def record_event(self, metric: str, *, dimension: str, date: str) -> None:
        """Tally one occurrence of something with no duration."""
        if metric not in EVENT_METRICS:
            raise ValueError(f"unknown latency event metric: {metric}")
        await self._conn.execute(
            "INSERT INTO latency_events (metric, date, dimension, count)"
            " VALUES (?, ?, ?, 1)"
            " ON CONFLICT(metric, date, dimension) DO UPDATE SET count = count + 1",
            (metric, date, dimension),
        )
        await self._conn.commit()

    async def summary(
        self, *, metric: str | None = None, since: str | None = None
    ) -> list[dict[str, Any]]:
        """One row per (metric, date, dimension), with its full bin ladder.

        Empty bins are returned too: the gaps are part of the shape, and a
        ladder that changes length between rows cannot be charted.
        """
        clauses = []
        params: list[Any] = []
        if metric is not None:
            clauses.append("metric = ?")
            params.append(metric)
        if since is not None:
            clauses.append("date >= ?")
            params.append(since)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        async with self._conn.execute(
            "SELECT metric, date, dimension, bin_index, count, total_ms, max_ms"
            f" FROM latency_counters{where}"
            " ORDER BY metric, date, dimension, bin_index",
            params,
        ) as cur:
            rows = await cur.fetchall()

        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for metric_name, date, dimension, index, count, total_ms, max_ms in rows:
            key = (metric_name, date, dimension)
            entry = grouped.get(key)
            if entry is None:
                ladder = LATENCY_BINS[metric_name]
                entry = {
                    "metric": metric_name,
                    "date": date,
                    "dimension": dimension,
                    "count": 0,
                    "total_ms": 0,
                    "max_ms": 0,
                    "mean_ms": None,
                    "bins": [
                        {"label": label, "upper_ms": upper, "count": 0}
                        for label, upper in ladder
                    ],
                }
                grouped[key] = entry
            entry["bins"][index]["count"] = count
            entry["count"] += count
            entry["total_ms"] += total_ms
            entry["max_ms"] = max(entry["max_ms"], max_ms)

        for entry in grouped.values():
            entry["mean_ms"] = (
                round(entry["total_ms"] / entry["count"]) if entry["count"] else None
            )
        return list(grouped.values())

    async def event_counts(self, *, since: str | None = None) -> list[dict[str, Any]]:
        where = " WHERE date >= ?" if since is not None else ""
        params = [since] if since is not None else []
        async with self._conn.execute(
            "SELECT metric, date, dimension, count"
            f" FROM latency_events{where}"
            " ORDER BY metric, date, dimension",
            params,
        ) as cur:
            rows = await cur.fetchall()
        return [
            {"metric": row[0], "date": row[1], "dimension": row[2], "count": row[3]}
            for row in rows
        ]
