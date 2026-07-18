"""Per-objective material indexing pipeline.

For each approved objective in a module, this service makes one LLM call with the objective,
its mastery criteria, and the module's materials as input. The LLM produces one whole-objective
summary plus one per criterion. Each summary carries a `support_status` flag; `unsupported`
summaries are persisted with `status='flagged'` for manager review.

The materials block is sent as a cache-controlled system block so that subsequent per-objective
calls within the same module hit the prompt cache.
"""

from __future__ import annotations

import asyncio
from time import perf_counter
import json
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError
from typing import TYPE_CHECKING

from ..llm.service import LLMService
from ..personas.prompt_loader import PromptLoader
from .span_resolver import resolve_span
from ..storage.course_repository import (
    CourseMaterial,
    CourseRepository,
    MasteryCriterion,
    ObjectiveMaterialSummary,
)
from ..storage.pipeline_audit_repository import PipelineAuditRepository

if TYPE_CHECKING:
    from ..storage.config_repository import ConfigRepository



PIPELINE_NAME = "course_material_indexing"
_MAX_TOKENS = 4096


MATERIAL_INDEXING_OUTPUT_CONFIG: dict[str, Any] = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "objective_slug": {"type": "string", "minLength": 1},
                "summaries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "criterion_position": {"type": ["integer", "null"]},
                            "summary_body": {"type": "string", "minLength": 1},
                            "source_material_slug": {"type": "string", "minLength": 1},
                            "source_anchor": {"type": ["string", "null"]},
                            "support_status": {
                                "type": "string",
                                "enum": ["supported", "weak", "unsupported"],
                            },
                            "spans": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "start_quote": {"type": "string", "minLength": 1},
                                        "end_quote": {"type": "string", "minLength": 1},
                                    },
                                    "required": ["start_quote", "end_quote"],
                                    "additionalProperties": False,
                                },
                            },
                        },
                        "required": [
                            "criterion_position",
                            "summary_body",
                            "source_material_slug",
                            "source_anchor",
                            "support_status",
                            "spans",
                        ],
                        "additionalProperties": False,
                    },
                    "minItems": 1,
                },
            },
            "required": ["objective_slug", "summaries"],
            "additionalProperties": False,
        },
    }
}


class IndexedSpan(BaseModel):
    start_quote: str = Field(min_length=1)
    end_quote: str = Field(min_length=1)


class IndexedSummary(BaseModel):
    criterion_position: int | None
    summary_body: str = Field(min_length=1)
    source_material_slug: str = Field(min_length=1)
    source_anchor: str | None = None
    support_status: Literal["supported", "weak", "unsupported"]
    spans: list[IndexedSpan] = Field(default_factory=list)


class IndexedObjective(BaseModel):
    objective_slug: str = Field(min_length=1)
    summaries: list[IndexedSummary] = Field(min_length=1)


class MaterialIndexingAlreadyRunning(RuntimeError):
    """Raised when a second concurrent indexing call targets the same module."""


class MaterialIndexingService:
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

    # -- Public entry points ------------------------------------------------

    async def index_module(
        self, *, course_run_slug: str, module_slug: str
    ) -> list[ObjectiveMaterialSummary]:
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
            materials = [m for m in all_materials if m.module_id == module.id]
            if not materials:
                raise ValueError(f"Module has no materials: {module_slug}")
            objectives = [
                o
                for o in await self._course_repo.list_objectives(run.id)
                if o.module_id == module.id and o.status == "approved"
            ]
            if not objectives:
                return []

            rendered_system_blocks = self._build_system_blocks(run, module, materials)
            created: list[ObjectiveMaterialSummary] = []
            for objective in objectives:
                criteria = await self._course_repo.list_criteria_for_objective(objective.id)
                persisted = await self._index_one_objective(
                    run=run,
                    module=module,
                    objective=objective,
                    criteria=criteria,
                    materials=materials,
                    system_blocks=rendered_system_blocks,
                )
                created.extend(persisted)
            return created
        finally:
            await self._mark_finished(key)

    async def _mark_running(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            if key in self._running_modules:
                raise MaterialIndexingAlreadyRunning(
                    "Material indexing is already running for this module."
                )
            self._running_modules.add(key)

    async def _mark_finished(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            self._running_modules.discard(key)

    async def reindex_objective(
        self, *, course_run_slug: str, objective_slug: str
    ) -> list[ObjectiveMaterialSummary]:
        run = await self._course_repo.get_run_by_slug(course_run_slug)
        if run is None:
            raise ValueError(f"Course run not found: {course_run_slug}")
        objective = await self._course_repo.get_objective_by_slug(run.id, objective_slug)
        if objective is None:
            raise ValueError(f"Objective not found: {objective_slug}")
        if objective.module_id is None:
            raise ValueError(f"Objective is not attached to a module: {objective_slug}")
        module = await self._course_repo.get_module(objective.module_id)
        if module is None:
            raise ValueError("Objective module not found")
        all_materials = await self._course_repo.list_materials(run.id)
        materials = [m for m in all_materials if m.module_id == module.id]
        if not materials:
            raise ValueError(f"Module has no materials: {module.slug}")
        criteria = await self._course_repo.list_criteria_for_objective(objective.id)

        existing = await self._course_repo.list_summaries_for_objective(objective.id)
        for row in existing:
            await self._course_repo.delete_summary(row.id)

        system_blocks = self._build_system_blocks(run, module, materials)
        return await self._index_one_objective(
            run=run,
            module=module,
            objective=objective,
            criteria=criteria,
            materials=materials,
            system_blocks=system_blocks,
        )

    # -- Internals ----------------------------------------------------------

    def _build_system_blocks(
        self, run, module, materials: list[CourseMaterial]
    ) -> list[dict]:
        intro = self._prompts.load("index_course_materials").split("## Inputs (this call)")[0]
        # Provide a stable, deterministic materials block so the cache can re-hit.
        materials_payload = {
            "course_run": {"slug": run.slug, "title": run.title},
            "module": {"slug": module.slug, "title": module.title, "position": module.position},
            "materials": [
                {
                    "slug": m.slug,
                    "title": m.title,
                    "content_type": m.content_type,
                    "body": m.body,
                }
                for m in materials
            ],
        }
        materials_block_text = (
            "## Module materials block (shared across all objective calls)\n\n"
            "```\n"
            f"{json.dumps(materials_payload, indent=2, sort_keys=True)}\n"
            "```"
        )
        return [
            {"type": "text", "text": intro.rstrip()},
            {
                "type": "text",
                "text": materials_block_text,
                "cache_control": {"type": "ephemeral"},
            },
        ]

    def _build_user_turn(
        self, objective, criteria: list[MasteryCriterion]
    ) -> str:
        """Build the per-objective user-turn content.

        Sends the objective + criteria payload after a short instruction so the model has the
        specific objective in hand. The system blocks above carry the static prompt body and
        the cached materials.
        """
        objective_payload = {
            "objective": {
                "slug": objective.slug,
                "label": objective.label,
                "description": objective.description,
            },
            "criteria": [
                {
                    "position": c.position,
                    "label": c.label,
                }
                for c in criteria
            ],
        }
        payload_json = json.dumps(objective_payload, indent=2, sort_keys=True)
        return (
            "Produce the indexed summaries for the objective below. Use ONLY this objective and"
            " its criteria; do not invent or substitute others. Refer to the module materials"
            " block in the system prompt for evidence.\n\n"
            "Objective and criteria:\n"
            f"{payload_json}"
        )

    async def _index_one_objective(
        self,
        *,
        run,
        module,
        objective,
        criteria: list[MasteryCriterion],
        materials: list[CourseMaterial],
        system_blocks: list[dict],
    ) -> list[ObjectiveMaterialSummary]:
        user_turn = self._build_user_turn(objective, criteria)
        # Compose the rendered prompt text for audit purposes.
        rendered_prompt_for_audit = (
            "\n\n".join(block.get("text", "") for block in system_blocks)
            + "\n\n---\n\n"
            + user_turn
        )
        input_json = {
            "course_run": {"slug": run.slug, "title": run.title},
            "module": {"slug": module.slug, "title": module.title},
            "objective": {
                "slug": objective.slug,
                "label": objective.label,
                "description": objective.description,
            },
            "criteria": [
                {"position": c.position, "label": c.label}
                for c in criteria
            ],
            "material_slugs": [m.slug for m in materials],
        }
        started = perf_counter()
        model = await self._resolve_model()
        raw_output: str | None = None
        parsed_output: dict[str, Any] | None = None
        materials_by_slug = {m.slug: m for m in materials}

        try:
            # TODO(multi-manager): attribute course-setup spend to the initiating
            # manager by passing user_id=<manager numeric id> and/or appending the
            # manager id to the label. Single-manager deployment treats this spend
            # as system-wide for now.
            raw_output = await self._llm.complete(
                system=system_blocks,
                messages=[{"role": "user", "content": user_turn}],
                output_config=MATERIAL_INDEXING_OUTPUT_CONFIG,
                max_tokens=_MAX_TOKENS,
                label=PIPELINE_NAME,
                model=model,
            )
            parsed_output = json.loads(raw_output.strip())
            parsed_model = IndexedObjective.model_validate(parsed_output)
        except ValidationError as exc:
            await self._write_audit(
                status="failed",
                run_slug=run.slug,
                module_slug=module.slug,
                objective_slug=objective.slug,
                rendered_prompt=rendered_prompt_for_audit,
                input_json=input_json,
                raw_output=raw_output,
                parsed_output=parsed_output,
                validation_error=f"validation failed: {exc}",
                duration_ms=self._duration_ms(started),
                model=model,
            )
            raise ValueError("Material indexing validation failed") from exc
        except Exception as exc:
            await self._write_audit(
                status="failed",
                run_slug=run.slug,
                module_slug=module.slug,
                objective_slug=objective.slug,
                rendered_prompt=rendered_prompt_for_audit,
                input_json=input_json,
                raw_output=raw_output,
                parsed_output=parsed_output,
                validation_error=str(exc),
                duration_ms=self._duration_ms(started),
                model=model,
            )
            raise

        # Validate source slugs but do not fail the whole call — drop bad rows and log.
        valid_summaries: list[IndexedSummary] = []
        invalid_slugs: list[str] = []
        for summary in parsed_model.summaries:
            if summary.source_material_slug not in materials_by_slug:
                invalid_slugs.append(summary.source_material_slug)
                continue
            valid_summaries.append(summary)

        validation_error = None
        if invalid_slugs:
            validation_error = (
                "validation warning: dropped summaries with unknown "
                f"source_material_slug: {sorted(set(invalid_slugs))}"
            )

        audit = await self._write_audit(
            status="succeeded",
            run_slug=run.slug,
            module_slug=module.slug,
            objective_slug=objective.slug,
            rendered_prompt=rendered_prompt_for_audit,
            input_json=input_json,
            raw_output=raw_output,
            parsed_output=parsed_output,
            validation_error=validation_error,
            duration_ms=self._duration_ms(started),
            model=model,
        )

        criteria_by_position = {c.position: c for c in criteria}
        created: list[ObjectiveMaterialSummary] = []
        for summary in valid_summaries:
            material = materials_by_slug[summary.source_material_slug]
            criterion_id: int | None = None
            if summary.criterion_position is not None:
                criterion = criteria_by_position.get(summary.criterion_position)
                if criterion is None:
                    # Skip criterion-targeted summary whose position doesn't exist.
                    continue
                criterion_id = criterion.id
            status = "flagged" if summary.support_status == "unsupported" else "draft"
            row = await self._course_repo.create_summary(
                objective_id=objective.id,
                criterion_id=criterion_id,
                summary_body=summary.summary_body,
                source_material_id=material.id,
                source_anchor=summary.source_anchor,
                support_status=summary.support_status,
                status=status,
                audit_log_id=audit.id,
            )
            await self._persist_spans(row.id, material, summary.spans)
            created.append(row)
        return created

    async def _persist_spans(
        self, summary_id: int, material: CourseMaterial, spans: list[IndexedSpan]
    ) -> None:
        """Resolve each boundary-quote pair to a body span and persist the resolved ones.

        Quotes that the resolver cannot anchor (LLM cited text not in the body, or an
        inverted ordering) are dropped silently — a bad span is not worth failing the
        whole indexing call over, and the audit log retains the raw output.
        """
        body = material.body or ""
        position = 0
        for span in spans:
            resolved = resolve_span(body, span.start_quote, span.end_quote)
            if resolved is None:
                continue
            await self._course_repo.create_span(
                summary_id=summary_id,
                source_material_id=material.id,
                start_quote=span.start_quote,
                end_quote=span.end_quote,
                span_start=resolved.start,
                span_end=resolved.end,
                method=resolved.method,
                score=resolved.score,
                position=position,
            )
            position += 1

    @staticmethod
    def _duration_ms(started: float) -> int:
        return int((perf_counter() - started) * 1000)

    async def _write_audit(
        self,
        *,
        status: str,
        run_slug: str,
        module_slug: str,
        objective_slug: str,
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
            entity_type="course_objective",
            entity_id=f"{run_slug}/{module_slug}/{objective_slug}",
            model=model if model is not None else self._model,
            label=PIPELINE_NAME,
            rendered_prompt=rendered_prompt,
            input_json=input_json,
            output_config_json=MATERIAL_INDEXING_OUTPUT_CONFIG,
            raw_output=raw_output,
            parsed_output_json=parsed_output,
            validation_error=validation_error,
            status=status,
            duration_ms=duration_ms,
        )
