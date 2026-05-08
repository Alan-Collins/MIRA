"""Read-only manager analytics aggregation service."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from ..storage.base import Message
from ..storage.manager_analytics_repository import (
    ManagerAnalyticsRepository,
    ManagerConcernFlag,
    ManagerSessionInsight,
)
from ..storage.profile_repository import ProfileRepository
from ..storage.sqlite import SqliteRepository


_HIGH_REPEAT_MENTOR_THRESHOLD = 2
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass(frozen=True)
class _UserSummary:
    user_id: str
    username: str
    preferred_name: str | None


@dataclass(frozen=True)
class _ExerciseSummary:
    exercise_id: int
    title: str


def _topic_name(topic_entry: Any) -> str | None:
    if isinstance(topic_entry, dict):
        raw = topic_entry.get("topic")
    else:
        raw = topic_entry
    if not isinstance(raw, str):
        return None
    topic = raw.strip()
    return topic or None


def _topic_excerpt(topic_entry: Any) -> str | None:
    if isinstance(topic_entry, dict):
        raw = topic_entry.get("evidence_excerpt")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return None


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _evidence_link(conv_id: str, user_id: str, tab: str) -> str:
    return f"mira://evidence?conv_id={conv_id}&user_id={user_id}&tab={tab}"


class ManagerAnalyticsService:
    def __init__(
        self,
        *,
        repo: SqliteRepository,
        manager_analytics_repo: ManagerAnalyticsRepository,
        profile_repo: ProfileRepository,
    ) -> None:
        self._repo = repo
        self._manager_analytics_repo = manager_analytics_repo
        self._profile_repo = profile_repo

    async def get_overview(self) -> dict[str, Any]:
        insights = await self._manager_analytics_repo.list_session_insights()
        flags = await self._manager_analytics_repo.list_concern_flags()
        users = await self._load_users()
        exercises = await self._load_exercises()
        profiles = await self._load_unified_profiles()

        return {
            "totals": {
                "session_count": len(insights),
                "student_count": len({insight.user_id for insight in insights}),
                "exercise_count": len({insight.exercise_id for insight in insights if insight.exercise_id is not None}),
                "concern_count": len(flags),
            },
            "most_missed_topics": self._build_most_missed_topics(insights),
            "high_repeat_mentor_users": self._build_high_repeat_mentor_users(insights, users),
            "high_abandonment_exercises": self._build_high_abandonment_exercises(insights, exercises),
            "completed_followed_by_persistent_confusion": self._build_persistent_confusion_cases(
                insights=insights,
                profiles=profiles,
                users=users,
                exercises=exercises,
            ),
        }

    async def get_concerns(self) -> dict[str, Any]:
        flags = await self._manager_analytics_repo.list_concern_flags()
        insights_by_conv = {
            insight.conv_id: insight for insight in await self._manager_analytics_repo.list_session_insights()
        }
        users = await self._load_users()
        exercises = await self._load_exercises()

        items = []
        for flag in sorted(
            flags,
            key=lambda item: (_SEVERITY_ORDER.get(item.severity, 99), item.created_at, item.id),
        ):
            user = users.get(flag.user_id)
            insight = insights_by_conv.get(flag.conv_id)
            exercise_title = None
            if flag.exercise_id is not None and flag.exercise_id in exercises:
                exercise_title = exercises[flag.exercise_id].title
            items.append(
                {
                    "id": flag.id,
                    "user_id": flag.user_id,
                    "username": user.username if user else None,
                    "preferred_name": user.preferred_name if user else None,
                    "conv_id": flag.conv_id,
                    "exercise_id": flag.exercise_id,
                    "exercise_title": exercise_title,
                    "category": flag.category,
                    "severity": flag.severity,
                    "description": flag.description,
                    "evidence_excerpt": flag.evidence_excerpt,
                    "summary_text": insight.summary_text if insight else None,
                    "evidence_link": _evidence_link(flag.conv_id, flag.user_id, "transcript"),
                }
            )
        return {"items": items}

    async def get_exercise_detail(self, exercise_id: int) -> dict[str, Any]:
        exercises = await self._load_exercises()
        exercise = exercises.get(exercise_id)
        if exercise is None:
            raise HTTPException(status_code=404, detail="Exercise not found")

        insights = [
            insight
            for insight in await self._manager_analytics_repo.list_session_insights()
            if insight.exercise_id == exercise_id
        ]
        users = await self._load_users()
        profiles = await self._load_unified_profiles()

        outcome_counts = {
            "completed": 0,
            "abandoned": 0,
            "insufficient_evidence": 0,
            "in_progress": 0,
            "not_applicable": 0,
        }
        for insight in insights:
            status = self._status_of(insight)
            outcome_counts.setdefault(status, 0)
            outcome_counts[status] += 1

        latest_by_user = self._latest_by_user(insights)
        students = []
        for user_id, latest in sorted(latest_by_user.items(), key=lambda item: item[1].updated_at, reverse=True):
            user = users.get(user_id)
            students.append(
                {
                    "user_id": user_id,
                    "username": user.username if user else None,
                    "preferred_name": user.preferred_name if user else None,
                    "latest_status": self._status_of(latest),
                    "latest_effectiveness": self._effectiveness_rating_of(latest),
                    "difficulty_topics": self._topics_of(latest),
                    "persistent_confusion": self._insight_has_persistent_confusion(
                        latest,
                        all_insights=insights,
                        unified_profile=profiles.get(user_id),
                    ),
                    "evidence_link": _evidence_link(latest.conv_id, latest.user_id, "summary"),
                }
            )

        return {
            "exercise_id": exercise_id,
            "title": exercise.title,
            "description": getattr(exercise, "description", None),
            "outcome_counts": outcome_counts,
            "most_missed_topics": self._build_most_missed_topics(insights),
            "students": students,
        }

    async def get_student_detail(self, user_id: str) -> dict[str, Any]:
        users = await self._load_users()
        user = users.get(user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")

        insights = [
            insight
            for insight in await self._manager_analytics_repo.list_session_insights()
            if insight.user_id == user_id
        ]
        exercises = await self._load_exercises()
        profiles = await self._load_unified_profiles()
        profile_text = profiles.get(user_id)

        mentor_insights = [insight for insight in insights if insight.session_kind == "mentor_standalone"]
        latest_by_exercise: dict[int, ManagerSessionInsight] = {}
        for insight in insights:
            if insight.exercise_id is None:
                continue
            current = latest_by_exercise.get(insight.exercise_id)
            if current is None or insight.updated_at > current.updated_at:
                latest_by_exercise[insight.exercise_id] = insight

        exercises_payload = []
        for exercise_id, latest in sorted(
            latest_by_exercise.items(), key=lambda item: item[1].updated_at, reverse=True
        ):
            exercise = exercises.get(exercise_id)
            exercises_payload.append(
                {
                    "exercise_id": exercise_id,
                    "title": exercise.title if exercise else None,
                    "latest_status": self._status_of(latest),
                    "latest_effectiveness": self._effectiveness_rating_of(latest),
                    "difficulty_topics": self._topics_of(latest),
                    "persistent_confusion": self._insight_has_persistent_confusion(
                        latest,
                        all_insights=insights,
                        unified_profile=profile_text,
                    ),
                    "evidence_link": _evidence_link(latest.conv_id, latest.user_id, "summary"),
                }
            )

        return {
            "user_id": user_id,
            "username": user.username,
            "preferred_name": user.preferred_name,
            "profile_text": profile_text,
            "mentor_session_count": len(mentor_insights),
            "high_repeat_mentor": len(mentor_insights) >= _HIGH_REPEAT_MENTOR_THRESHOLD,
            "most_missed_topics": self._build_most_missed_topics(insights),
            "exercises": exercises_payload,
            "completed_followed_by_persistent_confusion": self._build_persistent_confusion_cases(
                insights=insights,
                profiles={user_id: profile_text},
                users=users,
                exercises=exercises,
            ),
        }

    async def get_evidence(self, conv_id: str) -> dict[str, Any]:
        insight = await self._manager_analytics_repo.get_session_insight(conv_id)
        if insight is None:
            raise HTTPException(status_code=404, detail="Conversation evidence not found")

        transcript_messages = await self._repo.list_messages(conv_id)
        profile_text = await self._profile_repo.get_profile(insight.user_id, "unified")

        return {
            "conv_id": insight.conv_id,
            "user_id": insight.user_id,
            "exercise_id": insight.exercise_id,
            "session_kind": insight.session_kind,
            "transcript_messages": [
                {"role": msg.role, "content": msg.content, "ts": msg.ts}
                for msg in transcript_messages
                if not msg.hidden
            ],
            "summary_text": insight.summary_text,
            "profile_text": profile_text,
            "links": {
                "transcript": _evidence_link(insight.conv_id, insight.user_id, "transcript"),
                "summary": _evidence_link(insight.conv_id, insight.user_id, "summary"),
                "profile": _evidence_link(insight.conv_id, insight.user_id, "profile"),
            },
        }

    async def _load_users(self) -> dict[str, _UserSummary]:
        async with self._repo._conn.execute(
            "SELECT id, username, preferred_name FROM users ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        return {
            str(row[0]): _UserSummary(user_id=str(row[0]), username=row[1], preferred_name=row[2])
            for row in rows
        }

    async def _load_exercises(self) -> dict[int, _ExerciseSummary]:
        async with self._repo._conn.execute("SELECT id, title FROM exercises ORDER BY id") as cur:
            rows = await cur.fetchall()
        return {row[0]: _ExerciseSummary(exercise_id=row[0], title=row[1]) for row in rows}

    async def _load_unified_profiles(self) -> dict[str, str]:
        async with self._repo._conn.execute(
            "SELECT user_id, profile_text FROM learning_profiles WHERE persona_name = 'unified'"
        ) as cur:
            rows = await cur.fetchall()
        return {row[0]: row[1] for row in rows}

    def _build_most_missed_topics(
        self, insights: list[ManagerSessionInsight], *, limit: int = 5
    ) -> list[dict[str, Any]]:
        counts: dict[str, dict[str, Any]] = {}
        for insight in insights:
            for topic_entry in insight.difficulty_topics if isinstance(insight.difficulty_topics, list) else []:
                topic = _topic_name(topic_entry)
                if topic is None:
                    continue
                bucket = counts.setdefault(
                    topic,
                    {
                        "topic": topic,
                        "session_count": 0,
                        "user_ids": set(),
                        "conv_id": insight.conv_id,
                        "user_id": insight.user_id,
                        "evidence_excerpt": _topic_excerpt(topic_entry),
                    },
                )
                bucket["session_count"] += 1
                bucket["user_ids"].add(insight.user_id)
        ranked = sorted(
            counts.values(),
            key=lambda item: (-item["session_count"], -len(item["user_ids"]), item["topic"]),
        )
        return [
            {
                "topic": item["topic"],
                "session_count": item["session_count"],
                "user_count": len(item["user_ids"]),
                "evidence_excerpt": item["evidence_excerpt"],
                "evidence_link": _evidence_link(item["conv_id"], item["user_id"], "summary"),
            }
            for item in ranked[:limit]
        ]

    def _build_high_repeat_mentor_users(
        self,
        insights: list[ManagerSessionInsight],
        users: dict[str, _UserSummary],
        *,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        mentor_insights = [insight for insight in insights if insight.session_kind == "mentor_standalone"]
        by_user: dict[str, list[ManagerSessionInsight]] = defaultdict(list)
        for insight in mentor_insights:
            by_user[insight.user_id].append(insight)

        items = []
        for user_id, entries in by_user.items():
            if len(entries) < _HIGH_REPEAT_MENTOR_THRESHOLD:
                continue
            latest = max(entries, key=lambda item: item.updated_at)
            user = users.get(user_id)
            items.append(
                {
                    "user_id": user_id,
                    "username": user.username if user else None,
                    "preferred_name": user.preferred_name if user else None,
                    "mentor_session_count": len(entries),
                    "evidence_link": _evidence_link(latest.conv_id, latest.user_id, "summary"),
                }
            )
        items.sort(key=lambda item: (-item["mentor_session_count"], item["user_id"]))
        return items[:limit]

    def _build_high_abandonment_exercises(
        self,
        insights: list[ManagerSessionInsight],
        exercises: dict[int, _ExerciseSummary],
        *,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        by_exercise: dict[int, Counter[str]] = defaultdict(Counter)
        sample_conv_by_exercise: dict[int, tuple[str, str]] = {}
        for insight in insights:
            if insight.exercise_id is None:
                continue
            status = self._status_of(insight)
            by_exercise[insight.exercise_id][status] += 1
            if status == "abandoned" and insight.exercise_id not in sample_conv_by_exercise:
                sample_conv_by_exercise[insight.exercise_id] = (insight.conv_id, insight.user_id)

        items = []
        for exercise_id, counts in by_exercise.items():
            abandoned_count = counts.get("abandoned", 0)
            if abandoned_count == 0:
                continue
            exercise = exercises.get(exercise_id)
            items.append(
                {
                    "exercise_id": exercise_id,
                    "title": exercise.title if exercise else None,
                    "abandoned_count": abandoned_count,
                    "completed_count": counts.get("completed", 0),
                    "insufficient_evidence_count": counts.get("insufficient_evidence", 0),
                    "evidence_link": _evidence_link(
                        sample_conv_by_exercise[exercise_id][0],
                        sample_conv_by_exercise[exercise_id][1],
                        "summary",
                    ),
                }
            )
        items.sort(
            key=lambda item: (
                -item["abandoned_count"],
                -item["insufficient_evidence_count"],
                item["exercise_id"],
            )
        )
        return items[:limit]

    def _build_persistent_confusion_cases(
        self,
        *,
        insights: list[ManagerSessionInsight],
        profiles: dict[str, str | None],
        users: dict[str, _UserSummary],
        exercises: dict[int, _ExerciseSummary],
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        by_user: dict[str, list[ManagerSessionInsight]] = defaultdict(list)
        for insight in insights:
            by_user[insight.user_id].append(insight)

        items = []
        for user_id, user_insights in by_user.items():
            ordered = sorted(user_insights, key=lambda item: (item.updated_at, item.conv_id))
            profile_text = profiles.get(user_id)
            for idx, insight in enumerate(ordered):
                if self._status_of(insight) != "completed" or insight.exercise_id is None:
                    continue
                topics = self._topics_of(insight)
                if not topics:
                    continue
                persistent_topics = self._persistent_topics(
                    topics=topics,
                    later_insights=ordered[idx + 1 :],
                    profile_text=profile_text,
                )
                if not persistent_topics:
                    continue
                user = users.get(user_id)
                exercise = exercises.get(insight.exercise_id)
                items.append(
                    {
                        "user_id": user_id,
                        "username": user.username if user else None,
                        "preferred_name": user.preferred_name if user else None,
                        "exercise_id": insight.exercise_id,
                        "exercise_title": exercise.title if exercise else None,
                        "topics": persistent_topics,
                        "summary_link": _evidence_link(insight.conv_id, user_id, "summary"),
                        "profile_link": _evidence_link(insight.conv_id, user_id, "profile"),
                    }
                )
        items.sort(key=lambda item: (item["user_id"], item["exercise_id"]))
        return items[:limit]

    def _persistent_topics(
        self,
        *,
        topics: list[str],
        later_insights: list[ManagerSessionInsight],
        profile_text: str | None,
    ) -> list[str]:
        profile_normalized = _normalize(profile_text) if profile_text else ""
        later_topic_names = {
            topic
            for insight in later_insights
            for topic in self._topics_of(insight)
        }
        persistent = []
        for topic in topics:
            normalized_topic = _normalize(topic)
            in_later_analytics = topic in later_topic_names
            in_profile = bool(profile_normalized and normalized_topic in profile_normalized)
            if in_later_analytics or in_profile:
                persistent.append(topic)
        return persistent

    def _insight_has_persistent_confusion(
        self,
        insight: ManagerSessionInsight,
        *,
        all_insights: list[ManagerSessionInsight],
        unified_profile: str | None,
    ) -> bool:
        if self._status_of(insight) != "completed":
            return False
        later_insights = [
            candidate
            for candidate in all_insights
            if candidate.user_id == insight.user_id and candidate.updated_at > insight.updated_at
        ]
        return bool(
            self._persistent_topics(
                topics=self._topics_of(insight),
                later_insights=later_insights,
                profile_text=unified_profile,
            )
        )

    @staticmethod
    def _status_of(insight: ManagerSessionInsight) -> str:
        if isinstance(insight.exercise_outcome, dict):
            status = insight.exercise_outcome.get("status")
            if isinstance(status, str) and status:
                return status
        return "insufficient_evidence"

    @staticmethod
    def _effectiveness_rating_of(insight: ManagerSessionInsight) -> str | None:
        if isinstance(insight.effectiveness, dict):
            rating = insight.effectiveness.get("rating")
            if isinstance(rating, str):
                return rating
        return None

    @staticmethod
    def _topics_of(insight: ManagerSessionInsight) -> list[str]:
        if not isinstance(insight.difficulty_topics, list):
            return []
        topics = []
        for topic_entry in insight.difficulty_topics:
            topic = _topic_name(topic_entry)
            if topic is not None:
                topics.append(topic)
        return topics

    @staticmethod
    def _latest_by_user(insights: list[ManagerSessionInsight]) -> dict[str, ManagerSessionInsight]:
        latest: dict[str, ManagerSessionInsight] = {}
        for insight in insights:
            current = latest.get(insight.user_id)
            if current is None or insight.updated_at > current.updated_at:
                latest[insight.user_id] = insight
        return latest
