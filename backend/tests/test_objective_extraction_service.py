from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from mira.course.objective_extraction_service import (
    OBJECTIVE_EXTRACTION_OUTPUT_CONFIG,
    ExtractedObjectives,
    ObjectiveExtractionAlreadyRunning,
    ObjectiveExtractionService,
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
    def __init__(self, response: str | BaseException) -> None:
        self.response = response
        self.calls: list[dict] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response


class BlockingLLM:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls: list[dict] = []
        self.started = asyncio.Event()
        self.release = asyncio.Event()

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        self.started.set()
        await self.release.wait()
        return self.response


async def _seed_module(repo: CourseRepository):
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
    )
    material = await repo.create_material(
        material_uid="mat-tuples",
        course_run_id=run.id,
        module_id=module.id,
        slug="week-03-data-structures-notes",
        title="Data Structures Notes",
        content_type="markdown",
        body="Tuples cannot be modified by item assignment.",
    )
    return run, module, material


def _objective_json(slug: str = "tuple-mutability", criteria_count: int = 2) -> dict:
    return {
        "slug": slug,
        "label": "Tuple mutability",
        "description": "Explain that tuples cannot be modified by item assignment.",
        "criteria": [
            {"label": f"Criterion {i + 1}"}
            for i in range(criteria_count)
        ],
        "source_material_slugs": ["week-03-data-structures-notes"],
        "rationale": "The material contrasts mutable and immutable sequence types.",
    }


def _valid_response(reconciliation: list | None = None) -> str:
    payload = {"objectives": [_objective_json()]}
    if reconciliation is not None:
        payload["reconciliation"] = reconciliation
    return json.dumps(payload)


async def test_extraction_passes_output_config_writes_audit_and_candidates(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring",
        module_slug="week-03",
    )

    assert llm.calls[0]["kwargs"]["output_config"] is OBJECTIVE_EXTRACTION_OUTPUT_CONFIG
    assert llm.calls[0]["kwargs"].get("cache", False) is False
    assert "internal curriculum analysis" in llm.calls[0]["system"]
    assert candidates[0].slug == "tuple-mutability"
    assert candidates[0].criteria == [
        {"label": "Criterion 1", "verb": "literal"},
        {"label": "Criterion 2", "verb": "literal"},
    ]
    assert candidates[0].source_material_slugs == ["week-03-data-structures-notes"]

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert len(logs) == 1
    assert logs[0].status == "succeeded"
    assert logs[0].model == "claude-test"
    assert logs[0].label == "course_objective_extraction"
    assert logs[0].rendered_prompt
    assert logs[0].input_json["module"]["slug"] == "week-03"
    assert logs[0].output_config_json == OBJECTIVE_EXTRACTION_OUTPUT_CONFIG
    assert logs[0].parsed_output_json["objectives"][0]["slug"] == "tuple-mutability"
    assert logs[0].validation_error is None
    assert candidates[0].audit_log_id == logs[0].id


async def test_extraction_attributes_spend_to_triggering_manager(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    await service.extract_for_module(
        course_run_slug="cs1-spring",
        module_slug="week-03",
        triggered_by_user_id=7,
    )

    assert llm.calls[0]["kwargs"]["user_id"] == 7


async def test_duplicate_module_extraction_is_rejected_while_running(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = BlockingLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    first = asyncio.create_task(
        service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")
    )
    await asyncio.wait_for(llm.started.wait(), timeout=1)

    with pytest.raises(ObjectiveExtractionAlreadyRunning):
        await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    assert len(llm.calls) == 1
    llm.release.set()
    candidates = await first
    assert candidates[0].slug == "tuple-mutability"

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert len(logs) == 1
    assert logs[0].status == "succeeded"


async def test_type_mismatch_output_writes_failed_audit(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """A type-mismatched response (objectives is a string, not an array) is
    irrecoverable — there's no way to coerce that into stored candidates — so the
    extraction fails loudly and the audit log captures it for debugging.

    Content-level oddities (empty strings, missing rationale, hallucinated source
    slugs) are intentionally NOT in this category — they are recovered by the
    parsing layer rather than wasting the paid API call.
    """
    await _seed_module(course_repo)
    llm = FakeLLM(json.dumps({"objectives": "not-a-list"}))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    with pytest.raises(ValueError):
        await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert len(logs) == 1
    assert logs[0].status == "failed"
    assert logs[0].raw_output is not None
    assert "validation" in logs[0].validation_error.lower()
    assert await course_repo.list_objective_candidates(course_run_id=1) == []


async def test_empty_string_fields_are_accepted_not_discarded(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """An objective with empty/missing content fields stores anyway — the manager
    curates on review. Throwing away a paid extraction over a 2-character label
    would be a waste."""
    await _seed_module(course_repo)
    payload = {
        "objectives": [
            {
                "slug": "",
                "label": "ab",  # under the old 3-char min
                "description": None,  # was required non-empty
                "criteria": [{"label": "x"}],  # under the old 3-char min
                "source_material_slugs": [],
                "rationale": None,  # was required non-empty
            }
        ]
    }
    llm = FakeLLM(json.dumps(payload))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring", module_slug="week-03"
    )
    assert len(candidates) == 1
    assert candidates[0].label == "ab"
    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].status == "succeeded"


async def test_hallucinated_source_slugs_dropped_not_raised(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """An objective referencing a material slug that doesn't exist keeps the
    objective but drops the bogus slug. Storing 9 good candidates beats discarding
    all 10 because one slug was hallucinated."""
    await _seed_module(course_repo)
    payload = {
        "objectives": [
            {
                "slug": "tuple-mutability",
                "label": "Tuple mutability",
                "description": "Explain that tuples cannot be modified by item assignment.",
                "criteria": [{"label": "predicts t[0] = 1 raises TypeError"}],
                "source_material_slugs": [
                    "week-03-data-structures-notes",  # real
                    "made-up-slug",  # hallucinated
                ],
                "rationale": "Material contrasts mutable and immutable sequences.",
            }
        ]
    }
    llm = FakeLLM(json.dumps(payload))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring", module_slug="week-03"
    )
    assert len(candidates) == 1
    assert candidates[0].source_material_slugs == ["week-03-data-structures-notes"]
    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].status == "succeeded"
    # Raw output retains the hallucinated slug so the manager can audit it.
    assert "made-up-slug" in logs[0].raw_output


async def test_extraction_uses_config_repo_model_override(
    sqlite_repo: SqliteRepository,
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """When objective_extraction_model is set in config_repo, the LLM call uses it."""
    from mira.storage.config_repository import ConfigRepository

    config_repo = ConfigRepository(sqlite_repo._conn)
    await config_repo.set("objective_extraction_model", "claude-opus-4-7")
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="constructor-fallback",
        config_repo=config_repo,
    )

    await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    assert llm.calls[0]["kwargs"]["model"] == "claude-opus-4-7"
    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].model == "claude-opus-4-7"


async def test_extraction_falls_back_to_constructor_model_without_config(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """When no config_repo is supplied, the LLM call uses the constructor model."""
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="constructor-fallback",
    )

    await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    assert llm.calls[0]["kwargs"]["model"] == "constructor-fallback"


async def test_llm_exception_writes_failed_audit(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(RuntimeError("llm unavailable"))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    with pytest.raises(RuntimeError):
        await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].status == "failed"
    assert logs[0].validation_error == "llm unavailable"


def test_output_config_accepts_criteria_with_objects() -> None:
    payload = {
        "objectives": [_objective_json(criteria_count=3)],
        "reconciliation": [],
    }
    parsed = ExtractedObjectives.model_validate(payload)
    assert len(parsed.objectives[0].criteria) == 3
    assert parsed.objectives[0].criteria[0].label == "Criterion 1"


def test_any_criterion_count_accepted() -> None:
    """No count bound: a too-low or too-high criteria array shouldn't discard the
    whole extraction. The manager curates count on review."""
    for n in (0, 1, 2, 5, 10, 20):
        ExtractedObjectives.model_validate({"objectives": [_objective_json(criteria_count=n)]})


def test_criterion_verb_recovers_when_bad_or_missing() -> None:
    """A missing or invalid verb never discards the extraction — it recovers to an
    inferred value (falling back to ``literal``)."""
    payload = {
        "objectives": [
            {
                "slug": "obj",
                "label": "An objective",
                "description": None,
                "criteria": [
                    {"label": "Student writes a loop", "verb": "writes_implements"},
                    {"label": "Student predicts the output"},  # missing verb → infer
                    {"label": "Something vague", "verb": "not_a_real_verb"},  # invalid → infer→literal
                ],
                "source_material_slugs": [],
                "rationale": None,
            }
        ]
    }
    parsed = ExtractedObjectives.model_validate(payload)
    verbs = [c.verb for c in parsed.objectives[0].criteria]
    assert verbs == ["writes_implements", "predicts_traces", "literal"]


def test_output_config_uses_anthropic_compatible_minitems() -> None:
    """Regression guard: Anthropic structured outputs reject minItems > 1.

    Walks the entire OBJECTIVE_EXTRACTION_OUTPUT_CONFIG schema and asserts that
    every minItems constraint is 0 or 1. maxItems values cannot be capped here
    by the API, so we also assert none are present (safest: omit them).
    """

    def _walk(node, path: str) -> None:
        if isinstance(node, dict):
            if "minItems" in node:
                assert node["minItems"] in (0, 1), (
                    f"{path}.minItems={node['minItems']} would be rejected by Anthropic"
                )
            if "maxItems" in node:
                raise AssertionError(
                    f"{path}.maxItems is set; Anthropic structured outputs do not "
                    "support maxItems on arrays"
                )
            for key, value in node.items():
                _walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for i, item in enumerate(node):
                _walk(item, f"{path}[{i}]")

    _walk(OBJECTIVE_EXTRACTION_OUTPUT_CONFIG, "output_config")


async def test_extract_for_module_with_multiple_materials(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """Multiple materials in one module pool into a single LLM request.

    The objective response may reference any subset of the module's materials;
    the service must accept slugs from either material.
    """
    run = await course_repo.create_run(
        run_uid="run-cs1",
        template_id=None,
        slug="cs1-spring",
        title="CS1 Spring",
    )
    module = await course_repo.create_module(
        module_uid="mod-week-03",
        course_run_id=run.id,
        slug="week-03",
        title="Week 3",
    )
    await course_repo.create_material(
        material_uid="mat-tuples",
        course_run_id=run.id,
        module_id=module.id,
        slug="week-03-data-structures-notes",
        title="Data Structures Notes",
        content_type="markdown",
        body="Tuples cannot be modified by item assignment.",
    )
    await course_repo.create_material(
        material_uid="mat-list-comprehensions",
        course_run_id=run.id,
        module_id=module.id,
        slug="week-03-list-comprehensions",
        title="List Comprehensions",
        content_type="markdown",
        body="List comprehensions provide a concise syntax for transforming sequences.",
    )

    payload = {
        "objectives": [
            {
                "slug": "tuple-mutability",
                "label": "Tuple mutability",
                "description": "Explain that tuples cannot be modified by item assignment.",
                "criteria": [
                    {"label": "Student predicts t[0] = 1 raises TypeError."},
                ],
                "source_material_slugs": ["week-03-data-structures-notes"],
                "rationale": "Material contrasts mutable and immutable sequences.",
            },
            {
                "slug": "list-comprehensions",
                "label": "List comprehensions",
                "description": "Write list comprehensions that transform and filter sequences.",
                "criteria": [
                    {"label": "Student writes a comprehension that squares each element."},
                    {"label": "Student adds an if-clause to filter elements."},
                    {"label": "Student translates a comprehension to an equivalent for-loop."},
                    {"label": "Student predicts the output for a nested comprehension."},
                ],
                "source_material_slugs": [
                    "week-03-data-structures-notes",
                    "week-03-list-comprehensions",
                ],
                "rationale": "Material defines syntax and shows transform/filter examples.",
            },
        ]
    }
    llm = FakeLLM(json.dumps(payload))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring",
        module_slug="week-03",
    )

    assert len(candidates) == 2
    assert candidates[0].slug == "tuple-mutability"
    assert len(candidates[0].criteria) == 1
    assert candidates[1].slug == "list-comprehensions"
    assert len(candidates[1].criteria) == 4
    # Both materials were included in the prompt input.
    rendered_prompt = llm.calls[0]["system"]
    assert "week-03-data-structures-notes" in rendered_prompt
    assert "week-03-list-comprehensions" in rendered_prompt


async def test_reconciliation_field_persisted_on_audit(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    findings = [
        {
            "kind": "added_by_llm",
            "instructor_label": None,
            "unified_slug": "tuple-mutability",
            "note": "Material teaches this but instructor list omitted it.",
        },
        {
            "kind": "instructor_objective_unsupported",
            "instructor_label": "List comprehensions",
            "unified_slug": None,
            "note": "Mentioned in heading only.",
        },
    ]
    llm = FakeLLM(_valid_response(reconciliation=findings))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    await service.extract_for_module(course_run_slug="cs1-spring", module_slug="week-03")

    logs = await audit_repo.list_logs(pipeline_name="course_objective_extraction")
    assert logs[0].parsed_output_json["reconciliation"] == findings


def test_reconciliation_accepts_instructor_objective_subsumed() -> None:
    payload = {
        "objectives": [],
        "reconciliation": [
            {
                "kind": "instructor_objective_subsumed",
                "instructor_label": "Understand how to interact with a terminal application",
                "unified_slug": "terminal-and-bash-command-structure",
                "note": "Adequately covered; folded into the terminal objective.",
            }
        ],
    }
    parsed = ExtractedObjectives.model_validate(payload)
    assert parsed.reconciliation[0].kind == "instructor_objective_subsumed"


def test_output_config_enum_includes_subsumed_kind() -> None:
    recon = OBJECTIVE_EXTRACTION_OUTPUT_CONFIG["format"]["schema"]["properties"][
        "reconciliation"
    ]
    assert "instructor_objective_subsumed" in recon["items"]["properties"]["kind"]["enum"]


async def test_extract_for_module_injects_seeds_and_preserves_valid_seed_origin(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    run, module, _material = await _seed_module(course_repo)
    await course_repo.create_objective_seed(
        seed_uid="seed-obj-x", course_run_id=run.id, module_id=module.id,
        kind="objective", label="Tuple immutability", position=0,
    )
    await course_repo.create_objective_seed(
        seed_uid="seed-crit-x", course_run_id=run.id, module_id=module.id,
        kind="criterion", label="Student predicts t[0] = 1 raises TypeError.", position=1,
    )
    payload = {
        "objectives": [
            {
                "slug": "tuple-mutability",
                "label": "Tuple mutability",
                "description": None,
                "criteria": [
                    {
                        "label": "Student predicts that t[0] = 1 raises a TypeError.",
                        "seed_origin": {
                            "seed_id": "seed-crit-x",
                            "original_label": "Student predicts t[0] = 1 raises TypeError.",
                            "rewritten": True,
                            "reason": "Conformed phrasing.",
                        },
                    }
                ],
                "source_material_slugs": ["week-03-data-structures-notes"],
                "rationale": None,
            }
        ]
    }
    llm = FakeLLM(json.dumps(payload))
    service = ObjectiveExtractionService(
        llm=llm, course_repo=course_repo, audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR), model="claude-test",
    )

    await service.extract_for_module(
        course_run_slug="cs1-spring", module_slug="week-03"
    )

    # Seeds were rendered into the prompt input.
    system = llm.calls[0]["system"]
    assert "Tuple immutability" in system
    assert "seed-crit-x" in system
    # A valid seed_id survives normalization and persists on the candidate.
    listed = await course_repo.list_objective_candidates(course_run_id=run.id)
    assert listed[0].criteria[0]["seed_origin"]["seed_id"] == "seed-crit-x"


async def test_extract_for_module_nulls_unknown_and_empty_seed_ids(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """A seed_id the model invents (or an empty one on an LLM-authored item) is dropped."""
    await _seed_module(course_repo)  # no seeds created -> valid set is empty
    payload = {
        "objectives": [
            {
                "slug": "tuple-mutability",
                "label": "Tuple mutability",
                "description": None,
                "criteria": [
                    {
                        "label": "Student predicts t[0] = 1 raises TypeError.",
                        "seed_origin": {
                            "seed_id": "totally-made-up",
                            "original_label": "x",
                            "rewritten": False,
                            "reason": None,
                        },
                    }
                ],
                "source_material_slugs": ["week-03-data-structures-notes"],
                "rationale": None,
                "seed_origin": {
                    "seed_id": "",
                    "original_label": None,
                    "rewritten": False,
                    "reason": None,
                },
            }
        ]
    }
    llm = FakeLLM(json.dumps(payload))
    service = ObjectiveExtractionService(
        llm=llm, course_repo=course_repo, audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR), model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring", module_slug="week-03"
    )
    listed = await course_repo.list_objective_candidates(
        course_run_id=candidates[0].course_run_id
    )
    # Both the bogus criterion seed_origin and the empty objective one are gone.
    assert "seed_origin" not in listed[0].criteria[0]


def test_output_config_accepts_seed_origin_and_seed_unsupported() -> None:
    payload = {
        "objectives": [
            {
                "slug": "string-immutability",
                "label": "String immutability",
                "description": "d",
                "criteria": [
                    {
                        "label": "Student explains why s += t makes a new string object.",
                        "seed_origin": {
                            "seed_id": "seed_1a",
                            "original_label": "understand += on strings",
                            "rewritten": True,
                            "reason": "Reworded to lead with 'explains'.",
                        },
                    }
                ],
                "source_material_slugs": [],
                "rationale": None,
                "seed_origin": {
                    "seed_id": "seed_1",
                    "original_label": "String immutability",
                    "rewritten": False,
                    "reason": None,
                },
            }
        ],
        "reconciliation": [
            {
                "kind": "seed_unsupported",
                "instructor_label": "List comprehensions",
                "unified_slug": None,
                "note": "The material never teaches comprehensions.",
            }
        ],
    }
    parsed = ExtractedObjectives.model_validate(payload)
    assert parsed.objectives[0].seed_origin.seed_id == "seed_1"
    assert parsed.objectives[0].criteria[0].seed_origin.rewritten is True
    assert parsed.reconciliation[0].kind == "seed_unsupported"


async def test_candidate_persists_criterion_seed_origin(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    """Criterion-level seed provenance survives the round-trip through candidate storage."""
    run, module, _material = await _seed_module(course_repo)
    await course_repo.create_objective_seed(
        seed_uid="seed_1a", course_run_id=run.id, module_id=module.id,
        kind="criterion", label="understand += on strings",
    )
    payload = {
        "objectives": [
            {
                "slug": "string-immutability",
                "label": "String immutability",
                "description": None,
                "criteria": [
                    {
                        "label": "Student explains why s += t makes a new string object.",
                        "seed_origin": {
                            "seed_id": "seed_1a",
                            "original_label": "understand += on strings",
                            "rewritten": True,
                            "reason": "Reworded to lead with 'explains'.",
                        },
                    }
                ],
                "source_material_slugs": [],
                "rationale": None,
            }
        ]
    }
    llm = FakeLLM(json.dumps(payload))
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring", module_slug="week-03"
    )
    listed = await course_repo.list_objective_candidates(
        course_run_id=candidates[0].course_run_id
    )
    assert listed[0].criteria[0]["seed_origin"]["seed_id"] == "seed_1a"
    assert listed[0].criteria[0]["seed_origin"]["rewritten"] is True


async def test_candidate_persists_criteria_as_objects(
    course_repo: CourseRepository,
    audit_repo: PipelineAuditRepository,
) -> None:
    await _seed_module(course_repo)
    llm = FakeLLM(_valid_response())
    service = ObjectiveExtractionService(
        llm=llm,
        course_repo=course_repo,
        audit_repo=audit_repo,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        model="claude-test",
    )

    candidates = await service.extract_for_module(
        course_run_slug="cs1-spring",
        module_slug="week-03",
    )

    # Re-read so we see what's actually persisted, not just what was returned.
    listed = await course_repo.list_objective_candidates(course_run_id=candidates[0].course_run_id)
    # Each persisted criterion carries a verb (inferred → literal here, since "Criterion N"
    # has no leading vocabulary verb).
    assert listed[0].criteria == [
        {"label": "Criterion 1", "verb": "literal"},
        {"label": "Criterion 2", "verb": "literal"},
    ]
