"""The one rule for "a turn the human actually sent", in both of its forms.

``student_visible_text`` decides it from a message body; ``human_turn_sql``
decides it in SQL so a count over the whole ``messages`` table never has to load
every body into Python. They are built from one list of breadcrumb prefixes, and
these tests are what stops them drifting apart.
"""

from __future__ import annotations

import sqlite3

import pytest

from mira.ai_assisted_dev import checks_marker
from mira.code_change import compose_chat_content
from mira.predict_run import advance_marker
from mira.transcript_view import (
    SERVER_BREADCRUMB_PREFIXES,
    human_turn_sql,
    student_visible_text,
)


# ---------------------------------------------------------------------------
# The two rules agree on what a breadcrumb is
# ---------------------------------------------------------------------------


# One real marker per prefix. Keyed by prefix so a prefix added without a sample
# fails the test below rather than slipping through unchecked.
_SAMPLE_BY_PREFIX = {
    "[NEXT item-": advance_marker("item-1"),
    "[RUN OUTPUT item-": "[RUN OUTPUT item-1]\n3\n",
    "[CHECKS ": checks_marker(2, 5),
}


def test_every_breadcrumb_prefix_is_invisible_to_the_student():
    """The SQL excludes these by prefix; the content rule must agree.

    If someone adds a prefix here without teaching ``student_visible_text``
    about it, the SQL would stop counting a turn the transcript still renders.
    """
    assert set(_SAMPLE_BY_PREFIX) == set(SERVER_BREADCRUMB_PREFIXES)
    for prefix, sample in _SAMPLE_BY_PREFIX.items():
        assert sample.startswith(prefix)
        assert student_visible_text(sample) == ""


def test_real_server_authored_markers_match_a_prefix():
    """The markers as the server actually writes them, not hand-made samples."""
    for marker in (advance_marker("item-3"), checks_marker(2, 5), "[RUN OUTPUT item-1]\nok"):
        assert any(marker.startswith(prefix) for prefix in SERVER_BREADCRUMB_PREFIXES)
        assert student_visible_text(marker) == ""


# ---------------------------------------------------------------------------
# The SQL predicate, against a real table
# ---------------------------------------------------------------------------


@pytest.fixture()
def counted():
    """Insert rows into a stand-in ``messages`` table; return what SQL counts."""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE messages ("
        " id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, content TEXT,"
        " hidden INTEGER NOT NULL DEFAULT 0, content_json TEXT)"
    )

    def _count(rows: list[tuple]) -> int:
        conn.execute("DELETE FROM messages")
        conn.executemany(
            "INSERT INTO messages (role, content, hidden, content_json) VALUES (?, ?, ?, ?)",
            rows,
        )
        cur = conn.execute(
            f"SELECT COUNT(*) FROM messages m WHERE {human_turn_sql('m')}"
        )
        return cur.fetchone()[0]

    yield _count
    conn.close()


@pytest.mark.parametrize(
    "content",
    [
        "how do I fix this?",
        "[DIAGNOSIS]\nIntended behavior: sorts\nWhat's wrong: off by one\nProposed fix: <=",
        "[PREDICTION item-1] I think it prints 3",
        compose_chat_content("why does this loop?", code="while True: pass", language="python"),
        compose_chat_content("look at this error", terminal_output="Traceback ..."),
    ],
)
def test_counts_every_shape_a_student_sends(counted, content):
    assert counted([("user", content, 0, None)]) == 1


@pytest.mark.parametrize(
    "row",
    [
        # The AI's own reply.
        ("assistant", "here is why", 0, None),
        # The hidden auto-greeting that opens a session.
        ("user", "Hi, how can I help?", 1, None),
        # Tool plumbing: replayed into the prompt, never rendered.
        ("assistant", "", 1, '[{"type": "tool_use"}]'),
        ("user", "", 1, '[{"type": "tool_result"}]'),
        # Server-authored breadcrumbs, all three.
        ("user", "[RUN OUTPUT item-1]\n3\n", 0, None),
        ("user", advance_marker("item-1"), 0, None),
        ("user", checks_marker(1, 3), 0, None),
    ],
)
def test_counts_nothing_the_human_did_not_type(counted, row):
    assert counted([row]) == 0


def test_counts_a_whole_session_the_way_a_manager_would(counted):
    """One student turn in a session that stores seven rows."""
    rows = [
        ("user", "Hi, how can I help?", 1, None),          # hidden greeting
        ("assistant", "Hello!", 0, None),                   # AI
        ("user", "[PREDICTION item-1] prints 3", 0, None),  # human
        ("user", "[RUN OUTPUT item-1]\n4\n", 0, None),      # breadcrumb
        ("assistant", "Close — look again.", 0, None),      # AI
        ("user", advance_marker("item-1"), 0, None),        # breadcrumb
        ("assistant", "", 1, '[{"type": "tool_use"}]'),     # tool plumbing
    ]
    assert counted(rows) == 1


def test_alias_is_applied_to_every_column():
    """The predicate is joined against `sessions`, so it must qualify its columns."""
    sql = human_turn_sql("msg")
    assert "msg.role" in sql and "msg.hidden" in sql and "msg.content" in sql
    assert " role" not in sql.replace("msg.role", "")
