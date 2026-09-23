"""Assignment digest pipeline: the section router.

For one assignment, this service makes one LLM call per target (the prompt body, and the
solution body when present). The model walks the document section by section and decides,
per section, whether to preserve the instructor's wording verbatim (task / submission
instructions, where exact wording matters) or compress it to a topic summary (lengthy
motivational background). It also links the assignment to the approved objectives it
assesses. The structured digest replaces the verbatim body in the mentor's context.

This is a pipeline worker — it must not pass ``cache=True``.
"""

from __future__ import annotations

import asyncio
import hashlib
from time import perf_counter
import json
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, ValidationError
from typing import TYPE_CHECKING

from ..llm.service import LLMService
from ..personas.prompt_loader import PromptLoader
from ..storage.course_repository import AssignmentDigest, CourseAssignment, CourseRepository
from ..storage.pipeline_audit_repository import PipelineAuditRepository

if TYPE_CHECKING:
    from ..storage.config_repository import ConfigRepository

PIPELINE_NAME = "course_assignment_indexing"


def assignment_source_hash(body: str | None) -> str:
    """Fingerprint of the text a digest is built from."""
    return hashlib.sha256((body or "").encode("utf-8")).hexdigest()


def digest_is_stale(digest: AssignmentDigest, assignment: CourseAssignment) -> bool:
    """True when the assignment text changed after this digest was built.

    The mentor keeps being served a stale digest until the manager re-indexes —
    most edits are typo fixes that do not warrant a paid re-run — so this only
    drives the manager's re-index prompt. A digest predating the recorded hash
    is never called stale: there is no evidence either way.
    """
    if digest.source_hash is None:
        return False
    body = assignment.prompt_body if digest.target == "prompt" else assignment.solution_body
    return digest.source_hash != assignment_source_hash(body)
_MAX_TOKENS = 8096


ASSIGNMENT_DIGEST_OUTPUT_CONFIG: dict[str, Any] = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "overview": {"type": "string"},
                "assessed_objective_slugs": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "heading": {"type": "string"},
                            "treatment": {
                                "type": "string",
                                "enum": ["verbatim", "summarize"],
                            },
                            "content": {"type": "string"},
                        },
                        "required": ["heading", "treatment", "content"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["overview", "assessed_objective_slugs", "sections"],
            "additionalProperties": False,
        },
    }
}


class DigestSection(BaseModel):
    heading: str = ""
    treatment: Literal["verbatim", "summarize"] = "verbatim"
    content: str = ""


class AssignmentDigestOutput(BaseModel):
    overview: str = ""
    assessed_objective_slugs: list[str] = Field(default_factory=list)
    sections: list[DigestSection] = Field(default_factory=list)


class AssignmentDigestAlreadyRunning(RuntimeError):
    """Raised when a second concurrent indexing call targets the same assignment."""


class AssignmentDigestService:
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
        self._running: set[tuple[str, str]] = set()
        self._running_guard = asyncio.Lock()

    async def _resolve_model(self) -> str:
        # A single deployment-wide quality tier (resolved by LLMService against
        # the active provider) governs model choice; an explicit constructor
        # model still pins it for tests/advanced use.
        return self._model or await self._llm.current_model()

    async def index_assignment(
        self,
        *,
        course_run_slug: str,
        assignment_slug: str,
        triggered_by_user_id: int | None = None,
    ) -> list[AssignmentDigest]:
        run = await self._course_repo.get_run_by_slug(course_run_slug)
        if run is None:
            raise ValueError(f"Course run not found: {course_run_slug}")
        assignment = await self._course_repo.get_assignment_by_slug(run.id, assignment_slug)
        if assignment is None:
            raise ValueError(f"Assignment not found: {assignment_slug}")

        key = (run.slug, assignment.slug)
        await self._mark_running(key)
        try:
            objectives = [
                {"slug": o.slug, "label": o.label}
                for o in await self._course_repo.list_objectives(run.id)
                if o.status == "approved"
            ]
            known_slugs = {o["slug"] for o in objectives}
            targets: list[tuple[str, str]] = [("prompt", assignment.prompt_body or "")]
            if (assignment.solution_body or "").strip():
                targets.append(("solution", assignment.solution_body or ""))

            if len(targets) == 1:
                # The solution was removed since the last index: its old digest
                # would otherwise outlive the text it summarises.
                await self._course_repo.delete_assignment_digest_for_target(
                    assignment.id, "solution"
                )

            created: list[AssignmentDigest] = []
            for target, body in targets:
                if not body.strip():
                    continue
                digest = await self._index_one_target(
                    run=run,
                    assignment=assignment,
                    target=target,
                    body=body,
                    objectives=objectives,
                    known_slugs=known_slugs,
                    triggered_by_user_id=triggered_by_user_id,
                )
                created.append(digest)
            return created
        finally:
            await self._mark_finished(key)

    async def _mark_running(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            if key in self._running:
                raise AssignmentDigestAlreadyRunning(
                    "Assignment indexing is already running for this assignment."
                )
            self._running.add(key)

    async def _mark_finished(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            self._running.discard(key)

    async def _index_one_target(
        self,
        *,
        run,
        assignment,
        target: str,
        body: str,
        objectives: list[dict],
        known_slugs: set[str],
        triggered_by_user_id: int | None,
    ) -> AssignmentDigest:
        input_json = {
            "target": target,
            "assignment": {"slug": assignment.slug, "title": assignment.title},
            "objectives": objectives,
            "body": body,
        }
        rendered_prompt = self._prompts.render(
            "index_assignment",
            input_json=json.dumps(input_json, indent=2, sort_keys=True),
        )
        started = perf_counter()
        model = await self._resolve_model()
        raw_output: str | None = None
        parsed_output: dict[str, Any] | None = None
        try:
            raw_output = await self._llm.complete(
                system=rendered_prompt,
                messages=[{"role": "user", "content": f"Produce the {target} digest."}],
                output_config=ASSIGNMENT_DIGEST_OUTPUT_CONFIG,
                max_tokens=_MAX_TOKENS,
                label=PIPELINE_NAME,
                model=model,
                user_id=triggered_by_user_id,
            )
            parsed_output = json.loads(raw_output.strip())
            parsed = AssignmentDigestOutput.model_validate(parsed_output)
        except ValidationError as exc:
            await self._write_audit(
                status="failed", run=run, assignment=assignment, target=target,
                rendered_prompt=rendered_prompt, input_json=input_json,
                raw_output=raw_output, parsed_output=parsed_output,
                validation_error=f"validation failed: {exc}",
                duration_ms=self._duration_ms(started), model=model,
            )
            raise ValueError("Assignment digest validation failed") from exc
        except Exception as exc:
            await self._write_audit(
                status="failed", run=run, assignment=assignment, target=target,
                rendered_prompt=rendered_prompt, input_json=input_json,
                raw_output=raw_output, parsed_output=parsed_output,
                validation_error=str(exc),
                duration_ms=self._duration_ms(started), model=model,
            )
            raise

        # Drop hallucinated objective slugs but keep the digest — the audit log
        # retains the raw output and the manager can re-attach on review.
        valid_slugs = [s for s in parsed.assessed_objective_slugs if s in known_slugs]
        dropped = sorted(set(parsed.assessed_objective_slugs) - set(valid_slugs))
        validation_error = (
            f"validation warning: dropped unknown objective slugs: {dropped}"
            if dropped else None
        )

        audit = await self._write_audit(
            status="succeeded", run=run, assignment=assignment, target=target,
            rendered_prompt=rendered_prompt, input_json=input_json,
            raw_output=raw_output, parsed_output=parsed_output,
            validation_error=validation_error,
            duration_ms=self._duration_ms(started), model=model,
        )

        return await self._course_repo.create_assignment_digest(
            assignment_id=assignment.id,
            target=target,
            overview=parsed.overview,
            assessed_objective_slugs=valid_slugs,
            sections=[s.model_dump() for s in parsed.sections],
            status="draft",
            audit_log_id=audit.id,
            source_hash=assignment_source_hash(body),
        )

    @staticmethod
    def _duration_ms(started: float) -> int:
        return int((perf_counter() - started) * 1000)

    async def _write_audit(
        self,
        *,
        status: str,
        run,
        assignment,
        target: str,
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
            entity_type="course_assignment",
            entity_id=f"{run.slug}/{assignment.slug}/{target}",
            model=model if model is not None else self._model,
            label=PIPELINE_NAME,
            rendered_prompt=rendered_prompt,
            input_json=input_json,
            output_config_json=ASSIGNMENT_DIGEST_OUTPUT_CONFIG,
            raw_output=raw_output,
            parsed_output_json=parsed_output,
            validation_error=validation_error,
            status=status,
            duration_ms=duration_ms,
        )
