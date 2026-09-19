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

# The same three markers as literal prefixes, for callers that match in SQL
# rather than in Python. Paired with the regexes above by a test, so adding one
# without the other is caught rather than quietly changing a count.
SERVER_BREADCRUMB_PREFIXES: tuple[str, ...] = (
    "[NEXT item-",
    "[RUN OUTPUT item-",
    "[CHECKS ",
)


def human_turn_sql(alias: str = "m") -> str:
    """A SQL predicate selecting the turns a human typed, from ``messages``.

    Counting "how much did this student use MIRA" means counting what they sent,
    and a stored message list is mostly other things: the persona's replies, the
    hidden turn that opens a session, the tool_use/tool_result pairs replayed
    into each prompt, and the breadcrumbs above. A bare ``COUNT(*)`` over
    ``messages`` overstates a student's activity roughly threefold.

    This is the SQL twin of :func:`student_visible_text` — same rule, applied
    where the rows are, so a count over the whole table never loads a body. The
    two differ in exactly one case: a ``[CODE CHANGE]`` turn carrying no typed
    text is counted here but yields ``""`` there. That turn *was* deliberately
    sent (the client disables Send on an empty body), so for "did the human act"
    counting it is right, while for "what is there to render" it is not.
    """
    breadcrumbs = "".join(
        f" AND {alias}.content NOT LIKE '{prefix}%'"
        for prefix in SERVER_BREADCRUMB_PREFIXES
    )
    return (
        f"{alias}.role = 'user'"
        f" AND {alias}.hidden = 0"
        # Tool plumbing is the only user-role row that carries content_json.
        f" AND {alias}.content_json IS NULL"
        f"{breadcrumbs}"
        f" AND TRIM({alias}.content) <> ''"
    )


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
