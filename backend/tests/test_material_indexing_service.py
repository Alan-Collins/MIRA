from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from mira.course.material_indexing_service import (
    MATERIAL_INDEXING_OUTPUT_CONFIG,
    IndexedObjective,
    MaterialIndexingAlreadyRunning,
    MaterialIndexingService,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.course_repository import CourseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository


PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def audit_repo(sqlite_repo: SqliteRepository) -> PipelineAuditRepository:
    return PipelineAuditRepository(sqlite_repo._conn)


class FakeLLM:
    """Returns a sequence of responses, one per `complete` call."""

    def __init__(self, responses: list[str | BaseException]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    async def complete(self, *, system, messages, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        if not self.responses:
            raise RuntimeError("FakeLLM exhausted")
        item = self.responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class BlockingLLM:
    """Blocks on the first call until `release` is set, then returns each response in order."""

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def complete(self, *, system, messages, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        if not self.started.is_set():
            self.started.set()
            await self.release.wait()
        return self.responses.pop(0)


async def _seed_module_with_objectives(
    repo: CourseRepository,
    *,
    objective_count: int = 3,
    criteria_per_objective: int = 2,
):
    run = await repo.create_run(
        run_uid="run-cs1",
        template_id=None,
        slug="cs1-spring",
        title="CS1 Spring",
    )
    module = await repo.create_module(
        module_uid="mod-week-03",
        course_run_id=run.id,
        slug="week-03",
        title="Week 3",
        position=3,
    )
    material = await repo.create_material(
        material_uid="mat-tuples",
        course_run_id=run.id,
        module_id=module.id,
        slug="week-03-notes",
        title="Week 3 notes",
        content_type="markdown",
        body=(
            "# Tuples\n"
            "Tuples cannot be mutated.\n\n"
            "## Indexing\n"
            "Tuple indexing is zero-based.\n"
        ),
    )
    objectives = []
    for i in range(objective_count):
        slug = f"obj-{i}"
        objective = await repo.create_objective(
            objective_uid=f"obj-uid-{i}",
            course_run_id=run.id,
            module_id=module.id,
            slug=slug,
            label=f"Objective {i}",
            description=f"Objective {i} description",
            source="manual",
            status="approved",
        )
        for j in range(criteria_per_objective):
            await repo.create_criterion(
                objective.id,
                position=j,
                label=f"Criterion {i}-{j}",
            )
        objectives.append(objective)
    return run, module, material, objectives


def _summary_payload(
    *,
    objective_slug: str,
    criteria_count: int = 2,
    source_slug: str = "week-03-notes",
    overall_support: str = "supported",
    criterion_supports: list[str] | None = None,
    overall_spans: list[dict] | None = None,
    criterion_spans: list[dict] | None = None,
) -> dict:
    supports = criterion_supports or [overall_support] * criteria_count
    summaries = [
        {
            "criterion_position": None,
            "summary_body": f"Overall summary for {objective_slug}.",
            "source_material_slug": source_slug,
            "source_anchor": "tuples",
            "support_status": overall_support,
            "spans": overall_spans or [],
        }
    ]
    for i in range(criteria_count):
        summaries.append(
            {
                "criterion_position": i,
                "summary_body": f"Criterion {i} summary for {objective_slug}.",
                "source_material_slug": source_slug,
                "source_anchor": "indexing",
                "support_status": supports[i],
                "spans": criterion_spans if i == 0 and criterion_spans else [],
            }
        )
    return {"objective_slug": objective_slug, "summaries": summaries}


def _service(
    *,
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
    llm: FakeLLM,
) -> MaterialIndexingService:
    return MaterialIndexingService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )


async def test_index_module_uses_config_repo_model_override(
    sqlite_repo: SqliteRepository,
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """When material_indexing_model is set in config_repo, the LLM call uses it."""
    from mira.storage.config_repository import ConfigRepository

    config_repo = ConfigRepository(sqlite_repo._conn)
    await config_repo.set("material_indexing_model", "claude-opus-4-7")
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1
    )
    response = json.dumps(_summary_payload(objective_slug=objectives[0].slug))
    llm = FakeLLM([response])
    service = MaterialIndexingService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="constructor-fallback",
        config_repo=config_repo,
    )

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    assert llm.calls[0]["kwargs"]["model"] == "claude-opus-4-7"


async def test_index_module_falls_back_to_constructor_model_without_config(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """When no config_repo is supplied, the LLM call uses the constructor model."""
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1
    )
    response = json.dumps(_summary_payload(objective_slug=objectives[0].slug))
    llm = FakeLLM([response])
    service = MaterialIndexingService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="constructor-fallback",
    )

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    assert llm.calls[0]["kwargs"]["model"] == "constructor-fallback"


async def test_duplicate_module_indexing_is_rejected_while_running(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=1
    )
    responses = [json.dumps(_summary_payload(objective_slug=o.slug, criteria_count=1)) for o in objectives]
    llm = BlockingLLM(responses)
    service = MaterialIndexingService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    first = asyncio.create_task(
        service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)
    )
    await asyncio.wait_for(llm.started.wait(), timeout=1)

    with pytest.raises(MaterialIndexingAlreadyRunning):
        await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    llm.release.set()
    created = await first
    assert len(created) >= 1

    # After completion the lock is released and another call is allowed.
    llm.responses = responses
    llm.started = asyncio.Event()
    llm.release = asyncio.Event()
    llm.release.set()
    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)


async def test_index_module_runs_per_objective(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=3
    )
    responses = [json.dumps(_summary_payload(objective_slug=o.slug)) for o in objectives]
    llm = FakeLLM(responses)
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    created = await service.index_module(
        course_run_slug="cs1-spring", module_slug=module.slug
    )

    assert len(llm.calls) == 3
    assert len(created) == 3 * (1 + 2)
    for call in llm.calls:
        assert call["kwargs"].get("cache", False) is False
        assert call["kwargs"]["output_config"] is MATERIAL_INDEXING_OUTPUT_CONFIG


async def test_index_module_persists_summaries_per_criterion(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=2
    )
    objective = objectives[0]
    response = json.dumps(_summary_payload(objective_slug=objective.slug, criteria_count=2))
    llm = FakeLLM([response])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    created = await service.index_module(
        course_run_slug="cs1-spring", module_slug=module.slug
    )

    persisted = await course_repo.list_summaries_for_objective(objective.id)
    assert len(persisted) == 3
    overall = [s for s in persisted if s.criterion_id is None]
    crit_specific = [s for s in persisted if s.criterion_id is not None]
    assert len(overall) == 1
    assert len(crit_specific) == 2
    assert all(s.source_material_id is not None for s in persisted)
    assert all(s.audit_log_id is not None for s in persisted)
    assert {s.summary_uid for s in created} == {s.summary_uid for s in persisted}


async def test_index_module_resolves_and_persists_spans(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """Boundary quotes on a summary are resolved to indices and stored as spans."""
    _run, module, material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=1
    )
    objective = objectives[0]
    # The body is "# Tuples\nTuples cannot be mutated.\n\n## Indexing\nTuple indexing is zero-based.\n"
    payload = _summary_payload(
        objective_slug=objective.slug,
        criteria_count=1,
        overall_spans=[
            {"start_quote": "Tuples cannot be mutated", "end_quote": "cannot be mutated"}
        ],
        criterion_spans=[
            # LLM emits collapsed whitespace / casing; resolver must still anchor it.
            {"start_quote": "tuple indexing is", "end_quote": "zero-based"}
        ],
    )
    llm = FakeLLM([json.dumps(payload)])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    summaries = await course_repo.list_summaries_for_objective(objective.id)
    overall = next(s for s in summaries if s.criterion_id is None)
    crit = next(s for s in summaries if s.criterion_id is not None)

    overall_spans = await course_repo.list_spans_for_summary(overall.id)
    assert len(overall_spans) == 1
    span = overall_spans[0]
    assert span.source_material_id == material.id
    assert material.body[span.span_start : span.span_end] == "Tuples cannot be mutated"

    crit_spans = await course_repo.list_spans_for_summary(crit.id)
    assert len(crit_spans) == 1
    assert (
        material.body[crit_spans[0].span_start : crit_spans[0].span_end]
        == "Tuple indexing is zero-based"
    )

    all_for_obj = await course_repo.list_spans_for_objective(objective.id)
    assert len(all_for_obj) == 2


async def test_index_module_drops_unresolvable_spans(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """A span whose quotes don't appear in the body is silently skipped, not fatal."""
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=1
    )
    objective = objectives[0]
    payload = _summary_payload(
        objective_slug=objective.slug,
        criteria_count=1,
        overall_spans=[
            {"start_quote": "this text is absent", "end_quote": "also absent entirely"}
        ],
    )
    llm = FakeLLM([json.dumps(payload)])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    created = await service.index_module(
        course_run_slug="cs1-spring", module_slug=module.slug
    )

    assert len(created) == 2  # summaries still persisted
    overall = next(s for s in created if s.criterion_id is None)
    assert await course_repo.list_spans_for_summary(overall.id) == []


async def test_support_status_unsupported_marks_status_flagged(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=2
    )
    objective = objectives[0]
    payload = _summary_payload(
        objective_slug=objective.slug,
        criteria_count=2,
        overall_support="supported",
        criterion_supports=["unsupported", "weak"],
    )
    llm = FakeLLM([json.dumps(payload)])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    rows = await course_repo.list_summaries_for_objective(objective.id)
    by_support = {s.support_status: s for s in rows}
    assert by_support["unsupported"].status == "flagged"
    assert by_support["weak"].status == "draft"
    assert by_support["supported"].status == "draft"


async def test_support_status_supported_marks_status_draft(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=2
    )
    objective = objectives[0]
    payload = _summary_payload(
        objective_slug=objective.slug,
        criteria_count=2,
        overall_support="supported",
        criterion_supports=["supported", "supported"],
    )
    llm = FakeLLM([json.dumps(payload)])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    rows = await course_repo.list_summaries_for_objective(objective.id)
    assert {r.status for r in rows} == {"draft"}


async def test_audit_log_written_per_objective_call(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=2
    )
    responses = [json.dumps(_summary_payload(objective_slug=o.slug)) for o in objectives]
    llm = FakeLLM(responses)
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    logs = await audit_repo.list_logs(pipeline_name="course_material_indexing")
    assert len(logs) == 2
    for log in logs:
        assert log.status == "succeeded"
        assert log.label == "course_material_indexing"
        assert log.rendered_prompt
        assert log.input_json["module"]["slug"] == module.slug
        assert log.parsed_output_json["objective_slug"].startswith("obj-")


async def test_invalid_source_material_slug_records_validation_error(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=2
    )
    objective = objectives[0]
    payload = {
        "objective_slug": objective.slug,
        "summaries": [
            {
                "criterion_position": None,
                "summary_body": "Overall ok.",
                "source_material_slug": "week-03-notes",
                "source_anchor": "tuples",
                "support_status": "supported",
            },
            {
                "criterion_position": 0,
                "summary_body": "Bad slug.",
                "source_material_slug": "does-not-exist",
                "source_anchor": None,
                "support_status": "supported",
            },
            {
                "criterion_position": 1,
                "summary_body": "Ok.",
                "source_material_slug": "week-03-notes",
                "source_anchor": "indexing",
                "support_status": "supported",
            },
        ],
    }
    llm = FakeLLM([json.dumps(payload)])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    rows = await course_repo.list_summaries_for_objective(objective.id)
    # Two rows persisted (overall + criterion 1). The bad slug summary is dropped.
    assert len(rows) == 2
    assert all(r.source_material_id is not None for r in rows)
    logs = await audit_repo.list_logs(pipeline_name="course_material_indexing")
    assert "validation" in (logs[0].validation_error or "").lower() or \
           "does-not-exist" in (logs[0].validation_error or "")


async def test_invalid_support_status_raises_validation_error(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=1, criteria_per_objective=2
    )
    objective = objectives[0]
    payload = {
        "objective_slug": objective.slug,
        "summaries": [
            {
                "criterion_position": None,
                "summary_body": "Overall.",
                "source_material_slug": "week-03-notes",
                "source_anchor": None,
                "support_status": "bogus-value",
            }
        ],
    }
    llm = FakeLLM([json.dumps(payload)])
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    with pytest.raises(ValueError):
        await service.index_module(
            course_run_slug="cs1-spring", module_slug=module.slug
        )

    logs = await audit_repo.list_logs(pipeline_name="course_material_indexing")
    assert logs[0].status == "failed"
    assert logs[0].validation_error is not None


async def test_index_module_includes_materials_block_in_system_prompt(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """The materials body should appear in the system blocks for cache reuse."""
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=2
    )
    responses = [json.dumps(_summary_payload(objective_slug=o.slug)) for o in objectives]
    llm = FakeLLM(responses)
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    # system passed as list of blocks; the materials block should be present and identical.
    for call in llm.calls:
        system = call["system"]
        assert isinstance(system, list)
        # Find a block containing the materials body.
        joined = "\n".join(block["text"] for block in system if isinstance(block, dict))
        assert "Tuple indexing is zero-based." in joined
        # The block holding materials should have cache_control set.
        cached_blocks = [b for b in system if isinstance(b, dict) and b.get("cache_control")]
        assert cached_blocks, "expected at least one cache_control block (materials)"


async def test_user_turn_contains_per_objective_payload(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """The user turn must carry the specific objective + criteria so the model isn't blind."""
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=2, criteria_per_objective=2
    )
    responses = [json.dumps(_summary_payload(objective_slug=o.slug)) for o in objectives]
    llm = FakeLLM(responses)
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)

    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    assert len(llm.calls) == 2
    for call, expected in zip(llm.calls, objectives):
        messages = call["messages"]
        assert messages and messages[-1]["role"] == "user"
        body = messages[-1]["content"]
        assert isinstance(body, str)
        # The user turn must include the specific objective slug and at least one criterion label.
        assert expected.slug in body, f"objective slug {expected.slug} missing from user turn"
        criteria = await course_repo.list_criteria_for_objective(expected.id)
        assert criteria[0].label in body, "criterion label missing from user turn"


async def test_indexed_objective_model_rejects_bad_support_status() -> None:
    payload = {
        "objective_slug": "x",
        "summaries": [
            {
                "criterion_position": None,
                "summary_body": "body",
                "source_material_slug": "m",
                "source_anchor": None,
                "support_status": "not-a-real-value",
            }
        ],
    }
    with pytest.raises(Exception):
        IndexedObjective.model_validate(payload)


async def test_reindex_objective_replaces_existing_summaries(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    _run, module, _material, objectives = await _seed_module_with_objectives(
        course_repo, objective_count=2, criteria_per_objective=2
    )
    objective = objectives[0]
    other = objectives[1]
    responses = [json.dumps(_summary_payload(objective_slug=o.slug)) for o in objectives]
    llm = FakeLLM(responses)
    service = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm)
    await service.index_module(course_run_slug="cs1-spring", module_slug=module.slug)

    original = await course_repo.list_summaries_for_objective(objective.id)
    other_original = await course_repo.list_summaries_for_objective(other.id)
    original_uids = {s.summary_uid for s in original}

    # Re-run for one objective; ensure summaries are replaced (new uids) and other untouched.
    new_payload = _summary_payload(objective_slug=objective.slug)
    new_payload["summaries"][0]["summary_body"] = "REPLACED overall."
    llm2 = FakeLLM([json.dumps(new_payload)])
    service2 = _service(course_repo=course_repo, audit_repo=audit_repo, llm=llm2)

    await service2.reindex_objective(
        course_run_slug="cs1-spring", objective_slug=objective.slug
    )

    refreshed = await course_repo.list_summaries_for_objective(objective.id)
    refreshed_uids = {s.summary_uid for s in refreshed}
    assert refreshed_uids.isdisjoint(original_uids)
    overall = next(s for s in refreshed if s.criterion_id is None)
    assert overall.summary_body == "REPLACED overall."

    other_after = await course_repo.list_summaries_for_objective(other.id)
    assert {s.summary_uid for s in other_after} == {s.summary_uid for s in other_original}
