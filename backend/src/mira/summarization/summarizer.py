"""Pipeline: extract structured learning evidence from session transcripts."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from mira.learning.mentor_tools import _module_started
from mira.learning.testout_rubric import build_testout_rubric
from mira.llm.anthropic_client import AnthropicClient
from mira.personas.prompt_loader import PromptLoader
from mira.storage.base import Message
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository, HiddenTestRun
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.manager_analytics_repository import (
    ManagerConcernEventInput,
    ManagerAnalyticsRepository,
    ManagerConcernFlagInput,
)
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from pydantic import BaseModel, Field, ValidationError

if TYPE_CHECKING:
    from mira.manager.profile_service import ManagerProfileService
    from mira.storage.config_repository import ConfigRepository

_MODEL_CONFIG_KEY = "summarizer_model"
_MANAGER_PIPELINES_CONFIG_KEY = "manager_pipelines_enabled"

_TRUTHY_CONFIG_VALUES = {"1", "true", "yes", "on"}

logger = logging.getLogger(__name__)

_MANAGER_ANALYTICS_MAX_TOKENS = 2048
_EVIDENCE_EXTRACTION_MAX_TOKENS = 4096
LEARNING_EVIDENCE_PIPELINE_NAME = "learning_evidence_extraction"

# Per-field char cap for free-form blobs fed into the extraction prompt (code
# snapshots, hidden-test stdout/stderr). These can be arbitrarily large and add
# no evidence value past the relevant lines, so we keep the head and tail and
# elide the middle. ~2000 chars ≈ 500 tokens.
_EVIDENCE_FIELD_CHAR_CAP = 2000


def _truncate_blob(text: str | None, cap: int = _EVIDENCE_FIELD_CHAR_CAP) -> str | None:
    """Trim a large free-form blob to ``cap`` chars, keeping head and tail."""
    if text is None or len(text) <= cap:
        return text
    head = cap * 2 // 3
    tail = cap - head
    omitted = len(text) - head - tail
    return f"{text[:head]}\n…[{omitted} chars elided]…\n{text[-tail:]}"

# Sentinel passed as the user turn to the summarization LLM calls.
_USER_TURN = "Generate the profile now."

# Popup ("mentor") deliberately excluded — see .scratch/in_progress/pedagogical_model.md
_ELIGIBLE_MANAGER_ANALYTICS_KINDS = {"student", "pair_coder", "mentor_standalone", "broken_code"}

_SCENARIO_DESCRIPTIONS: dict[str, str] = {
    "student": (
        "The HUMAN USER is playing the role of a teaching assistant or explainer. "
        "The AI PERSONA is playing the role of a confused student asking questions. "
        "Even if the HUMAN USER's explanations contain errors, those are USER_ERRORs. "
        "Even if the AI PERSONA asks insightful questions or expresses skepticism, "
        "those are role-playing behaviors — not the AI's genuine understanding."
    ),
    "pair_coder": (
        "The HUMAN USER and the AI PERSONA are pair coding together. "
        "Errors made by the HUMAN USER are USER_ERRORs. "
        "Deliberate mistakes introduced by the AI PERSONA are PERSONA_ERRORs."
    ),
    "mentor_standalone": (
        "The HUMAN USER is a student receiving mentorship and guidance. "
        "The AI PERSONA is a genuine academic mentor — not playing a pedagogical "
        "role and not introducing deliberate errors. "
        "There are no PERSONA_ERRORs in mentor sessions."
    ),
    "broken_code": (
        "The HUMAN USER is a student diagnosing and fixing a deliberately planted "
        "bug. The AI PERSONA is a debugging coach that knows the answer key but "
        "never reveals it; persona hints are not USER evidence. The [DIAGNOSIS] "
        "message is the student's own structured claim about intent, fault, and "
        "fix — treat its correctness (against the exercise notes) as primary "
        "evidence. Hidden-test passes are functional signals only; a sound "
        "diagnosis in the student's words is required for mastery."
    ),
    "mentor": (
        "The HUMAN USER is a student mid-exercise who paused to ask the AI PERSONA "
        "for clarification. The AI PERSONA is a constrained mentor whose role is "
        "bounded by the parent exercise's context. There are no PERSONA_ERRORs "
        "in popup sessions. Evidence here is help-seeking signal — be conservative "
        "with `mastered`; a student who needed help on a topic and then explained "
        "it back has at best `partial` mastery of that topic at this point in time."
    ),
    "testout": (
        "The HUMAN USER is a student attempting to TEST OUT of a single objective. "
        "The AI PERSONA is a strict assessor that asks questions but never teaches, "
        "hints, or supplies answers — persona statements are never USER evidence. "
        "Only credit `mastered` when the HUMAN USER independently demonstrates every "
        "success criterion with clear, unaided reasoning or working code. Anything "
        "less is `partial`: a test-out requires unambiguous, complete demonstration."
    ),
}

# Test-out (assessor) sessions use a stricter extraction prompt than the general one.
TESTOUT_EVIDENCE_PROMPT = "extract_testout_evidence"
GENERAL_EVIDENCE_PROMPT = "extract_learning_evidence"

# Every conditional section the general-evidence prompt declares. The call site
# owns this set; a test asserts it equals the prompt's declared sections so an
# orphaned block (declared but never selected) or a stale flag is caught.
EVIDENCE_SECTION_KEYS = frozenset(
    {
        "kind_mentor_standalone",
        "ta_completion",
        "popup_evidence",
        "prior_events",
        "prior_notes",
    }
)


def _evidence_sections(input_json: dict) -> set[str]:
    """Task-specific sections of the general-evidence prompt that apply to this
    session, derived from the already-assembled extraction context so the prompt
    is never rendered missing a section it needs (or carrying one it doesn't)."""
    sections: set[str] = set()
    if input_json.get("session_kind") == "mentor_standalone":
        sections.add("kind_mentor_standalone")
    if input_json.get("ta_topics"):
        sections.add("ta_completion")
    if input_json.get("mentor_popup_evidence"):
        sections.add("popup_evidence")
    if input_json.get("prior_events"):
        sections.add("prior_events")
    if (
        input_json.get("prior_anchors")
        or input_json.get("prior_freeform_observations")
        or input_json.get("prior_open_threads")
    ):
        sections.add("prior_notes")
    return sections

_DEFAULT_SCENARIO_DESCRIPTION = (
    "The HUMAN USER is the student whose learning we are tracking. "
    "The AI PERSONA is playing a role in the exercise."
)

_OBJECTIVE_STATUS_ENUM = [
    "mastered",
    "partial",
    "misconception",
    "struggling",
    "not_observed",
    "insufficient_evidence",
]
_CONFIDENCE_ENUM = ["low", "medium", "high"]
_TA_COMPONENT_STATUS_ENUM = ["addressed", "not_known", "unresolved"]
_EVIDENCE_KIND_ENUM = [
    "student_statement",
    "student_code",
    "student_action",
    "hidden_test",
    "completion_signal",
    "not_observed",
]

LEARNING_EVIDENCE_OUTPUT_CONFIG: dict = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "exercise_outcome": {
                    "type": "object",
                    "properties": {
                        "status": {
                            "type": "string",
                            "enum": [
                                "completed",
                                "abandoned",
                                "in_progress",
                                "not_applicable",
                                "insufficient_evidence",
                            ],
                        },
                        "rationale": {"type": "string", "minLength": 1},
                    },
                    "required": ["status", "rationale"],
                    "additionalProperties": False,
                },
                "objective_evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "objective_slug": {"type": "string", "minLength": 1},
                            "criterion_uid": {"type": ["string", "null"]},
                            "status": {"type": "string", "enum": _OBJECTIVE_STATUS_ENUM},
                            "evidence_kind": {"type": "string", "enum": _EVIDENCE_KIND_ENUM},
                            "evidence_excerpt": {"type": "string", "minLength": 1},
                            "interpretation": {"type": "string", "minLength": 1},
                            "confidence": {"type": "string", "enum": _CONFIDENCE_ENUM},
                        },
                        "required": [
                            "objective_slug",
                            "criterion_uid",
                            "status",
                            "evidence_kind",
                            "evidence_excerpt",
                            "interpretation",
                            "confidence",
                        ],
                        "additionalProperties": False,
                    },
                },
                "misconceptions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "objective_slug": {"type": ["string", "null"]},
                            "criterion_uid": {"type": ["string", "null"]},
                            "evidence_kind": {"type": "string", "enum": _EVIDENCE_KIND_ENUM},
                            "evidence_excerpt": {"type": "string", "minLength": 1},
                            "interpretation": {"type": "string", "minLength": 1},
                            "confidence": {"type": "string", "enum": _CONFIDENCE_ENUM},
                        },
                        "required": [
                            "objective_slug",
                            "criterion_uid",
                            "evidence_kind",
                            "evidence_excerpt",
                            "interpretation",
                            "confidence",
                        ],
                        "additionalProperties": False,
                    },
                },
                "resolved_misconceptions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "misconception_id": {"type": "string", "minLength": 1},
                            "evidence_excerpt": {"type": "string", "minLength": 1},
                            "interpretation": {"type": "string", "minLength": 1},
                        },
                        "required": [
                            "misconception_id",
                            "evidence_excerpt",
                            "interpretation",
                        ],
                        "additionalProperties": False,
                    },
                },
                "freeform_observations": {"type": "array", "items": {"type": "string"}},
                "anchors": {"type": "array", "items": {"type": "string"}},
                "open_threads": {"type": "array", "items": {"type": "string"}},
                "ta_topic_completion": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "topic_uid": {"type": "string", "minLength": 1},
                            "status": {
                                "type": "string",
                                "enum": ["complete", "incomplete", "insufficient_evidence"],
                            },
                            "rationale": {"type": "string", "minLength": 1},
                            "components": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "objective_slug": {"type": "string", "minLength": 1},
                                        "component": {"type": "string", "minLength": 1},
                                        "status": {"type": "string", "enum": _TA_COMPONENT_STATUS_ENUM},
                                        "evidence_excerpt": {"type": "string", "minLength": 1},
                                        "interpretation": {"type": "string", "minLength": 1},
                                        "confidence": {"type": "string", "enum": _CONFIDENCE_ENUM},
                                    },
                                    "required": [
                                        "objective_slug",
                                        "component",
                                        "status",
                                        "evidence_excerpt",
                                        "interpretation",
                                        "confidence",
                                    ],
                                    "additionalProperties": False,
                                },
                            },
                        },
                        "required": ["topic_uid", "status", "rationale", "components"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": [
                "exercise_outcome",
                "objective_evidence",
                "freeform_observations",
                "anchors",
                "open_threads",
            ],
            "additionalProperties": False,
        },
    }
}


class ExtractedObjectiveEvidence(BaseModel):
    objective_slug: str = Field(min_length=1)
    criterion_uid: str | None = None
    status: Literal[
        "mastered",
        "partial",
        "misconception",
        "struggling",
        "not_observed",
        "insufficient_evidence",
    ]
    evidence_kind: Literal[
        "student_statement",
        "student_code",
        "student_action",
        "hidden_test",
        "completion_signal",
        "not_observed",
    ]
    evidence_excerpt: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)
    confidence: Literal["low", "medium", "high"]
    # True when the student's demonstration was scaffolded by the mentor's
    # explanation in the same exchange (mentor-standalone sessions only). Guided
    # mastery is capped at `partial` until unassisted reinforcement, mirroring the
    # popup-assisted gate. Ignored for non-mentor session kinds.
    guided: bool = False


class ExtractedMisconception(BaseModel):
    """A student belief gap, recorded as the source-of-truth misconception event.

    Linked to an in-scope objective via ``objective_slug`` when one fits, else
    ``None`` (free-floating). ``criterion_uid`` is an optional context tag only —
    it does NOT drive criterion mastery.
    """

    objective_slug: str | None = None
    criterion_uid: str | None = None
    evidence_kind: Literal[
        "student_statement",
        "student_code",
        "student_action",
        "hidden_test",
        "completion_signal",
        "not_observed",
    ]
    evidence_excerpt: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)
    confidence: Literal["low", "medium", "high"]


class ExtractedMisconceptionResolution(BaseModel):
    """Evidence the student no longer holds a previously-open misconception,
    referencing it by the id supplied in ``prior_open_misconceptions``."""

    misconception_id: str = Field(min_length=1)
    evidence_excerpt: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)


class ExtractedExerciseOutcome(BaseModel):
    status: Literal[
        "completed",
        "abandoned",
        "in_progress",
        "not_applicable",
        "insufficient_evidence",
    ]
    rationale: str = Field(min_length=1)


class ExtractedTaTopicComponentCompletion(BaseModel):
    objective_slug: str = Field(min_length=1)
    component: str = Field(min_length=1)
    status: Literal["addressed", "not_known", "unresolved"]
    evidence_excerpt: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)
    confidence: Literal["low", "medium", "high"]


class ExtractedTaTopicCompletion(BaseModel):
    topic_uid: str = Field(min_length=1)
    status: Literal["complete", "incomplete", "insufficient_evidence"]
    rationale: str = Field(min_length=1)
    components: list[ExtractedTaTopicComponentCompletion] = Field(default_factory=list)


class ExtractedLearningEvidence(BaseModel):
    exercise_outcome: ExtractedExerciseOutcome
    objective_evidence: list[ExtractedObjectiveEvidence]
    misconceptions: list[ExtractedMisconception] = Field(default_factory=list)
    resolved_misconceptions: list[ExtractedMisconceptionResolution] = Field(
        default_factory=list
    )
    freeform_observations: list[str] = Field(default_factory=list)
    anchors: list[str] = Field(default_factory=list)
    open_threads: list[str] = Field(default_factory=list)
    ta_topic_completion: list[ExtractedTaTopicCompletion] = Field(default_factory=list)


class Summarizer:
    def __init__(
        self,
        *,
        llm: AnthropicClient,
        profile_repo: ProfileRepository,
        prompts_dir: str | Path,
        manager_analytics_repo: ManagerAnalyticsRepository | None = None,
        manager_profile_service: "ManagerProfileService | None" = None,
        evidence_repo: EvidenceRepository | None = None,
        exercise_repo: ExerciseRepository | None = None,
        course_repo: CourseRepository | None = None,
        audit_repo: PipelineAuditRepository | None = None,
        model: str | None = None,
        config_repo: "ConfigRepository | None" = None,
    ) -> None:
        self._llm = llm
        self._profile_repo = profile_repo
        self._manager_analytics_repo = manager_analytics_repo
        self._manager_profile_service = manager_profile_service
        self._evidence_repo = evidence_repo
        self._exercise_repo = exercise_repo
        self._course_repo = course_repo
        self._audit_repo = audit_repo
        self._model = model
        self._config_repo = config_repo
        self._loader = PromptLoader(prompts_dir)

    async def _resolve_model(self) -> str | None:
        if self._config_repo is not None:
            value = await self._config_repo.get(_MODEL_CONFIG_KEY)
            if value:
                return value
        return self._model

    async def _manager_pipelines_enabled(self) -> bool:
        """Whether the manager-focused analytics branch should run.

        Gated by the ``manager_pipelines_enabled`` system config flag (default
        off). The check happens at session-end pipeline time, so toggling the
        flag on only affects sessions whose pipeline fires afterwards — it is
        not retroactive. When no config repo is wired (minimal/legacy
        constructions) we fall back to enabled so the branch stays exercised;
        production always wires the repo, where the seeded default is off.
        """
        if self._config_repo is None:
            return True
        value = await self._config_repo.get(_MANAGER_PIPELINES_CONFIG_KEY)
        return (value or "").strip().lower() in _TRUTHY_CONFIG_VALUES

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run_pipeline(
        self,
        conv_id: str,
        user_id: int,
        persona_name: str,
        messages: list[Message],
        *,
        prior_events: list[dict] | None = None,
    ) -> None:
        """Extract structured evidence and persist a derived Markdown debug summary.

        ``prior_events`` is an optional list of previously-extracted
        evidence events for this conversation (as plain dicts). When the
        caller fires the pipeline incrementally — e.g. after each
        watermark crossing — passing them lets the extractor LLM focus on
        net-new signal instead of re-emitting observations it has already
        captured. Each dict should at minimum carry ``objective_slug``,
        ``status``, ``evidence_excerpt``, ``interpretation``,
        ``confidence``, and ``created_at``.
        """

        count = await self._profile_repo.count_persona_sessions(user_id, persona_name)
        session_id = f"{user_id}_{persona_name}_{count + 1}"
        scenario_description = _SCENARIO_DESCRIPTIONS.get(persona_name, _DEFAULT_SCENARIO_DESCRIPTION)

        extracted, audit = await self.extract_learning_evidence(
            conv_id=conv_id,
            user_id=user_id,
            messages=messages,
            persona_name=persona_name,
            session_id=session_id,
            scenario_description=scenario_description,
            prior_events=prior_events,
        )
        events = await self._persist_learning_evidence(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_id=session_id,
            extracted=extracted,
            audit_id=audit.id if audit is not None else None,
        )
        session_summary = self.render_markdown_debug_summary(
            extracted=extracted,
            session_id=session_id,
            events=events,
        )
        await self._profile_repo.save_session_summary(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_id=session_id,
            summary_text=session_summary,
        )

        await self._maybe_extract_manager_analytics(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_summary=session_summary,
            messages=messages,
        )

    async def extract_learning_evidence(
        self,
        *,
        conv_id: str,
        user_id: str,
        messages: list[Message],
        persona_name: str,
        session_id: str,
        scenario_description: str = _DEFAULT_SCENARIO_DESCRIPTION,
        prior_events: list[dict] | None = None,
    ) -> tuple[ExtractedLearningEvidence, object | None]:
        if self._evidence_repo is None or self._audit_repo is None:
            raise RuntimeError("learning evidence extraction requires evidence and audit repositories")

        started = perf_counter()
        input_json = await self._build_learning_evidence_context(
            conv_id=conv_id,
            user_id=user_id,
            messages=messages,
            persona_name=persona_name,
            session_id=session_id,
            scenario_description=scenario_description,
            prior_events=prior_events,
        )
        is_testout = input_json.get("session_kind") == "testout"
        template = TESTOUT_EVIDENCE_PROMPT if is_testout else GENERAL_EVIDENCE_PROMPT
        rendered_prompt = self._loader.render(
            template,
            sections=None if is_testout else _evidence_sections(input_json),
            input_json=json.dumps(input_json, indent=2, sort_keys=True),
        )
        model = await self._resolve_model()
        raw_output: str | None = None
        parsed_output: dict | None = None
        try:
            raw_output = await self._llm.complete(
                system=rendered_prompt,
                messages=[{"role": "user", "content": _USER_TURN}],
                output_config=LEARNING_EVIDENCE_OUTPUT_CONFIG,
                max_tokens=_EVIDENCE_EXTRACTION_MAX_TOKENS,
                label=f"{LEARNING_EVIDENCE_PIPELINE_NAME}:{persona_name}",
                model=model,
                user_id=user_id,
            )
            parsed_output = json.loads(raw_output.strip())
            extracted = ExtractedLearningEvidence.model_validate(parsed_output)
            self._validate_objective_slugs(extracted, input_json)
            self._normalize_ta_topic_completion(extracted, input_json)
            self._normalize_exercise_outcome_by_kind(extracted, input_json)
        except ValidationError as exc:
            await self._write_learning_evidence_audit(
                status="failed",
                conv_id=conv_id,
                user_id=user_id,
                rendered_prompt=rendered_prompt,
                input_json=input_json,
                raw_output=raw_output,
                parsed_output=parsed_output,
                validation_error=f"validation failed: {exc}",
                duration_ms=self._duration_ms(started),
                model=model,
            )
            raise ValueError("Learning evidence extraction validation failed") from exc
        except Exception as exc:
            await self._write_learning_evidence_audit(
                status="failed",
                conv_id=conv_id,
                user_id=user_id,
                rendered_prompt=rendered_prompt,
                input_json=input_json,
                raw_output=raw_output,
                parsed_output=parsed_output,
                validation_error=str(exc),
                duration_ms=self._duration_ms(started),
                model=model,
            )
            raise

        audit = await self._write_learning_evidence_audit(
            status="succeeded",
            conv_id=conv_id,
            user_id=user_id,
            rendered_prompt=rendered_prompt,
            input_json=input_json,
            raw_output=raw_output,
            parsed_output=parsed_output,
            validation_error=None,
            duration_ms=self._duration_ms(started),
            model=model,
        )
        return extracted, audit

    async def _persist_learning_evidence(
        self,
        *,
        conv_id: str,
        user_id: str,
        persona_name: str,
        session_id: str,
        extracted: ExtractedLearningEvidence,
        audit_id: int | None,
    ):
        if self._evidence_repo is None:
            return []
        session_kind, exercise_id = await self._get_session_metadata(conv_id, fallback_kind="")
        if session_kind == "mentor" and exercise_id is None:
            exercise_id = await self._resolve_exercise_via_parent(conv_id)
        exercise = await self._exercise_repo.get(exercise_id) if self._exercise_repo and exercise_id else None
        is_testout = session_kind == "testout"
        testout_objective = (
            await self._resolve_testout_objective(conv_id) if is_testout else None
        )
        if testout_objective is not None:
            course_run_id = testout_objective.course_run_id
            objective_by_slug = {testout_objective.slug: testout_objective}
        else:
            course_run_id = exercise.course_run_id if exercise is not None else None
            objective_by_slug = await self._objectives_for_exercise(exercise)
        events = []
        is_popup = persona_name == "mentor"
        criterion_cache: dict[str, object] = {}

        def _assistance_context(guided: bool) -> dict:
            """The assistance tag that caps mastery at `partial` for assisted evidence.

            Popup-mentor evidence is always assisted. For a standalone mentor session
            it is per-item: the extractor flags `guided` when the demonstration was
            scaffolded by the mentor in the same exchange.
            """
            if is_popup:
                return {"assistance_context": "mentor_popup"}
            if guided and session_kind == "mentor_standalone":
                return {"assistance_context": "mentor_standalone"}
            return {}

        async def _resolve_criterion_id(uid: str | None, objective) -> int | None:
            """Resolve an extracted criterion_uid to its id, scoped to its objective.

            Unknown/hallucinated uids and uids belonging to a different objective
            resolve to None (recorded as objective-level evidence) rather than
            failing the batch.
            """
            if not uid or self._course_repo is None or objective is None:
                return None
            if uid not in criterion_cache:
                criterion_cache[uid] = await self._course_repo.get_criterion_by_uid(uid)
            crit = criterion_cache[uid]
            return crit.id if crit is not None and crit.objective_id == objective.id else None

        for item in extracted.objective_evidence:
            objective = objective_by_slug.get(item.objective_slug)
            criterion_id = await _resolve_criterion_id(item.criterion_uid, objective)
            status = item.status
            # Strict test-out gate: only high-confidence `mastered` grants the
            # exemption; anything weaker is recorded as `partial` (no test-out).
            if is_testout and status == "mastered" and item.confidence != "high":
                status = "partial"
            events.append(
                await self._evidence_repo.append_event(
                    event_uid=f"ev_{uuid4().hex}",
                    user_id=user_id,
                    course_run_id=course_run_id,
                    objective_id=objective.id if objective is not None else None,
                    criterion_id=criterion_id,
                    exercise_id=exercise_id,
                    conv_id=conv_id,
                    session_id=session_id,
                    status=status,
                    evidence_kind=item.evidence_kind,
                    evidence_excerpt=item.evidence_excerpt,
                    interpretation=item.interpretation,
                    confidence=item.confidence,
                    source_json={
                        "pipeline": LEARNING_EVIDENCE_PIPELINE_NAME,
                        "audit_log_id": audit_id,
                        "objective_slug": item.objective_slug,
                        "criterion_uid": item.criterion_uid,
                        "session_kind": session_kind,
                        "exercise_outcome": extracted.exercise_outcome.model_dump(),
                        **_assistance_context(item.guided),
                        **({"assessment_mode": "test_out"} if is_testout else {}),
                    },
                )
            )

        events.extend(
            await self._persist_misconceptions(
                conv_id=conv_id,
                user_id=user_id,
                session_id=session_id,
                course_run_id=course_run_id,
                exercise_id=exercise_id,
                objective_by_slug=objective_by_slug,
                resolve_criterion_id=_resolve_criterion_id,
                extracted=extracted,
                session_kind=session_kind,
                is_popup=is_popup,
                is_testout=is_testout,
                audit_id=audit_id,
            )
        )

        await self._persist_learning_notes(
            user_id=user_id,
            conv_id=conv_id,
            session_id=session_id,
            course_run_id=course_run_id,
            extracted=extracted,
            audit_id=audit_id,
        )
        for topic in extracted.ta_topic_completion:
            for component in topic.components:
                objective = objective_by_slug.get(component.objective_slug)
                events.append(
                    await self._evidence_repo.append_event(
                        event_uid=f"ev_{uuid4().hex}",
                        user_id=user_id,
                        course_run_id=course_run_id,
                        objective_id=objective.id if objective is not None else None,
                        exercise_id=exercise_id,
                        conv_id=conv_id,
                        session_id=session_id,
                        status=component.status,
                        evidence_kind="completion_signal",
                        evidence_excerpt=component.evidence_excerpt,
                        interpretation=component.interpretation,
                        confidence=component.confidence,
                        source_json={
                            "pipeline": LEARNING_EVIDENCE_PIPELINE_NAME,
                            "audit_log_id": audit_id,
                            "objective_slug": component.objective_slug,
                            "session_kind": session_kind,
                            "ta_topic_uid": topic.topic_uid,
                            "ta_topic_status": topic.status,
                            "ta_topic_rationale": topic.rationale,
                            "expected_component": component.component,
                            "exercise_outcome": extracted.exercise_outcome.model_dump(),
                            **({"assistance_context": "mentor_popup"} if is_popup else {}),
                        },
                    )
                )
        return events

    async def _persist_misconceptions(
        self,
        *,
        conv_id: str,
        user_id: str,
        session_id: str,
        course_run_id: int | None,
        exercise_id: int | None,
        objective_by_slug: dict,
        resolve_criterion_id,
        extracted: ExtractedLearningEvidence,
        session_kind: str,
        is_popup: bool,
        is_testout: bool,
        audit_id: int | None,
    ) -> list:
        """Persist the misconception ledger: new open misconceptions + resolutions.

        Misconceptions are the immutable source of truth (status ``misconception``),
        linked to an in-scope objective when the slug resolves, else free-floating
        (``objective_id`` NULL). A resolution is a ``misconception_resolved`` event
        carrying the open misconception's ``event_uid`` in ``resolves_event_uid``.

        Both writes are idempotent across summary re-runs: new misconceptions are
        deduped by ``(objective_id, interpretation)`` within the conversation, and a
        resolution is skipped when the target is no longer open (a prior pass cleared
        it) or already resolved in this conversation.
        """
        events: list = []
        if self._evidence_repo is None:
            return events

        conv_events = await self._evidence_repo.list_events(
            conv_id=conv_id, user_id=user_id
        )
        seen_misconceptions = {
            (event.objective_id, event.interpretation.strip())
            for event in conv_events
            if event.status == "misconception"
        }
        for item in extracted.misconceptions:
            objective = (
                objective_by_slug.get(item.objective_slug)
                if item.objective_slug
                else None
            )
            objective_id = objective.id if objective is not None else None
            criterion_id = await resolve_criterion_id(item.criterion_uid, objective)
            key = (objective_id, item.interpretation.strip())
            if key in seen_misconceptions:
                continue
            seen_misconceptions.add(key)
            events.append(
                await self._evidence_repo.append_event(
                    event_uid=f"ev_{uuid4().hex}",
                    user_id=user_id,
                    course_run_id=course_run_id,
                    objective_id=objective_id,
                    criterion_id=criterion_id,
                    exercise_id=exercise_id,
                    conv_id=conv_id,
                    session_id=session_id,
                    status="misconception",
                    evidence_kind=item.evidence_kind,
                    evidence_excerpt=item.evidence_excerpt,
                    interpretation=item.interpretation,
                    confidence=item.confidence,
                    source_json={
                        "pipeline": LEARNING_EVIDENCE_PIPELINE_NAME,
                        "audit_log_id": audit_id,
                        "objective_slug": item.objective_slug,
                        "criterion_uid": item.criterion_uid,
                        "session_kind": session_kind,
                        **({"assistance_context": "mentor_popup"} if is_popup else {}),
                        **({"assessment_mode": "test_out"} if is_testout else {}),
                    },
                )
            )

        if extracted.resolved_misconceptions:
            open_by_uid = {
                m.event_uid: m
                for m in await self._evidence_repo.list_open_misconceptions(
                    user_id=user_id
                )
            }
            resolved_this_run: set[str] = set()
            for resolution in extracted.resolved_misconceptions:
                target = open_by_uid.get(resolution.misconception_id)
                # Skip unknown/hallucinated ids and ones already cleared (idempotent).
                if target is None or resolution.misconception_id in resolved_this_run:
                    continue
                resolved_this_run.add(resolution.misconception_id)
                events.append(
                    await self._evidence_repo.append_event(
                        event_uid=f"ev_{uuid4().hex}",
                        user_id=user_id,
                        course_run_id=target.course_run_id,
                        objective_id=target.objective_id,
                        criterion_id=target.criterion_id,
                        exercise_id=exercise_id,
                        conv_id=conv_id,
                        session_id=session_id,
                        status="misconception_resolved",
                        evidence_kind="student_statement",
                        evidence_excerpt=resolution.evidence_excerpt,
                        interpretation=resolution.interpretation,
                        confidence="high",
                        resolves_event_uid=resolution.misconception_id,
                        source_json={
                            "pipeline": LEARNING_EVIDENCE_PIPELINE_NAME,
                            "audit_log_id": audit_id,
                            "session_kind": session_kind,
                            **({"assessment_mode": "test_out"} if is_testout else {}),
                        },
                    )
                )
        return events

    async def _persist_learning_notes(
        self,
        *,
        user_id: str,
        conv_id: str,
        session_id: str,
        course_run_id: int | None,
        extracted: ExtractedLearningEvidence,
        audit_id: int | None,
    ) -> None:
        """Promote off-rubric signal (anchors, open threads) into queryable
        course-run-scoped ``student_learning_notes``.

        Misconceptions are NOT notes — they are the misconception-event ledger
        (see ``_persist_misconceptions``). Deduplicated by body against existing
        active notes of the same kind so incremental re-runs don't pile up repeats.
        """
        if self._evidence_repo is None:
            return
        existing = await self._evidence_repo.list_learning_notes(user_id=user_id)
        seen = {(note.kind, note.body) for note in existing}

        async def _add(kind: str, body: str, *, objective_id: int | None = None,
                       evidence_excerpt: str | None = None) -> None:
            body = body.strip()
            if not body or (kind, body) in seen:
                return
            seen.add((kind, body))
            await self._evidence_repo.create_learning_note(
                note_uid=f"note_{uuid4().hex}",
                user_id=user_id,
                kind=kind,
                body=body,
                course_run_id=course_run_id,
                objective_id=objective_id,
                evidence_excerpt=evidence_excerpt,
                conv_id=conv_id,
                session_id=session_id,
                source_json={"pipeline": LEARNING_EVIDENCE_PIPELINE_NAME, "audit_log_id": audit_id},
            )

        for anchor in extracted.anchors:
            await _add("anchor", anchor)
        for thread in extracted.open_threads:
            await _add("open_thread", thread)

    @staticmethod
    def render_markdown_debug_summary(
        *,
        extracted: ExtractedLearningEvidence,
        session_id: str,
        events: list | None = None,
    ) -> str:
        lines = [
            f"# Learning Evidence Debug Summary: {session_id}",
            "",
            "## Exercise Outcome",
            f"- Status: {extracted.exercise_outcome.status}",
            f"- Rationale: {extracted.exercise_outcome.rationale}",
            "",
            "## Objective Evidence",
        ]
        event_uids = [getattr(event, "event_uid", None) for event in events or []]
        for index, item in enumerate(extracted.objective_evidence):
            suffix = f" ({event_uids[index]})" if index < len(event_uids) and event_uids[index] else ""
            lines.extend([
                f"- `{item.objective_slug}`: {item.status}{suffix}",
                f"  - Evidence: {item.evidence_excerpt}",
                f"  - Interpretation: {item.interpretation}",
                f"  - Confidence: {item.confidence}",
            ])
        if not extracted.objective_evidence:
            lines.append("- None.")
        for title, values in (
            ("Freeform Observations", extracted.freeform_observations),
            ("Anchors", extracted.anchors),
            ("Open Threads", extracted.open_threads),
        ):
            lines.extend(["", f"## {title}"])
            lines.extend(f"- {value}" for value in values) if values else lines.append("- None.")
        lines.extend(["", "## TA Topic Completion"])
        if extracted.ta_topic_completion:
            for topic in extracted.ta_topic_completion:
                lines.append(f"- `{topic.topic_uid}`: {topic.status} — {topic.rationale}")
                for component in topic.components:
                    lines.append(
                        f"  - `{component.objective_slug}` {component.status}: {component.component}"
                    )
        else:
            lines.append("- None.")
        return "\n".join(lines)

    async def _maybe_extract_manager_analytics(
        self,
        *,
        conv_id: str,
        user_id: str,
        persona_name: str,
        session_summary: str,
        messages: list[Message],
    ) -> None:
        if self._manager_analytics_repo is None:
            return
        if not await self._manager_pipelines_enabled():
            return

        try:
            session_kind, exercise_id = await self._get_session_metadata(
                conv_id, fallback_kind=persona_name
            )
            if session_kind not in _ELIGIBLE_MANAGER_ANALYTICS_KINDS:
                return

            extracted = await self.extract_manager_insights(
                conv_id=conv_id,
                session_kind=session_kind,
                persona_name=persona_name,
                exercise_id=exercise_id,
                scenario_description=_SCENARIO_DESCRIPTIONS.get(
                    persona_name, _DEFAULT_SCENARIO_DESCRIPTION
                ),
                session_summary=session_summary,
                messages=messages,
                user_id=user_id,
            )
            await self._manager_analytics_repo.upsert_session_insight(
                conv_id=conv_id,
                user_id=user_id,
                session_kind=session_kind,
                exercise_id=exercise_id,
                summary_text=session_summary,
                exercise_outcome=extracted["exercise_outcome"],
                effectiveness=extracted["effectiveness"],
                difficulty_topics=extracted["difficulty_topics"],
                topic_progress=extracted.get("topic_progress", []),
                concerns=extracted["concerns"],
                support_recommendations=extracted.get("support_recommendations", []),
                engagement_signals=extracted["engagement_signals"],
                extraction_version=2,
            )
            concern_events = extracted.get("concern_events")
            if concern_events is None:
                concern_events = [
                    {"event_type": "opened", **flag}
                    for flag in extracted.get("concern_flags", [])
                ]
            await self._manager_analytics_repo.apply_concern_events(
                user_id=user_id,
                conv_id=conv_id,
                exercise_id=exercise_id,
                events=[
                    ManagerConcernEventInput(
                        event_type=event["event_type"],
                        category=event["category"],
                        severity=event["severity"],
                        description=event["description"],
                        evidence_excerpt=event["evidence_excerpt"],
                        topic=event.get("topic"),
                    )
                    for event in concern_events
                ],
            )
            await self._manager_analytics_repo.replace_concern_flags(
                conv_id,
                [
                    ManagerConcernFlagInput(
                        user_id=user_id,
                        conv_id=conv_id,
                        exercise_id=exercise_id,
                        category=event["category"],
                        severity=event["severity"],
                        description=event["description"],
                        evidence_excerpt=event["evidence_excerpt"],
                    )
                    for event in concern_events
                    if event.get("event_type") in {"opened", "reinforced"}
                ],
            )
            if self._manager_profile_service is not None:
                insight = await self._manager_analytics_repo.get_session_insight(conv_id)
                if insight is not None:
                    await self._manager_profile_service.update_student_profile(
                        user_id=user_id,
                        insight=insight,
                    )
        except Exception:
            logger.exception("manager analytics extraction failed for conv_id=%s", conv_id)

    async def extract_manager_insights(
        self,
        *,
        conv_id: str,
        session_kind: str,
        persona_name: str,
        exercise_id: int | None,
        session_summary: str,
        messages: list[Message],
        scenario_description: str = _DEFAULT_SCENARIO_DESCRIPTION,
        user_id: int | None = None,
    ) -> dict:
        transcript = self._format_transcript(messages)
        hidden_test_context = await self._format_hidden_test_context(conv_id)
        system = self._loader.render(
            "extract_manager_insights",
            conv_id=conv_id,
            session_kind=session_kind,
            persona_name=persona_name,
            exercise_id=str(exercise_id) if exercise_id is not None else "none",
            scenario_description=scenario_description,
            session_summary=session_summary,
            conversation=transcript,
            hidden_test_context=hidden_test_context,
        )
        response = await self._llm.complete(
            system=system,
            messages=[{"role": "user", "content": _USER_TURN}],
            output_config=self._manager_analytics_output_config(conv_id),
            max_tokens=_MANAGER_ANALYTICS_MAX_TOKENS,
            label=f"manager_analytics:{session_kind}",
            model=await self._resolve_model(),
            user_id=user_id,
        )
        return json.loads(response.strip())

    async def _get_session_metadata(
        self, conv_id: str, *, fallback_kind: str
    ) -> tuple[str, int | None]:
        meta = await self._profile_repo.get_session_kind_and_exercise(conv_id)
        if meta is None:
            return fallback_kind, None
        kind, exercise_id = meta
        return (kind or fallback_kind), exercise_id

    async def _resolve_exercise_via_parent(self, conv_id: str) -> int | None:
        """For popup mentor sessions, exercise_id lives on the parent row."""
        return await self._profile_repo.get_parent_exercise_id(conv_id)

    async def _resolve_testout_objective(self, conv_id: str):
        """The objective a test-out (assessor) session is assessing, or None.

        Test-out sessions have no exercise, so evidence anchors to this single
        objective (and its course run) instead of the exercise's objective set.
        """
        if self._course_repo is None:
            return None
        objective_id = await self._profile_repo.get_session_testout_objective_id(conv_id)
        if objective_id is None:
            return None
        return await self._course_repo.get_objective(objective_id)

    async def _load_popup_evidence_for_parent(self, parent_conv_id: str) -> list[dict]:
        """Return popup-derived events emitted during child popup sessions of this parent."""
        return await self._profile_repo.list_popup_evidence_for_parent(parent_conv_id)

    async def _format_hidden_test_context(self, conv_id: str) -> str:
        if self._evidence_repo is None:
            return "_No hidden test runs available._"
        runs = await self._evidence_repo.list_hidden_test_runs(conv_id=conv_id)
        if not runs:
            return "_No hidden test runs available._"
        return "\n\n".join(self._format_hidden_test_run(run) for run in runs)

    async def _build_learning_evidence_context(
        self,
        *,
        conv_id: str,
        user_id: str,
        messages: list[Message],
        persona_name: str,
        session_id: str,
        scenario_description: str,
        prior_events: list[dict] | None = None,
    ) -> dict:
        session_kind, exercise_id = await self._get_session_metadata(conv_id, fallback_kind=persona_name)
        if session_kind == "mentor" and exercise_id is None:
            exercise_id = await self._resolve_exercise_via_parent(conv_id)
        exercise = await self._exercise_repo.get(exercise_id) if self._exercise_repo and exercise_id else None
        snapshot = await self._get_code_snapshot(conv_id)
        hidden_runs = (
            await self._evidence_repo.list_hidden_test_runs(conv_id=conv_id)
            if self._evidence_repo is not None
            else []
        )
        testout_objective = (
            await self._resolve_testout_objective(conv_id)
            if session_kind == "testout"
            else None
        )
        if testout_objective is not None:
            primary = {testout_objective.slug: testout_objective}
            secondary: dict[str, object] = {}
        elif session_kind == "mentor_standalone" and exercise is None:
            # A flagged mentor session has no exercise; assess against the student's
            # active rubric, scoped to any objectives the mentor named when flagging.
            named_slugs = await self._profile_repo.get_session_learning_signal_slugs(conv_id)
            primary, secondary = await self._objectives_for_mentor_standalone(
                user_id, named_slugs
            )
        else:
            primary, secondary = await self._tiered_objectives_for_exercise(exercise)
        mentor_popup_evidence: list[dict] = []
        if session_kind != "mentor":
            mentor_popup_evidence = await self._load_popup_evidence_for_parent(conv_id)
        course_materials = []
        course_run = None
        module = None
        if self._course_repo is not None and exercise is not None and exercise.course_run_id is not None:
            course_run = await self._course_repo.get_run(exercise.course_run_id)
            if exercise.module_id is not None:
                module = await self._course_repo.get_module(exercise.module_id)
            materials = await self._course_repo.list_materials(exercise.course_run_id)
            # Material bodies are intentionally omitted: the extraction maps
            # evidence to objectives (which carry their own success criteria),
            # not to raw material prose. Including every module material body
            # added ~17K tokens per run for no evidence value.
            course_materials = [
                {
                    "slug": material.slug,
                    "title": material.title,
                    "content_type": material.content_type,
                }
                for material in materials
                if exercise.module_id is None or material.module_id == exercise.module_id
            ]
        all_objectives = {**primary, **secondary}
        # Test-out scores only what still blocks the objective's mastery: unmastered
        # criteria (each with its criterion_uid so the extractor can score per
        # criterion) plus active linked misconceptions. Already-mastered criteria are
        # omitted; their prior events still carry the roll-up to `mastered`.
        testout_criteria: list[dict] = []
        testout_misconceptions: list[dict] = []
        if (
            testout_objective is not None
            and self._course_repo is not None
            and self._evidence_repo is not None
        ):
            rubric = await build_testout_rubric(
                user_id=user_id,
                objective=testout_objective,
                course_repo=self._course_repo,
                evidence_repo=self._evidence_repo,
            )
            testout_criteria = [
                {"criterion_uid": c.criterion_uid, "label": c.label, "description": c.description}
                for c in rubric.criteria
            ]
            testout_misconceptions = [
                {"id": m.event_uid, "text": m.interpretation}
                for m in rubric.misconceptions
            ]
            if rubric.fell_back:
                # A non-mastered objective should always expose a blocking criterion or
                # misconception; an empty rubric is a data-integrity bug. Surface it.
                logger.error(
                    "Test-out rubric for objective %s (conv %s, user %s) had no unmastered "
                    "criteria or linked misconceptions; fell back to the full visible rubric.",
                    testout_objective.slug, conv_id, user_id,
                )
                if self._manager_analytics_repo is not None:
                    await self._manager_analytics_repo.record_concern(
                        user_id=str(user_id),
                        category="data_integrity",
                        topic=f"testout:{testout_objective.slug}",
                        description=(
                            f"Test-out for objective '{testout_objective.slug}' by user {user_id} "
                            "had no unmastered criteria or linked misconceptions to assess — rubric "
                            "assembly fell back to the full criteria list. A non-mastered objective "
                            "should always expose a blocking criterion or misconception; investigate "
                            "the objective's criteria and the student's criterion states."
                        ),
                        conv_id=conv_id,
                    )
        # Per-exercise criterion selection ({slug: [criterion_uid]}). When an
        # exercise targets a subset of an objective's criteria, only those are fed
        # to the extractor; an empty/absent selection means the whole rubric.
        selected_uids_by_slug = (
            self._decode_json_object(exercise.objective_criteria_uids_json)
            if exercise is not None
            else {}
        )
        criteria_by_objective_id: dict[int, list] = {}
        if self._course_repo is not None:
            for objective in all_objectives.values():
                criteria = await self._course_repo.list_criteria_for_objective(objective.id)
                selected = selected_uids_by_slug.get(objective.slug)
                if selected:
                    selected_set = set(selected)
                    criteria = [c for c in criteria if c.criterion_uid in selected_set]
                criteria_by_objective_id[objective.id] = criteria

        def _obj_ctx(objective) -> dict:
            return self._objective_context(
                objective, exercise, criteria_by_objective_id.get(objective.id)
            )

        prior_anchors, prior_freeform, prior_open_threads = (
            await self._prior_summary_lists(conv_id)
        )
        prior_open_misconceptions = await self._prior_open_misconceptions(
            user_id=user_id, in_scope=all_objectives
        )
        return {
            "conv_id": conv_id,
            "user_id": user_id,
            "session_id": session_id,
            "session_kind": session_kind,
            "persona_name": persona_name,
            "scenario_context": scenario_description,
            "transcript": self._format_transcript(messages),
            "exercise": self._exercise_context(exercise),
            "ta_topics": Summarizer._decode_json_array(exercise.ta_topics_json) if exercise is not None else [],
            "primary_objectives": [_obj_ctx(o) for o in primary.values()],
            "secondary_objectives": [_obj_ctx(o) for o in secondary.values()],
            "objectives": [_obj_ctx(o) for o in all_objectives.values()],
            "testout_criteria": testout_criteria,
            "testout_misconceptions": testout_misconceptions,
            "completion_criteria": exercise.completion_criteria if exercise is not None else None,
            "code_snapshot": {
                "language": snapshot[0],
                "content": _truncate_blob(snapshot[1]),
            } if snapshot is not None else None,
            "hidden_test_runs": [self._hidden_test_context(run) for run in hidden_runs],
            "course_context": {
                "course_run": asdict(course_run) if course_run is not None else None,
                "module": asdict(module) if module is not None else None,
                "materials": course_materials,
            },
            "prior_events": list(prior_events or []),
            "prior_anchors": prior_anchors,
            "prior_freeform_observations": prior_freeform,
            "prior_open_threads": prior_open_threads,
            "prior_open_misconceptions": prior_open_misconceptions,
            "mentor_popup_evidence": mentor_popup_evidence,
        }

    async def _prior_open_misconceptions(
        self, *, user_id: str, in_scope: dict
    ) -> list[dict]:
        """Open misconceptions the extractor may resolve this pass.

        Covers in-scope objectives plus free-floating (objective-less)
        misconceptions; each carries its ``id`` (event_uid) so the extractor can
        reference it in ``resolved_misconceptions``. Out-of-scope objectives are
        omitted to keep the prompt bounded.
        """
        if self._evidence_repo is None:
            return []
        id_to_slug = {obj.id: obj.slug for obj in in_scope.values()}
        open_mcs = await self._evidence_repo.list_open_misconceptions(user_id=user_id)
        result: list[dict] = []
        for mc in open_mcs:
            if mc.objective_id is not None and mc.objective_id not in id_to_slug:
                continue
            result.append(
                {
                    "id": mc.event_uid,
                    "objective_slug": id_to_slug.get(mc.objective_id),
                    "text": mc.interpretation,
                }
            )
        return result

    async def _prior_summary_lists(
        self, conv_id: str
    ) -> tuple[list[str], list[str], list[str]]:
        """Union of anchors / freeform observations / open threads emitted by
        earlier extraction passes for this conversation.

        Sourced from the structured ``parsed_output_json`` already persisted in
        ``pipeline_audit_logs`` — these three lists live only in the rendered
        markdown otherwise, so without feeding them back a re-run has no memory
        of them and re-emits duplicates. Accumulated across *all* prior passes
        (each pass only emits net-new items), deduped by exact text.
        """
        anchors: list[str] = []
        freeform: list[str] = []
        threads: list[str] = []
        if self._audit_repo is None:
            return anchors, freeform, threads
        logs = await self._audit_repo.list_logs(
            pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME, conv_id=conv_id
        )
        seen: dict[str, set[str]] = {"a": set(), "f": set(), "t": set()}
        for log in logs:
            out = log.parsed_output_json
            if not isinstance(out, dict):
                continue
            for key, dst, bucket in (
                ("anchors", anchors, "a"),
                ("freeform_observations", freeform, "f"),
                ("open_threads", threads, "t"),
            ):
                for item in out.get(key) or []:
                    if isinstance(item, str) and item not in seen[bucket]:
                        seen[bucket].add(item)
                        dst.append(item)
        return anchors, freeform, threads

    async def _get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        return await self._profile_repo.get_session_code_snapshot(conv_id)

    async def _tiered_objectives_for_exercise(
        self, exercise
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Return (primary_by_slug, secondary_by_slug).

        Primary: approved objectives directly linked to the exercise.
        Secondary: all other approved objectives from earlier or current modules
                   in the same course run (excluded when exercise has no module_id).
        """
        if self._course_repo is None or exercise is None or exercise.course_run_id is None:
            return {}, {}
        all_objectives = await self._course_repo.list_objectives(exercise.course_run_id)
        approved = [o for o in all_objectives if o.status == "approved"]
        primary_slugs = set(self._decode_json_list(exercise.objective_ids_json))
        primary = {o.slug: o for o in approved if o.slug in primary_slugs}
        if exercise.module_id is None:
            return primary, {}
        current_module = await self._course_repo.get_module(exercise.module_id)
        if current_module is None:
            return primary, {}
        secondary: dict[str, object] = {}
        for obj in approved:
            if obj.slug in primary_slugs or obj.module_id is None:
                continue
            obj_module = await self._course_repo.get_module(obj.module_id)
            if obj_module is not None and obj_module.position <= current_module.position:
                secondary[obj.slug] = obj
        return primary, secondary

    async def _resolve_student_course_run_id(self, user_id: str) -> int | None:
        """The student's most recent course run, derived from their evidence events.

        A mentor-standalone session carries no exercise to name a run, so we infer it
        from the student's learning evidence (the same source
        ``LearningStateService.student_course_run_slugs`` uses). Events are ordered
        oldest-first, so we scan from the end for the latest run the student has signal
        in. Returns None for a student with no evidence yet (nothing to assess against).
        """
        if self._evidence_repo is None:
            return None
        events = await self._evidence_repo.list_events(user_id=user_id)
        for event in reversed(events):
            if event.course_run_id is not None:
                return event.course_run_id
        return None

    async def _active_objectives_for_run(self, run_id: int) -> dict[str, object]:
        """Approved, non-excluded objectives in started modules for a course run.

        The mentor-standalone analogue of ``_tiered_objectives_for_exercise``: a mentor
        session has no exercise, so the assessable set is the student's currently-active
        rubric — the same selection the mentor's ``get_objectives_overview`` tool used to
        pick the slugs it may have flagged (see ``mentor_tools.build_objective_entries``).
        """
        if self._course_repo is None:
            return {}
        objectives = await self._course_repo.list_objectives(run_id)
        module_starts = {
            m.id: m.starts_at for m in await self._course_repo.list_modules(run_id)
        }
        now = datetime.now(timezone.utc)
        active: dict[str, object] = {}
        for obj in objectives:
            if obj.status != "approved" or getattr(obj, "practice_excluded", False):
                continue
            if obj.module_id is not None and not _module_started(
                module_starts.get(obj.module_id), now
            ):
                continue
            active[obj.slug] = obj
        return active

    async def _objectives_for_mentor_standalone(
        self, user_id: str, named_slugs: list[str]
    ) -> tuple[dict[str, object], dict[str, object]]:
        """(primary, secondary) for a flagged mentor-standalone session.

        Resolves the student's active rubric, then scopes to the objective slugs the
        mentor named when flagging (``primary`` = those, ``secondary`` = {}). When the
        mentor named none, the whole active rubric is the primary set. There is no
        exercise, so there is no primary/secondary tiering to mirror.
        """
        run_id = await self._resolve_student_course_run_id(user_id)
        if run_id is None:
            return {}, {}
        active = await self._active_objectives_for_run(run_id)
        if named_slugs:
            scoped = {slug: active[slug] for slug in named_slugs if slug in active}
            return scoped, {}
        return active, {}

    async def _objectives_for_exercise(self, exercise) -> dict[str, object]:
        primary, secondary = await self._tiered_objectives_for_exercise(exercise)
        return {**primary, **secondary}

    @staticmethod
    def _exercise_context(exercise) -> dict | None:
        if exercise is None:
            return None
        return {
            "id": exercise.id,
            "slug": exercise.slug,
            "title": exercise.title,
            "kind": exercise.kind,
            "description": exercise.description,
            "topics": exercise.topics,
            "ta_topics": Summarizer._decode_json_array(exercise.ta_topics_json),
            "manager_prompt": exercise.manager_prompt,
            "starter_code_language": exercise.starter_code_language,
            "starter_code": exercise.starter_code,
            "objective_slugs": Summarizer._decode_json_list(exercise.objective_ids_json),
            "objective_success_criteria": Summarizer._decode_json_object(
                exercise.objective_success_criteria_json
            ),
            "completion_criteria": exercise.completion_criteria,
            "has_hidden_tests": bool(exercise.hidden_tests),
        }

    @staticmethod
    def _objective_context(objective, exercise, criteria: list | None = None) -> dict:
        success_by_slug = (
            Summarizer._decode_json_object(exercise.objective_success_criteria_json)
            if exercise is not None
            else {}
        )
        return {
            "slug": objective.slug,
            "label": objective.label,
            "description": objective.description,
            "approved_success_criteria": objective.success_criteria,
            "exercise_success_criteria": success_by_slug.get(objective.slug, []),
            # The manager's structured mastery rubric. Tag each evidence item with
            # the matching criterion_uid; off-rubric signal omits it. Hidden
            # criteria are included for scoring (this is a pipeline worker, not a
            # persona) — never surface them to students.
            "criteria": [
                {
                    "criterion_uid": c.criterion_uid,
                    "label": c.label,
                    "description": c.description,
                }
                for c in (criteria or [])
            ],
        }

    @staticmethod
    def _hidden_test_context(run: HiddenTestRun) -> dict:
        return {
            "run_uid": run.run_uid,
            "status": run.status,
            "exit_code": run.exit_code,
            "stdout": _truncate_blob(run.stdout),
            "stderr": _truncate_blob(run.stderr),
            "created_at": run.created_at,
            "code_snapshot": _truncate_blob(run.code_snapshot),
        }

    @staticmethod
    def _validate_objective_slugs(extracted: ExtractedLearningEvidence, input_json: dict) -> None:
        known = {objective["slug"] for objective in input_json.get("objectives", [])}
        unknown = sorted(
            {
                item.objective_slug
                for item in extracted.objective_evidence
                if item.objective_slug not in known
            }
            | {
                component.objective_slug
                for topic in extracted.ta_topic_completion
                for component in topic.components
                if component.objective_slug not in known
            }
        )
        if unknown:
            raise ValueError(f"unknown objective_slug(s): {', '.join(unknown)}")

    @staticmethod
    def _normalize_exercise_outcome_by_kind(
        extracted: ExtractedLearningEvidence,
        input_json: dict,
    ) -> None:
        """Anchor `exercise_outcome` to each kind's natural completion signal.

        Completion is an axis distinct from objective mastery. For coding
        exercises (pair_coding, broken_code) the hard signal is the hidden tests:
        a `completed` verdict requires the latest hidden-test run to have passed,
        so a failing/absent run caps the outcome at `in_progress`. TA office-hours
        completion is handled separately by ``_normalize_ta_topic_completion``;
        exercises without hidden tests keep the extractor's verdict.
        """
        exercise = input_json.get("exercise") or {}
        kind = exercise.get("kind")
        if kind not in {"pair_coding", "broken_code"}:
            return
        if not exercise.get("has_hidden_tests"):
            return
        runs = input_json.get("hidden_test_runs") or []
        latest_passed = bool(runs) and runs[-1].get("status") == "passed"
        if not latest_passed and extracted.exercise_outcome.status == "completed":
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="in_progress",
                rationale=(
                    "Hidden tests have not passed, so the exercise task is not yet "
                    "complete (mastery of objectives is tracked separately)."
                ),
            )

    @staticmethod
    def _normalize_ta_topic_completion(
        extracted: ExtractedLearningEvidence,
        input_json: dict,
    ) -> None:
        configured_topics = {
            str(topic.get("uid") or "").strip(): topic
            for topic in input_json.get("ta_topics", [])
            if isinstance(topic, dict) and str(topic.get("uid") or "").strip()
        }
        if not configured_topics:
            return
        unknown_topics = sorted(
            {
                topic.topic_uid
                for topic in extracted.ta_topic_completion
                if topic.topic_uid not in configured_topics
            }
        )
        if unknown_topics:
            raise ValueError(f"unknown ta_topic uid(s): {', '.join(unknown_topics)}")

        normalized: list[ExtractedTaTopicCompletion] = []
        for topic in extracted.ta_topic_completion:
            configured = configured_topics[topic.topic_uid]
            expected_components = [
                component for component in configured.get("expected_components", [])
                if isinstance(component, dict)
            ]
            extracted_by_key = {
                (
                    component.objective_slug.strip(),
                    component.component.strip(),
                ): component
                for component in topic.components
            }
            components: list[ExtractedTaTopicComponentCompletion] = []
            for expected in expected_components:
                objective_slug = str(expected.get("objective_slug") or "").strip()
                component_text = str(expected.get("component") or "").strip()
                if not objective_slug or not component_text:
                    continue
                component = extracted_by_key.get((objective_slug, component_text))
                if component is None:
                    component = ExtractedTaTopicComponentCompletion(
                        objective_slug=objective_slug,
                        component=component_text,
                        status="unresolved",
                        evidence_excerpt="No direct evidence for this expected component.",
                        interpretation="The session did not resolve this expected component.",
                        confidence="medium",
                    )
                components.append(component)
            topic.components = components
            topic.status = (
                "complete"
                if components and all(component.status in {"addressed", "not_known"} for component in components)
                else "incomplete"
            )
            normalized.append(topic)
        extracted.ta_topic_completion = normalized
        if not normalized:
            if extracted.exercise_outcome.status == "completed":
                extracted.exercise_outcome = ExtractedExerciseOutcome(
                    status="in_progress",
                    rationale=(
                        "TA office-hours completion requires per-topic component "
                        "evidence, but no topic completion was extracted."
                    ),
                )
            return
        if all(topic.status == "complete" for topic in normalized):
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="completed",
                rationale="Every assessed TA topic component was addressed or marked not_known.",
            )
        elif extracted.exercise_outcome.status == "completed":
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="in_progress",
                rationale="One or more assessed TA topic components remains unresolved.",
            )

    async def _write_learning_evidence_audit(
        self,
        *,
        status: str,
        conv_id: str,
        user_id: str,
        rendered_prompt: str,
        input_json: dict,
        raw_output: str | None,
        parsed_output: dict | None,
        validation_error: str | None,
        duration_ms: int,
        model: str | None = None,
    ):
        if self._audit_repo is None:
            return None
        return await self._audit_repo.create_log(
            audit_uid=f"aud_{uuid4().hex}",
            pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME,
            entity_type="session",
            entity_id=conv_id,
            conv_id=conv_id,
            user_id=user_id,
            model=model if model is not None else self._model,
            label=LEARNING_EVIDENCE_PIPELINE_NAME,
            rendered_prompt=rendered_prompt,
            input_json=input_json,
            output_config_json=LEARNING_EVIDENCE_OUTPUT_CONFIG,
            raw_output=raw_output,
            parsed_output_json=parsed_output,
            validation_error=validation_error,
            status=status,
            duration_ms=duration_ms,
        )

    @staticmethod
    def _duration_ms(started: float) -> int:
        return int((perf_counter() - started) * 1000)

    @staticmethod
    def _decode_json_list(value: str | None) -> list[str]:
        if not value:
            return []
        decoded = json.loads(value)
        return [str(item) for item in decoded] if isinstance(decoded, list) else []

    @staticmethod
    def _decode_json_array(value: str | None) -> list:
        if not value:
            return []
        decoded = json.loads(value)
        return decoded if isinstance(decoded, list) else []

    @staticmethod
    def _decode_json_object(value: str | None) -> dict:
        if not value:
            return {}
        decoded = json.loads(value)
        return decoded if isinstance(decoded, dict) else {}

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _format_hidden_test_run(run: HiddenTestRun) -> str:
        parts = [
            f"- run_uid: {run.run_uid}",
            f"- status: {run.status}",
            f"- exit_code: {run.exit_code}",
        ]
        if run.stdout:
            parts.append("- stdout:\n" + run.stdout)
        if run.stderr:
            parts.append("- stderr:\n" + run.stderr)
        return "\n".join(parts)

    @staticmethod
    def _format_transcript(messages: list[Message]) -> str:
        def _label(role: str) -> str:
            return "HUMAN USER" if role == "user" else "AI PERSONA"

        return "\n\n".join(
            f"{_label(msg.role)}: {msg.content}" for msg in messages if not msg.hidden
        )

    @staticmethod
    def _manager_analytics_output_config(conv_id: str) -> dict:
        category_enum = ["stress", "below_level", "repetition", "self_doubt", "other"]
        severity_enum = ["low", "medium", "high"]
        topic_schema = {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "minLength": 1},
                "evidence_excerpt": {"type": "string", "minLength": 1},
            },
            "required": ["topic", "evidence_excerpt"],
            "additionalProperties": False,
        }
        concern_schema = {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": category_enum},
                "severity": {"type": "string", "enum": severity_enum},
                "description": {"type": "string", "minLength": 1},
                "evidence_excerpt": {"type": "string", "minLength": 1},
            },
            "required": ["category", "severity", "description", "evidence_excerpt"],
            "additionalProperties": False,
        }
        flag_schema = {
            "type": "object",
            "properties": {
                "conv_id": {"type": "string", "const": conv_id},
                "category": {"type": "string", "enum": category_enum},
                "severity": {"type": "string", "enum": severity_enum},
                "description": {"type": "string", "minLength": 1},
                "evidence_excerpt": {"type": "string", "minLength": 1},
            },
            "required": ["conv_id", "category", "severity", "description", "evidence_excerpt"],
            "additionalProperties": False,
        }
        return {
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "exercise_outcome": {
                            "type": "object",
                            "properties": {
                                "status": {
                                    "type": "string",
                                    "enum": [
                                        "completed",
                                        "abandoned",
                                        "in_progress",
                                        "not_applicable",
                                        "insufficient_evidence",
                                    ],
                                },
                                "rationale": {"type": "string"},
                            },
                            "required": ["status", "rationale"],
                            "additionalProperties": False,
                        },
                        "effectiveness": {
                            "type": "object",
                            "properties": {
                                "rating": {
                                    "type": "string",
                                    "enum": [
                                        "effective",
                                        "mixed",
                                        "ineffective",
                                        "insufficient_evidence",
                                    ],
                                },
                                "rationale": {"type": "string"},
                            },
                            "required": ["rating", "rationale"],
                            "additionalProperties": False,
                        },
                        "difficulty_topics": {
                            "type": "array",
                            "items": topic_schema,
                        },
                        "topic_progress": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "topic": {"type": "string", "minLength": 1},
                                    "initial_state": {
                                        "type": "string",
                                        "enum": [
                                            "struggling",
                                            "partial",
                                            "mastered",
                                            "not_observed",
                                            "insufficient_evidence",
                                        ],
                                    },
                                    "end_state": {
                                        "type": "string",
                                        "enum": [
                                            "struggling",
                                            "partial",
                                            "mastered",
                                            "not_observed",
                                            "insufficient_evidence",
                                        ],
                                    },
                                    "improvement": {
                                        "type": "string",
                                        "enum": [
                                            "worsened",
                                            "none",
                                            "some",
                                            "mastered",
                                            "insufficient_evidence",
                                        ],
                                    },
                                    "evidence_excerpt": {"type": "string", "minLength": 1},
                                },
                                "required": [
                                    "topic",
                                    "initial_state",
                                    "end_state",
                                    "improvement",
                                    "evidence_excerpt",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "concerns": {
                            "type": "array",
                            "items": concern_schema,
                        },
                        "support_recommendations": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "topic": {"type": "string"},
                                    "recommendation": {"type": "string", "minLength": 1},
                                    "evidence_excerpt": {"type": "string", "minLength": 1},
                                },
                                "required": ["recommendation", "evidence_excerpt"],
                                "additionalProperties": False,
                            },
                        },
                        "engagement_signals": {
                            "type": "object",
                            "properties": {
                                "level": {
                                    "type": "string",
                                    "enum": [
                                        "high",
                                        "mixed",
                                        "low",
                                        "disengaged",
                                        "insufficient_evidence",
                                    ],
                                },
                                "rationale": {"type": "string"},
                            },
                            "required": ["level", "rationale"],
                            "additionalProperties": False,
                        },
                        "concern_flags": {
                            "type": "array",
                            "items": flag_schema,
                        },
                        "concern_events": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "event_type": {
                                        "type": "string",
                                        "enum": ["opened", "reinforced", "reduced"],
                                    },
                                    "category": {"type": "string", "enum": category_enum},
                                    "topic": {"type": "string"},
                                    "severity": {"type": "string", "enum": severity_enum},
                                    "description": {"type": "string", "minLength": 1},
                                    "evidence_excerpt": {"type": "string", "minLength": 1},
                                },
                                "required": [
                                    "event_type",
                                    "category",
                                    "severity",
                                    "description",
                                    "evidence_excerpt",
                                ],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": [
                        "exercise_outcome",
                        "effectiveness",
                        "difficulty_topics",
                        "topic_progress",
                        "concerns",
                        "support_recommendations",
                        "engagement_signals",
                        "concern_flags",
                        "concern_events",
                    ],
                    "additionalProperties": False,
                },
            }
        }
