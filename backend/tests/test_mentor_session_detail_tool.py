"""``get_exercise_session_detail`` end to end, against a real SQLite store.

Covers what the pure renderer's tests cannot: resolving which session is meant,
refusing another student's, and pulling the artifacts out of the real repos.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.orchestration.tools.mentor import (
    MENTOR_STANDALONE_TOOLS,
    MentorStandaloneToolExecutor,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "detail.sqlite")
    await r.connect()
    from .conftest import seed_users
    await seed_users(r._conn, (7, "alice"), (8, "bob"))
    try:
        yield r
    finally:
        await r.close()


def _executor(repo, user_id=7) -> MentorStandaloneToolExecutor:
    async def _broadcast(conv_id, msg):
        pass

    return MentorStandaloneToolExecutor(
        conv_id="mentor-standalone-1",
        user_id=user_id,
        owner_uid=user_id,
        exercise_repo=ExerciseRepository(repo._conn),
        profile_repo=ProfileRepository(repo._conn),
        conv_repo=repo,
        user_repo=None,
        evidence_repo=EvidenceRepository(repo._conn),
        course_repo=None,
        learning_state_service=None,
        llm=None,
        prompts=PromptLoader(PROMPTS_DIR),
        broadcast=_broadcast,
        set_preferred_name=lambda name: None,
        runner=None,
    )


def test_detail_tool_is_registered() -> None:
    assert "get_exercise_session_detail" in {t["name"] for t in MENTOR_STANDALONE_TOOLS}


async def test_detail_pulls_the_students_code_and_the_answer_key(repo) -> None:
    exercise = await ExerciseRepository(repo._conn).create(
        kind="broken_code",
        title="Off by one",
        description="Fix the sum.",
        manager_prompt="Bug: the range runs one too far.",
        starter_code="for i in range(n + 1):",
        starter_code_language="python",
    )
    await repo.ensure_session("broken-code-1", kind="broken_code", user_id=7)
    await repo.set_session_exercise("broken-code-1", exercise.id)
    await repo.append_message("broken-code-1", "user", "[DIAGNOSIS] It runs one too far.")
    await repo.save_code_snapshot("broken-code-1", "python", "for i in range(n):")

    result = await _executor(repo).execute(
        "get_exercise_session_detail", {"exercise_id": exercise.id}
    )

    assert "Off by one" in result
    assert "for i in range(n):" in result       # what they left
    assert "for i in range(n + 1):" in result   # what they were given
    assert "one too far" in result              # the answer key
    # The per-kind briefing rides along with the artifacts.
    assert "planted bug" in result


async def test_detail_includes_probe_runs_for_ai_assisted_dev(repo) -> None:
    exercise = await ExerciseRepository(repo._conn).create(
        kind="ai_assisted_dev",
        title="Line counter",
        invocation_contract="count.py FILE",
        decision_points_json=json.dumps([{"point_uid": "blank", "text": "Blank lines?"}]),
    )
    await repo.ensure_session("aidev-1", kind="ai_assisted_dev", user_id=7)
    await repo.set_session_exercise("aidev-1", exercise.id)
    evidence = EvidenceRepository(repo._conn)
    await evidence.create_probe_run(
        conv_id="aidev-1", exercise_id=exercise.id, user_id="7",
        script="./count.py f.txt", args="", exit_code=0, stdout="3", stderr="",
    )

    result = await _executor(repo).execute(
        "get_exercise_session_detail", {"exercise_id": exercise.id}
    )

    assert "./count.py f.txt" in result
    assert "count.py FILE" in result
    assert "Blank lines?" in result


async def test_detail_refuses_another_students_session(repo) -> None:
    exercise = await ExerciseRepository(repo._conn).create(
        kind="pair_coding", title="Loops"
    )
    await repo.ensure_session("pair-bob", kind="pair_coder", user_id=8)
    await repo.set_session_exercise("pair-bob", exercise.id)
    await repo.save_code_snapshot("pair-bob", "python", "SECRET = 1")

    result = await _executor(repo, user_id=7).execute(
        "get_exercise_session_detail",
        {"exercise_id": exercise.id, "conv_id": "pair-bob"},
    )

    assert "SECRET" not in result
    assert "belongs to this student" in result


async def test_detail_selects_the_named_session_over_the_latest(repo) -> None:
    exercise = await ExerciseRepository(repo._conn).create(
        kind="pair_coding", title="Loops"
    )
    for conv, code in (("pair-first", "attempt one"), ("pair-second", "attempt two")):
        await repo.ensure_session(conv, kind="pair_coder", user_id=7)
        await repo.set_session_exercise(conv, exercise.id)
        await repo.save_code_snapshot(conv, "python", code)

    latest = await _executor(repo).execute(
        "get_exercise_session_detail", {"exercise_id": exercise.id}
    )
    named = await _executor(repo).execute(
        "get_exercise_session_detail",
        {"exercise_id": exercise.id, "conv_id": "pair-first"},
    )

    assert "attempt two" in latest
    assert "attempt one" in named
    assert "attempt two" not in named
