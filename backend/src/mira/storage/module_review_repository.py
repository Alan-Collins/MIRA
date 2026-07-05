"""Repository for AI module reviews, their findings, and per-module suppressions.

See ``.scratch/module_review/design.md`` §3–§5. Frozen dataclasses mirror the columns;
JSON columns are parsed to Python values on the dataclass (as in ``course_repository``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


def _dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"))


@dataclass(frozen=True)
class ModuleReview:
    id: int
    review_uid: str
    course_run_id: int
    module_id: int
    status: str
    check_status: dict
    model: str | None
    error: str | None
    triggered_by_user_id: int | None
    started_at: str
    finished_at: str | None
    created_at: str


@dataclass(frozen=True)
class ModuleReviewFinding:
    id: int
    finding_uid: str
    review_id: int
    check_code: str
    source: str
    severity: str
    title: str
    explanation: str
    entity_refs: list
    proposed_resolution: str | None
    fix_kind: str | None
    fix_payload: dict | None
    fingerprint: str
    state: str
    applied_result: dict | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ModuleReviewSuppression:
    id: int
    module_id: int
    fingerprint: str
    check_code: str
    title: str
    source_finding_uid: str | None
    created_by_user_id: int | None
    created_at: str


_REVIEW_COLS = (
    "id, review_uid, course_run_id, module_id, status, check_status_json, model,"
    " error, triggered_by_user_id, started_at, finished_at, created_at"
)
_FINDING_COLS = (
    "id, finding_uid, review_id, check_code, source, severity, title, explanation,"
    " entity_refs_json, proposed_resolution, fix_kind, fix_payload_json, fingerprint,"
    " state, applied_result_json, created_at, updated_at"
)
_SUPPRESSION_COLS = (
    "id, module_id, fingerprint, check_code, title, source_finding_uid,"
    " created_by_user_id, created_at"
)


def _review(row: tuple) -> ModuleReview:
    return ModuleReview(
        id=row[0],
        review_uid=row[1],
        course_run_id=row[2],
        module_id=row[3],
        status=row[4],
        check_status=_loads(row[5], {}),
        model=row[6],
        error=row[7],
        triggered_by_user_id=row[8],
        started_at=row[9],
        finished_at=row[10],
        created_at=row[11],
    )


def _finding(row: tuple) -> ModuleReviewFinding:
    return ModuleReviewFinding(
        id=row[0],
        finding_uid=row[1],
        review_id=row[2],
        check_code=row[3],
        source=row[4],
        severity=row[5],
        title=row[6],
        explanation=row[7],
        entity_refs=_loads(row[8], []),
        proposed_resolution=row[9],
        fix_kind=row[10],
        fix_payload=_loads(row[11], None),
        fingerprint=row[12],
        state=row[13],
        applied_result=_loads(row[14], None),
        created_at=row[15],
        updated_at=row[16],
    )


def _suppression(row: tuple) -> ModuleReviewSuppression:
    return ModuleReviewSuppression(*row)


class ModuleReviewRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    # -- Reviews -----------------------------------------------------------

    async def create_review(
        self,
        *,
        course_run_id: int,
        module_id: int,
        model: str | None = None,
        triggered_by_user_id: int | None = None,
        status: str = "running",
    ) -> ModuleReview:
        now = _now_iso()
        review_uid = f"rev_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO module_reviews"
            " (review_uid, course_run_id, module_id, status, model,"
            "  triggered_by_user_id, started_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (review_uid, course_run_id, module_id, status, model,
             triggered_by_user_id, now, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_review(row_id)
        assert result is not None
        return result

    async def get_review(self, review_id: int) -> ModuleReview | None:
        return await self._fetch_one(
            f"SELECT {_REVIEW_COLS} FROM module_reviews WHERE id = ?",
            (review_id,),
            _review,
        )

    async def get_review_by_uid(self, review_uid: str) -> ModuleReview | None:
        return await self._fetch_one(
            f"SELECT {_REVIEW_COLS} FROM module_reviews WHERE review_uid = ?",
            (review_uid,),
            _review,
        )

    async def list_reviews_for_module(self, module_id: int) -> list[ModuleReview]:
        return await self._fetch_all(
            f"SELECT {_REVIEW_COLS} FROM module_reviews"
            " WHERE module_id = ? ORDER BY started_at DESC, id DESC",
            (module_id,),
            _review,
        )

    async def delete_review(self, review_id: int) -> None:
        # Findings cascade via ON DELETE CASCADE, but we delete explicitly to match the
        # repository's explicit-children convention and stay independent of the pragma.
        await self._conn.execute(
            "DELETE FROM module_review_findings WHERE review_id = ?", (review_id,)
        )
        await self._conn.execute(
            "DELETE FROM module_reviews WHERE id = ?", (review_id,)
        )
        await self._conn.commit()

    async def update_review_status(
        self,
        review_id: int,
        status: str,
        *,
        error: str | None = None,
        finished_at: str | None = None,
    ) -> ModuleReview:
        fields = {"status": status, "error": error}
        if finished_at is not None:
            fields["finished_at"] = finished_at
        set_clause = ", ".join(f"{key} = ?" for key in fields)
        values = list(fields.values()) + [review_id]
        await self._conn.execute(
            f"UPDATE module_reviews SET {set_clause} WHERE id = ?", values
        )
        await self._conn.commit()
        result = await self.get_review(review_id)
        assert result is not None
        return result

    async def record_check(
        self,
        review_id: int,
        check_code: str,
        status: str,
        error: str | None = None,
    ) -> None:
        """Read-modify-write one entry in check_status_json.

        Single-writer per review (the review's own background task), so no locking is
        needed."""
        review = await self.get_review(review_id)
        assert review is not None
        check_status = dict(review.check_status)
        entry: dict = {"status": status}
        if error is not None:
            entry["error"] = error
        check_status[check_code] = entry
        await self._conn.execute(
            "UPDATE module_reviews SET check_status_json = ? WHERE id = ?",
            (_dumps(check_status), review_id),
        )
        await self._conn.commit()

    async def fail_orphaned_running(self) -> int:
        """Flip every still-``running`` review to ``failed`` (server-restart recovery).

        Returns the number of rows updated."""
        async with self._conn.execute(
            "UPDATE module_reviews SET status = 'failed',"
            " error = 'interrupted by server restart' WHERE status = 'running'"
        ) as cur:
            count = cur.rowcount
        await self._conn.commit()
        return count

    # -- Findings ----------------------------------------------------------

    async def create_finding(
        self,
        *,
        review_id: int,
        check_code: str,
        source: str,
        severity: str,
        title: str,
        explanation: str,
        fingerprint: str,
        entity_refs: list | None = None,
        proposed_resolution: str | None = None,
        fix_kind: str | None = None,
        fix_payload: dict | None = None,
        state: str = "open",
        applied_result: dict | None = None,
    ) -> ModuleReviewFinding:
        now = _now_iso()
        finding_uid = f"find_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO module_review_findings"
            " (finding_uid, review_id, check_code, source, severity, title, explanation,"
            "  entity_refs_json, proposed_resolution, fix_kind, fix_payload_json,"
            "  fingerprint, state, applied_result_json, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                finding_uid,
                review_id,
                check_code,
                source,
                severity,
                title,
                explanation,
                _dumps(entity_refs or []),
                proposed_resolution,
                fix_kind,
                _dumps(fix_payload) if fix_payload is not None else None,
                fingerprint,
                state,
                _dumps(applied_result) if applied_result is not None else None,
                now,
                now,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_finding(row_id)
        assert result is not None
        return result

    async def get_finding(self, finding_id: int) -> ModuleReviewFinding | None:
        return await self._fetch_one(
            f"SELECT {_FINDING_COLS} FROM module_review_findings WHERE id = ?",
            (finding_id,),
            _finding,
        )

    async def list_findings_for_review(self, review_id: int) -> list[ModuleReviewFinding]:
        return await self._fetch_all(
            f"SELECT {_FINDING_COLS} FROM module_review_findings"
            " WHERE review_id = ? ORDER BY id",
            (review_id,),
            _finding,
        )

    async def update_finding_state(
        self,
        finding_id: int,
        state: str,
        applied_result: dict | None = None,
    ) -> ModuleReviewFinding:
        fields: dict = {"state": state, "updated_at": _now_iso()}
        if applied_result is not None:
            fields["applied_result_json"] = _dumps(applied_result)
        set_clause = ", ".join(f"{key} = ?" for key in fields)
        values = list(fields.values()) + [finding_id]
        await self._conn.execute(
            f"UPDATE module_review_findings SET {set_clause} WHERE id = ?", values
        )
        await self._conn.commit()
        result = await self.get_finding(finding_id)
        assert result is not None
        return result

    async def count_findings_for_review(self, review_id: int) -> dict[str, dict[str, int]]:
        """Counts grouped by severity and by state, for the history summary."""
        severity: dict[str, int] = {}
        state: dict[str, int] = {}
        async with self._conn.execute(
            "SELECT severity, state FROM module_review_findings WHERE review_id = ?",
            (review_id,),
        ) as cur:
            rows = await cur.fetchall()
        for sev, st in rows:
            severity[sev] = severity.get(sev, 0) + 1
            state[st] = state.get(st, 0) + 1
        return {"severity": severity, "state": state}

    # -- Suppressions ------------------------------------------------------

    async def create_suppression(
        self,
        *,
        module_id: int,
        fingerprint: str,
        check_code: str,
        title: str,
        source_finding_uid: str | None = None,
        created_by_user_id: int | None = None,
    ) -> ModuleReviewSuppression:
        """Upsert a won't-fix suppression. ``INSERT OR IGNORE`` on (module_id,
        fingerprint): a second insert for the same pair is a no-op that returns the
        existing row."""
        now = _now_iso()
        await self._conn.execute(
            "INSERT OR IGNORE INTO module_review_suppressions"
            " (module_id, fingerprint, check_code, title, source_finding_uid,"
            "  created_by_user_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (module_id, fingerprint, check_code, title, source_finding_uid,
             created_by_user_id, now),
        )
        await self._conn.commit()
        result = await self._fetch_one(
            f"SELECT {_SUPPRESSION_COLS} FROM module_review_suppressions"
            " WHERE module_id = ? AND fingerprint = ?",
            (module_id, fingerprint),
            _suppression,
        )
        assert result is not None
        return result

    async def list_suppressions_for_module(
        self, module_id: int
    ) -> list[ModuleReviewSuppression]:
        return await self._fetch_all(
            f"SELECT {_SUPPRESSION_COLS} FROM module_review_suppressions"
            " WHERE module_id = ? ORDER BY created_at, id",
            (module_id,),
            _suppression,
        )

    async def list_suppression_fingerprints(self, module_id: int) -> set[str]:
        async with self._conn.execute(
            "SELECT fingerprint FROM module_review_suppressions WHERE module_id = ?",
            (module_id,),
        ) as cur:
            rows = await cur.fetchall()
        return {row[0] for row in rows}

    async def delete_suppression(self, suppression_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM module_review_suppressions WHERE id = ?", (suppression_id,)
        )
        await self._conn.commit()

    async def delete_suppression_by_fingerprint(
        self, module_id: int, fingerprint: str
    ) -> None:
        await self._conn.execute(
            "DELETE FROM module_review_suppressions"
            " WHERE module_id = ? AND fingerprint = ?",
            (module_id, fingerprint),
        )
        await self._conn.commit()

    # -- Internal helpers --------------------------------------------------

    async def _fetch_one(self, sql: str, params: tuple, mapper):
        async with self._conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return mapper(row) if row is not None else None

    async def _fetch_all(self, sql: str, params: tuple, mapper):
        async with self._conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [mapper(row) for row in rows]
