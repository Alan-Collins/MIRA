"""What a student actually saw of a stored turn — the rule behind session review.

A transcript is not only what the student read. Two other kinds of text share the
message list: riders the client composes for the persona's benefit (the edited
code behind a ``[CODE CHANGE]``, the run output behind a ``[TERMINAL OUTPUT]``),
and breadcrumbs the server writes so an exercise's phases survive a refresh
(``[RUN OUTPUT item-N]``, ``[NEXT item-N]``). Every live view filters these out
before rendering, each in its own way; a review that replays the transcript has
to apply the same rule, or a student meets the wiring of their own exercise for
the first time when they go back to read it.

Markers stored with ``hidden=True`` (``[CHECKS n/m]``, ``[EDITOR UNLOCKED]``,
``[SHARED EXERCISE]``) never reach a transcript payload at all, so they are not
this module's business.
"""

from __future__ import annotations

from .ai_assisted_dev import CHECKS_MARKER_RE
from .code_change import split_code_change
from .predict_run import (
    ADVANCE_MARKER_RE,
    PREDICTION_MARKER_RE,
    RUN_OUTPUT_MARKER_RE,
)

_DIAGNOSIS_MARKER = "[DIAGNOSIS]"

# Turns that exist only to keep the server and the persona in step. The student
# saw the *event* — a reveal in the terminal pane, a press of Next — but never
# this text, which is written in the third person and addressed to the persona.
_SERVER_BREADCRUMBS = (ADVANCE_MARKER_RE, RUN_OUTPUT_MARKER_RE, CHECKS_MARKER_RE)


def student_visible_text(content: str) -> str:
    """The part of a stored turn the student saw, or ``""`` if none of it.

    An empty return means the whole turn was wiring: the caller drops it rather
    than rendering a blank bubble.
    """
    text = content or ""
    if any(pattern.match(text) for pattern in _SERVER_BREADCRUMBS):
        return ""
    prediction = PREDICTION_MARKER_RE.match(text)
    if prediction:
        return text[prediction.end():].strip()
    if text.startswith(_DIAGNOSIS_MARKER):
        return text[len(_DIAGNOSIS_MARKER):].strip()
    return split_code_change(text)[0]
