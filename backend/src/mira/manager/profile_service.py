"""Build and persist manager-facing student profiles."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..llm.anthropic_client import AnthropicClient
from ..personas.prompt_loader import PromptLoader
from ..storage.manager_analytics_repository import (
    ManagerAnalyticsRepository,
    ManagerConcern,
    ManagerSessionInsight,
)

logger = logging.getLogger(__name__)

_MAX_TOKENS = 2048
_USER_TURN = "Update the manager student profile now."
_TOPIC_STATE_ENUM = ["struggling", "partial", "mastered", "insufficient_evidence"]
_TREND_ENUM = ["improving", "stable", "worsening", "insufficient_evidence"]
_EFFECTIVENESS_ENUM = ["effective", "mixed", "ineffective", "insufficient_evidence"]
_STATUS_ENUM = ["completed", "abandoned", "in_progress", "not_applicable", "insufficient_evidence"]


def _nullable_string_enum(values: list[str]) -> dict[str, Any]:
    return {
        "anyOf": [
            {"type": "string", "enum": values},
            {"type": "null"},
        ],
    }

MANAGER_STUDENT_PROFILE_OUTPUT_CONFIG: dict[str, Any] = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "profile_json": {
                    "type": "object",
                    "properties": {
                        "student": {
                            "type": "object",
                            "properties": {
                                "user_id": {"type": "string"},
                                "username": {"type": "string"},
                                "preferred_name": {"type": ["string", "null"]},
                            },
                            "required": ["user_id", "username", "preferred_name"],
                            "additionalProperties": False,
                        },
                        "topics": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "topic": {"type": "string"},
                                    "current_state": {"type": "string", "enum": _TOPIC_STATE_ENUM},
                                    "trend": {"type": "string", "enum": _TREND_ENUM},
                                    "latest_evidence_excerpt": {"type": ["string", "null"]},
                                    "latest_conv_id": {"type": ["string", "null"]},
                                },
                                "required": [
                                    "topic",
                                    "current_state",
                                    "trend",
                                    "latest_evidence_excerpt",
                                    "latest_conv_id",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "exercise_history": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "exercise_id": {"type": ["integer", "null"]},
                                    "title": {"type": ["string", "null"]},
                                    "latest_status": {"type": "string", "enum": _STATUS_ENUM},
                                    "effectiveness": _nullable_string_enum(_EFFECTIVENESS_ENUM),
                                    "topics": {"type": "array", "items": {"type": "string"}},
                                },
                                "required": [
                                    "exercise_id",
                                    "title",
                                    "latest_status",
                                    "effectiveness",
                                    "topics",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "support_recommendations": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "topic": {"type": ["string", "null"]},
                                    "recommendation": {"type": "string"},
                                    "evidence_conv_id": {"type": ["string", "null"]},
                                },
                                "required": ["topic", "recommendation", "evidence_conv_id"],
                                "additionalProperties": False,
                            },
                        },
                        "active_concern_count": {"type": "integer"},
                        "reduced_concern_count": {"type": "integer"},
                    },
                    "required": [
                        "student",
                        "topics",
                        "exercise_history",
                        "support_recommendations",
                        "active_concern_count",
                        "reduced_concern_count",
                    ],
                    "additionalProperties": False,
                },
                "narrative_summary": {"type": "string"},
            },
            "required": ["profile_json", "narrative_summary"],
            "additionalProperties": False,
        },
    }
}


def _topic_name(entry: Any) -> str | None:
    if isinstance(entry, dict):
        raw = entry.get("topic")
    else:
        raw = entry
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


def _topic_evidence(entry: Any) -> str | None:
    if isinstance(entry, dict):
        raw = entry.get("evidence_excerpt")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return None


def _progress_entries(insight: ManagerSessionInsight) -> list[dict[str, Any]]:
    if isinstance(insight.topic_progress, list):
        return [item for item in insight.topic_progress if isinstance(item, dict)]
    return []


def _difficulty_entries(insight: ManagerSessionInsight) -> list[dict[str, Any]]:
    if not isinstance(insight.difficulty_topics, list):
        return []
    entries = []
    for item in insight.difficulty_topics:
        topic = _topic_name(item)
        if topic:
            entries.append(
                {
                    "topic": topic,
                    "current_state": "struggling",
                    "trend": "stable",
                    "latest_evidence_excerpt": _topic_evidence(item),
                    "latest_conv_id": insight.conv_id,
                }
            )
    return entries


def _state_from_progress(entry: dict[str, Any]) -> str:
    end_state = entry.get("end_state")
    if end_state in {"struggling", "partial", "mastered", "insufficient_evidence"}:
        return end_state
    if end_state == "not_observed":
        return "insufficient_evidence"
    return "insufficient_evidence"


def _trend_from_progress(entry: dict[str, Any]) -> str:
    improvement = entry.get("improvement")
    if improvement in {"some", "mastered"}:
        return "improving"
    if improvement == "worsened":
        return "worsening"
    if improvement == "none":
        return "stable"
    return "insufficient_evidence"


class ManagerProfileService:
    def __init__(
        self,
        *,
        llm: AnthropicClient,
        manager_analytics_repo: ManagerAnalyticsRepository,
        prompt_loader: PromptLoader,
        user_repo: Any | None = None,
    ) -> None:
        self._llm = llm
        self._manager_analytics_repo = manager_analytics_repo
        self._prompts = prompt_loader
        self._user_repo = user_repo

    async def update_student_profile(
        self,
        *,
        user_id: int,
        insight: ManagerSessionInsight,
    ) -> None:
        previous = await self._manager_analytics_repo.get_student_profile(user_id)
        insights = [
            item
            for item in await self._manager_analytics_repo.list_session_insights()
            if item.user_id == user_id
        ]
        concerns = await self._manager_analytics_repo.list_concerns_for_user(user_id)
        fallback = self._build_fallback_profile(
            user_id=user_id,
            previous=previous.profile_json if previous else None,
            insight=insight,
            insights=insights,
            concerns=concerns,
        )
        profile = fallback
        try:
            rendered = self._prompts.render(
                "merge_manager_student_profile",
                user_id=user_id,
                previous_profile=json.dumps(previous.profile_json if previous else {}, indent=2),
                new_insight=json.dumps(self._insight_payload(insight), indent=2),
                concern_summary=json.dumps([self._concern_payload(item) for item in concerns], indent=2),
            )
            # This is a manager-analytics pipeline: attribute its spend to the
            # manager, not the student it describes. Falls back to None (unattributed)
            # rather than charging the student when no manager is resolvable.
            manager_user_id = (
                await self._user_repo.get_sole_manager_id()
                if self._user_repo is not None
                else None
            )
            raw = await self._llm.complete(
                system=rendered,
                messages=[{"role": "user", "content": _USER_TURN}],
                output_config=MANAGER_STUDENT_PROFILE_OUTPUT_CONFIG,
                max_tokens=_MAX_TOKENS,
                label=f"manager_profile:{insight.session_kind}",
                user_id=manager_user_id,
            )
            profile = json.loads(raw.strip())
        except Exception:
            logger.exception("manager profile generation failed for user_id=%s; using fallback", user_id)

        await self._manager_analytics_repo.upsert_student_profile(
            user_id=user_id,
            profile_json=profile["profile_json"],
            narrative_summary=profile["narrative_summary"],
            generated_from_insight_count=len(insights),
        )

    @staticmethod
    def _insight_payload(insight: ManagerSessionInsight) -> dict[str, Any]:
        return {
            "conv_id": insight.conv_id,
            "session_kind": insight.session_kind,
            "exercise_id": insight.exercise_id,
            "summary_text": insight.summary_text,
            "exercise_outcome": insight.exercise_outcome,
            "effectiveness": insight.effectiveness,
            "difficulty_topics": insight.difficulty_topics,
            "topic_progress": insight.topic_progress,
            "support_recommendations": insight.support_recommendations,
        }

    @staticmethod
    def _concern_payload(concern: ManagerConcern) -> dict[str, Any]:
        return {
            "id": concern.id,
            "category": concern.category,
            "topic": concern.topic,
            "status": concern.status,
            "severity": concern.severity,
            "description": concern.description,
            "latest_conv_id": concern.latest_conv_id,
        }

    def _build_fallback_profile(
        self,
        *,
        user_id: str,
        previous: Any,
        insight: ManagerSessionInsight,
        insights: list[ManagerSessionInsight],
        concerns: list[ManagerConcern],
    ) -> dict[str, Any]:
        profile_json = previous if isinstance(previous, dict) else {}
        topics_by_name: dict[str, dict[str, Any]] = {
            str(item.get("topic")).lower(): dict(item)
            for item in profile_json.get("topics", [])
            if isinstance(item, dict) and item.get("topic")
        }
        for entry in _progress_entries(insight):
            topic = _topic_name(entry)
            if not topic:
                continue
            topics_by_name[topic.lower()] = {
                "topic": topic,
                "current_state": _state_from_progress(entry),
                "trend": _trend_from_progress(entry),
                "latest_evidence_excerpt": _topic_evidence(entry),
                "latest_conv_id": insight.conv_id,
            }
        for entry in _difficulty_entries(insight):
            topics_by_name.setdefault(str(entry["topic"]).lower(), entry)

        support_recommendations = []
        if isinstance(profile_json.get("support_recommendations"), list):
            support_recommendations.extend(profile_json["support_recommendations"])
        if isinstance(insight.support_recommendations, list):
            for item in insight.support_recommendations:
                if isinstance(item, dict) and item.get("recommendation"):
                    support_recommendations.append(
                        {
                            "topic": item.get("topic"),
                            "recommendation": item.get("recommendation"),
                            "evidence_conv_id": insight.conv_id,
                        }
                    )
        support_recommendations = support_recommendations[-10:]

        exercises = []
        for item in insights:
            if item.exercise_id is None:
                continue
            exercises.append(
                {
                    "exercise_id": item.exercise_id,
                    "title": None,
                    "latest_status": self._status_of(item),
                    "effectiveness": self._effectiveness_of(item),
                    "topics": [_topic_name(topic) for topic in item.difficulty_topics if _topic_name(topic)]
                    if isinstance(item.difficulty_topics, list)
                    else [],
                }
            )

        active_count = len([item for item in concerns if item.status == "active"])
        reduced_count = len([item for item in concerns if item.status == "reduced"])
        topic_names = ", ".join(sorted(item["topic"] for item in topics_by_name.values())[:5])
        narrative = (
            f"{user_id} has {len(insights)} analyzed session(s)."
            + (f" Current tracked topics: {topic_names}." if topic_names else "")
            + (f" Active concerns: {active_count}." if active_count else " No active concerns.")
        )
        return {
            "profile_json": {
                "student": {"user_id": user_id, "username": user_id, "preferred_name": None},
                "topics": sorted(topics_by_name.values(), key=lambda item: item["topic"]),
                "exercise_history": exercises[-20:],
                "support_recommendations": support_recommendations,
                "active_concern_count": active_count,
                "reduced_concern_count": reduced_count,
            },
            "narrative_summary": narrative,
        }

    @staticmethod
    def _status_of(insight: ManagerSessionInsight) -> str:
        if isinstance(insight.exercise_outcome, dict) and isinstance(insight.exercise_outcome.get("status"), str):
            return insight.exercise_outcome["status"]
        return "insufficient_evidence"

    @staticmethod
    def _effectiveness_of(insight: ManagerSessionInsight) -> str | None:
        if isinstance(insight.effectiveness, dict) and isinstance(insight.effectiveness.get("rating"), str):
            return insight.effectiveness["rating"]
        return None
