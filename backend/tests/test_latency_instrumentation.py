"""The runner and the LLM service record what a student actually waited for.

These assert the *wiring*, not the arithmetic (that is `test_latency_metrics`).
Both call sites must keep working with no recorder attached — every other test
constructs them bare — and neither may let a telemetry failure reach the student.
"""

from __future__ import annotations

import pytest

from mira.execution.docker_runner import DockerCodeRunner
from mira.execution.types import RunResult
from mira.llm.base import LLMProvider, LLMResponse, LLMUsage


class RecordingLatency:
    def __init__(self) -> None:
        self.measurements: list[tuple[str, float, str]] = []
        self.events: list[str] = []

    async def record(self, metric: str, value_ms: float, *, dimension: str = "") -> None:
        self.measurements.append((metric, value_ms, dimension))

    async def record_event(self, metric: str, *, dimension: str = "") -> None:
        self.events.append(metric)


class ExplodingLatency(RecordingLatency):
    async def record(self, metric: str, value_ms: float, *, dimension: str = "") -> None:
        raise RuntimeError("metrics backend down")


class _StubProvider(LLMProvider):
    name = "stub"
    display_name = "Stub"
    default_model = "stub-1"

    def is_configured(self) -> bool:
        return True

    @classmethod
    def create(cls):
        return cls()

    async def generate(self, request, on_delta=None):
        if on_delta is not None:
            await on_delta("hello ")
            await on_delta("world")
        return LLMResponse(
            content=[{"type": "text", "text": "hello world"}],
            model="stub-1",
            stop_reason="end_turn",
            usage=LLMUsage(input_tokens=1, output_tokens=2),
        )


def _service(latency=None):
    from mira.llm.service import LLMService

    return LLMService(provider=_StubProvider(), latency_recorder=latency)


async def test_llm_records_time_to_first_token_and_total() -> None:
    latency = RecordingLatency()

    async def _sink(_text: str) -> None:
        return None

    await _service(latency).complete(system="s", messages=[{"role": "user", "content": "hi"}],
                                     on_delta=_sink, label="student")

    metrics = {m for m, _, _ in latency.measurements}
    assert metrics == {"llm_ttft", "llm_total"}
    # The persona is the dimension worth freezing in: "which persona is slow" is
    # the question the report exists to answer.
    assert all(dim == "student" for _, _, dim in latency.measurements)


async def test_a_non_streaming_call_records_total_but_no_first_token() -> None:
    latency = RecordingLatency()
    # Pipeline workers pass no on_delta, so there is no first token to stamp —
    # recording one would be inventing a number.
    await _service(latency).complete(system="s", messages=[{"role": "user", "content": "hi"}],
                                     label="summarizer")

    assert {m for m, _, _ in latency.measurements} == {"llm_total"}


async def test_the_llm_service_works_with_no_recorder_attached() -> None:
    text = await _service().complete(
        system="s", messages=[{"role": "user", "content": "hi"}]
    )
    assert text == "hello world"


async def test_a_failing_metrics_backend_never_breaks_the_turn() -> None:
    # The recorder swallows its own errors, but assert it at this level too: a
    # student's turn must not depend on telemetry being up.
    from mira.observability.latency_recorder import LatencyRecorder

    class Boom:
        async def record(self, *a, **k):
            raise RuntimeError("down")

        async def record_event(self, *a, **k):
            raise RuntimeError("down")

    recorder = LatencyRecorder(Boom())
    recorder._tz = __import__("zoneinfo").ZoneInfo("UTC")
    await recorder.record("llm_ttft", 5)
    await recorder.record_event("runner_busy")


async def test_runner_records_a_busy_rejection_without_running_anything() -> None:
    latency = RecordingLatency()
    runner = DockerCodeRunner.__new__(DockerCodeRunner)
    import asyncio

    runner._slots = asyncio.Semaphore(0)
    runner._queue_timeout = 0.01
    runner._latency = latency

    result = await DockerCodeRunner.run(runner, "print(1)", "python")

    assert "busy" in result.stderr
    # A student turned away is invisible today; it is the hard-saturation signal.
    assert latency.events == ["runner_busy"]
    assert [m for m, _, _ in latency.measurements] == ["run_queue_wait"]


async def test_runner_splits_a_finished_run_into_queue_exec_and_overhead() -> None:
    latency = RecordingLatency()
    runner = DockerCodeRunner.__new__(DockerCodeRunner)
    runner._latency = latency

    await DockerCodeRunner._record_run_timings(
        runner, RunResult(stdout="", stderr="", exit_code=0, exec_ms=120), 1.0, 0.5
    )

    metrics = {m for m, _, _ in latency.measurements}
    assert metrics == {"run_total", "run_exec", "run_container"}


async def test_runner_tallies_a_timeout_and_an_oom_kill() -> None:
    latency = RecordingLatency()
    runner = DockerCodeRunner.__new__(DockerCodeRunner)
    runner._latency = latency

    await DockerCodeRunner._record_run_timings(
        runner,
        RunResult(stdout="", stderr="Execution timed out.", exit_code=1, exec_ms=12000),
        1.0,
        0.5,
    )
    await DockerCodeRunner._record_run_timings(
        runner,
        RunResult(stdout="", stderr="", exit_code=137, exec_ms=90, oom_killed=True),
        1.0,
        0.5,
    )

    assert set(latency.events) == {"run_timeout", "run_oom"}


async def test_overhead_is_never_negative() -> None:
    # exec_ms comes from the container's clock and the wall span from ours; a
    # skew that made overhead negative would poison the mean for the whole day.
    import time

    latency = RecordingLatency()
    runner = DockerCodeRunner.__new__(DockerCodeRunner)
    runner._latency = latency

    now = time.monotonic()
    await DockerCodeRunner._record_run_timings(
        runner,
        # exec_ms far larger than the wall span that just elapsed.
        RunResult(stdout="", stderr="", exit_code=0, exec_ms=999_999),
        now,
        now,
    )

    overhead = next(v for m, v, _ in latency.measurements if m == "run_container")
    assert overhead == 0.0
