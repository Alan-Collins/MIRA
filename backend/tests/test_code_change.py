"""Tests for the ``[CODE CHANGE]`` parsing helpers."""

from mira.code_change import extract_code_change, split_code_change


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
