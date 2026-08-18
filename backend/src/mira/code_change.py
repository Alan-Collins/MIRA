"""Parsing helpers for ``[CODE CHANGE]`` chat messages.

The frontend rides a student's edited code along with a normal chat turn by
prefixing the message with ``[CODE CHANGE]`` and appending a fenced code block.
These helpers extract the fenced code so it can be persisted as the session's
code snapshot and rendered in transcripts, and compose it in the first place —
the client sends the parts separately so each can carry its own budget, and this
module is where they become one stored message.
"""

from __future__ import annotations

import re

# Per-turn character budgets, one per part of a chat turn. They are separate
# because they are spent by different people: the student types the chat body,
# the exercise decides how big the code is, and the program decides how much it
# printed. A single shared budget meant a student's typed message was refused
# for the size of the code they were asking about — and the refusal quoted the
# chat limit, which they had not come close to.
MAX_CHAT_CONTENT_CHARS = 2000
MAX_CHAT_CODE_CHARS = 3000
MAX_TERMINAL_ATTACHMENT_CHARS = 2000
# Run output is unbounded (a print loop runs until the sandbox timeout), so the
# client clips before sending and this only guards the frame size. Anything
# between the two is clipped here rather than refused: there is nothing the
# student could do about it, and the run already happened.
MAX_TERMINAL_FRAME_CHARS = 8000

_TERMINAL_OUTPUT_RE = re.compile(r"\[TERMINAL OUTPUT\]\n```\n.*?```\n\n?", re.DOTALL)
_CODE_FENCE_RE = re.compile(r"```([\w+-]+)\n(.*?)```", re.DOTALL)


def split_code_change(content: str) -> tuple[str, tuple[str, str] | None]:
    """Split a chat message into (text, (language, code) | None).

    Strips any leading ``[TERMINAL OUTPUT]`` block, then — if the remainder is a
    ``[CODE CHANGE]`` message — returns the accompanying text and the fenced
    ``(language, code)`` pair. For any other message the whole stripped text is
    returned with ``None`` for the code.
    """
    stripped = _TERMINAL_OUTPUT_RE.sub("", content).strip()
    if not stripped.startswith("[CODE CHANGE]\n"):
        return stripped, None
    body = stripped[len("[CODE CHANGE]\n"):]
    match = _CODE_FENCE_RE.search(body)
    if match is None:
        return body.strip(), None
    text = body[:match.start()].strip()
    return text, (match.group(1), match.group(2).strip("\n"))


def extract_code_change(content: str) -> tuple[str, str] | None:
    """Return the ``(language, code)`` of a ``[CODE CHANGE]`` message, else ``None``."""
    return split_code_change(content)[1]


# How much of a clipped run's output is kept from the front. The tail carries the
# traceback and the final result, which is what a student is usually asking about;
# the head carries what a long dump was doing before it got there.
_HEAD_SHARE = 0.4


def clip_terminal_output(text: str, *, limit: int) -> str:
    """Bound run output to ``limit`` characters, keeping both ends.

    Cutting to the tail alone loses what a long dump started with; cutting to the
    head alone loses the traceback, which is the usual reason for sharing output
    at all. So keep both and say what went missing — without the marker the
    persona reasons about a clipped dump as if it were the whole run.
    """
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    head_len = tail_len = 0
    marker = ""
    # The marker states the omitted count, and its own width changes how much is
    # omitted. Two passes settle it (a third guards a digit-count flip).
    for _ in range(3):
        marker = f"\n… [{omitted:,} characters omitted] …\n"
        budget = limit - len(marker)
        if budget <= 0:
            return text[:limit]
        head_len = int(budget * _HEAD_SHARE)
        tail_len = budget - head_len
        settled = len(text) - head_len - tail_len
        if settled == omitted:
            break
        omitted = settled
    return text[:head_len] + marker + text[-tail_len:]


def compose_chat_content(
    text: str,
    *,
    code: str | None = None,
    language: str | None = None,
    terminal_output: str | None = None,
    terminal_limit: int = MAX_TERMINAL_ATTACHMENT_CHARS,
) -> str:
    """Build the stored message body from a turn's separately-budgeted parts.

    The inverse of :func:`split_code_change`. Composing server-side is what lets
    the chat body, the code and the run output each have their own limit: they
    arrive as separate fields and only become one string here, so a student's
    2,000 characters of prose are never spent on the code they are asking about.
    The wire format is unchanged, so stored history, transcripts and the
    ``[TERMINAL OUTPUT]`` display strip all keep working.
    """
    body = text
    if code and language:
        body = f"[CODE CHANGE]\n{text}\n\n```{language}\n{code}\n```"
    if terminal_output:
        terminal_output = clip_terminal_output(terminal_output, limit=terminal_limit)
        body = f"[TERMINAL OUTPUT]\n```\n{terminal_output}\n```\n\n{body}"
    return body
