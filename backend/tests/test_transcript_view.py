"""Tests for the student-visible transcript rule used by session review."""

from mira.transcript_view import student_visible_text


def test_plain_message_is_unchanged():
    assert student_visible_text("why does this loop never end?") == (
        "why does this loop never end?"
    )


def test_code_change_keeps_only_the_typed_commentary():
    content = "[CODE CHANGE]\nI added a guard\n\n```python\nif n > 0:\n    pass\n```"
    assert student_visible_text(content) == "I added a guard"


def test_terminal_output_block_is_dropped():
    content = "[TERMINAL OUTPUT]\n```\nZeroDivisionError\n```\n\nwhat does this mean?"
    assert student_visible_text(content) == "what does this mean?"


def test_prediction_keeps_the_students_words_without_the_marker():
    assert student_visible_text("[PREDICTION item-a1b2] it prints 6") == "it prints 6"


def test_run_output_reveal_is_dropped_entirely():
    # The student saw this in the terminal pane, never as a chat turn — the
    # review replays it in the terminal pane too.
    content = "[RUN OUTPUT item-a1b2]\nTraceback (most recent call last)\nZeroDivisionError"
    assert student_visible_text(content) == ""


def test_advance_breadcrumb_is_dropped_entirely():
    content = (
        "[NEXT item-a1b2] The student has finished with this snippet and "
        "moved on to the next one."
    )
    assert student_visible_text(content) == ""


def test_diagnosis_keeps_the_answers_without_the_marker_line():
    content = (
        "[DIAGNOSIS]\nIntended behavior: sum 1..n\nWhat's wrong: off by one\n"
        "Proposed fix: use n + 1"
    )
    assert student_visible_text(content) == (
        "Intended behavior: sum 1..n\nWhat's wrong: off by one\nProposed fix: use n + 1"
    )


def test_prediction_riding_with_a_code_change_keeps_only_the_prose():
    content = "[CODE CHANGE]\nmy prediction stands\n\n```python\nx = 1\n```"
    assert student_visible_text(content) == "my prediction stands"


def test_a_code_change_with_no_commentary_is_empty():
    assert student_visible_text("[CODE CHANGE]\n\n\n```python\nx = 1\n```") == ""
