"""Pipeline worker: draft a candidate exercise from targeted objectives.

A single-shot LLM call that turns a manager's choice of exercise kind plus the
objectives and mastery criteria to target into a complete draft exercise. The
draft is returned to the manager's creation form for review and editing — nothing
is persisted here. Like the other pipeline workers (see ``summarization``), this
must **not** use prompt caching.
"""

from __future__ import annotations

import copy
import json
import logging
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from ..execution.base import CodeRunner
from ..execution.hidden_tests import (
    build_hidden_test_script,
    generate_nonce,
    hidden_test_status,
)
from ..llm.service import LLMService
from ..personas.prompt_loader import PromptLoader
from ..storage.course_repository import CourseRepository
from .constants import EXERCISE_FIELD_LIMITS

logger = logging.getLogger(__name__)

DRAFT_PROMPT = "draft_exercise"

# Every conditional section the drafting prompt declares — one per exercise kind,
# plus ``untargeted`` for a draft built from a subject with no objectives. The call
# site selects exactly one ``kind_{kind}`` and adds ``untargeted`` when no objective
# is given; a test asserts this set equals the prompt's declared sections so an
# orphaned or stale block is caught.
DRAFT_SECTION_KEYS = frozenset(
    {
        "kind_ta_office_hours",
        "kind_pair_coding",
        "kind_broken_code",
        "kind_predict_run",
        "untargeted",
    }
)

SUPPORTED_KINDS = frozenset({"ta_office_hours", "pair_coding", "broken_code", "predict_run"})

_DRAFT_MAX_TOKENS = 8192


class DraftError(Exception):
    """Raised when drafting fails (LLM error, or output that won't validate)."""


# --- Per-kind output models (validate the schema-constrained LLM output) ------


class _TaTopicDraft(BaseModel):
    question: str
    # Objectives this topic targets for mastery (a subset of the provided slugs).
    objective_slugs: list[str] = Field(default_factory=list)
    # Free-text answers the AI student must hear to consider the question satisfied.
    # Decoupled from mastery scoring.
    expected_answers: list[str] = Field(default_factory=list)


class _TaDraft(BaseModel):
    title: str
    ta_topics: list[_TaTopicDraft]
    manager_prompt: str | None = None
    completion_criteria: str | None = None
    completion_criterion_uids: list[str] = Field(default_factory=list)


class _PairDraft(BaseModel):
    title: str
    description: str
    mode: str
    focus: str
    starter_code: str
    starter_code_language: str
    manager_prompt: str
    completion_criteria: str | None = None
    completion_criterion_uids: list[str] = Field(default_factory=list)
    hidden_tests: str | None = None


class _BrokenDraft(BaseModel):
    title: str
    description: str | None = None
    starter_code: str
    hidden_tests: str
    intended_behavior: str
    the_bug: str
    the_fix: str
    completion_criteria: str | None = None
    completion_criterion_uids: list[str] = Field(default_factory=list)


class _PredictionItemDraft(BaseModel):
    language: str
    code: str
    question: str | None = None


class _PredictRunDraft(BaseModel):
    title: str
    description: str | None = None
    prediction_items: list[_PredictionItemDraft]
    manager_prompt: str | None = None
    completion_criteria: str | None = None
    completion_criterion_uids: list[str] = Field(default_factory=list)


_KIND_MODELS: dict[str, type[BaseModel]] = {
    "ta_office_hours": _TaDraft,
    "pair_coding": _PairDraft,
    "broken_code": _BrokenDraft,
    "predict_run": _PredictRunDraft,
}


def _nullable_str() -> dict:
    return {"type": ["string", "null"]}


def _uid_array() -> dict:
    # A (possibly empty) list of criterion_uids the drafter selects as the
    # exercise's completion definition. No ``minItems`` — Anthropic structured
    # output forbids ``minItems > 1`` and an empty list is a valid choice.
    return {"type": "array", "items": {"type": "string"}}


_OUTPUT_CONFIGS: dict[str, dict] = {
    "ta_office_hours": {
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1},
                    "ta_topics": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": {
                                "question": {"type": "string", "minLength": 1},
                                "objective_slugs": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {"type": "string", "minLength": 1},
                                },
                                "expected_answers": {
                                    "type": "array",
                                    "minItems": 1,
                                    "items": {"type": "string", "minLength": 1},
                                },
                            },
                            "required": ["question", "objective_slugs", "expected_answers"],
                            "additionalProperties": False,
                        },
                    },
                    "manager_prompt": _nullable_str(),
                    "completion_criteria": _nullable_str(),
                    "completion_criterion_uids": _uid_array(),
                },
                "required": [
                    "title",
                    "ta_topics",
                    "manager_prompt",
                    "completion_criteria",
                    "completion_criterion_uids",
                ],
                "additionalProperties": False,
            },
        }
    },
    "pair_coding": {
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1},
                    "description": {"type": "string", "minLength": 1},
                    "mode": {"type": "string", "enum": ["driver", "navigator"]},
                    "focus": {"type": "string", "enum": ["low", "medium", "high"]},
                    "starter_code": {"type": "string"},
                    "starter_code_language": {"type": "string", "enum": ["python", "bash"]},
                    "manager_prompt": {"type": "string", "minLength": 1},
                    "completion_criteria": _nullable_str(),
                    "completion_criterion_uids": _uid_array(),
                    "hidden_tests": _nullable_str(),
                },
                "required": [
                    "title",
                    "description",
                    "mode",
                    "focus",
                    "starter_code",
                    "starter_code_language",
                    "manager_prompt",
                    "completion_criteria",
                    "completion_criterion_uids",
                    "hidden_tests",
                ],
                "additionalProperties": False,
            },
        }
    },
    "broken_code": {
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1},
                    "description": _nullable_str(),
                    "starter_code": {"type": "string", "minLength": 1},
                    "hidden_tests": {"type": "string", "minLength": 1},
                    "intended_behavior": {"type": "string", "minLength": 1},
                    "the_bug": {"type": "string", "minLength": 1},
                    "the_fix": {"type": "string", "minLength": 1},
                    "completion_criteria": _nullable_str(),
                    "completion_criterion_uids": _uid_array(),
                },
                "required": [
                    "title",
                    "description",
                    "starter_code",
                    "hidden_tests",
                    "intended_behavior",
                    "the_bug",
                    "the_fix",
                    "completion_criteria",
                    "completion_criterion_uids",
                ],
                "additionalProperties": False,
            },
        }
    },
    "predict_run": {
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "minLength": 1},
                    "description": _nullable_str(),
                    "prediction_items": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "properties": {
                                "language": {"type": "string", "enum": ["python", "bash"]},
                                "code": {"type": "string", "minLength": 1},
                                "question": _nullable_str(),
                            },
                            "required": ["language", "code", "question"],
                            "additionalProperties": False,
                        },
                    },
                    "manager_prompt": _nullable_str(),
                    "completion_criteria": _nullable_str(),
                    "completion_criterion_uids": _uid_array(),
                },
                "required": [
                    "title",
                    "description",
                    "prediction_items",
                    "manager_prompt",
                    "completion_criteria",
                    "completion_criterion_uids",
                ],
                "additionalProperties": False,
            },
        }
    },
}


def _output_config(kind: str, *, targeted: bool) -> dict:
    """The kind's structured-output config, relaxed for an untargeted draft.

    A TA topic's ``objective_slugs`` carries ``minItems: 1`` so a targeted draft
    cannot forget its rubric; a draft given no objectives has nothing to put
    there, and the requirement would force it to invent one.
    """
    config = copy.deepcopy(_OUTPUT_CONFIGS[kind])
    if not targeted and kind == "ta_office_hours":
        slugs = config["format"]["schema"]["properties"]["ta_topics"]["items"][
            "properties"
        ]["objective_slugs"]
        slugs.pop("minItems", None)
    return config


class ExerciseDrafter:
    def __init__(
        self,
        *,
        llm: LLMService,
        loader: PromptLoader,
        course_repo: CourseRepository | None = None,
        model: str | None = None,
        runner: CodeRunner | None = None,
    ) -> None:
        self._llm = llm
        self._loader = loader
        self._course_repo = course_repo
        self._model = model
        self._runner = runner

    async def draft(
        self,
        *,
        kind: str,
        course_run_id: int,
        objective_slugs: list[str],
        criterion_uids: dict[str, list[str]] | None = None,
        subject: str | None = None,
        user_id: int | None = None,
    ) -> dict:
        """Resolve objective/criteria details from the course repo, then draft.

        ``criterion_uids`` maps each objective slug to the subset of its mastery
        criteria the exercise should target; an absent/empty list means all of
        that objective's criteria are in scope.
        """
        objectives = await self._resolve_objectives(
            course_run_id=course_run_id,
            objective_slugs=objective_slugs,
            criterion_uids=criterion_uids or {},
        )
        return await self.draft_from_context(
            kind=kind, objectives=objectives, subject=subject, user_id=user_id
        )

    async def _resolve_objectives(
        self,
        *,
        course_run_id: int,
        objective_slugs: list[str],
        criterion_uids: dict[str, list[str]],
    ) -> list[dict]:
        if self._course_repo is None:
            raise DraftError("course repository is not configured")
        resolved: list[dict] = []
        for slug in objective_slugs:
            objective = await self._course_repo.get_objective_by_slug(course_run_id, slug)
            if objective is None:
                raise DraftError(f"unknown objective slug: {slug}")
            criteria = await self._course_repo.list_criteria_for_objective(objective.id)
            wanted = set(criterion_uids.get(slug) or [])
            selected = [c for c in criteria if not wanted or c.criterion_uid in wanted]
            resolved.append(
                {
                    "slug": objective.slug,
                    "label": objective.label,
                    "description": objective.description,
                    "criteria": [
                        {"criterion_uid": c.criterion_uid, "label": c.label, "verb": c.verb}
                        for c in selected
                    ],
                }
            )
        return resolved

    async def draft_from_context(
        self,
        *,
        kind: str,
        objectives: list[dict],
        subject: str | None = None,
        user_id: int | None = None,
    ) -> dict:
        """Render the prompt, call the LLM, validate, and return the draft fields.

        Takes already-resolved objective dicts (``slug``/``label``/``description``
        plus a ``criteria`` list of ``{criterion_uid, label, verb}`` — a criterion is
        one self-contained sentence carried in its label, with no separate
        description), so it works without a course repository — used directly by the
        manual prompt-testing script.
        """
        if kind not in SUPPORTED_KINDS:
            raise DraftError(f"unsupported exercise kind: {kind}")
        targeted = bool(objectives)
        if not targeted and not (subject or "").strip():
            raise DraftError("an objective or a subject is required")

        input_json = {
            "kind": kind,
            "objectives": objectives,
            "subject": (subject or "").strip() or None,
            "field_limits": EXERCISE_FIELD_LIMITS,
        }
        sections = {f"kind_{kind}"}
        if not targeted:
            sections.add("untargeted")
        rendered = self._loader.render(
            DRAFT_PROMPT,
            sections=sections,
            input_json=json.dumps(input_json, indent=2, sort_keys=True),
            verb_evidence_standards=self._loader.load("verb_evidence_standards"),
        )
        try:
            raw = await self._llm.complete(
                system=rendered,
                messages=[{"role": "user", "content": "Draft the exercise now."}],
                output_config=_output_config(kind, targeted=targeted),
                max_tokens=_DRAFT_MAX_TOKENS,
                label=f"exercise_draft:{kind}",
                model=self._model,
                user_id=user_id,
            )
        except Exception as exc:
            logger.error("exercise drafting LLM call failed: %s", exc)
            raise DraftError(f"drafting failed: {exc}") from exc

        try:
            parsed = json.loads(raw.strip())
            model = _KIND_MODELS[kind].model_validate(parsed)
        except (json.JSONDecodeError, ValidationError) as exc:
            logger.error("exercise draft output failed to validate: %s", exc)
            raise DraftError("drafting produced invalid output") from exc

        result: dict[str, Any] = model.model_dump()
        if not targeted:
            # It was given no slugs and no uids, so any it names are invented.
            for topic in result.get("ta_topics") or []:
                topic["objective_slugs"] = []
            if "completion_criterion_uids" in result:
                result["completion_criterion_uids"] = []
        if kind == "broken_code":
            warning = await self._broken_code_integrity_warning(
                starter_code=result["starter_code"], hidden_tests=result["hidden_tests"]
            )
            if warning is not None:
                result["warning"] = warning
        return result

    async def _broken_code_integrity_warning(
        self, *, starter_code: str, hidden_tests: str
    ) -> str | None:
        """Surface a non-blocking warning if the hidden tests pass on the buggy code.

        Mirrors the broken-code integrity check on the create path: a draft whose
        tests already pass has an undetectable bug. Drafting only warns (the
        manager edits before saving); the create endpoint enforces it. Skipped
        when no runner is wired or the verdict is inconclusive.
        """
        if self._runner is None:
            return None
        nonce = generate_nonce()
        script = build_hidden_test_script(starter_code, hidden_tests, "python", nonce=nonce)
        try:
            result = await self._runner.run(script, "python", "")
        except Exception as exc:
            logger.error("broken_code draft integrity check failed to run: %s", exc)
            return None
        if hidden_test_status(result, nonce=nonce) == "passed":
            return (
                "The drafted hidden tests pass on the buggy starter code, so the planted bug is "
                "not detectable. Adjust the bug or the tests before saving — the tests must FAIL "
                "on the starter code and PASS only once it is fixed."
            )
        return None
