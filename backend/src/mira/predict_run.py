"""Shared predict-run transcript markers.

A predict-run session records two deterministic, refresh-safe breadcrumbs in the
transcript: the student's pre-reveal commitment for item N rides in a
``[PREDICTION item-N] …`` user message, and the runner's reveal for item N rides
in a ``[RUN OUTPUT item-N]`` user message. Both are the source of truth for which
items have been predicted/run, and both are visible to the grader.

These patterns live here (not inside ``chat_service``) so the summarizer can reuse
the exact same matcher when it decides predict-run completion deterministically,
rather than duplicating the regex.
"""

from __future__ import annotations

import re

PREDICTION_MARKER_RE = re.compile(r"^\[PREDICTION item-([^\]]+)\]")
RUN_OUTPUT_MARKER_RE = re.compile(r"^\[RUN OUTPUT item-([^\]]+)\]")


def prediction_item_uid(content: str) -> str | None:
    m = PREDICTION_MARKER_RE.match(content or "")
    return m.group(1) if m else None


def run_output_item_uid(content: str) -> str | None:
    m = RUN_OUTPUT_MARKER_RE.match(content or "")
    return m.group(1) if m else None
