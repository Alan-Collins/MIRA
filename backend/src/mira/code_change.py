"""Parsing helpers for ``[CODE CHANGE]`` chat messages.

The frontend rides a student's edited code along with a normal chat turn by
prefixing the message with ``[CODE CHANGE]`` and appending a fenced code block.
These helpers extract the fenced code so it can be persisted as the session's
code snapshot and rendered in transcripts.
"""

from __future__ import annotations

import re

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
