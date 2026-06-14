"""Repository for human-authored evidence calibration labels."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CalibrationLabel:
    id: int
    conv_id: str
    objective_id: int | None
    objective_slug: str
    labeller: str
    human_status: str
    created_at: str
    updated_at: str


_COLS = (
    "id, conv_id, objective_id, objective_slug, labeller, human_status,"
    " created_at, updated_at"
)


def _row(row: tuple) -> CalibrationLabel:
    return CalibrationLabel(*row)


class CalibrationLabelRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def upsert(
        self,
        *,
        conv_id: str,
        objective_id: int | None,
        objective_slug: str,
        labeller: str,
        human_status: str,
    ) -> CalibrationLabel:
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO calibration_labels"
            " (conv_id, objective_id, objective_slug, labeller, human_status,"
            " created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(conv_id, objective_slug, labeller) DO UPDATE SET"
            " objective_id = excluded.objective_id,"
            " human_status = excluded.human_status,"
            " updated_at = excluded.updated_at",
            (conv_id, objective_id, objective_slug, labeller, human_status, now, now),
        )
        await self._conn.commit()
        result = await self.get(conv_id=conv_id, objective_slug=objective_slug, labeller=labeller)
        assert result is not None
        return result

    async def get(
        self, *, conv_id: str, objective_slug: str, labeller: str
    ) -> CalibrationLabel | None:
        async with self._conn.execute(
            f"SELECT {_COLS} FROM calibration_labels"
            " WHERE conv_id = ? AND objective_slug = ? AND labeller = ?",
            (conv_id, objective_slug, labeller),
        ) as cur:
            row = await cur.fetchone()
        return _row(row) if row is not None else None

    async def list_for_labeller(self, labeller: str) -> list[CalibrationLabel]:
        async with self._conn.execute(
            f"SELECT {_COLS} FROM calibration_labels WHERE labeller = ?"
            " ORDER BY conv_id, objective_slug",
            (labeller,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row(row) for row in rows]

    async def list_labellers(self) -> list[str]:
        async with self._conn.execute(
            "SELECT DISTINCT labeller FROM calibration_labels ORDER BY labeller"
        ) as cur:
            rows = await cur.fetchall()
        return [row[0] for row in rows]
