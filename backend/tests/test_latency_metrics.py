"""Pre-bucketed latency counters.

Chosen over one row per call: incrementing a bin in place costs almost nothing
and never grows. The price is that bucket edges and dimensions are frozen at
write time — the raw values are not kept, so a distribution that turns out to
sit inside one bar cannot be re-cut later.

`count`, `total_ms` and `max_ms` ride along in the same row precisely because of
that. They give an exact mean and an exact worst case, which survive bad edges
when the bins alone would not.
"""

from __future__ import annotations

import pytest

from mira.storage.latency_repository import (
    LATENCY_BINS,
    LatencyRepository,
    bin_index,
)
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def repo(tmp_path):
    store = SqliteRepository(tmp_path / "latency.db")
    await store.connect()
    yield LatencyRepository(store._conn)
    await store.close()


async def test_records_a_measurement_into_its_bin(repo) -> None:
    await repo.record("llm_ttft", 1500, dimension="student", date="2026-08-18")

    rows = await repo.summary()
    row = rows[0]
    assert row["metric"] == "llm_ttft"
    assert row["dimension"] == "student"
    assert row["count"] == 1
    assert row["bins"][bin_index("llm_ttft", 1500)]["count"] == 1


async def test_repeated_measurements_accumulate_in_place(repo) -> None:
    for _ in range(5):
        await repo.record("run_queue_wait", 20, dimension="", date="2026-08-18")

    rows = await repo.summary()
    assert rows[0]["count"] == 5
    # One row per (metric, date, dimension) however many calls land on it —
    # that is the whole reason for choosing counters.
    assert len(rows) == 1


async def test_keeps_an_exact_mean_and_worst_case_alongside_the_bins(repo) -> None:
    for value in (100, 300, 5000):
        await repo.record("llm_ttft", value, dimension="pair", date="2026-08-18")

    row = (await repo.summary())[0]
    assert row["count"] == 3
    assert row["total_ms"] == 5400
    assert row["mean_ms"] == 1800
    # The bins cannot say this; a p99 read off them would be a guess.
    assert row["max_ms"] == 5000


async def test_separates_dimensions_and_dates(repo) -> None:
    await repo.record("llm_ttft", 100, dimension="student", date="2026-08-18")
    await repo.record("llm_ttft", 100, dimension="mentor", date="2026-08-18")
    await repo.record("llm_ttft", 100, dimension="student", date="2026-08-19")

    assert len(await repo.summary()) == 3
    assert len(await repo.summary(metric="llm_ttft", since="2026-08-19")) == 1


async def test_counts_events_that_have_no_duration(repo) -> None:
    # A student turned away because the queue was full waited the timeout and
    # got nothing. It is a tally, not a measurement, so it has no bins.
    await repo.record_event("runner_busy", dimension="", date="2026-08-18")
    await repo.record_event("runner_busy", dimension="", date="2026-08-18")

    events = await repo.event_counts()
    assert events == [{"metric": "runner_busy", "date": "2026-08-18", "dimension": "", "count": 2}]


async def test_a_value_past_the_last_edge_lands_in_the_overflow_bin(repo) -> None:
    await repo.record("run_queue_wait", 10_000_000, dimension="", date="2026-08-18")

    row = (await repo.summary())[0]
    assert row["bins"][-1]["count"] == 1
    assert row["bins"][-1]["upper_ms"] is None


async def test_each_metric_uses_a_ladder_sized_for_what_it_measures() -> None:
    # A two-second container start is a problem; a two-second model reply is not.
    # One shared ladder would put both in the same bar and say nothing about either.
    assert LATENCY_BINS["run_queue_wait"] != LATENCY_BINS["llm_ttft"]
    assert bin_index("run_queue_wait", 2000) > bin_index("llm_ttft", 2000)


async def test_an_unknown_metric_is_rejected_rather_than_silently_binned(repo) -> None:
    # Metric names are the schema here; a typo that quietly created a new series
    # would be invisible until someone noticed a report was missing data.
    with pytest.raises(ValueError):
        await repo.record("llm_ttfd", 100, dimension="", date="2026-08-18")


async def test_a_negative_measurement_is_clamped_rather_than_dropped(repo) -> None:
    # Monotonic clocks make this near-impossible, but a dropped measurement
    # silently understates the count it feeds; zero is the honest floor.
    await repo.record("llm_ttft", -5, dimension="", date="2026-08-18")
    row = (await repo.summary())[0]
    assert row["count"] == 1
    assert row["max_ms"] == 0
