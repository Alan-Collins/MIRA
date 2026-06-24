"""aiosqlite-backed repository for persisted manager analytics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any, Sequence

import aiosqlite


JsonValue = dict[str, Any] | list[Any] | str | int | float | bool | None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode_json(value: JsonValue) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _decode_json(value: str) -> JsonValue:
    return json.loads(value)


@dataclass(frozen=True)
class ManagerSessionInsight:
    conv_id: str
    user_id: str
    session_kind: str
    exercise_id: int | None
    summary_text: str
    exercise_outcome: JsonValue
    effectiveness: JsonValue
    difficulty_topics: JsonValue
    topic_progress: JsonValue
    concerns: JsonValue
    support_recommendations: JsonValue
    engagement_signals: JsonValue
    extraction_version: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ManagerConcernFlagInput:
    user_id: str
    conv_id: str
    exercise_id: int | None
    category: str
    severity: str
    description: str
    evidence_excerpt: str


@dataclass(frozen=True)
class ManagerConcernFlag:
    id: int
    user_id: str
    conv_id: str
    exercise_id: int | None
    category: str
    severity: str
    description: str
    evidence_excerpt: str
    created_at: str


@dataclass(frozen=True)
class ManagerConcernEventInput:
    event_type: str
    category: str
    severity: str
    description: str
    evidence_excerpt: str
    topic: str | None = None


@dataclass(frozen=True)
class ManagerConcern:
    id: int
    user_id: str
    category: str
    topic: str | None
    status: str
    severity: str
    description: str
    first_conv_id: str
    latest_conv_id: str
    created_at: str
    updated_at: str
    reviewed_at: str | None = None


@dataclass(frozen=True)
class ManagerConcernEvent:
    id: int
    concern_id: int
    event_type: str
    severity: str
    description: str
    evidence_excerpt: str
    conv_id: str
    exercise_id: int | None
    created_at: str


@dataclass(frozen=True)
class ManagerStudentProfile:
    user_id: str
    profile_json: JsonValue
    narrative_summary: str
    generated_from_insight_count: int
    updated_at: str


def _row_to_insight(row: tuple) -> ManagerSessionInsight:
    return ManagerSessionInsight(
        conv_id=row[0],
        user_id=row[1],
        session_kind=row[2],
        exercise_id=row[3],
        summary_text=row[4],
        exercise_outcome=_decode_json(row[5]),
        effectiveness=_decode_json(row[6]),
        difficulty_topics=_decode_json(row[7]),
        topic_progress=_decode_json(row[8]),
        concerns=_decode_json(row[9]),
        support_recommendations=_decode_json(row[10]),
        engagement_signals=_decode_json(row[11]),
        extraction_version=row[12],
        created_at=row[13],
        updated_at=row[14],
    )


def _row_to_flag(row: tuple) -> ManagerConcernFlag:
    return ManagerConcernFlag(
        id=row[0],
        user_id=row[1],
        conv_id=row[2],
        exercise_id=row[3],
        category=row[4],
        severity=row[5],
        description=row[6],
        evidence_excerpt=row[7],
        created_at=row[8],
    )


_INSIGHT_SELECT = (
    "conv_id, user_id, session_kind, exercise_id, summary_text,"
    " exercise_outcome, effectiveness, difficulty_topics, topic_progress, concerns,"
    " support_recommendations, engagement_signals, extraction_version,"
    " created_at, updated_at"
)

_FLAG_SELECT = (
    "id, user_id, conv_id, exercise_id, category, severity, description,"
    " evidence_excerpt, created_at"
)

_CONCERN_SELECT = (
    "id, user_id, category, topic, status, severity, description,"
    " first_conv_id, latest_conv_id, created_at, updated_at, reviewed_at"
)

_CONCERN_EVENT_SELECT = (
    "id, concern_id, event_type, severity, description, evidence_excerpt,"
    " conv_id, exercise_id, created_at"
)


def _normalize_topic(topic: str | None) -> str | None:
    if topic is None:
        return None
    normalized = " ".join(topic.lower().split())
    return normalized or None


def _row_to_concern(row: tuple) -> ManagerConcern:
    return ManagerConcern(
        id=row[0],
        user_id=row[1],
        category=row[2],
        topic=row[3],
        status=row[4],
        severity=row[5],
        description=row[6],
        first_conv_id=row[7],
        latest_conv_id=row[8],
        created_at=row[9],
        updated_at=row[10],
        reviewed_at=row[11],
    )


def _row_to_event(row: tuple) -> ManagerConcernEvent:
    return ManagerConcernEvent(
        id=row[0],
        concern_id=row[1],
        event_type=row[2],
        severity=row[3],
        description=row[4],
        evidence_excerpt=row[5],
        conv_id=row[6],
        exercise_id=row[7],
        created_at=row[8],
    )


class ManagerAnalyticsRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def upsert_session_insight(
        self,
        *,
        conv_id: str,
        user_id: str,
        session_kind: str,
        exercise_id: int | None,
        summary_text: str,
        exercise_outcome: JsonValue,
        effectiveness: JsonValue,
        difficulty_topics: JsonValue,
        concerns: JsonValue,
        engagement_signals: JsonValue,
        topic_progress: JsonValue | None = None,
        support_recommendations: JsonValue | None = None,
        extraction_version: int = 1,
    ) -> None:
        created_at = _now_iso()
        updated_at = created_at
        await self._conn.execute(
            "INSERT INTO manager_session_insights ("
            " conv_id, user_id, session_kind, exercise_id, summary_text,"
            " exercise_outcome, effectiveness, difficulty_topics, topic_progress, concerns,"
            " support_recommendations, engagement_signals, extraction_version,"
            " created_at, updated_at"
            " ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(conv_id) DO UPDATE SET"
            " user_id = excluded.user_id,"
            " session_kind = excluded.session_kind,"
            " exercise_id = excluded.exercise_id,"
            " summary_text = excluded.summary_text,"
            " exercise_outcome = excluded.exercise_outcome,"
            " effectiveness = excluded.effectiveness,"
            " difficulty_topics = excluded.difficulty_topics,"
            " topic_progress = excluded.topic_progress,"
            " concerns = excluded.concerns,"
            " support_recommendations = excluded.support_recommendations,"
            " engagement_signals = excluded.engagement_signals,"
            " extraction_version = excluded.extraction_version,"
            " updated_at = excluded.updated_at",
            (
                conv_id,
                user_id,
                session_kind,
                exercise_id,
                summary_text,
                _encode_json(exercise_outcome),
                _encode_json(effectiveness),
                _encode_json(difficulty_topics),
                _encode_json(topic_progress or []),
                _encode_json(concerns),
                _encode_json(support_recommendations or []),
                _encode_json(engagement_signals),
                extraction_version,
                created_at,
                updated_at,
            ),
        )
        await self._conn.commit()

    async def replace_concern_flags(
        self,
        conv_id: str,
        flags: Sequence[ManagerConcernFlagInput],
    ) -> None:
        for flag in flags:
            if flag.conv_id != conv_id:
                raise ValueError(
                    f"concern flag conv_id {flag.conv_id!r} does not match requested conv_id {conv_id!r}"
                )
        await self._conn.execute(
            "DELETE FROM manager_concern_flags WHERE conv_id = ?",
            (conv_id,),
        )
        now = _now_iso()
        for flag in flags:
            await self._conn.execute(
                "INSERT INTO manager_concern_flags ("
                " user_id, conv_id, exercise_id, category, severity, description, evidence_excerpt, created_at"
                " ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    flag.user_id,
                    flag.conv_id,
                    flag.exercise_id,
                    flag.category,
                    flag.severity,
                    flag.description,
                    flag.evidence_excerpt,
                    now,
                ),
            )
        await self._conn.commit()

    async def get_session_insight(self, conv_id: str) -> ManagerSessionInsight | None:
        async with self._conn.execute(
            f"SELECT {_INSIGHT_SELECT} FROM manager_session_insights WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_insight(row)

    async def get_concern_flags(self, conv_id: str) -> list[ManagerConcernFlag]:
        async with self._conn.execute(
            f"SELECT {_FLAG_SELECT} FROM manager_concern_flags WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_flag(row) for row in rows]

    async def list_session_insights(self) -> list[ManagerSessionInsight]:
        async with self._conn.execute(
            f"SELECT {_INSIGHT_SELECT} FROM manager_session_insights ORDER BY created_at, conv_id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_insight(row) for row in rows]

    async def list_concern_flags(self) -> list[ManagerConcernFlag]:
        async with self._conn.execute(
            f"SELECT {_FLAG_SELECT} FROM manager_concern_flags ORDER BY created_at, id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_flag(row) for row in rows]

    async def apply_concern_events(
        self,
        *,
        user_id: str,
        conv_id: str,
        exercise_id: int | None,
        events: Sequence[ManagerConcernEventInput],
    ) -> None:
        now = _now_iso()
        for event in events:
            if not event.evidence_excerpt.strip():
                raise ValueError("concern event evidence_excerpt cannot be empty")
            topic = _normalize_topic(event.topic)
            concern = await self._find_matching_concern(
                user_id=user_id,
                category=event.category,
                topic=topic,
            )
            if concern is None:
                if event.event_type == "reduced":
                    continue
                concern_id = await self._insert_concern(
                    user_id=user_id,
                    category=event.category,
                    topic=topic,
                    status="active",
                    severity=event.severity,
                    description=event.description,
                    conv_id=conv_id,
                    now=now,
                )
            else:
                concern_id = concern.id
                status = "reduced" if event.event_type == "reduced" else "active"
                await self._conn.execute(
                    "UPDATE manager_concerns SET status = ?, severity = ?, description = ?,"
                    " latest_conv_id = ?, updated_at = ? WHERE id = ?",
                    (status, event.severity, event.description, conv_id, now, concern_id),
                )
            await self._conn.execute(
                "INSERT INTO manager_concern_events"
                " (concern_id, event_type, severity, description, evidence_excerpt,"
                " conv_id, exercise_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    concern_id,
                    event.event_type,
                    event.severity,
                    event.description,
                    event.evidence_excerpt.strip(),
                    conv_id,
                    exercise_id,
                    now,
                ),
            )
        await self._conn.commit()

    async def _find_matching_concern(
        self, *, user_id: str, category: str, topic: str | None
    ) -> ManagerConcern | None:
        if topic is None:
            params = (user_id, category)
            where = "user_id = ? AND category = ? AND topic IS NULL"
        else:
            params = (user_id, category, topic)
            where = "user_id = ? AND category = ? AND topic = ?"
        async with self._conn.execute(
            f"SELECT {_CONCERN_SELECT} FROM manager_concerns WHERE {where}"
            " ORDER BY updated_at DESC, id DESC LIMIT 1",
            params,
        ) as cur:
            row = await cur.fetchone()
        return _row_to_concern(row) if row is not None else None

    async def _insert_concern(
        self,
        *,
        user_id: str,
        category: str,
        topic: str | None,
        status: str,
        severity: str,
        description: str,
        conv_id: str,
        now: str,
    ) -> int:
        async with self._conn.execute(
            "INSERT INTO manager_concerns"
            " (user_id, category, topic, status, severity, description,"
            " first_conv_id, latest_conv_id, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, category, topic, status, severity, description, conv_id, conv_id, now, now),
        ) as cur:
            concern_id = cur.lastrowid
        assert concern_id is not None
        return concern_id

    async def record_concern(
        self,
        *,
        user_id: str,
        category: str,
        description: str,
        conv_id: str,
        severity: str = "high",
        topic: str | None = None,
    ) -> int:
        """Insert (or refresh) one manager concern outside the analytics LLM path.

        Used for system-detected data-integrity issues (e.g. a test-out whose rubric
        assembly hit an impossible empty state). Deduplicated by
        ``(user_id, category, topic)`` so repeated detections refresh the existing
        concern instead of piling up."""
        now = _now_iso()
        existing = await self._find_matching_concern(
            user_id=user_id, category=category, topic=topic
        )
        if existing is None:
            concern_id = await self._insert_concern(
                user_id=user_id, category=category, topic=topic, status="active",
                severity=severity, description=description, conv_id=conv_id, now=now,
            )
        else:
            concern_id = existing.id
            await self._conn.execute(
                "UPDATE manager_concerns SET status = 'active', severity = ?,"
                " description = ?, latest_conv_id = ?, updated_at = ? WHERE id = ?",
                (severity, description, conv_id, now, concern_id),
            )
        await self._conn.commit()
        return concern_id

    async def list_concerns(
        self, status: str = "active", *, include_reviewed: bool = False
    ) -> list[ManagerConcern]:
        clauses: list[str] = []
        params: list[Any] = []
        if status != "all":
            clauses.append("status = ?")
            params.append(status)
        if not include_reviewed:
            clauses.append("reviewed_at IS NULL")
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        async with self._conn.execute(
            f"SELECT {_CONCERN_SELECT} FROM manager_concerns{where}"
            " ORDER BY updated_at DESC, id DESC",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_concern(row) for row in rows]

    async def mark_concern_reviewed(self, concern_id: int) -> bool:
        """Flag a concern as reviewed (cleared from the manager UI). Returns False if
        the concern does not exist."""
        now = _now_iso()
        async with self._conn.execute(
            "UPDATE manager_concerns SET reviewed_at = ? WHERE id = ?",
            (now, concern_id),
        ) as cur:
            updated = cur.rowcount
        await self._conn.commit()
        return updated > 0

    async def list_concerns_for_user(self, user_id: str, status: str = "all") -> list[ManagerConcern]:
        params: list[Any] = [user_id]
        where = "user_id = ?"
        if status != "all":
            where += " AND status = ?"
            params.append(status)
        async with self._conn.execute(
            f"SELECT {_CONCERN_SELECT} FROM manager_concerns WHERE {where}"
            " ORDER BY updated_at DESC, id DESC",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_concern(row) for row in rows]

    async def list_concern_events(self, concern_id: int) -> list[ManagerConcernEvent]:
        async with self._conn.execute(
            f"SELECT {_CONCERN_EVENT_SELECT} FROM manager_concern_events"
            " WHERE concern_id = ? ORDER BY created_at, id",
            (concern_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_event(row) for row in rows]

    async def list_concern_events_for_user(self, user_id: str) -> list[ManagerConcernEvent]:
        async with self._conn.execute(
            f"SELECT e.{_CONCERN_EVENT_SELECT}"
            " FROM manager_concern_events e"
            " JOIN manager_concerns c ON c.id = e.concern_id"
            " WHERE c.user_id = ? ORDER BY e.created_at, e.id",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_event(row) for row in rows]

    async def upsert_student_profile(
        self,
        *,
        user_id: str,
        profile_json: JsonValue,
        narrative_summary: str,
        generated_from_insight_count: int,
    ) -> None:
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO manager_student_profiles"
            " (user_id, profile_json, narrative_summary, generated_from_insight_count, updated_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id) DO UPDATE SET"
            " profile_json = excluded.profile_json,"
            " narrative_summary = excluded.narrative_summary,"
            " generated_from_insight_count = excluded.generated_from_insight_count,"
            " updated_at = excluded.updated_at",
            (
                user_id,
                _encode_json(profile_json),
                narrative_summary,
                generated_from_insight_count,
                now,
            ),
        )
        await self._conn.commit()

    async def get_student_profile(self, user_id: str) -> ManagerStudentProfile | None:
        async with self._conn.execute(
            "SELECT user_id, profile_json, narrative_summary, generated_from_insight_count, updated_at"
            " FROM manager_student_profiles WHERE user_id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return ManagerStudentProfile(
            user_id=row[0],
            profile_json=_decode_json(row[1]),
            narrative_summary=row[2],
            generated_from_insight_count=row[3],
            updated_at=row[4],
        )

    async def list_student_profiles(self) -> list[ManagerStudentProfile]:
        async with self._conn.execute(
            "SELECT user_id, profile_json, narrative_summary, generated_from_insight_count, updated_at"
            " FROM manager_student_profiles ORDER BY user_id"
        ) as cur:
            rows = await cur.fetchall()
        return [
            ManagerStudentProfile(
                user_id=row[0],
                profile_json=_decode_json(row[1]),
                narrative_summary=row[2],
                generated_from_insight_count=row[3],
                updated_at=row[4],
            )
            for row in rows
        ]
