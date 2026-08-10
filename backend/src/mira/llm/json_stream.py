"""Reading ``response_message`` out of a JSON persona's reply — live and stored.

The JSON-persona output schemas (``personas/student.py``,
``personas/pair_coder.py``, ``personas/ai_assisted_dev.py``) place
``response_message`` first, so its string value arrives early in the
left-to-right structured-output generation. :class:`ResponseMessageExtractor`
pulls the unescaped value out of the accumulating JSON prefix so it can be
streamed to clients while the rest of the payload (the ``code`` field) is still
being generated. Everything after the value's closing quote is ignored — code is
applied on completion from the fully parsed reply.

The reply is *stored* whole, though, because the model must be replayed its own
turn verbatim. :func:`visible_reply_text` is the same question asked of a stored
message, and every human-facing surface has to ask it.
"""

from __future__ import annotations

import json
import re

_KEY_RE = re.compile(r'"response_message"\s*:\s*"')

_ESCAPES = {
    '"': '"', "\\": "\\", "/": "/",
    "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t",
}


class ResponseMessageExtractor:
    """Feed JSON text deltas; get back newly-decoded response_message text.

    Deltas may split anywhere — mid-key, mid-escape, or inside a ``\\uXXXX``
    (or surrogate-pair) sequence; incomplete sequences are buffered until the
    next feed.
    """

    def __init__(self) -> None:
        self._buf = ""
        self._state = "searching"  # searching → in_string → done

    def feed(self, delta: str) -> str:
        if self._state == "done":
            return ""
        self._buf += delta
        if self._state == "searching":
            match = _KEY_RE.search(self._buf)
            if match is None:
                return ""
            self._buf = self._buf[match.end():]
            self._state = "in_string"
        return self._decode_available()

    def _decode_available(self) -> str:
        out: list[str] = []
        buf = self._buf
        i = 0
        n = len(buf)
        while i < n:
            ch = buf[i]
            if ch == '"':
                self._state = "done"
                self._buf = ""
                return "".join(out)
            if ch != "\\":
                out.append(ch)
                i += 1
                continue
            if i + 1 >= n:
                break  # escape split across deltas — wait for more
            esc = buf[i + 1]
            if esc != "u":
                out.append(_ESCAPES.get(esc, esc))
                i += 2
                continue
            if i + 6 > n:
                break  # incomplete \uXXXX — wait for more
            decoded, consumed = self._decode_unicode_escape(buf, i)
            if consumed == 0:
                break  # awaiting the low half of a surrogate pair
            out.append(decoded)
            i += consumed
        self._buf = buf[i:]
        return "".join(out)

    @staticmethod
    def _decode_unicode_escape(buf: str, i: int) -> tuple[str, int]:
        """Decode the ``\\uXXXX`` at ``buf[i:]``; (text, chars consumed).

        Returns consumed == 0 when a high surrogate's pair is not yet buffered.
        """
        try:
            code = int(buf[i + 2:i + 6], 16)
        except ValueError:
            return "�", 6
        if 0xDC00 <= code <= 0xDFFF:  # unpaired low surrogate
            return "�", 6
        if not 0xD800 <= code <= 0xDBFF:
            return chr(code), 6
        # High surrogate: needs the following \uXXXX low half.
        if i + 12 > len(buf):
            return "", 0
        if buf[i + 6:i + 8] == "\\u":
            try:
                low = int(buf[i + 8:i + 12], 16)
            except ValueError:
                low = -1
            if 0xDC00 <= low <= 0xDFFF:
                combined = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)
                return chr(combined), 12
        return "�", 6


def visible_reply_text(content: str) -> str:
    """The part of a stored assistant turn a human may see.

    The counterpart to :class:`ResponseMessageExtractor` for the *stored* half:
    a JSON persona's turn is persisted as the whole payload, because the model
    has to be replayed its own reply verbatim, but every human-facing surface
    (chat replay, manager transcript, data export) must show only what streamed
    live — the ``response_message``.

    Deliberately **not** conditioned on the session kind. The rule used to be
    spelled out per kind at each call site, which is a list that silently goes
    stale: ``ai_assisted_dev`` was added as a JSON persona and inherited none of
    them, so its raw payload — including the ``code`` field holding the tool the
    student must not read — was replayed into the chat panel and written into the
    student's own data export. A payload that carries ``response_message`` is a
    persona reply whatever produced it; anything else is returned unchanged.
    """
    try:
        parsed = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return content
    if isinstance(parsed, dict) and "response_message" in parsed:
        message = parsed["response_message"]
        # The key is present, so this *is* a persona payload; one whose message
        # is not a string simply has no visible text. Falling back to the raw
        # content here would leak the whole payload on the malformed reply —
        # exactly the case least likely to be noticed.
        return message if isinstance(message, str) else ""
    return content
