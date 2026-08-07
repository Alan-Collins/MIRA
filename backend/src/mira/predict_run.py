"""Shared predict-run transcript markers.

A predict-run session records three deterministic, refresh-safe breadcrumbs in the
transcript, one per phase of an item: the student's pre-reveal commitment for item
N rides in a ``[PREDICTION item-N] …`` user message, the runner's reveal for item N
rides in a ``[RUN OUTPUT item-N]`` user message, and the student's decision to
leave item N behind rides in a ``[NEXT item-N]`` user message. All three are the
source of truth for how far the session has got, and all three are visible to the
grader.

The reveal deliberately does *not* end the item — the reconciliation beat happens
after it, so only ``[NEXT item-N]`` moves the exercise on.

These patterns live here (not inside ``chat_service``) so the summarizer can reuse
the exact same matcher when it decides predict-run completion deterministically,
rather than duplicating the regex.
"""

from __future__ import annotations

import re

PREDICTION_MARKER_RE = re.compile(r"^\[PREDICTION item-([^\]]+)\]")
RUN_OUTPUT_MARKER_RE = re.compile(r"^\[RUN OUTPUT item-([^\]]+)\]")
ADVANCE_MARKER_RE = re.compile(r"^\[NEXT item-([^\]]+)\]")


def prediction_item_uid(content: str) -> str | None:
    m = PREDICTION_MARKER_RE.match(content or "")
    return m.group(1) if m else None


def run_output_item_uid(content: str) -> str | None:
    m = RUN_OUTPUT_MARKER_RE.match(content or "")
    return m.group(1) if m else None


def advance_item_uid(content: str) -> str | None:
    m = ADVANCE_MARKER_RE.match(content or "")
    return m.group(1) if m else None


def advance_marker(item_uid: str) -> str:
    """The server-authored user turn posted when the student presses Next.

    It carries its own one-line gloss so the coach reads it as "the student has
    closed this snippet" even if it arrives mid-reconciliation.
    """
    return (
        f"[NEXT item-{item_uid}] The student has finished with this snippet and "
        "moved on to the next one."
    )
