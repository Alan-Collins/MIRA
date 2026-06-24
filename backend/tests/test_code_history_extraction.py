"""Tests for `_code_history_from_messages`, the manager-side code snapshot
extractor. Kept aligned with the live extractor in `chat_service._on_join`."""

from mira.manager.analytics_service import _code_history_from_messages
from mira.storage.base import Message


def _code_change(code: str, ts: str) -> Message:
    return Message(
        role="user",
        content=f"[CODE CHANGE]\nmy fix\n\n```python\n{code}\n```",
        ts=ts,
    )


def test_broken_code_extracts_user_code_change_snapshots():
    messages = [
        _code_change("x = 1", "2024-06-15T10:00:00Z"),
        Message(role="assistant", content="Nice, keep going.", ts="2024-06-15T10:01:00Z"),
        _code_change("x = 2", "2024-06-15T10:02:00Z"),
    ]

    snapshots = _code_history_from_messages("broken_code", messages)

    assert [s.content for s in snapshots] == ["x = 1\n", "x = 2\n"]
    assert all(s.language == "python" for s in snapshots)
    # Snapshots inherit the originating message's timestamp (the message↔snapshot link).
    assert [s.ts for s in snapshots] == ["2024-06-15T10:00:00Z", "2024-06-15T10:02:00Z"]


def test_mentor_kind_yields_no_code_history():
    messages = [_code_change("x = 1", "2024-06-15T10:00:00Z")]
    assert _code_history_from_messages("mentor", messages) == []


def test_broken_code_prepends_starter_snapshot_at_earliest_message():
    messages = [
        Message(role="assistant", content="Read the code first.", ts="2024-06-15T10:00:00Z"),
        _code_change("x = 2", "2024-06-15T10:02:00Z"),
    ]

    snapshots = _code_history_from_messages(
        "broken_code",
        messages,
        starter_code="x = 1\n",
        starter_language="python",
    )

    # The buggy starter is prepended as snapshot 0 with the earliest message's ts,
    # so clicking the opening (pre-change) message rewinds to it.
    assert [s.content for s in snapshots] == ["x = 1\n", "x = 2\n"]
    assert [s.ts for s in snapshots] == ["2024-06-15T10:00:00Z", "2024-06-15T10:02:00Z"]
    assert snapshots[0].language == "python"


def test_broken_code_no_starter_prepend_without_starter_code():
    messages = [_code_change("x = 2", "2024-06-15T10:02:00Z")]
    snapshots = _code_history_from_messages("broken_code", messages)
    assert [s.content for s in snapshots] == ["x = 2\n"]


def test_non_broken_kind_ignores_starter_code():
    messages = [_code_change("x = 2", "2024-06-15T10:02:00Z")]
    snapshots = _code_history_from_messages(
        "pair_coder", messages, starter_code="x = 1\n", starter_language="python"
    )
    assert [s.content for s in snapshots] == ["x = 2\n"]
