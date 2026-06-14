"""Shared types for code execution."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RunResult:
    stdout: str
    stderr: str
    exit_code: int


# Emitted by the runner's run.sh when the optional before-script (sandbox
# setup) exits nonzero, so callers can tell "exercise setup failed" apart from
# "the student's code failed" and never run/show the student script then.
SETUP_FAILED_MARKER = "__MIRA_SETUP_FAILED__"


def is_setup_failure(result: RunResult) -> bool:
    """True when the runner reported the before-script (setup) failed."""
    return SETUP_FAILED_MARKER in result.stderr


def strip_setup_marker(text: str) -> str:
    """Drop the setup-failure marker line from captured output."""
    return "".join(
        line for line in text.splitlines(keepends=True) if SETUP_FAILED_MARKER not in line
    )
