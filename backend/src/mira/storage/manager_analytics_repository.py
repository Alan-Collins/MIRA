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
    concerns: JsonValue
    engagement_signals: JsonValue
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
        concerns=_decode_json(row[8]),
        engagement_signals=_decode_json(row[9]),
        created_at=row[10],
        updated_at=row[11],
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
    " exercise_outcome, effectiveness, difficulty_topics, concerns, engagement_signals,"
    " created_at, updated_at"
)

_FLAG_SELECT = (
    "id, user_id, conv_id, exercise_id, category, severity, description,"
    " evidence_excerpt, created_at"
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
    ) -> None:
        created_at = _now_iso()
        updated_at = created_at
        await self._conn.execute(
            "INSERT INTO manager_session_insights ("
            " conv_id, user_id, session_kind, exercise_id, summary_text,"
            " exercise_outcome, effectiveness, difficulty_topics, concerns, engagement_signals,"
            " created_at, updated_at"
            " ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(conv_id) DO UPDATE SET"
            " user_id = excluded.user_id,"
            " session_kind = excluded.session_kind,"
            " exercise_id = excluded.exercise_id,"
            " summary_text = excluded.summary_text,"
            " exercise_outcome = excluded.exercise_outcome,"
            " effectiveness = excluded.effectiveness,"
            " difficulty_topics = excluded.difficulty_topics,"
            " concerns = excluded.concerns,"
            " engagement_signals = excluded.engagement_signals,"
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
                _encode_json(concerns),
                _encode_json(engagement_signals),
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
