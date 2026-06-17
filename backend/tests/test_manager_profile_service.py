"""Tests for manager-facing student profile generation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mira.manager.profile_service import (
    MANAGER_STUDENT_PROFILE_OUTPUT_CONFIG,
    ManagerProfileService,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.manager_analytics_repository import ManagerSessionInsight

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class FakeLLM:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.kwargs: dict[str, Any] | None = None

    async def complete(self, **kwargs) -> str:
        self.kwargs = kwargs
        return json.dumps(self.response)


class FakeUserRepo:
    def __init__(self, manager_id: int | None) -> None:
        self.manager_id = manager_id

    async def get_sole_manager_id(self) -> int | None:
        return self.manager_id


class FakeRepo:
    def __init__(self, insight: ManagerSessionInsight) -> None:
        self.insight = insight
        self.saved: dict[str, Any] | None = None

    async def get_student_profile(self, user_id: str):
        return None

    async def list_session_insights(self):
        return [self.insight]

    async def list_concerns_for_user(self, user_id: str):
        return []

    async def upsert_student_profile(
        self,
        *,
        user_id: str,
        profile_json,
        narrative_summary: str,
        generated_from_insight_count: int,
    ) -> None:
        self.saved = {
            "user_id": user_id,
            "profile_json": profile_json,
            "narrative_summary": narrative_summary,
            "generated_from_insight_count": generated_from_insight_count,
        }


def _insight() -> ManagerSessionInsight:
    return ManagerSessionInsight(
        conv_id="office_hours-1",
        user_id="alice",
        session_kind="student",
        exercise_id=7,
        summary_text="Alice improved on recursion.",
        exercise_outcome={"status": "completed", "rationale": "Finished."},
        effectiveness={"rating": "effective", "rationale": "Improved."},
        difficulty_topics=[],
        topic_progress=[
            {
                "topic": "recursion",
                "initial_state": "struggling",
                "end_state": "partial",
                "improvement": "some",
                "evidence_excerpt": "I can trace it now.",
            }
        ],
        concerns=[],
        support_recommendations=[],
        engagement_signals={"level": "high", "rationale": "Engaged."},
        extraction_version=2,
        created_at="t1",
        updated_at="t2",
    )


def test_manager_student_profile_output_config_defines_nested_json_schema() -> None:
    schema = MANAGER_STUDENT_PROFILE_OUTPUT_CONFIG["format"]["schema"]

    assert MANAGER_STUDENT_PROFILE_OUTPUT_CONFIG["format"]["type"] == "json_schema"
    assert schema["additionalProperties"] is False
    profile_schema = schema["properties"]["profile_json"]
    assert profile_schema["additionalProperties"] is False
    assert profile_schema["properties"]["topics"]["items"]["properties"]["current_state"]["enum"] == [
        "struggling",
        "partial",
        "mastered",
        "insufficient_evidence",
    ]
    effectiveness_schema = profile_schema["properties"]["exercise_history"]["items"]["properties"]["effectiveness"]
    assert effectiveness_schema == {
        "anyOf": [
            {"type": "string", "enum": ["effective", "mixed", "ineffective", "insufficient_evidence"]},
            {"type": "null"},
        ]
    }
    assert profile_schema["properties"]["support_recommendations"]["items"]["additionalProperties"] is False


async def test_manager_profile_service_passes_output_config_to_llm() -> None:
    response = {
        "profile_json": {
            "student": {"user_id": "alice", "username": "alice", "preferred_name": None},
            "topics": [
                {
                    "topic": "recursion",
                    "current_state": "partial",
                    "trend": "improving",
                    "latest_evidence_excerpt": "I can trace it now.",
                    "latest_conv_id": "office_hours-1",
                }
            ],
            "exercise_history": [
                {
                    "exercise_id": 7,
                    "title": None,
                    "latest_status": "completed",
                    "effectiveness": "effective",
                    "topics": ["recursion"],
                }
            ],
            "support_recommendations": [],
            "active_concern_count": 0,
            "reduced_concern_count": 0,
        },
        "narrative_summary": "Alice is improving on recursion.",
    }
    insight = _insight()
    llm = FakeLLM(response)
    repo = FakeRepo(insight)
    service = ManagerProfileService(
        llm=llm,
        manager_analytics_repo=repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
    )

    await service.update_student_profile(user_id="alice", insight=insight)

    assert llm.kwargs is not None
    assert llm.kwargs["output_config"] is MANAGER_STUDENT_PROFILE_OUTPUT_CONFIG
    assert "Do not say the student discovered" in llm.kwargs["system"]
    assert repo.saved is not None
    assert repo.saved["profile_json"]["topics"][0]["current_state"] == "partial"


async def test_manager_profile_service_attributes_spend_to_manager_not_student() -> None:
    """The merge LLM call is a manager pipeline: it must be charged to the manager,
    not the student it describes."""
    response = {
        "profile_json": {
            "student": {"user_id": "alice", "username": "alice", "preferred_name": None},
            "topics": [],
            "exercise_history": [],
            "support_recommendations": [],
            "active_concern_count": 0,
            "reduced_concern_count": 0,
        },
        "narrative_summary": "Empty.",
    }
    insight = _insight()
    llm = FakeLLM(response)
    repo = FakeRepo(insight)
    service = ManagerProfileService(
        llm=llm,
        manager_analytics_repo=repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        user_repo=FakeUserRepo(manager_id=3),
    )

    await service.update_student_profile(user_id=99, insight=insight)

    assert llm.kwargs is not None
    # Manager id (3), not the student id (99).
    assert llm.kwargs.get("user_id") == 3
    # Student id is still used for fetching/saving the student's own profile row.
    assert repo.saved is not None
    assert repo.saved["user_id"] == 99


async def test_manager_profile_service_emits_session_kind_in_label() -> None:
    """Manager profile merge label encodes the originating session kind."""
    response = {
        "profile_json": {
            "student": {"user_id": "alice", "username": "alice", "preferred_name": None},
            "topics": [],
            "exercise_history": [],
            "support_recommendations": [],
            "active_concern_count": 0,
            "reduced_concern_count": 0,
        },
        "narrative_summary": "Empty.",
    }
    insight = _insight()  # session_kind == "student"
    llm = FakeLLM(response)
    repo = FakeRepo(insight)
    service = ManagerProfileService(
        llm=llm,
        manager_analytics_repo=repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
    )

    await service.update_student_profile(user_id="alice", insight=insight)

    assert llm.kwargs is not None
    assert llm.kwargs.get("label") == "manager_profile:student"


async def test_manager_profile_service_leaves_spend_unattributed_without_manager() -> None:
    """With no resolvable manager, the call is unattributed (None) rather than
    charged to the student."""
    response = {
        "profile_json": {
            "student": {"user_id": "alice", "username": "alice", "preferred_name": None},
            "topics": [],
            "exercise_history": [],
            "support_recommendations": [],
            "active_concern_count": 0,
            "reduced_concern_count": 0,
        },
        "narrative_summary": "Empty.",
    }
    insight = _insight()
    llm = FakeLLM(response)
    repo = FakeRepo(insight)
    service = ManagerProfileService(
        llm=llm,
        manager_analytics_repo=repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        user_repo=FakeUserRepo(manager_id=None),
    )

    await service.update_student_profile(user_id=5, insight=insight)

    assert llm.kwargs is not None
    assert llm.kwargs.get("user_id") is None
