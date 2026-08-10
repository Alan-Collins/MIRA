"""ResponseMessageExtractor — incremental response_message extraction.

Streaming JSON personas: structured output arrives as text deltas of one
left-to-right JSON generation. The extractor pulls the (unescaped) value of
the leading "response_message" property out of the accumulating prefix so it
can be streamed, ignoring everything after its closing quote (the code field).
"""

from __future__ import annotations

import json

from mira.llm.json_stream import ResponseMessageExtractor, visible_reply_text
from mira.personas.pair_coder import RESPONSE_OUTPUT_CONFIG as PAIR_OUTPUT_CONFIG
from mira.personas.student import RESPONSE_OUTPUT_CONFIG as STUDENT_OUTPUT_CONFIG


def _feed_all(extractor: ResponseMessageExtractor, text: str, chunk: int) -> str:
    out = []
    for i in range(0, len(text), chunk):
        out.append(extractor.feed(text[i:i + chunk]))
    return "".join(out)


def test_extracts_message_from_single_delta():
    raw = json.dumps({"response_message": "Hello there", "code": {"language": "none"}})
    ex = ResponseMessageExtractor()
    assert ex.feed(raw) == "Hello there"


def test_extracts_message_split_across_tiny_deltas():
    raw = json.dumps({"response_message": "Hello there, friend", "code": {"language": "none"}})
    for chunk in (1, 2, 3, 7):
        ex = ResponseMessageExtractor()
        assert _feed_all(ex, raw, chunk) == "Hello there, friend", f"chunk={chunk}"


def test_ignores_everything_after_the_closing_quote():
    raw = json.dumps({
        "response_message": "Done",
        "code": {"language": "python", "content": 'print("not a message")', "args": ""},
    })
    ex = ResponseMessageExtractor()
    assert ex.feed(raw) == "Done"
    assert ex.feed('{"another": "chunk"}') == ""


def test_unescapes_standard_escapes():
    raw = json.dumps({"response_message": 'line1\nline2\t"quoted" \\ end', "code": {}})
    for chunk in (1, 5, len(raw)):
        ex = ResponseMessageExtractor()
        assert _feed_all(ex, raw, chunk) == 'line1\nline2\t"quoted" \\ end'


def test_unicode_escapes_split_across_deltas():
    # ensure_ascii forces \uXXXX escapes, including a surrogate pair emoji
    raw = json.dumps({"response_message": "héllo 😀", "code": {}}, ensure_ascii=True)
    for chunk in (1, 3, 4, 11):
        ex = ResponseMessageExtractor()
        assert _feed_all(ex, raw, chunk) == "héllo 😀", f"chunk={chunk}"


def test_ignores_trailing_scratchpad_field():
    """The private scratchpad note must never reach the streamed reply."""
    raw = json.dumps({
        "response_message": "Here's my attempt!",
        "code": {"language": "python", "content": "x = [1, 2, 3]\nprint(x[3])", "args": ""},
        "scratchpad": "Planted an off-by-one index on purpose; don't fix it next turn.",
    })
    for chunk in (1, 7, len(raw)):
        ex = ResponseMessageExtractor()
        out = _feed_all(ex, raw, chunk)
        assert out == "Here's my attempt!", f"chunk={chunk}"
        assert "Planted" not in out


def test_no_response_message_key_yields_nothing():
    ex = ResponseMessageExtractor()
    assert ex.feed('{"something_else": "x"}') == ""


def test_whitespace_around_colon_is_tolerated():
    ex = ResponseMessageExtractor()
    assert ex.feed('{"response_message" :  "hi"}') == "hi"


def test_empty_message_value():
    ex = ResponseMessageExtractor()
    assert ex.feed('{"response_message": "", "code": {}}') == ""


# ---------------------------------------------------------------------------
# Schema ordering contract: streaming the response_message early relies on it
# being the FIRST property of both JSON-persona output schemas.
# ---------------------------------------------------------------------------


def test_student_schema_puts_response_message_first():
    schema = STUDENT_OUTPUT_CONFIG["format"]["schema"]
    assert next(iter(schema["properties"])) == "response_message"


def test_pair_schema_puts_response_message_first():
    schema = PAIR_OUTPUT_CONFIG["format"]["schema"]
    assert next(iter(schema["properties"])) == "response_message"


# ---------------------------------------------------------------------------
# visible_reply_text — the stored counterpart
# ---------------------------------------------------------------------------


def test_visible_reply_text_surfaces_only_the_message():
    raw = json.dumps({
        "response_message": "Built it.",
        "code": {"language": "python", "content": "SECRET = 1"},
        "decision_log": [{"point_uid": "dp_1", "reading": "partial matches count"}],
        "scratchpad": "keep this to myself",
    })
    assert visible_reply_text(raw) == "Built it."


def test_visible_reply_text_leaves_plain_text_alone():
    assert visible_reply_text("Just talking.") == "Just talking."


def test_visible_reply_text_leaves_unrelated_json_alone():
    """A message that merely happens to parse as JSON is not a persona payload —
    returning "" for it would silently blank real content."""
    raw = json.dumps({"note": "not a persona reply"})
    assert visible_reply_text(raw) == raw
    assert visible_reply_text("42") == "42"


def test_visible_reply_text_blanks_a_malformed_payload_rather_than_leaking_it():
    """A reply that declares response_message but fills it with something else
    has no visible text — and must not fall back to dumping the payload."""
    raw = json.dumps({"response_message": None, "code": {"content": "SECRET = 1"}})
    assert visible_reply_text(raw) == ""
