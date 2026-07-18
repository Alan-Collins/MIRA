"""LLM-assisted extraction of candidate course objectives."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from time import perf_counter
import json
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError, model_validator
from typing import TYPE_CHECKING

from ..course.verbs import VERB_CLASSES, infer_verb, normalize_verb
from ..llm.service import LLMService
from ..personas.prompt_loader import PromptLoader
from ..storage.course_repository import CourseRepository, ObjectiveExtractionCandidate
from ..storage.pipeline_audit_repository import PipelineAuditRepository

if TYPE_CHECKING:
    from ..storage.config_repository import ConfigRepository


PIPELINE_NAME = "course_objective_extraction"
_USER_TURN = "Extract candidate learning objectives from the provided module materials."
_MAX_TOKENS = 8096


class ObjectiveExtractionAlreadyRunning(RuntimeError):
    """Raised when the same module extraction pipeline is already in flight."""


# Provenance stamped on any objective or criterion that originates from a manager seed.
# Optional (omitted for LLM-generated items). `seed_id` points back to the input seed; a seed
# split into several criteria stamps the same `seed_id` on each with `rewritten: true`.
_SEED_ORIGIN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "seed_id": {"type": "string"},
        "original_label": {"type": ["string", "null"]},
        "rewritten": {"type": "boolean"},
        "reason": {"type": ["string", "null"]},
    },
    "required": ["seed_id", "original_label", "rewritten", "reason"],
    "additionalProperties": False,
}


OBJECTIVE_EXTRACTION_OUTPUT_CONFIG: dict[str, Any] = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "objectives": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "slug": {"type": "string"},
                            "label": {"type": "string"},
                            "description": {"type": ["string", "null"]},
                            "criteria": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "label": {"type": "string"},
                                        "verb": {
                                            "type": "string",
                                            "enum": list(VERB_CLASSES),
                                        },
                                        "seed_origin": _SEED_ORIGIN_SCHEMA,
                                    },
                                    "required": ["label", "verb"],
                                    "additionalProperties": False,
                                },
                            },
                            "source_material_slugs": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "rationale": {"type": ["string", "null"]},
                            "seed_origin": _SEED_ORIGIN_SCHEMA,
                        },
                        "required": [
                            "slug",
                            "label",
                            "description",
                            "criteria",
                            "source_material_slugs",
                            "rationale",
                        ],
                        "additionalProperties": False,
                    },
                },
                "reconciliation": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "kind": {
                                "type": "string",
                                "enum": [
                                    "instructor_objective_unsupported",
                                    "instructor_objective_subsumed",
                                    "added_by_llm",
                                    "merged",
                                    "seed_unsupported",
                                ],
                            },
                            "instructor_label": {"type": ["string", "null"]},
                            "unified_slug": {"type": ["string", "null"]},
                            "note": {"type": ["string", "null"]},
                        },
                        "required": ["kind", "note"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["objectives"],
            "additionalProperties": False,
        },
    }
}


class SeedOrigin(BaseModel):
    seed_id: str = ""
    original_label: str | None = None
    rewritten: bool = False
    reason: str | None = None


class ExtractedCriterion(BaseModel):
    label: str = ""
    verb: str = ""
    seed_origin: SeedOrigin | None = None

    @model_validator(mode="after")
    def _recover_verb(self) -> "ExtractedCriterion":
        # Never discard an extraction over a bad/missing verb: coerce a recognised value
        # through, otherwise infer from the label (falling back to ``literal``).
        if self.verb in VERB_CLASSES:
            self.verb = normalize_verb(self.verb)
        else:
            self.verb = infer_verb(self.label)
        return self


class ExtractedObjective(BaseModel):
    slug: str = ""
    label: str = ""
    description: str | None = None
    criteria: list[ExtractedCriterion] = Field(default_factory=list)
    source_material_slugs: list[str] = Field(default_factory=list)
    rationale: str | None = None
    seed_origin: SeedOrigin | None = None


class ReconciliationFinding(BaseModel):
    kind: Literal[
        "instructor_objective_unsupported",
        "instructor_objective_subsumed",
        "added_by_llm",
        "merged",
        "seed_unsupported",
    ]
    instructor_label: str | None = None
    unified_slug: str | None = None
    note: str = ""


class ExtractedObjectives(BaseModel):
    objectives: list[ExtractedObjective] = Field(default_factory=list)
    reconciliation: list[ReconciliationFinding] = Field(default_factory=list)


def _build_seeds_block(seeds: list[Any]) -> tuple[dict[str, Any] | None, set[str]]:
    """Assemble the flat ObjectiveSeed rows into the canonical `seeds` prompt block.

    Returns the block (or None when there are no seeds) and the set of valid seed_uids so
    the caller can reject any `seed_origin` the model invents.
    """
    if not seeds:
        return None, set()

    by_kind = {"objective": [], "criterion": []}
    for seed in seeds:
        by_kind.get(seed.kind, []).append(seed)

    objectives_block = []
    for obj in by_kind["objective"]:
        children = [
            {"seed_id": c.seed_uid, "label": c.label}
            for c in by_kind["criterion"]
            if c.parent_seed_uid == obj.seed_uid
        ]
        objectives_block.append(
            {
                "seed_id": obj.seed_uid,
                "label": obj.label,
                "description": obj.description,
                "criteria": children,
            }
        )
    unparented = [
        {"seed_id": c.seed_uid, "label": c.label}
        for c in by_kind["criterion"]
        if c.parent_seed_uid is None
    ]
    block = {"objectives": objectives_block, "criteria": unparented}
    valid_ids = {seed.seed_uid for seed in seeds}
    return block, valid_ids


def _normalize_seed_origins(extracted: ExtractedObjectives, valid_seed_ids: set[str]) -> None:
    """Drop any `seed_origin` whose `seed_id` is empty or not a real seed.

    The model sometimes stamps an empty seed_origin on LLM-authored items, or could invent a
    seed_id; either way the provenance is meaningless, so we null it rather than store or surface
    a dangling reference the revert UI could not resolve.
    """

    def _keep(origin: SeedOrigin | None) -> SeedOrigin | None:
        if origin is None:
            return None
        if not origin.seed_id or origin.seed_id not in valid_seed_ids:
            return None
        return origin

    for objective in extracted.objectives:
        objective.seed_origin = _keep(objective.seed_origin)
        for criterion in objective.criteria:
            criterion.seed_origin = _keep(criterion.seed_origin)


class ObjectiveExtractionService:
    def __init__(
        self,
        *,
        llm: LLMService,
        course_repo: CourseRepository,
        audit_repo: PipelineAuditRepository,
        prompt_loader: PromptLoader,
        model: str | None = None,
        config_repo: "ConfigRepository | None" = None,
    ) -> None:
        self._llm = llm
        self._course_repo = course_repo
        self._audit_repo = audit_repo
        self._prompts = prompt_loader
        self._model = model
        self._config_repo = config_repo
        self._running_modules: set[tuple[str, str]] = set()
        self._running_guard = asyncio.Lock()

    async def _resolve_model(self) -> str:
        # A single deployment-wide quality tier (resolved by LLMService against
        # the active provider) governs model choice; an explicit constructor
        # model still pins it for tests/advanced use.
        return self._model or await self._llm.current_model()

    async def extract_for_module(
        self,
        *,
        course_run_slug: str,
        module_slug: str,
        triggered_by_user_id: int | None = None,
    ) -> list[ObjectiveExtractionCandidate]:
        started = perf_counter()
        run = await self._course_repo.get_run_by_slug(course_run_slug)
        if run is None:
            raise ValueError(f"Course run not found: {course_run_slug}")
        module = await self._course_repo.get_module_by_slug(run.id, module_slug)
        if module is None:
            raise ValueError(f"Module not found: {module_slug}")

        key = (run.slug, module.slug)
        await self._mark_running(key)
        try:
            all_materials = await self._course_repo.list_materials(run.id)
            materials = [material for material in all_materials if material.module_id == module.id]
            if not materials:
                raise ValueError(f"Module has no materials: {module_slug}")

            seeds = await self._course_repo.list_objective_seeds(module_id=module.id)
            seeds_block, valid_seed_ids = _build_seeds_block(seeds)
            input_json = {
                "course_run": asdict(run),
                "module": asdict(module),
                "materials": [asdict(material) for material in materials],
            }
            if seeds_block is not None:
                input_json["seeds"] = seeds_block
            rendered_prompt = self._prompts.render(
                "extract_course_objectives",
                input_json=json.dumps(input_json, indent=2, sort_keys=True),
                verb_evidence_standards=self._prompts.load("verb_evidence_standards"),
            )
            model = await self._resolve_model()
            raw_output: str | None = None
            parsed_output: dict[str, Any] | None = None
            try:
                # Attribute course-setup spend to the initiating manager so it counts
                # as a manager cost rather than student usage. Single-manager
                # deployments resolve this id at the call site (route / manager tool).
                raw_output = await self._llm.complete(
                    system=rendered_prompt,
                    messages=[{"role": "user", "content": _USER_TURN}],
                    output_config=OBJECTIVE_EXTRACTION_OUTPUT_CONFIG,
                    max_tokens=_MAX_TOKENS,
                    label=PIPELINE_NAME,
                    model=model,
                    user_id=triggered_by_user_id,
                )
                parsed_output = json.loads(raw_output.strip())
                extracted = ExtractedObjectives.model_validate(parsed_output)
                self._drop_unknown_source_slugs(
                    extracted, {material.slug for material in materials}
                )
                _normalize_seed_origins(extracted, valid_seed_ids)
            except ValidationError as exc:
                await self._write_audit(
                    status="failed",
                    run_slug=course_run_slug,
                    module_slug=module_slug,
                    rendered_prompt=rendered_prompt,
                    input_json=input_json,
                    raw_output=raw_output,
                    parsed_output=parsed_output,
                    validation_error=f"validation failed: {exc}",
                    duration_ms=self._duration_ms(started),
                    model=model,
                )
                raise ValueError("Objective extraction validation failed") from exc
            except Exception as exc:
                await self._write_audit(
                    status="failed",
                    run_slug=course_run_slug,
                    module_slug=module_slug,
                    rendered_prompt=rendered_prompt,
                    input_json=input_json,
                    raw_output=raw_output,
                    parsed_output=parsed_output,
                    validation_error=str(exc),
                    duration_ms=self._duration_ms(started),
                    model=model,
                )
                raise

            audit = await self._write_audit(
                status="succeeded",
                run_slug=course_run_slug,
                module_slug=module_slug,
                rendered_prompt=rendered_prompt,
                input_json=input_json,
                raw_output=raw_output,
                parsed_output=parsed_output,
                validation_error=None,
                duration_ms=self._duration_ms(started),
                model=model,
            )
            candidates = []
            for objective in extracted.objectives:
                candidates.append(
                    await self._course_repo.create_objective_candidate(
                        candidate_uid=f"cand_{uuid4().hex}",
                        course_run_id=run.id,
                        module_id=module.id,
                        slug=objective.slug,
                        label=objective.label,
                        description=objective.description,
                        criteria=[c.model_dump() for c in objective.criteria],
                        source_material_slugs=objective.source_material_slugs,
                        rationale=objective.rationale,
                        audit_log_id=audit.id,
                        seed_origin=(
                            objective.seed_origin.model_dump()
                            if objective.seed_origin is not None
                            else None
                        ),
                    )
                )
            return candidates
        finally:
            await self._mark_finished(key)

    async def _mark_running(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            if key in self._running_modules:
                raise ObjectiveExtractionAlreadyRunning(
                    "Objective extraction is already running for this module."
                )
            self._running_modules.add(key)

    async def _mark_finished(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            self._running_modules.discard(key)

    @staticmethod
    def _duration_ms(started: float) -> int:
        return int((perf_counter() - started) * 1000)

    @staticmethod
    def _drop_unknown_source_slugs(
        extracted: ExtractedObjectives, known_slugs: set[str]
    ) -> None:
        """Silently drop hallucinated material slugs in-place.

        An LLM-hallucinated slug isn't a reason to throw away the whole batch and waste
        the API call — the audit log retains the raw output for debugging, and the
        manager can attach the correct source on review.
        """
        for objective in extracted.objectives:
            objective.source_material_slugs = [
                s for s in objective.source_material_slugs if s in known_slugs
            ]

    async def _write_audit(
        self,
        *,
        status: str,
        run_slug: str,
        module_slug: str,
        rendered_prompt: str,
        input_json: dict[str, Any],
        raw_output: str | None,
        parsed_output: dict[str, Any] | None,
        validation_error: str | None,
        duration_ms: int,
        model: str | None = None,
    ):
        return await self._audit_repo.create_log(
            audit_uid=f"aud_{uuid4().hex}",
            pipeline_name=PIPELINE_NAME,
            entity_type="course_module",
            entity_id=f"{run_slug}/{module_slug}",
            model=model if model is not None else self._model,
            label=PIPELINE_NAME,
            rendered_prompt=rendered_prompt,
            input_json=input_json,
            output_config_json=OBJECTIVE_EXTRACTION_OUTPUT_CONFIG,
            raw_output=raw_output,
            parsed_output_json=parsed_output,
            validation_error=validation_error,
            status=status,
            duration_ms=duration_ms,
        )
