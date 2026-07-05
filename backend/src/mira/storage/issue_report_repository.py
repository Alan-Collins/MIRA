"""aiosqlite-backed repository for student issue reports."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class IssueReport:
    id: int
    user_id: str
    username: str | None
    exercise_id: int | None
    exercise_title: str | None
    conv_id: str | None
    topic_uid: str | None
    title: str
    description: str | None
    read_at: str | None
    created_at: str


_SELECT = (
    "ir.id, ir.user_id, u.username, ir.exercise_id, e.title,"
    " ir.conv_id, ir.topic_uid, ir.title, ir.description, ir.read_at, ir.created_at"
)


def _row_to_report(row: tuple) -> IssueReport:
    return IssueReport(
        id=row[0],
        user_id=row[1],
        username=row[2] or row[1],
        exercise_id=row[3],
        exercise_title=row[4],
        conv_id=row[5],
        topic_uid=row[6],
        title=row[7],
        description=row[8],
        read_at=row[9],
        created_at=row[10],
    )


class IssueReportRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        user_id: str,
        exercise_id: int | None,
        conv_id: str | None,
        topic_uid: str | None,
        title: str,
        description: str | None,
    ) -> IssueReport:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO issue_reports"
            " (user_id, exercise_id, conv_id, topic_uid, title, description, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, exercise_id, conv_id, topic_uid, title, description, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get(row_id)
        assert result is not None
        return result

    async def get(self, report_id: int) -> IssueReport | None:
        async with self._conn.execute(
            f"SELECT {_SELECT}"
            " FROM issue_reports ir"
            " LEFT JOIN users u ON u.id = ir.user_id"
            " LEFT JOIN exercises e ON e.id = ir.exercise_id"
            " WHERE ir.id = ?",
            (report_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_report(row) if row is not None else None

    async def list_reports(self) -> list[IssueReport]:
        async with self._conn.execute(
            f"SELECT {_SELECT}"
            " FROM issue_reports ir"
            " LEFT JOIN users u ON u.id = ir.user_id"
            " LEFT JOIN exercises e ON e.id = ir.exercise_id"
            " ORDER BY ir.created_at DESC, ir.id DESC"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_report(row) for row in rows]

    async def count_unread(self) -> int:
        async with self._conn.execute(
            "SELECT COUNT(*) FROM issue_reports WHERE read_at IS NULL"
        ) as cur:
            row = await cur.fetchone()
        return int(row[0] or 0)

    async def set_read(self, report_id: int, *, read: bool) -> IssueReport | None:
        await self._conn.execute(
            "UPDATE issue_reports SET read_at = ? WHERE id = ?",
            (_now_iso() if read else None, report_id),
        )
        await self._conn.commit()
        return await self.get(report_id)
