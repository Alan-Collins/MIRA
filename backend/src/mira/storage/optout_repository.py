"""Per-student objective opt-outs.

A student dismisses objectives they don't want to review. This mirrors the
manager-level ``course_objectives.practice_excluded`` flag but is scoped to one
student and is fully reversible. Effect is gated by the
``student_objective_optout_enabled`` system-config flag (read by callers).
"""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# System-config key gating whether students may opt out of objectives. Default
# OFF: managers must enable it. While disabled, stored opt-outs have no effect
# and the opt-out UI is hidden from students.
OPTOUT_ENABLED_CONFIG_KEY = "student_objective_optout_enabled"


async def student_optout_enabled(config_repo) -> bool:
    """True iff a manager has enabled student objective opt-out. Defaults False."""
    if config_repo is None:
        return False
    value = await config_repo.get(OPTOUT_ENABLED_CONFIG_KEY)
    return str(value).strip().lower() in ("true", "1", "yes", "on")


class StudentObjectiveOptoutRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def list_optouts(self, user_id: str | int) -> set[int]:
        """The objective ids this student has opted out of."""
        async with self._conn.execute(
            "SELECT objective_id FROM student_objective_optouts WHERE user_id = ?",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return {row[0] for row in rows}

    async def set_optout(self, user_id: str | int, objective_id: int) -> None:
        await self._conn.execute(
            "INSERT OR IGNORE INTO student_objective_optouts"
            " (user_id, objective_id, created_at) VALUES (?, ?, ?)",
            (user_id, objective_id, _now_iso()),
        )
        await self._conn.commit()

    async def clear_optout(self, user_id: str | int, objective_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM student_objective_optouts WHERE user_id = ? AND objective_id = ?",
            (user_id, objective_id),
        )
        await self._conn.commit()

    async def set_optouts(
        self, user_id: str | int, objective_ids: list[int], *, opted_out: bool
    ) -> None:
        """Bulk set/clear opt-outs (used for per-module toggles)."""
        if not objective_ids:
            return
        now = _now_iso()
        if opted_out:
            await self._conn.executemany(
                "INSERT OR IGNORE INTO student_objective_optouts"
                " (user_id, objective_id, created_at) VALUES (?, ?, ?)",
                [(user_id, oid, now) for oid in objective_ids],
            )
        else:
            placeholders = ",".join("?" for _ in objective_ids)
            await self._conn.execute(
                f"DELETE FROM student_objective_optouts WHERE user_id = ?"
                f" AND objective_id IN ({placeholders})",
                (user_id, *objective_ids),
            )
        await self._conn.commit()
