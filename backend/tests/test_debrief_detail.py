"""The per-session debrief pack handed to the mentor.

The rule these tests encode: what an exercise concealed from the student
*in-session* is fair game in a debrief — the concealment protects roleplay
fidelity, not a secret, and none of it is graded. Two things stay out on cost
grounds: the ai_assisted_dev tool source and the hidden-test source.
"""

from __future__ import annotations

import json

from mira.learning.debrief_detail import render_session_detail
from mira.storage.base import Message, Session
from mira.storage.evidence_repository import HiddenTestRun, ProbeRun
from mira.storage.exercise_repository import Exercise


def _exercise(**kwargs) -> Exercise:
    base = dict(
        id=12, kind="pair_coding", title="Loop bounds", description="Sum a list.",
        manager_prompt=None, topics=None, created_at="t", updated_at="t",
    )
    base.update(kwargs)
    return Exercise(**base)


def _session(conv_id="pair-1", kind="pair_coder") -> Session:
    return Session(
        conv_id=conv_id, kind=kind, user_id="7", created_at="2026-01-01T09:00:00",
        exercise_id=12,
    )


def _probe(seq, script, stdout="", exit_code=0) -> ProbeRun:
    return ProbeRun(
        id=seq, run_uid=f"r{seq}", conv_id="aidev-1", exercise_id=12, user_id="7",
        seq=seq, script=script, args="", exit_code=exit_code, stdout=stdout,
        stderr="", created_at="t",
    )


def _hidden_run(status="passed") -> HiddenTestRun:
    return HiddenTestRun(
        id=1, run_uid="h1", conv_id="pair-1", exercise_id=12, user_id="7",
        code_snapshot="print(1)", test_code="assert SECRET_TEST_SOURCE",
        stdout="1 passed", stderr="", exit_code=0, status=status,
        created_at="2026-01-01T10:00:00",
    )


# ---------------------------------------------------------------------------
# Shared frame
# ---------------------------------------------------------------------------


def test_detail_names_the_exercise_session_and_task() -> None:
    detail = render_session_detail(
        exercise=_exercise(), session=_session(), messages=[],
        outcome_status="completed",
    )
    assert "Loop bounds" in detail
    assert "pair-1" in detail
    assert "Sum a list." in detail
    assert "completed" in detail


def test_detail_includes_the_students_code_and_the_starter() -> None:
    detail = render_session_detail(
        exercise=_exercise(starter_code="total = 0", starter_code_language="python"),
        session=_session(), messages=[],
        student_code=("python", "total = sum(xs)"),
    )
    assert "total = sum(xs)" in detail
    assert "total = 0" in detail


# ---------------------------------------------------------------------------
# Per-kind artifacts
# ---------------------------------------------------------------------------


def test_broken_code_detail_carries_the_answer_key() -> None:
    """No exercise in MIRA is graded, and a student who wants to talk about the
    actual bug in a debrief is entitled to. Without the key the mentor is
    debriefing a bug it cannot see."""
    detail = render_session_detail(
        exercise=_exercise(
            kind="broken_code",
            starter_code="for i in range(n + 1):",
            starter_code_language="python",
            manager_prompt="Intent: sum 0..n-1. Bug: off-by-one. Fix: drop the +1.",
        ),
        session=_session(conv_id="broken-code-1", kind="broken_code"),
        messages=[Message(role="user", content="[EDITOR UNLOCKED]", ts="t", hidden=True)],
    )
    assert "off-by-one" in detail
    assert "for i in range(n + 1):" in detail


def test_predict_run_detail_lists_the_snippets() -> None:
    """The transcript has [PREDICTION item-N] / [RUN OUTPUT item-N] markers and
    no snippet: the code lives on the exercise, so without it the mentor is
    reading predictions about something it cannot see."""
    detail = render_session_detail(
        exercise=_exercise(
            kind="predict_run",
            prediction_items_json=json.dumps([
                {"item_uid": "a", "language": "python",
                 "code": "print([1,2,3][0:2])", "question": "What prints?"},
                {"item_uid": "b", "language": "python",
                 "code": "print(7 // 2)", "question": "And this?"},
            ]),
        ),
        session=_session(conv_id="predict-run-1", kind="predict_run"), messages=[],
    )
    assert "print([1,2,3][0:2])" in detail
    assert "print(7 // 2)" in detail
    assert "What prints?" in detail
    assert "item-a" in detail


def test_ta_detail_carries_the_topic_and_expected_answers() -> None:
    detail = render_session_detail(
        exercise=_exercise(
            kind="ta_office_hours",
            ta_topics_json=json.dumps([
                {"uid": "stack", "question": "What is on the call stack?",
                 "expected_answers": ["names the growing call stack", "base case returns"]},
                {"uid": "other", "question": "Unrelated topic",
                 "expected_answers": ["not this one"]},
            ]),
        ),
        session=Session(
            conv_id="office_hours-1", kind="student", user_id="7",
            created_at="t", exercise_id=12, topic_uid="stack",
        ),
        messages=[],
    )
    assert "What is on the call stack?" in detail
    assert "names the growing call stack" in detail
    # Scoped to the session's own topic — the others were different sittings.
    assert "Unrelated topic" not in detail
    assert "not this one" not in detail


def test_ai_assisted_dev_detail_carries_contract_points_and_probes() -> None:
    detail = render_session_detail(
        exercise=_exercise(
            kind="ai_assisted_dev",
            invocation_contract="count.py [-c] FILE",
            decision_points_json=json.dumps([
                {"point_uid": "blank", "text": "Are blank lines counted?"},
            ]),
        ),
        session=_session(conv_id="aidev-1", kind="ai_assisted_dev"),
        messages=[
            Message(
                role="assistant",
                content=json.dumps({
                    "response_message": "Done.",
                    "code": {"language": "python", "content": "SECRET_TOOL_SOURCE"},
                    "decision_log": [
                        {"point_uid": "blank", "reading": "counted",
                         "pinned_by_student": False},
                    ],
                }),
                ts="t1",
            ),
            Message(role="user", content="[CHECKS 4/5] ...", ts="t2", hidden=True),
        ],
        probe_runs=[
            _probe(1, "printf 'a\\n\\nb\\n' > f.txt; ./count.py f.txt", stdout="3"),
            _probe(2, "./count.py -c f.txt", stdout="6"),
        ],
    )
    assert "count.py [-c] FILE" in detail
    assert "Are blank lines counted?" in detail
    # The persona's actual resolution — a runtime fact the point text cannot carry.
    assert "counted" in detail
    # The probe scripts are the primary evidence for this kind.
    assert "./count.py -c f.txt" in detail
    assert "4/5" in detail
    # Cost, not secrecy: the tool's source is the largest thing here and helps
    # nobody in a debrief.
    assert "SECRET_TOOL_SOURCE" not in detail


# ---------------------------------------------------------------------------
# Session facts
# ---------------------------------------------------------------------------


def test_detail_reports_hidden_test_outcome_without_the_test_source() -> None:
    detail = render_session_detail(
        exercise=_exercise(hidden_tests="assert SECRET_TEST_SOURCE"),
        session=_session(), messages=[], hidden_test_runs=[_hidden_run("passed")],
    )
    assert "passed" in detail
    assert "SECRET_TEST_SOURCE" not in detail


def test_detail_reports_the_editor_unlock() -> None:
    """[EDITOR UNLOCKED] is a hidden breadcrumb, so it never reaches the mentor
    through the transcript — but whether a broken-code student earned the unlock
    is half of what the session was about."""
    unlocked = render_session_detail(
        exercise=_exercise(kind="broken_code"),
        session=_session(conv_id="broken-code-1", kind="broken_code"),
        messages=[Message(role="user", content="[EDITOR UNLOCKED]", ts="t", hidden=True)],
    )
    still_locked = render_session_detail(
        exercise=_exercise(kind="broken_code"),
        session=_session(conv_id="broken-code-1", kind="broken_code"),
        messages=[],
    )
    assert "unlocked" in unlocked.lower()
    assert "never unlocked" in still_locked.lower()
