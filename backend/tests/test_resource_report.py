"""Resource reporting: turning a run's measured cost into manager-facing advice.

Pure logic, no Docker — the measurement itself is covered in
test_docker_runner_unit.py (fake daemon) and test_docker_runner.py (real one).
"""

from __future__ import annotations

from mira.execution.resource_report import RESOURCE_WARN_RATIO, build_resource_report
from mira.execution.types import DEFAULT_MEM_LIMIT_MB, DEFAULT_TIMEOUT_S, RunResult


def _result(*, peak_mem_mb=None, duration_ms=None, exit_code=0, oom_killed=False) -> RunResult:
    return RunResult(
        stdout="", stderr="", exit_code=exit_code,
        duration_ms=duration_ms, peak_mem_mb=peak_mem_mb, oom_killed=oom_killed,
    )


def test_report_states_the_limits_the_run_actually_used() -> None:
    report = build_resource_report(
        _result(peak_mem_mb=100.0, duration_ms=2000), mem_limit_mb=512, timeout_s=30
    )
    assert report["mem_limit_mb"] == 512
    assert report["timeout_s"] == 30
    assert report["peak_mem_mb"] == 100.0
    assert report["duration_ms"] == 2000


def test_report_falls_back_to_the_global_defaults_when_no_override_is_set() -> None:
    report = build_resource_report(
        _result(peak_mem_mb=10.0, duration_ms=100), mem_limit_mb=None, timeout_s=None
    )
    assert report["mem_limit_mb"] == DEFAULT_MEM_LIMIT_MB
    assert report["timeout_s"] == DEFAULT_TIMEOUT_S


def test_usage_is_reported_as_a_percentage_of_the_limit() -> None:
    report = build_resource_report(
        _result(peak_mem_mb=256.0, duration_ms=6000), mem_limit_mb=512, timeout_s=12
    )
    assert report["mem_pct"] == 50.0
    assert report["time_pct"] == 50.0


def test_comfortable_usage_produces_no_warning() -> None:
    report = build_resource_report(
        _result(peak_mem_mb=100.0, duration_ms=1000), mem_limit_mb=512, timeout_s=12
    )
    assert report["warnings"] == []


def test_memory_at_the_warn_ratio_warns_and_names_the_setting() -> None:
    peak = 512 * RESOURCE_WARN_RATIO
    report = build_resource_report(
        _result(peak_mem_mb=peak, duration_ms=1000), mem_limit_mb=512, timeout_s=12
    )
    assert len(report["warnings"]) == 1
    warning = report["warnings"][0].lower()
    assert "memory" in warning
    assert "512" in report["warnings"][0]


def test_memory_just_below_the_warn_ratio_does_not_warn() -> None:
    peak = 512 * RESOURCE_WARN_RATIO - 1
    report = build_resource_report(
        _result(peak_mem_mb=peak, duration_ms=1000), mem_limit_mb=512, timeout_s=12
    )
    assert report["warnings"] == []


def test_runtime_near_the_timeout_warns() -> None:
    report = build_resource_report(
        _result(peak_mem_mb=10.0, duration_ms=11_500), mem_limit_mb=512, timeout_s=12
    )
    assert len(report["warnings"]) == 1
    assert "time" in report["warnings"][0].lower()


def test_both_limits_can_warn_at_once() -> None:
    report = build_resource_report(
        _result(peak_mem_mb=500.0, duration_ms=11_500), mem_limit_mb=512, timeout_s=12
    )
    assert len(report["warnings"]) == 2


def test_an_oom_kill_is_reported_even_without_a_peak_reading() -> None:
    report = build_resource_report(
        _result(duration_ms=1000, exit_code=137), mem_limit_mb=512, timeout_s=12
    )
    assert report["oom_killed"] is True
    assert any("memory" in w.lower() for w in report["warnings"])


def test_the_daemons_oom_flag_warns_even_when_the_run_exited_zero() -> None:
    """A killed child can leave the container exiting 0 — the flag still counts."""
    report = build_resource_report(
        _result(peak_mem_mb=120.0, duration_ms=1000, exit_code=0, oom_killed=True),
        mem_limit_mb=512,
        timeout_s=12,
    )
    assert report["oom_killed"] is True
    assert any("memory" in w.lower() for w in report["warnings"])


def test_a_missing_peak_reading_reports_none_rather_than_a_bogus_zero() -> None:
    report = build_resource_report(
        _result(duration_ms=1000), mem_limit_mb=512, timeout_s=12
    )
    assert report["peak_mem_mb"] is None
    assert report["mem_pct"] is None
    assert report["warnings"] == []
