"""Unit tests for MentorStandaloneToolExecutor at the post-refactor seam.

These exercise the executor class directly with fake repos (no ChatService),
pinning the W4 fail-closed screening on the student-reachable create_exercise
path so the guarantee survives the A2 decomposition.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mira.orchestration.tools.mentor import MentorStandaloneToolExecutor
from mira.personas.prompt_loader import PromptLoader
from mira.storage.exercise_repository import Exercise
from mira.ws.protocol import ExerciseCreated

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"

_TA_TOPICS = [
    {
        "uid": "recursion",
        "question": "Why does recursion need a base case?",
        "expected_components": [
            {"objective_slug": "recursion-base-case", "component": "Explains base cases."}
        ],
    }
]


class FakeExerciseRepo:
    def __init__(self) -> None:
        self.created: list[dict] = []

    async def create_user_exercise(self, **kwargs):
        self.created.append(kwargs)
        return Exercise(
            id=1,
            kind=kwargs.get("kind", "ta_office_hours"),
            title=kwargs.get("title", ""),
            description=kwargs.get("description"),
            manager_prompt=kwargs.get("manager_prompt"),
            topics=None,
            created_at="t",
            updated_at="t",
        )


class ScreenerOutageLLM:
    """`complete` (called only by screen_exercise_content) always errors."""

    async def complete(self, **kwargs) -> str:
        raise RuntimeError("screener down")


class SafeScreenerLLM:
    async def complete(self, **kwargs) -> str:
        return json.dumps({"is_safe": True, "reason": ""})


def _make_executor(llm, exercise_repo) -> tuple[MentorStandaloneToolExecutor, list[Any]]:
    broadcasts: list[Any] = []

    async def _broadcast(conv_id, msg):
        broadcasts.append((conv_id, msg))

    executor = MentorStandaloneToolExecutor(
        conv_id="mentor-standalone-1",
        user_id=7,
        owner_uid=7,
        exercise_repo=exercise_repo,
        profile_repo=None,
        conv_repo=None,
        user_repo=None,
        evidence_repo=None,
        course_repo=None,
        learning_state_service=None,
        llm=llm,
        prompts=PromptLoader(PROMPTS_DIR),
        broadcast=_broadcast,
        set_preferred_name=lambda name: None,
    )
    return executor, broadcasts


async def test_create_exercise_fails_closed_when_screener_unavailable() -> None:
    repo = FakeExerciseRepo()
    executor, broadcasts = _make_executor(ScreenerOutageLLM(), repo)

    result = await executor.execute(
        "create_exercise",
        {
            "kind": "ta_office_hours",
            "title": "Recursion practice",
            "manager_prompt": "Focus on base cases.",
            "ta_topics": _TA_TOPICS,
        },
    )

    assert result.startswith("Error:")
    assert "unsafe" in result
    # Fail-closed: a screener outage must not create an exercise or broadcast.
    assert repo.created == []
    assert broadcasts == []


async def test_create_exercise_succeeds_when_screener_passes() -> None:
    repo = FakeExerciseRepo()
    executor, broadcasts = _make_executor(SafeScreenerLLM(), repo)

    result = await executor.execute(
        "create_exercise",
        {
            "kind": "ta_office_hours",
            "title": "Recursion practice",
            "manager_prompt": "Focus on base cases.",
            "ta_topics": _TA_TOPICS,
        },
    )

    assert result == "Exercise created with ID 1."
    assert len(repo.created) == 1
    assert repo.created[0]["kind"] == "ta_office_hours"
    assert len(broadcasts) == 1
    conv_id, msg = broadcasts[0]
    assert conv_id == "mentor-standalone-1"
    assert isinstance(msg, ExerciseCreated)
    assert msg.exercise_id == 1
