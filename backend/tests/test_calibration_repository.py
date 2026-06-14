"""Tests for CalibrationLabelRepository (real SQLite)."""

from __future__ import annotations

from pathlib import Path

import aiosqlite

from mira.storage.calibration_repository import CalibrationLabelRepository


async def _conn(tmp_path: Path) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(tmp_path / "calib.sqlite")
    schema = (
        Path(__file__).resolve().parents[1]
        / "src" / "mira" / "storage" / "schema.sql"
    ).read_text()
    await conn.executescript(schema)
    await conn.commit()
    return conn


async def test_upsert_inserts_then_returns_row(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    repo = CalibrationLabelRepository(conn)
    label = await repo.upsert(
        conv_id="pair-1",
        objective_id=7,
        objective_slug="loops",
        labeller="alan",
        human_status="mastered",
    )
    assert label.id > 0
    assert label.human_status == "mastered"
    assert label.objective_id == 7
    await conn.close()


async def test_upsert_updates_existing_label(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    repo = CalibrationLabelRepository(conn)
    await repo.upsert(
        conv_id="pair-1",
        objective_id=7,
        objective_slug="loops",
        labeller="alan",
        human_status="mastered",
    )
    await repo.upsert(
        conv_id="pair-1",
        objective_id=7,
        objective_slug="loops",
        labeller="alan",
        human_status="partial",
    )
    rows = await repo.list_for_labeller("alan")
    assert len(rows) == 1
    assert rows[0].human_status == "partial"
    await conn.close()


async def test_different_labellers_are_distinct(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    repo = CalibrationLabelRepository(conn)
    await repo.upsert(
        conv_id="pair-1",
        objective_id=7,
        objective_slug="loops",
        labeller="alan",
        human_status="mastered",
    )
    await repo.upsert(
        conv_id="pair-1",
        objective_id=7,
        objective_slug="loops",
        labeller="jordan",
        human_status="struggling",
    )
    assert len(await repo.list_for_labeller("alan")) == 1
    assert len(await repo.list_for_labeller("jordan")) == 1
    await conn.close()


async def test_list_for_labeller_empty(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    repo = CalibrationLabelRepository(conn)
    assert await repo.list_for_labeller("nobody") == []
    await conn.close()


async def test_null_objective_id_allowed(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    repo = CalibrationLabelRepository(conn)
    label = await repo.upsert(
        conv_id="pair-1",
        objective_id=None,
        objective_slug="freeform-obs",
        labeller="alan",
        human_status="no_evidence",
    )
    assert label.objective_id is None
    await conn.close()
