"""Turn a measured run into resource advice for the exercise author.

The sandbox limits an exercise runs under (memory cap, timeout) are invisible
until they bite: a student hits an opaque OOM kill or a timeout, in a session
the author never sees. A manager therefore has no way to tell "512 MB is
plenty" from "512 MB is one pandas frame away from failing".

The authoring diagnostics run the real solution in the real image at the real
limits, so they can measure both and say which. Anything at or above
``RESOURCE_WARN_RATIO`` of a limit is called out with the setting to raise —
a run that peaks at 92% of its cap passes today and fails on the first student
whose input is slightly larger.
"""

from __future__ import annotations

from .types import DEFAULT_MEM_LIMIT_MB, DEFAULT_TIMEOUT_S, RunResult

# Fraction of a limit at which usage stops being comfortable. Chosen so a run
# with less than ~10% headroom is flagged; below that, normal variation between
# one student's data and another's is enough to cross the line.
RESOURCE_WARN_RATIO = 0.9

# Docker reports an OOM-killed container as 128 + SIGKILL(9).
_OOM_EXIT_CODE = 137


def build_resource_report(
    result: RunResult, *, mem_limit_mb: int | None, timeout_s: int | None
) -> dict:
    """Describe what a run cost against the limits it was given.

    ``mem_limit_mb`` / ``timeout_s`` are the caller's *effective* limits (the
    exercise override, the image floor, or ``None`` for the global default) —
    the same values that were passed to the runner, so the percentages are
    against the limits the run actually had.
    """
    mem_limit = mem_limit_mb or DEFAULT_MEM_LIMIT_MB
    timeout = timeout_s or DEFAULT_TIMEOUT_S
    peak = result.peak_mem_mb
    duration_ms = result.duration_ms
    # The daemon's flag is authoritative; 137 is the fallback for the case
    # where the container is gone before its state could be read.
    oom_killed = result.oom_killed or result.exit_code == _OOM_EXIT_CODE

    mem_pct = round(peak / mem_limit * 100, 1) if peak is not None else None
    time_pct = (
        round(duration_ms / (timeout * 1000) * 100, 1) if duration_ms is not None else None
    )

    warnings: list[str] = []
    if oom_killed:
        warnings.append(
            f"The run was killed for exceeding the {mem_limit} MB memory limit. "
            "Raise this exercise's memory limit (or the image's default) before "
            "students meet it."
        )
    elif mem_pct is not None and mem_pct >= RESOURCE_WARN_RATIO * 100:
        warnings.append(
            f"Peak memory reached {mem_pct}% of the {mem_limit} MB limit. "
            "Raise this exercise's memory limit — student code that loads a "
            "little more data will be killed."
        )
    if time_pct is not None and time_pct >= RESOURCE_WARN_RATIO * 100:
        warnings.append(
            f"The run took {time_pct}% of the {timeout}s time limit. "
            "Raise this exercise's time limit — a slower solution than yours "
            "will time out."
        )

    return {
        "peak_mem_mb": peak,
        "mem_limit_mb": mem_limit,
        "mem_pct": mem_pct,
        "duration_ms": duration_ms,
        "timeout_s": timeout,
        "time_pct": time_pct,
        "oom_killed": oom_killed,
        "warnings": warnings,
    }


def format_resource_lines(report: dict) -> list[str]:
    """Render a report for a terminal: a cost line, then anything alarming.

    The playground prints this after every run, which is a different job from
    the authoring diagnostics' panel — there a manager has asked a question and
    is reading the answer, here the numbers appear unbidden beneath the output.
    So the summary is one line and the notes are phrased around *choosing* a
    limit for an exercise, rather than raising one already set on it.

    Returns an empty list when nothing was measured: a line reading "time —,
    memory —" is worse than no line.
    """
    peak, duration_ms = report["peak_mem_mb"], report["duration_ms"]
    mem_limit, timeout = report["mem_limit_mb"], report["timeout_s"]

    measured: list[str] = []
    if duration_ms is not None:
        measured.append(f"time {duration_ms / 1000:.2f}s of {timeout}s")
    if peak is not None:
        measured.append(f"peak memory {peak} MB of {mem_limit} MB ({report['mem_pct']}%)")
    if not measured:
        return []

    lines = [" · ".join(measured)]
    if report["oom_killed"]:
        lines.append(
            f"Killed: out of memory at the {mem_limit} MB limit. Raise the memory "
            "limit above to find out how much this needs."
        )
    elif report["mem_pct"] is not None and report["mem_pct"] >= RESOURCE_WARN_RATIO * 100:
        lines.append(
            f"That is {report['mem_pct']}% of the {mem_limit} MB memory limit — an "
            "exercise doing this should set a higher one."
        )
    if report["time_pct"] is not None and report["time_pct"] >= RESOURCE_WARN_RATIO * 100:
        lines.append(
            f"That is {report['time_pct']}% of the {timeout}s time limit — an exercise "
            "doing this should set a higher one."
        )
    return lines
