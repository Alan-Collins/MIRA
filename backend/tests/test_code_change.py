"""Tests for the ``[CODE CHANGE]`` parsing helpers."""

from mira.code_change import (
    clip_terminal_output,
    compose_chat_content,
    extract_code_change,
    split_code_change,
)


def test_extract_code_change_returns_language_and_code():
    content = "[CODE CHANGE]\nHere is my fix\n\n```python\nfor i in range(20):\n    pass\n```"
    assert extract_code_change(content) == ("python", "for i in range(20):\n    pass")


def test_extract_code_change_strips_leading_terminal_output_block():
    content = (
        "[TERMINAL OUTPUT]\n```\nsome output\n```\n\n"
        "[CODE CHANGE]\nfixed it\n\n```bash\necho hi\n```"
    )
    assert extract_code_change(content) == ("bash", "echo hi")


def test_extract_code_change_returns_none_for_plain_message():
    assert extract_code_change("just a regular chat message") is None


def test_extract_code_change_returns_none_without_fence():
    assert extract_code_change("[CODE CHANGE]\nI changed something but pasted no code") is None


def test_split_code_change_returns_text_and_code():
    content = "[CODE CHANGE]\nmy explanation\n\n```python\nx = 1\n```"
    text, code = split_code_change(content)
    assert text == "my explanation"
    assert code == ("python", "x = 1")


# ---------------------------------------------------------------------------
# compose_chat_content — the inverse of split_code_change
# ---------------------------------------------------------------------------


def test_compose_returns_plain_text_when_nothing_attached():
    assert compose_chat_content("just talking") == "just talking"


def test_compose_code_change_round_trips_through_split():
    content = compose_chat_content("my fix", code="x = 1", language="python")
    assert content.startswith("[CODE CHANGE]\n")
    assert split_code_change(content) == ("my fix", ("python", "x = 1"))


def test_compose_terminal_output_round_trips_through_split():
    content = compose_chat_content("why did it do that?", terminal_output="boom")
    assert content.startswith("[TERMINAL OUTPUT]\n")
    assert split_code_change(content) == ("why did it do that?", None)


def test_compose_code_and_terminal_together_round_trips():
    content = compose_chat_content(
        "here is the fix", code="echo hi", language="bash", terminal_output="err"
    )
    text, code = split_code_change(content)
    assert text == "here is the fix"
    assert code == ("bash", "echo hi")


def test_compose_ignores_code_without_language():
    assert compose_chat_content("hi", code="x = 1") == "hi"


def test_compose_clips_oversized_terminal_output():
    content = compose_chat_content("look", terminal_output="y" * 5000)
    assert "characters omitted" in content
    assert len(content) < 3000


# ---------------------------------------------------------------------------
# clip_terminal_output
# ---------------------------------------------------------------------------


def test_clip_terminal_output_leaves_short_text_untouched():
    assert clip_terminal_output("short", limit=2000) == "short"


def test_clip_terminal_output_at_exactly_the_limit_is_untouched():
    text = "z" * 2000
    assert clip_terminal_output(text, limit=2000) == text


def test_clip_terminal_output_keeps_both_ends_and_marks_the_gap():
    text = "HEAD" + ("m" * 5000) + "TAIL"
    clipped = clip_terminal_output(text, limit=2000)
    assert clipped.startswith("HEAD")
    assert clipped.endswith("TAIL")
    assert "characters omitted" in clipped


def test_clip_terminal_output_result_never_exceeds_the_limit():
    for size in (2001, 3000, 12345, 100000):
        assert len(clip_terminal_output("q" * size, limit=2000)) <= 2000


def test_clip_terminal_output_reports_how_many_characters_went_missing():
    import re

    clipped = clip_terminal_output("q" * 3000, limit=2000)
    marker = re.search(r"\n… \[([\d,]+) characters omitted\] …\n", clipped)
    assert marker is not None
    stated = int(marker.group(1).replace(",", ""))
    kept = len(clipped) - len(marker.group(0))
    assert stated + kept == 3000
