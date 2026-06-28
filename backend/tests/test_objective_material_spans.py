from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


async def _scaffold(repo: CourseRepository):
    run = await repo.create_run(run_uid="r", template_id=None, slug="cs1", title="CS1")
    obj = await repo.create_objective(
        objective_uid="o", course_run_id=run.id, module_id=None, slug="obj-1", label="Obj"
    )
    mat = await repo.create_material(
        material_uid="m",
        course_run_id=run.id,
        module_id=None,
        slug="notes",
        title="Notes",
        content_type="markdown",
        body="x" * 200,
    )
    summary = await repo.create_summary(
        objective_id=obj.id,
        criterion_id=None,
        summary_body="Overall",
        source_material_id=mat.id,
        support_status="supported",
    )
    return run, obj, mat, summary


async def test_create_span_persists_fields(repo: CourseRepository) -> None:
    _run, _obj, mat, summary = await _scaffold(repo)
    span = await repo.create_span(
        summary_id=summary.id,
        source_material_id=mat.id,
        start_quote="the start",
        end_quote="the end",
        span_start=10,
        span_end=42,
        method="normalized",
        score=0.95,
    )
    assert span.span_uid
    assert span.summary_id == summary.id
    assert span.source_material_id == mat.id
    assert span.start_quote == "the start"
    assert span.end_quote == "the end"
    assert span.span_start == 10
    assert span.span_end == 42
    assert span.method == "normalized"
    assert span.score == pytest.approx(0.95)
    assert span.position == 0


async def test_list_spans_for_summary_orders_by_position(repo: CourseRepository) -> None:
    _run, _obj, mat, summary = await _scaffold(repo)
    await repo.create_span(
        summary_id=summary.id, source_material_id=mat.id,
        start_quote="b", end_quote="b", span_start=50, span_end=60,
        method="exact", score=1.0, position=1,
    )
    await repo.create_span(
        summary_id=summary.id, source_material_id=mat.id,
        start_quote="a", end_quote="a", span_start=10, span_end=20,
        method="exact", score=1.0, position=0,
    )
    spans = await repo.list_spans_for_summary(summary.id)
    assert [s.position for s in spans] == [0, 1]
    assert [s.span_start for s in spans] == [10, 50]


async def test_list_spans_for_objective_spans_all_summaries(repo: CourseRepository) -> None:
    run, obj, mat, summary = await _scaffold(repo)
    crit = await repo.create_criterion(obj.id, position=0, label="Crit")
    crit_summary = await repo.create_summary(
        objective_id=obj.id,
        criterion_id=crit.id,
        summary_body="Criterion",
        source_material_id=mat.id,
        support_status="supported",
    )
    await repo.create_span(
        summary_id=summary.id, source_material_id=mat.id,
        start_quote="a", end_quote="a", span_start=0, span_end=10,
        method="exact", score=1.0,
    )
    await repo.create_span(
        summary_id=crit_summary.id, source_material_id=mat.id,
        start_quote="b", end_quote="b", span_start=20, span_end=30,
        method="exact", score=1.0,
    )
    spans = await repo.list_spans_for_objective(obj.id)
    assert len(spans) == 2
    assert {s.summary_id for s in spans} == {summary.id, crit_summary.id}


async def test_deleting_summary_cascades_to_spans(repo: CourseRepository) -> None:
    _run, _obj, mat, summary = await _scaffold(repo)
    span = await repo.create_span(
        summary_id=summary.id, source_material_id=mat.id,
        start_quote="a", end_quote="a", span_start=0, span_end=10,
        method="exact", score=1.0,
    )
    await repo.delete_summary(summary.id)
    assert await repo.list_spans_for_summary(summary.id) == []
    assert await repo.get_span(span.id) is None
