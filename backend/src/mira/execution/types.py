"""Shared types for code execution."""

from __future__ import annotations

from dataclasses import dataclass


# Runner defaults, kept here rather than in docker_runner so callers that only
# want to *report* the effective limits (the authoring diagnostics) don't have
# to import the Docker runner to learn them.
DEFAULT_MEM_LIMIT_MB = 64
DEFAULT_TIMEOUT_S = 12

# The sandbox's only writable *and* executable directory, created empty by the
# runner on every run. Lives here rather than in docker_runner so a caller that
# only composes a setup script (ai_assisted_dev's tool install) doesn't have to
# import the Docker runner to learn where an executable may go.
SANDBOX_BIN_DIR = "/sandbox/bin"


@dataclass(frozen=True)
class RunResult:
    stdout: str
    stderr: str
    exit_code: int
    # Populated only when the caller asked for metrics (``collect_metrics``);
    # ``None`` means "not measured", never "measured as zero".
    duration_ms: int | None = None
    peak_mem_mb: float | None = None
    # Container start -> exit, in milliseconds. Unlike ``duration_ms`` this is
    # populated on *every* run: the measurement is a pair of ``time.monotonic``
    # reads that already happen, and the responsiveness report needs it on
    # student runs, where asking for ``collect_metrics`` would not be free.
    # ``duration_ms`` stays gated because it is paired with ``peak_mem_mb`` in
    # the authoring resource report, which genuinely does cost something.
    exec_ms: int | None = None
    # The daemon's own OOM verdict. More dependable than the exit code: when the
    # memory cap kills a *child* of the sandbox shell, the container can still
    # exit 0, and the shell's own 137 is not distinguishable from any other
    # SIGKILL. Only ever True; False also means "not measured".
    oom_killed: bool = False


# Emitted by the runner's run.sh when the optional before-script (sandbox
# setup) exits nonzero, so callers can tell "exercise setup failed" apart from
# "the student's code failed" and never run/show the student script then.
SETUP_FAILED_MARKER = "__MIRA_SETUP_FAILED__"


def is_setup_failure(result: RunResult) -> bool:
    """True when the runner reported the before-script (setup) failed."""
    return SETUP_FAILED_MARKER in result.stderr


# Emitted on stderr by the instrumented run.sh when a caller asks for metrics:
# "<marker><peak bytes>". The runner parses it off and strips the line, so it
# never reaches a caller's output even if metrics were requested by mistake.
METRICS_MARKER = "__MIRA_METRICS__"


def extract_metrics(text: str) -> tuple[str, int | None]:
    """Split a metrics marker line off captured stderr.

    Returns the text without the marker line and the peak memory in bytes, or
    ``None`` when the container could not read its own cgroup (an older kernel,
    or a run that died before reaching the read).
    """
    kept: list[str] = []
    peak: int | None = None
    for line in text.splitlines(keepends=True):
        if METRICS_MARKER in line:
            raw = line.split(METRICS_MARKER, 1)[1].strip()
            if raw.isdigit():
                peak = int(raw)
            continue
        kept.append(line)
    return "".join(kept), peak


def strip_setup_marker(text: str) -> str:
    """Drop the setup-failure marker line from captured output."""
    return "".join(
        line for line in text.splitlines(keepends=True) if SETUP_FAILED_MARKER not in line
    )
