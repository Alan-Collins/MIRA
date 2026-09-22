"""Pipeline: extract structured learning evidence from session transcripts."""

from __future__ import annotations

import json
import re
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import TYPE_CHECKING, Any, Literal, get_args
from uuid import uuid4

from mira.learning.mentor_tools import _module_started
from mira.learning.state_service import _status_rank
from mira.learning.testout_rubric import build_testout_rubric
from mira.llm.service import LLMService
from mira.personas.prompt_loader import PromptLoader
from mira.ai_assisted_dev import (
    all_checks_passed,
    first_submission_counts,
    strip_tool_source,
)
from mira.execution.aidev_checks import decode_checks
from mira.exercise.evidence_scope import parse_evidence_scope
from mira.exercise.state_aggregation import has_kind_completion_definition
from mira.predict_run import run_output_item_uid
from mira.storage.base import Message
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository, HiddenTestRun
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from pydantic import BaseModel, Field, ValidationError, model_validator

if TYPE_CHECKING:
    from mira.learning.state_service import LearningStateService
    from mira.storage.config_repository import ConfigRepository


logger = logging.getLogger(__name__)

_EVIDENCE_EXTRACTION_MAX_TOKENS = 4096
LEARNING_EVIDENCE_PIPELINE_NAME = "learning_evidence_extraction"

# Per-field char cap for free-form blobs fed into the extraction prompt (code
# snapshots, hidden-test stdout/stderr). These can be arbitrarily large and add
# no evidence value past the relevant lines, so we keep the head and tail and
# elide the middle. ~2000 chars ≈ 500 tokens.
_EVIDENCE_FIELD_CHAR_CAP = 2000

# Context keys kept for the *readers* of the extraction context but never
# serialized into the prompt. One dict serves three purposes — prompt, audit row,
# slug validation — and `objectives` exists only for the last two: it is the union
# of `primary_objectives` and `secondary_objectives`, which is the tiering the
# prompt reasons in. Sent as well, it put the entire rubric in every call twice
# (29.6k of a 69k-char context on the 21 Sep UAT database, against a 1.6k
# transcript), at the cache-write rate, 2-5 times per session.
PROMPT_OMITTED_CONTEXT_KEYS: frozenset[str] = frozenset({"objectives"})


def _prompt_context(input_json: dict) -> dict:
    """The context as the model sees it: everything the prompt can name.

    Returns a copy — the caller's dict goes on the audit row, where the full
    objective list is what the calibration export renders from.
    """
    return {k: v for k, v in input_json.items() if k not in PROMPT_OMITTED_CONTEXT_KEYS}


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


@dataclass
class EvidenceCall:
    """Everything needed to make — or later finish — one extraction call.

    Serialisable on purpose: the batch path persists this in the job payload and
    reconstitutes it up to 24h later, so it must not hold repositories, model
    objects, or anything else that cannot survive a server restart.
    """

    conv_id: str
    user_id: int
    persona_name: str
    session_id: str
    input_json: dict
    rendered_prompt: str
    model: str

    def to_payload(self) -> dict:
        return {
            "conv_id": self.conv_id,
            "user_id": self.user_id,
            "persona_name": self.persona_name,
            "session_id": self.session_id,
            "input_json": self.input_json,
            "rendered_prompt": self.rendered_prompt,
            "model": self.model,
        }

    @classmethod
    def from_payload(cls, payload: dict) -> "EvidenceCall":
        return cls(
            conv_id=payload["conv_id"],
            user_id=payload["user_id"],
            persona_name=payload["persona_name"],
            session_id=payload["session_id"],
            input_json=payload["input_json"],
            rendered_prompt=payload["rendered_prompt"],
            model=payload["model"],
        )

# Office-hours sessions run under the `student` persona (the AI plays the confused
# student); the *exercise* kind is `ta_office_hours`. Named because the summary
# renderer gates the topic-completion section on it.
_OFFICE_HOURS_PERSONA = "student"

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
    "predict_run": (
        "The HUMAN USER is a student working through short code snippets, one at a "
        "time. For each snippet they commit a written prediction of its output "
        "BEFORE running it (a `[PREDICTION item-N]` message), then run it and see the "
        "real output (a `[RUN OUTPUT item-N]` message). The AI PERSONA is a prediction "
        "coach that never states or hints the outcome pre-run and never confirms or "
        "denies a prediction pre-run — persona statements are never USER evidence. A "
        "correct `[PREDICTION item-N]` that appears BEFORE its matching "
        "`[RUN OUTPUT item-N]` is the pre-reveal commitment `predicts / traces` "
        "requires; the student's post-run reconciliation of what they expected versus "
        "what happened is candidate `explains` evidence, and a confidently wrong "
        "prediction with faulty reasoning is a misconception candidate."
    ),
    "ai_assisted_dev": (
        "The HUMAN USER is a student who holds a written specification the AI "
        "PERSONA has never seen. The student instructs the persona to build a "
        "command-line tool and never sees its source. **The persona wrote the "
        "tool, not the student** — a working tool is never USER evidence of "
        "writing or implementing code. What the student authored is the probe "
        "script (bash: heredocs, command-line arguments, redirection, "
        "conditionals) plus their instructions; those are the only USER-authored "
        "artifacts. Credit `writes / implements` only against that probe script, "
        "never against the tool's behaviour. The persona deliberately resolves "
        "every underspecified point in the cheapest way the student's words "
        "allow, so a tool behaving wrongly is a PERSONA_ERROR by design and "
        "evidence about the student's *specification*, not a USER_ERROR of "
        "implementation. A precise instruction that closes an ambiguity, and a "
        "diagnosis reached by probing a tool the student cannot read, are the "
        "strongest USER evidence in these sessions."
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
        "kind_predict_run",
        "kind_ai_assisted_dev",
        "ta_completion",
        "popup_segments",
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
    if input_json.get("session_kind") == "predict_run":
        sections.add("kind_predict_run")
    if input_json.get("session_kind") == "ai_assisted_dev":
        sections.add("kind_ai_assisted_dev")
    if input_json.get("ta_topics"):
        sections.add("ta_completion")
    if input_json.get("has_popup_segments"):
        sections.add("popup_segments")
    if input_json.get("prior_events"):
        sections.add("prior_events")
    if (
        input_json.get("prior_anchors")
        or input_json.get("prior_freeform_observations")
        or input_json.get("prior_open_threads")
    ):
        sections.add("prior_notes")
    return sections

# Fences around an in-session mentor popup in the rendered transcript. The
# student stepped aside for help and came back; everything between these markers
# happened with a helper who was not the exercise's own persona.
_POPUP_START_MARKER = (
    "--- BEGIN MENTOR POPUP: the HUMAN USER stepped aside to ask an AI MENTOR "
    "for help, then returned to the exercise ---"
)
_POPUP_END_MARKER = "--- END MENTOR POPUP: back to the exercise ---"

_DEFAULT_SCENARIO_DESCRIPTION = (
    "The HUMAN USER is the student whose learning we are tracking. "
    "The AI PERSONA is playing a role in the exercise."
)

# `insufficient_evidence` was retired from this enum: the scale is full evidence ->
# `mastered`, some -> `partial`, none -> `not_observed`, and it had no territory on
# it. In practice the extractor used it as a synonym for `not_observed` (20 of 25
# occurrences in the UAT corpus quote boilerplate about an absent turn), while
# destroying the reporting distinction between "the exercise never reached this
# criterion" and "the student could not show it". It was already rank-0 dead weight
# in the state machine.
#
# Readers still understand it — `learning_evidence_events.status` has no CHECK, so
# legacy rows survive. See `state_service.NON_DOWNGRADING_STATUSES`. Note that
# `exercise_outcome` and `ta_topic_completion` are *separate* enums that keep the
# value, and mean something different by it.
_OBJECTIVE_STATUS_ENUM = [
    "mastered",
    "partial",
    "misconception",
    "struggling",
    "not_observed",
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

# One freeform note: the text plus the scoping the reader needs. `objective_slug`
# is nullable because an anchor is deliberately course-run-level and usually has
# no single objective; open threads and observations usually do.
_NOTE_ARRAY_SCHEMA: dict = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "body": {"type": "string", "minLength": 1},
            "objective_slug": {"type": ["string", "null"]},
            "evidence_excerpt": {"type": ["string", "null"]},
        },
        "required": ["body", "objective_slug", "evidence_excerpt"],
        "additionalProperties": False,
    },
}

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
                            # Nullable for `not_observed` only. Requiring an excerpt
                            # for a finding that asserts *absence* left the model no
                            # valid content, so it quoted whatever human turn existed
                            # — five events in the UAT corpus cite the same unrelated
                            # turn. Every other status asserts presence and still
                            # requires a quote (enforced on the model below).
                            "evidence_excerpt": {"type": ["string", "null"]},
                            "interpretation": {"type": "string", "minLength": 1},
                            "confidence": {"type": "string", "enum": _CONFIDENCE_ENUM},
                            # The mentor scaffolded this demonstration in the same
                            # exchange. Drives the assistance cap in
                            # `LearningStateService`; the prompt has asked for it
                            # all along, but `additionalProperties: False` meant a
                            # model obeying the schema could never send it.
                            "guided": {"type": "boolean"},
                        },
                        "required": [
                            "objective_slug",
                            "criterion_uid",
                            "status",
                            "evidence_kind",
                            "evidence_excerpt",
                            "interpretation",
                            "confidence",
                            "guided",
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
                            # The student revealed this belief and abandoned it in
                            # the same session. `resolved_misconceptions` cannot
                            # express that: it references prior misconceptions by an
                            # id that does not exist yet for one created this pass,
                            # so the model invented one and the resolution was
                            # dropped. Required, like `guided` — a non-required
                            # field under `additionalProperties: false` is one a
                            # model obeying the schema can never send.
                            "resolved_in_session": {"type": "boolean"},
                            "resolution_excerpt": {"type": ["string", "null"]},
                            "resolution_interpretation": {"type": ["string", "null"]},
                        },
                        "required": [
                            "objective_slug",
                            "criterion_uid",
                            "evidence_kind",
                            "evidence_excerpt",
                            "interpretation",
                            "confidence",
                            "resolved_in_session",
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
                # Objects, not bare strings. `_persist_learning_notes` always
                # accepted an objective and an excerpt; the schema gave it nothing
                # to pass, so all 48 notes in the UAT corpus landed with NULL
                # objective_id, criterion_id and evidence_excerpt — and a mentor
                # could not scope 43 open threads to the objective in front of them.
                "freeform_observations": _NOTE_ARRAY_SCHEMA,
                "anchors": _NOTE_ARRAY_SCHEMA,
                "open_threads": _NOTE_ARRAY_SCHEMA,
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
                                        "component": {"type": "string", "minLength": 1},
                                        "status": {"type": "string", "enum": _TA_COMPONENT_STATUS_ENUM},
                                        "evidence_excerpt": {"type": "string", "minLength": 1},
                                        "interpretation": {"type": "string", "minLength": 1},
                                        "confidence": {"type": "string", "enum": _CONFIDENCE_ENUM},
                                    },
                                    "required": [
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
    ]
    evidence_kind: Literal[
        "student_statement",
        "student_code",
        "student_action",
        "hidden_test",
        "completion_signal",
        "not_observed",
    ]
    # None only for `not_observed`, which asserts that nothing is there. See
    # `_excerpt_required_unless_absent` below.
    evidence_excerpt: str | None = None
    interpretation: str = Field(min_length=1)
    confidence: Literal["low", "medium", "high"]
    # True when the student's demonstration was scaffolded by the mentor's
    # explanation in the same exchange (mentor-standalone sessions only). Guided
    # mastery is capped at `partial` until unassisted reinforcement, mirroring the
    # popup-assisted gate. Ignored for non-mentor session kinds.
    guided: bool = False

    @model_validator(mode="after")
    def _excerpt_required_unless_absent(self) -> "ExtractedObjectiveEvidence":
        """Every status that asserts presence must quote something.

        Relaxing the field for `not_observed` is what stops the model quoting an
        unrelated turn to satisfy a required field; letting the relaxation reach
        `mastered` would be the same failure in the other direction — an award
        with nothing behind it.
        """
        if self.status == "not_observed":
            return self
        if not (self.evidence_excerpt or "").strip():
            raise ValueError(
                f"evidence_excerpt is required for status {self.status!r}"
            )
        return self


class ExtractedMisconception(BaseModel):
    """A student belief gap, recorded as the source-of-truth misconception event.

    Linked to an in-scope objective via ``objective_slug`` when one fits, else
    ``None`` (free-floating). ``criterion_uid`` does NOT drive criterion mastery —
    the ``objective_evidence`` status decides that — but it is not inert either: an
    open misconception tagged to a criterion makes that criterion *display* as
    needing work, instead of showing a wrong statement as partial progress. See
    ``mentor_tools.build_objective_entries``.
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
    # The student revealed this belief and abandoned it within the same session.
    # Persisted as the misconception event plus an immediate `misconception_resolved`
    # event against its own event_uid — the only way to express a resolution whose
    # target did not exist when the pass began.
    resolved_in_session: bool = False
    resolution_excerpt: str | None = None
    resolution_interpretation: str | None = None


class ExtractedMisconceptionResolution(BaseModel):
    """Evidence the student no longer holds a previously-open misconception,
    referencing it by the id supplied in ``prior_open_misconceptions``."""

    misconception_id: str = Field(min_length=1)
    evidence_excerpt: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)


class ExtractedNote(BaseModel):
    """One freeform note (anchor, open thread, or observation) with its scoping.

    ``objective_slug`` is optional by design: an anchor is a durable, course-run-level
    fact about the learner and rarely belongs to one objective. Open threads and
    observations usually do, and without the slug a mentor cannot scope them to the
    objective in front of them.
    """

    body: str = Field(min_length=1)
    objective_slug: str | None = None
    evidence_excerpt: str | None = None


# Off-vocabulary statuses worth accepting, and only those with exactly one
# possible target. The extractor sees three status vocabularies in one payload —
# this one, `ta_topic_completion[].status` (complete/incomplete) and
# `objective_evidence[].status` (mastered/partial/not_observed) — and borrows from
# its neighbours: "incomplete" arrived twice in the 21 Sep UAT database, each time
# with a rationale describing a session that ran and did not finish, and each time
# costing a billed extraction and its retry.
#
# Values that could mean two things (`not_started`, `none`, `unknown`,
# `not_observed` — `abandoned` or `insufficient_evidence`?) are deliberately
# absent: a wrong outcome written into a student's profile is worse than a failed
# extraction, which is at least visible.
EXERCISE_OUTCOME_ALIASES: dict[str, str] = {
    "incomplete": "in_progress",
    "complete": "completed",
    "partial": "in_progress",
    "n/a": "not_applicable",
    "na": "not_applicable",
}


class ExtractedExerciseOutcome(BaseModel):
    status: Literal[
        "completed",
        "abandoned",
        "in_progress",
        "not_applicable",
        "insufficient_evidence",
    ]
    rationale: str = Field(min_length=1)

    @model_validator(mode="before")
    @classmethod
    def _coerce_status_alias(cls, data: Any) -> Any:
        """Map a near-miss status onto the enum before the Literal check.

        Case, spacing and hyphens are normalised first and carry no meaning of
        their own ("In Progress"); only then is the alias map consulted. Every
        substitution is logged with what the model actually said, so a new alias
        surfaces in the logs rather than in a cost report.
        """
        if not isinstance(data, dict):
            return data
        raw = data.get("status")
        if not isinstance(raw, str):
            return data
        normalized = re.sub(r"[\s\-]+", "_", raw.strip().lower())
        if normalized in _EXERCISE_OUTCOME_VALUES:
            if normalized != raw:
                data = {**data, "status": normalized}
            return data
        target = EXERCISE_OUTCOME_ALIASES.get(normalized)
        if target is None:
            return data
        logger.warning(
            "coercing off-vocabulary exercise_outcome.status %r to %r", raw, target
        )
        return {**data, "status": target}


_EXERCISE_OUTCOME_VALUES: frozenset[str] = frozenset(
    get_args(ExtractedExerciseOutcome.model_fields["status"].annotation)
)


class ExtractedTaTopicComponentCompletion(BaseModel):
    # The expected-answer text this completion result is for. Named `component` for
    # backward-compatible source_json/debrief keys; it is a free-text answer, not an
    # objective — office-hours completion is decoupled from mastery scoring.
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

    @model_validator(mode="before")
    @classmethod
    def _drop_unresolved_components_without_evidence(cls, data: Any) -> Any:
        """Discard an ``unresolved`` component whose excerpt came back empty.

        There is no excerpt because the student never reached that expected
        answer — the model is right, and it cost three billed extractions in the
        21 Sep UAT database to say so against a ``min_length=1`` field.

        Dropping rather than tolerating a blank, because
        :meth:`Summarizer._normalize_ta_topic_completion` rebuilds this list from
        the exercise's configured expected answers and re-adds whatever is
        missing as ``unresolved`` with a real placeholder excerpt. The component
        therefore comes back intact, the topic status is recomputed from the
        rebuilt list (so nothing is quietly marked complete), and the debrief
        never shows the blank excerpt a relaxed field would have persisted.

        Narrow on purpose: only ``unresolved``. Dropping an ``addressed``
        component would silently downgrade the student, and substituting the
        placeholder would invent evidence for a positive claim — so those keep
        failing, loudly and visibly.
        """
        if not isinstance(data, dict):
            return data
        components = data.get("components")
        if not isinstance(components, list):
            return data
        kept = [
            component
            for component in components
            if not (
                isinstance(component, dict)
                and component.get("status") == "unresolved"
                and not str(component.get("evidence_excerpt") or "").strip()
            )
        ]
        if len(kept) == len(components):
            return data
        logger.warning(
            "dropping %d unresolved ta_topic component(s) with no evidence excerpt "
            "for topic %r",
            len(components) - len(kept),
            data.get("topic_uid"),
        )
        return {**data, "components": kept}


class ExtractedLearningEvidence(BaseModel):
    exercise_outcome: ExtractedExerciseOutcome
    objective_evidence: list[ExtractedObjectiveEvidence]
    misconceptions: list[ExtractedMisconception] = Field(default_factory=list)
    resolved_misconceptions: list[ExtractedMisconceptionResolution] = Field(
        default_factory=list
    )
    freeform_observations: list[ExtractedNote] = Field(default_factory=list)
    anchors: list[ExtractedNote] = Field(default_factory=list)
    open_threads: list[ExtractedNote] = Field(default_factory=list)
    ta_topic_completion: list[ExtractedTaTopicCompletion] = Field(default_factory=list)


class Summarizer:
    def __init__(
        self,
        *,
        llm: LLMService,
        profile_repo: ProfileRepository,
        prompts_dir: str | Path,
        evidence_repo: EvidenceRepository | None = None,
        exercise_repo: ExerciseRepository | None = None,
        course_repo: CourseRepository | None = None,
        audit_repo: PipelineAuditRepository | None = None,
        model: str | None = None,
        config_repo: "ConfigRepository | None" = None,
        state_service: "LearningStateService | None" = None,
    ) -> None:
        self._llm = llm
        self._profile_repo = profile_repo
        self._evidence_repo = evidence_repo
        self._exercise_repo = exercise_repo
        self._course_repo = course_repo
        self._audit_repo = audit_repo
        self._model = model
        self._config_repo = config_repo
        self._state_service = state_service
        self._loader = PromptLoader(prompts_dir)

    async def _resolve_model(self) -> str:
        # A single deployment-wide quality tier (resolved by LLMService against
        # the active provider) governs model choice; an explicit constructor
        # model still pins it for tests/advanced use.
        return self._model or await self._llm.current_model()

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

        An in-session mentor popup is never summarised on its own: its turns are
        spliced into its parent exercise session's pass instead. Refused here as
        well as upstream, because this is the layer that would write the evidence
        — a popup pass sees help with no sight of the work it fed into, and its
        events would be filed against the parent's exercise all the same.
        """
        if persona_name == "mentor":
            logger.debug(
                "summarisation skipped for popup %s; folded into its parent session",
                conv_id,
            )
            return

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
            persona_name=persona_name,
        )
        await self._profile_repo.save_session_summary(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_id=session_id,
            summary_text=session_summary,
        )

    async def prepare_evidence_call(
        self,
        *,
        conv_id: str,
        user_id: str,
        messages: list[Message],
        persona_name: str,
        session_id: str,
        scenario_description: str = _DEFAULT_SCENARIO_DESCRIPTION,
        prior_events: list[dict] | None = None,
    ) -> EvidenceCall:
        """Build the extraction prompt without calling the model.

        Split out so the same prompt can be either sent immediately
        (``extract_learning_evidence``) or deferred to a batch and finished hours
        later by ``finalize_evidence`` — the two paths must send byte-identical
        prompts or batched sessions would be summarised differently from live ones.
        """
        if self._evidence_repo is None or self._audit_repo is None:
            raise RuntimeError("learning evidence extraction requires evidence and audit repositories")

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
            input_json=json.dumps(_prompt_context(input_json), indent=2, sort_keys=True),
            verb_evidence_standards=self._loader.load("verb_evidence_standards"),
        )
        return EvidenceCall(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_id=session_id,
            input_json=input_json,
            rendered_prompt=rendered_prompt,
            model=await self._resolve_model(),
        )

    def evidence_llm_kwargs(self, call: EvidenceCall) -> dict:
        """The ``LLMService.complete`` kwargs for an extraction call.

        One definition, used by the live path and by the batch request builder.
        """
        return {
            "system": call.rendered_prompt,
            "messages": [{"role": "user", "content": _USER_TURN}],
            "output_config": LEARNING_EVIDENCE_OUTPUT_CONFIG,
            "max_tokens": _EVIDENCE_EXTRACTION_MAX_TOKENS,
            "label": f"{LEARNING_EVIDENCE_PIPELINE_NAME}:{call.persona_name}",
            "model": call.model,
            "user_id": call.user_id,
        }

    async def finalize_evidence(
        self,
        call: EvidenceCall,
        raw_output: str | None,
        *,
        messages: list[Message],
        started: float | None = None,
    ) -> tuple[ExtractedLearningEvidence, object | None]:
        """Parse, validate and normalise a completed extraction, writing the audit row.

        Shared by the live and batch paths; ``raw_output`` is whatever the model
        returned, however it got here.
        """
        conv_id = call.conv_id
        user_id = call.user_id
        input_json = call.input_json
        rendered_prompt = call.rendered_prompt
        model = call.model
        if started is None:
            started = perf_counter()
        parsed_output: dict | None = None
        try:
            if raw_output is None:
                raise ValueError("no output returned for evidence extraction")
            parsed_output = json.loads(raw_output.strip())
            extracted = ExtractedLearningEvidence.model_validate(parsed_output)
            self._validate_objective_slugs(extracted, input_json)
            self._normalize_ta_topic_completion(extracted, input_json)
            self._normalize_exercise_outcome_by_kind(extracted, input_json)
            self._normalize_predict_run_completion(extracted, input_json, messages)
            self._normalize_ai_assisted_dev_completion(extracted, input_json, messages)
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

    # ------------------------------------------------------------------
    # Batch path: the same pipeline, split around a provider-side wait
    # ------------------------------------------------------------------

    async def prepare_batch_submission(
        self,
        conv_id: str,
        user_id: int,
        persona_name: str,
        messages: list[Message],
        *,
        prior_events: list[dict] | None = None,
    ) -> tuple[dict, dict]:
        """Build one deferred extraction: ``(llm_kwargs, payload)``.

        The payload carries everything ``apply_batch_result`` needs to finish the
        pipeline hours later, including the transcript — the session may have
        moved on (or the server restarted) by the time results land, so nothing
        may be re-derived from live state.
        """
        count = await self._profile_repo.count_persona_sessions(user_id, persona_name)
        session_id = f"{user_id}_{persona_name}_{count + 1}"
        call = await self.prepare_evidence_call(
            conv_id=conv_id,
            user_id=user_id,
            messages=messages,
            persona_name=persona_name,
            session_id=session_id,
            scenario_description=_SCENARIO_DESCRIPTIONS.get(
                persona_name, _DEFAULT_SCENARIO_DESCRIPTION
            ),
            prior_events=prior_events,
        )
        payload = {
            "call": call.to_payload(),
            # Only the fields the normalisers read; the full transcript already
            # lives inside the rendered prompt.
            "messages": [
                {"role": m.role, "content": m.content, "ts": m.ts, "id": m.id}
                for m in messages
            ],
        }
        return self.evidence_llm_kwargs(call), payload

    async def apply_batch_result(self, payload: dict, raw_output: str | None) -> None:
        """Finish a deferred extraction from its batch result.

        Identical to the tail of ``run_pipeline`` — the only difference between a
        batched and a live summary is how long the model call took.
        """
        call = EvidenceCall.from_payload(payload["call"])
        messages = [
            Message(role=m["role"], content=m["content"], ts=m.get("ts", ""), id=m.get("id", 0))
            for m in payload.get("messages", [])
        ]
        extracted, audit = await self.finalize_evidence(call, raw_output, messages=messages)
        events = await self._persist_learning_evidence(
            conv_id=call.conv_id,
            user_id=call.user_id,
            persona_name=call.persona_name,
            session_id=call.session_id,
            extracted=extracted,
            audit_id=audit.id if audit is not None else None,
        )
        session_summary = self.render_markdown_debug_summary(
            extracted=extracted,
            session_id=call.session_id,
            events=events,
            persona_name=call.persona_name,
        )
        await self._profile_repo.save_session_summary(
            conv_id=call.conv_id,
            user_id=call.user_id,
            persona_name=call.persona_name,
            session_id=call.session_id,
            summary_text=session_summary,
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
        """Run the extraction now, in-line. The batch path calls the same two
        halves with a wait in between."""
        started = perf_counter()
        call = await self.prepare_evidence_call(
            conv_id=conv_id,
            user_id=user_id,
            messages=messages,
            persona_name=persona_name,
            session_id=session_id,
            scenario_description=scenario_description,
            prior_events=prior_events,
        )
        raw_output: str | None = None
        try:
            raw_output = await self._llm.complete(**self.evidence_llm_kwargs(call))
        except Exception as exc:
            await self._write_learning_evidence_audit(
                status="failed",
                conv_id=conv_id,
                user_id=user_id,
                rendered_prompt=call.rendered_prompt,
                input_json=call.input_json,
                raw_output=raw_output,
                parsed_output=None,
                validation_error=str(exc),
                duration_ms=self._duration_ms(started),
                model=call.model,
            )
            raise
        return await self.finalize_evidence(
            call, raw_output, messages=messages, started=started
        )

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
        exercise = await self._exercise_repo.get(exercise_id) if self._exercise_repo and exercise_id else None
        # Whether this session's transcript carried popup segments, which is what
        # makes a `guided` item popup-assisted rather than mentor-chat-assisted.
        has_popup_segments = bool(
            await self._profile_repo.list_popup_messages_for_parent(conv_id)
        )
        is_testout = session_kind == "testout"
        testout_objective = (
            await self._resolve_testout_objective(conv_id) if is_testout else None
        )
        course_run_id, primary, secondary = await self._evidence_scope(
            conv_id=conv_id,
            user_id=user_id,
            session_kind=session_kind,
            exercise=exercise,
            testout_objective=testout_objective,
        )
        objective_by_slug = {**primary, **secondary}
        events = []
        criterion_cache: dict[str, object] = {}

        def _assistance_context(guided: bool) -> dict:
            """The assistance tag that caps mastery at `partial` for assisted evidence.

            Per item, from the extractor's own `guided` flag, in both places a
            mentor can help: a standalone mentor chat, and an in-session popup
            whose turns are spliced into this session's transcript. It used to be
            per *conversation* for popups — every event from the popup's separate
            pass was assisted by definition — which could only ever be a blanket
            judgement, since that pass never saw the exercise the help fed into.
            """
            if not guided:
                return {}
            if has_popup_segments:
                return {"assistance_context": "mentor_popup"}
            if session_kind == "mentor_standalone":
                return {"assistance_context": "mentor_standalone"}
            return {}

        # Identifiers the extractor emitted that we could not resolve back to a row.
        # Refusing to fail the batch over one is right; being silent about it is not
        # — a fabricated uid carrying `mastered` used to disappear with no counter,
        # log line or audit field recording that anything had happened. The two
        # criterion buckets stay separate because only the first indicates a bug:
        # a cross-objective uid is correct behaviour with an invisible outcome.
        unresolved: dict[str, list[str]] = {
            "unknown_criterion_uids": [],
            "cross_objective_criterion_uids": [],
            "unknown_objective_slugs": [],
        }

        def _note_unresolved(bucket: str, value: str) -> None:
            if value in unresolved[bucket]:
                return
            unresolved[bucket].append(value)
            logger.warning(
                "learning evidence: unresolved %s %r in conv_id=%s (user_id=%s)",
                bucket,
                value,
                conv_id,
                user_id,
            )

        async def _resolve_criterion_id(uid: str | None, objective) -> int | None:
            """Resolve an extracted criterion_uid to its id, scoped to its objective.

            Unknown/hallucinated uids and uids belonging to a different objective
            resolve to None (recorded as objective-level evidence) rather than
            failing the batch. Both are tallied — see ``unresolved`` above.
            """
            if not uid or self._course_repo is None or objective is None:
                return None
            if uid not in criterion_cache:
                criterion_cache[uid] = await self._course_repo.get_criterion_by_uid(uid)
            crit = criterion_cache[uid]
            if crit is None:
                _note_unresolved("unknown_criterion_uids", uid)
                return None
            if crit.objective_id != objective.id:
                _note_unresolved("cross_objective_criterion_uids", uid)
                return None
            return crit.id

        # Criterion-linked completion: when the exercise names a subset of its
        # targeted criteria as its completion definition, MIRA (not the LLM)
        # decides the outcome, deterministically. Done here — before the events
        # are persisted — so every event emitted this pass carries the
        # authoritative outcome in ``source_json.exercise_outcome``.
        await self._apply_criterion_linked_completion(
            exercise=exercise,
            conv_id=conv_id,
            extracted=extracted,
            objective_by_slug=objective_by_slug,
            resolve_criterion_id=_resolve_criterion_id,
            criterion_cache=criterion_cache,
        )

        for item in extracted.objective_evidence:
            objective = objective_by_slug.get(item.objective_slug)
            if objective is None and item.objective_slug:
                _note_unresolved("unknown_objective_slugs", item.objective_slug)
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
                    # The column is NOT NULL; a `not_observed` item may legitimately
                    # carry no excerpt (see `ExtractedObjectiveEvidence`). Empty
                    # string, matching the ai_assisted_dev fallback event below.
                    evidence_excerpt=item.evidence_excerpt or "",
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
            objective_by_slug=objective_by_slug,
        )
        for topic in extracted.ta_topic_completion:
            for component in topic.components:
                # Completion signals are decoupled from mastery: no objective/criterion
                # linkage, so the criterion-based objective roll-up ignores them (they
                # drive only the per-topic completion flag and the debrief view).
                events.append(
                    await self._evidence_repo.append_event(
                        event_uid=f"ev_{uuid4().hex}",
                        user_id=user_id,
                        course_run_id=course_run_id,
                        objective_id=None,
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
                            "session_kind": session_kind,
                            "ta_topic_uid": topic.topic_uid,
                            "ta_topic_status": topic.status,
                            "ta_topic_rationale": topic.rationale,
                            "expected_component": component.component,
                            "exercise_outcome": extracted.exercise_outcome.model_dump(),
                        },
                    )
                )

        if (
            exercise is not None
            and not is_testout
            and session_kind not in ("mentor", "mentor_standalone")
            and has_kind_completion_definition(exercise)
            and not any(
                isinstance(e.source_json, dict) and "exercise_outcome" in e.source_json
                for e in events
            )
        ):
            # The assessed verdict is read back off `source_json.exercise_outcome`
            # (state_aggregation._latest_outcome_status), and every carrier above
            # is tied to an objective. An exercise may target no objective at all,
            # and a session that shows nothing against its observed scope then
            # wrote no events — so its card read "none" forever however many
            # hidden tests or checks had passed. One unlinked event closes that.
            # Gated on the same per-kind completion definition the read side
            # consults, so it only ever carries a verdict the kind's normalizer
            # has already anchored (hidden tests, prediction items, the
            # `[CHECKS p/t]` breadcrumb) — never the extractor's bare narrative.
            events.append(
                await self._evidence_repo.append_event(
                    event_uid=f"ev_{uuid4().hex}",
                    user_id=user_id,
                    course_run_id=course_run_id,
                    objective_id=None,
                    criterion_id=None,
                    exercise_id=exercise_id,
                    conv_id=conv_id,
                    session_id=session_id,
                    # Mastery-neutral by construction: this says the tool works,
                    # not that the student demonstrated anything. `not_observed`
                    # ranks 0, so even a caller that ignored the null criterion
                    # could not lift a roll-up with it.
                    status="not_observed",
                    evidence_kind="completion_signal",
                    evidence_excerpt="",
                    interpretation=extracted.exercise_outcome.rationale,
                    confidence="high",
                    source_json={
                        "pipeline": LEARNING_EVIDENCE_PIPELINE_NAME,
                        "audit_log_id": audit_id,
                        "session_kind": session_kind,
                        "exercise_outcome": extracted.exercise_outcome.model_dump(),
                    },
                )
            )
        # Present-but-empty on a clean pass, so a zero is distinguishable from a run
        # that predates the counting. Best-effort: an audit write must never be the
        # thing that loses a batch of successfully persisted evidence.
        if audit_id is not None and self._audit_repo is not None:
            try:
                await self._audit_repo.record_unresolved_ids(audit_id, unresolved)
            except Exception as exc:  # pragma: no cover - defensive
                logger.warning("could not record unresolved-id tally: %s", exc)
        await self._project_derived_state(events)
        return events

    async def _project_derived_state(self, events: list) -> None:
        """Roll the just-written evidence up into the derived state cache.

        ``learning_evidence_events`` is append-only, but nothing reads it directly:
        manager reporting, the student's "My Skills" view and the mentor brief all
        read ``student_objective_states`` / ``student_criterion_states``. Extraction
        is the only moment new evidence comes into being, so it is the only place
        that can keep the cache in step — before this, a session's mastery was
        recorded in the log and shown by no view at all, unless a later mentor
        session or test-out happened to trigger a recompute.

        ``derive_for_student`` recomputes a whole (student, run) from the entire
        log, so one call per distinct pair covers every objective the pass touched.

        Best-effort by design: the events are already durable, and failing here
        would cost the session its summary over a cache the next extraction
        rebuilds from scratch anyway.
        """
        if self._state_service is None:
            return
        pairs = sorted(
            {
                (str(event.user_id), event.course_run_id)
                for event in events
                if event.course_run_id is not None
            }
        )
        for user_id, course_run_id in pairs:
            try:
                await self._state_service.derive_for_student(
                    user_id=user_id, course_run_id=course_run_id
                )
            except Exception:
                logger.exception(
                    "learning state projection failed for user=%s course_run=%s",
                    user_id,
                    course_run_id,
                )

    async def _apply_criterion_linked_completion(
        self,
        *,
        exercise,
        conv_id: str,
        extracted: ExtractedLearningEvidence,
        objective_by_slug: dict,
        resolve_criterion_id,
        criterion_cache: dict[str, object],
    ) -> None:
        """Override ``exercise_outcome`` deterministically for criterion-linked exercises.

        When the exercise names a non-empty subset of its targeted criteria as the
        completion definition, the exercise is ``completed`` iff **every** selected
        criterion has at least one evidence event — within **this session**, plus the
        evidence being extracted this pass — whose status ranks ≥ ``partial``.
        ``misconception`` (rank 1) does not count; ``mastered`` (rank 3) does.
        Otherwise the outcome is ``in_progress``.

        Scoped to the session, not to (user, exercise): completion means "did the
        whole thing in one attempt". Counting across attempts would let a student
        who meets half the criteria each time ratchet to complete without ever
        demonstrating command in a single sitting, and it would put this rule out
        of step with the other three completion paths (hidden tests, predict-run,
        TA topics), which have always been session-scoped. Earlier *passes* over
        the same session still count — incremental re-summarisation of one growing
        conversation is the same attempt.

        No-ops for exercises with an empty selection (legacy free-text completion),
        for sessions with no exercise (test-out, flagged mentor), or when the course
        repository is unavailable to resolve criteria. The LLM's own narrative
        verdict is still recorded in the audit log; only the persisted/authoritative
        outcome is replaced here.

        Also no-ops for ``ai_assisted_dev``, whose checks are its whole completion
        definition (see ``_normalize_ai_assisted_dev_completion``). Overriding them
        here would swap a fact — every check passed — for a judgement drawn from a
        transcript that deliberately withholds which checks failed. Authoring no
        longer stores a selection for that kind; this covers rows that predate the
        pin or arrive through a course import.
        """
        if exercise is None or self._course_repo is None or self._evidence_repo is None:
            return
        if getattr(exercise, "kind", None) == "ai_assisted_dev":
            return
        selected_uids = self._decode_json_list(
            getattr(exercise, "completion_criterion_uids_json", None)
        )
        if not selected_uids:
            return
        selected_ids: set[int] = set()
        for uid in selected_uids:
            if uid not in criterion_cache:
                criterion_cache[uid] = await self._course_repo.get_criterion_by_uid(uid)
            crit = criterion_cache[uid]
            if crit is not None:
                selected_ids.add(crit.id)
        if not selected_ids:
            return

        partial_rank = _status_rank("partial")
        met: set[int] = set()
        # Events already persisted for this session only — earlier passes over the
        # same growing conversation, not earlier attempts at the exercise.
        prior = await self._evidence_repo.list_events(conv_id=conv_id)
        for event in prior:
            if event.criterion_id in selected_ids and _status_rank(event.status) >= partial_rank:
                met.add(event.criterion_id)
        # This pass's not-yet-persisted evidence.
        for item in extracted.objective_evidence:
            objective = objective_by_slug.get(item.objective_slug)
            criterion_id = await resolve_criterion_id(item.criterion_uid, objective)
            if criterion_id in selected_ids and _status_rank(item.status) >= partial_rank:
                met.add(criterion_id)

        remaining = len(selected_ids - met)
        if remaining == 0:
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="completed",
                rationale=(
                    "Every criterion selected as this exercise's completion definition "
                    "reached at least partial demonstration in the student's sessions."
                ),
            )
        else:
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="in_progress",
                rationale=(
                    f"{remaining} of {len(selected_ids)} completion-defining criteria "
                    "have not yet reached partial demonstration."
                ),
            )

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
            opened = await self._evidence_repo.append_event(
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
                    **({"assessment_mode": "test_out"} if is_testout else {}),
                },
            )
            events.append(opened)
            if item.resolved_in_session:
                # A belief the student revealed and abandoned in the same session.
                # Written as a pair rather than suppressed, because the ledger is
                # the record of what the student once believed — a misconception
                # they worked out of is exactly the thing a mentor wants to see.
                # Inside the dedupe guard above, so a re-run writes neither event.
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
                        status="misconception_resolved",
                        evidence_kind="student_statement",
                        evidence_excerpt=item.resolution_excerpt
                        or item.evidence_excerpt,
                        interpretation=item.resolution_interpretation
                        or f"Resolved in the same session: {item.interpretation}",
                        confidence="high",
                        resolves_event_uid=opened.event_uid,
                        source_json={
                            "pipeline": LEARNING_EVIDENCE_PIPELINE_NAME,
                            "audit_log_id": audit_id,
                            "session_kind": session_kind,
                            "resolved_in_session": True,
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
        objective_by_slug: dict | None = None,
    ) -> None:
        """Promote off-rubric signal (anchors, open threads, observations) into
        queryable course-run-scoped ``student_learning_notes``.

        ``freeform_observations`` is the richest of the three and used to reach
        nothing: 43 of 51 summaries emitted one and none were persisted, so the
        channel existed only as prose inside ``session_summaries.summary_text``.
        It carries an assistance/struggle signal nothing else records.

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

        for kind, items in (
            ("anchor", extracted.anchors),
            ("open_thread", extracted.open_threads),
            ("observation", extracted.freeform_observations),
        ):
            for note in items:
                objective = (
                    (objective_by_slug or {}).get(note.objective_slug)
                    if note.objective_slug
                    else None
                )
                # An unresolvable slug costs the scoping, never the note: this is
                # off-rubric signal by definition, and dropping it would lose the
                # very thing the channel exists to keep.
                await _add(
                    kind,
                    note.body,
                    objective_id=getattr(objective, "id", None),
                    evidence_excerpt=note.evidence_excerpt,
                )

    @staticmethod
    def render_markdown_debug_summary(
        *,
        extracted: ExtractedLearningEvidence,
        session_id: str,
        events: list | None = None,
        persona_name: str | None = None,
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
        # The misconception ledger is a separate list on the same extraction result,
        # and the one reporting counts from — omitting it here left a manager who
        # clicked through from a misconception tally at a summary that never
        # mentioned it. Paired to persisted events by interpretation rather than by
        # position: `_persist_misconceptions` drops items already recorded for this
        # conversation, so the two lists need not be the same length.
        misconception_uids = {
            (event.interpretation or "").strip(): event.event_uid
            for event in events or []
            if getattr(event, "status", None) == "misconception"
            and getattr(event, "event_uid", None)
        }
        if extracted.misconceptions:
            lines.extend(["", "## Misconceptions"])
            for item in extracted.misconceptions:
                slug = f"`{item.objective_slug}`" if item.objective_slug else "_(not linked to an objective)_"
                uid = misconception_uids.get(item.interpretation.strip())
                suffix = f" ({uid})" if uid else ""
                lines.extend([
                    f"- {slug}{suffix}",
                    f"  - Evidence: {item.evidence_excerpt}",
                    f"  - Interpretation: {item.interpretation}",
                    f"  - Confidence: {item.confidence}",
                ])
        if extracted.resolved_misconceptions:
            lines.extend(["", "## Resolved Misconceptions"])
            for resolution in extracted.resolved_misconceptions:
                lines.extend([
                    f"- Resolves `{resolution.misconception_id}`",
                    f"  - Evidence: {resolution.evidence_excerpt}",
                    f"  - Interpretation: {resolution.interpretation}",
                ])
        for title, values in (
            ("Freeform Observations", extracted.freeform_observations),
            ("Anchors", extracted.anchors),
            ("Open Threads", extracted.open_threads),
        ):
            lines.extend(["", f"## {title}"])
            lines.extend(f"- {note.body}" for note in values) if values else lines.append("- None.")
        # Office-hours only. The extractor is asked for `ta_topic_completion` solely
        # when the exercise has `ta_topics` (`_evidence_sections`), so every other
        # kind printed an empty heading for a mechanism its sessions cannot have.
        # In an office-hours summary the heading stays even when empty, because
        # there the absence is the finding: the topic's expected answers went
        # unevaluated. The `or` keeps the gate from ever discarding content —
        # `_normalize_ta_topic_completion` returns early when the exercise
        # configures no topics, so a stray entry survives to here unfiltered.
        if persona_name == _OFFICE_HOURS_PERSONA or extracted.ta_topic_completion:
            lines.extend(["", "## TA Topic Completion"])
        if extracted.ta_topic_completion:
            for topic in extracted.ta_topic_completion:
                lines.append(f"- `{topic.topic_uid}`: {topic.status} — {topic.rationale}")
                for component in topic.components:
                    lines.append(
                        f"  - {component.status}: {component.component}"
                    )
        elif persona_name == _OFFICE_HOURS_PERSONA:
            lines.append("- None.")
        return "\n".join(lines)

    async def _get_session_metadata(
        self, conv_id: str, *, fallback_kind: str
    ) -> tuple[str, int | None]:
        meta = await self._profile_repo.get_session_kind_and_exercise(conv_id)
        if meta is None:
            return fallback_kind, None
        kind, exercise_id = meta
        return (kind or fallback_kind), exercise_id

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
        exercise = await self._exercise_repo.get(exercise_id) if self._exercise_repo and exercise_id else None
        # Office-hours sessions are per-topic: scope mastery to the objectives that
        # this topic targets, not the exercise-wide union, so questions targeting a
        # subset don't flood the extractor with not_observed criteria.
        topic_uid = await self._profile_repo.get_session_topic_uid(conv_id)
        topic_refs = self._ta_topic_objective_refs(exercise, topic_uid)
        snapshot = await self._get_code_snapshot(conv_id)
        hidden_runs = (
            await self._evidence_repo.list_hidden_test_runs(conv_id=conv_id)
            if self._evidence_repo is not None
            else []
        )
        # The student's experiment record. Only ai_assisted_dev writes these, and
        # in that kind they are the primary evidence — the bash the student wrote
        # to find out how a tool they cannot read behaves.
        probe_runs = (
            await self._evidence_repo.list_probe_runs(conv_id=conv_id)
            if self._evidence_repo is not None and session_kind == "ai_assisted_dev"
            else []
        )
        testout_objective = (
            await self._resolve_testout_objective(conv_id)
            if session_kind == "testout"
            else None
        )
        _run_id, primary, secondary = await self._evidence_scope(
            conv_id=conv_id,
            user_id=user_id,
            session_kind=session_kind,
            exercise=exercise,
            testout_objective=testout_objective,
            primary_slugs=set(topic_refs.keys()) if topic_refs is not None else None,
        )
        # The in-session mentor popups this session spawned, spliced into the
        # transcript below rather than summarised on their own. One pass sees the
        # help *and* the work it fed into, which is the only way to tell a
        # student applying what they were just told from one repeating it.
        popup_messages = await self._profile_repo.list_popup_messages_for_parent(conv_id)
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
                {"criterion_uid": c.criterion_uid, "label": c.label, "verb": c.verb}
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
        # Per-exercise criterion selection ({slug: [criterion_uid]}). When an
        # exercise targets a subset of an objective's criteria, only those are fed
        # to the extractor; an empty/absent selection means the whole rubric.
        if topic_refs is not None:
            # Per-topic scope: narrow to the topic's own selected criteria (a slug
            # with an empty selection targets its whole rubric).
            selected_uids_by_slug = {slug: uids for slug, uids in topic_refs.items() if uids}
        else:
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
                objective, criteria_by_objective_id.get(objective.id)
            )

        prior_anchors, prior_freeform, prior_open_threads = (
            await self._prior_summary_lists(conv_id)
        )
        prior_open_misconceptions = await self._prior_open_misconceptions(
            user_id=user_id, in_scope=all_objectives
        )
        # Office-hours sessions are per-topic: scope the exercise's TA topics to
        # the session's topic so the extractor only evaluates the one in play.
        # A popup carries none at all — it has no topic binding, so the scoping
        # fallback would hand it *every* topic's expected answers to score
        # against a mentor chat it is not an attempt at. Empty also leaves the
        # `ta_completion` prompt section unrendered (see `_evidence_sections`).
        ta_topics = (
            self._scope_ta_topics(
                Summarizer._decode_json_array(exercise.ta_topics_json), topic_uid
            )
            if exercise is not None and session_kind != "mentor"
            else []
        )
        return {
            "conv_id": conv_id,
            "user_id": user_id,
            "session_id": session_id,
            "session_kind": session_kind,
            "persona_name": persona_name,
            "scenario_context": scenario_description,
            "transcript": self._format_transcript(
                messages, session_kind=session_kind, popup_messages=popup_messages
            ),
            "exercise": self._exercise_context(exercise, ta_topics=ta_topics),
            "probe_runs": [self._probe_run_context(run) for run in probe_runs],
            "decision_log": (
                self._decision_log(messages)
                if session_kind == "ai_assisted_dev" else []
            ),
            "ta_topics": ta_topics,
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
            # A flag, not a payload: the popup turns are in the transcript, so the
            # prompt needs only to know they are there and how to read them.
            "has_popup_segments": bool(popup_messages),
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
                    # Both shapes. Audit rows written before these channels became
                    # objects hold bare strings, and they are the whole point of
                    # this function — reading only the new shape would fail
                    # silently, re-emitting every note a past pass recorded.
                    body = item if isinstance(item, str) else (
                        item.get("body") if isinstance(item, dict) else None
                    )
                    if isinstance(body, str) and body and body not in seen[bucket]:
                        seen[bucket].add(body)
                        dst.append(body)
        return anchors, freeform, threads

    async def _get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        return await self._profile_repo.get_session_code_snapshot(conv_id)

    @staticmethod
    def _scope_ta_topics(topics: list, topic_uid: str | None) -> list:
        """Narrow an exercise's TA topics to the one the session is bound to.

        Office-hours sessions are per-topic (``session.topic_uid``), but
        ``exercise.ta_topics_json`` holds *every* topic. Feeding the extractor
        the full list lets it evaluate a never-discussed topic's
        ``expected_answers`` — which necessarily comes back ``incomplete`` and
        drags a completed session to ``in_progress`` (or crashes on empty
        excerpts). Scoping the payload means the model physically cannot see the
        other topics. A session with no bound topic (any non-office-hours
        session) keeps the full list; a ``topic_uid`` that matches nothing in the
        exercise (a data inconsistency) also falls back to the full list rather
        than silently dropping all completion tracking.
        """
        if not topic_uid:
            return topics
        scoped = [
            topic
            for topic in topics
            if isinstance(topic, dict)
            and str(topic.get("uid") or "").strip() == topic_uid
        ]
        return scoped or topics

    def _ta_topic_objective_refs(
        self, exercise, topic_uid: str | None
    ) -> dict[str, list[str]] | None:
        """For an office-hours session bound to a topic, that topic's per-objective
        criterion selection (``{slug: criterion_uids}``); None for any other session.

        An empty list for a slug means the whole rubric (no narrowing). If a slug
        appears more than once in the topic, a whole-rubric reference wins over a
        subset one, otherwise the subsets union.
        """
        if (
            exercise is None
            or getattr(exercise, "kind", None) != "ta_office_hours"
            or not topic_uid
        ):
            return None
        for topic in self._decode_json_array(exercise.ta_topics_json):
            if not isinstance(topic, dict):
                continue
            if str(topic.get("uid") or "").strip() != topic_uid:
                continue
            refs: dict[str, list[str]] = {}
            whole: set[str] = set()
            for ref in topic.get("objective_references", []):
                if not isinstance(ref, dict):
                    continue
                slug = str(ref.get("objective_slug") or "").strip()
                if not slug:
                    continue
                uids = [str(u) for u in ref.get("criterion_uids", []) if isinstance(u, str)]
                acc = refs.setdefault(slug, [])
                if not uids:
                    whole.add(slug)
                else:
                    for u in uids:
                        if u not in acc:
                            acc.append(u)
            for slug in whole:
                refs[slug] = []
            return refs
        return None

    async def _evidence_scope(
        self,
        *,
        conv_id: str,
        user_id: str,
        session_kind: str,
        exercise,
        testout_objective,
        primary_slugs: set[str] | None = None,
    ) -> tuple[int | None, dict[str, object], dict[str, object]]:
        """``(course_run_id, primary_by_slug, secondary_by_slug)`` for one session.

        The single answer to "what rubric is this session assessed against, and
        which course run does the result belong to". Both halves of the pipeline
        ask it: the context builder, to tell the extractor what it may score, and
        the persister, to resolve what came back.

        It exists because those two carried *separate* copies of this branch and
        only the first knew about mentor sessions — so a flagged mentor chat was
        scored against the right rubric and then written with ``objective_id``,
        ``criterion_id`` and ``course_run_id`` all NULL, unable to roll up into
        anything. Every event the feature produced was lost. One function, two
        callers: the branch cannot drift apart again.

        ``primary_slugs`` narrows the primary tier (per-topic office-hours scoping)
        and is passed only by the context builder; the persister deliberately
        resolves against the exercise's full objective list, so an event can still
        be written for anything the exercise targets.
        """
        if testout_objective is not None:
            return (
                testout_objective.course_run_id,
                {testout_objective.slug: testout_objective},
                {},
            )
        if session_kind == "mentor_standalone" and exercise is None:
            # A flagged mentor session has no exercise; assess against the student's
            # active rubric, scoped to any objectives the mentor named when flagging.
            # The run has to be inferred from the student's own evidence history —
            # there is no exercise to name it. That returns None for a student with
            # no evidence yet, which correctly puts no rubric in scope at all.
            named_slugs = await self._profile_repo.get_session_learning_signal_slugs(
                conv_id
            )
            primary, secondary = await self._objectives_for_mentor_standalone(
                user_id, named_slugs
            )
            return (
                await self._resolve_student_course_run_id(user_id),
                primary,
                secondary,
            )
        primary, secondary = await self._tiered_objectives_for_exercise(
            exercise, primary_slugs=primary_slugs
        )
        return (
            exercise.course_run_id if exercise is not None else None,
            primary,
            secondary,
        )

    async def _tiered_objectives_for_exercise(
        self, exercise, primary_slugs: set[str] | None = None
    ) -> tuple[dict[str, object], dict[str, object]]:
        """Return (primary_by_slug, secondary_by_slug).

        Primary: approved objectives directly linked to the exercise. ``primary_slugs``
        overrides that link set — used for per-topic office-hours scoping, where the
        session's primary objectives are just the ones its topic targets.
        Secondary: approved, practisable objectives in a module that has already
                   started, drawn from the exercise's *observed* sections and modules:

                   - the sections of the primary objectives, always. Deriving them
                     from the targets (not the exercise's own module) lets an exercise
                     span sections, while a single-section exercise never pulls in
                     another section's objectives — a Python exercise won't drag in
                     Bash LOs;
                   - plus the sections and modules its explicit evidence scope names
                     (``evidence_scope_json``), when it has one;
                   - otherwise, for an exercise with no primary objectives, its own
                     module's section — or, with no module either, every active
                     objective in the run. Without this fallback an exercise
                     targeting nothing had an empty rubric and banked no evidence
                     however much the student demonstrated.

                   The started gate keeps not-yet-reached modules out of scope.
        """
        if self._course_repo is None or exercise is None or exercise.course_run_id is None:
            return {}, {}
        all_objectives = await self._course_repo.list_objectives(exercise.course_run_id)
        approved = [o for o in all_objectives if o.status == "approved"]
        if primary_slugs is None:
            primary_slugs = set(self._decode_json_list(exercise.objective_ids_json))
        primary = {o.slug: o for o in approved if o.slug in primary_slugs}

        modules = await self._course_repo.list_modules(exercise.course_run_id)
        module_by_id = {m.id: m for m in modules}

        def _section_of(obj) -> int | None:
            module = module_by_id.get(obj.module_id)
            return module.section_id if module is not None else None

        observed_sections = {
            sid for o in primary.values() if (sid := _section_of(o)) is not None
        }
        observed_modules: set[int] = set()
        whole_rubric = False
        scope = parse_evidence_scope(getattr(exercise, "evidence_scope_json", "{}"))
        if not scope.is_empty:
            section_ids = {
                s.slug: s.id
                for s in await self._course_repo.list_sections(exercise.course_run_id)
            }
            observed_sections |= {
                section_ids[slug] for slug in scope.sections if slug in section_ids
            }
            module_ids = {m.slug: m.id for m in modules}
            observed_modules = {
                module_ids[slug] for slug in scope.modules if slug in module_ids
            }
        elif not primary:
            own_module = module_by_id.get(exercise.module_id)
            if own_module is not None:
                observed_sections = {own_module.section_id}
            else:
                whole_rubric = True

        now = datetime.now(timezone.utc)
        secondary: dict[str, object] = {}
        for obj in approved:
            if obj.slug in primary_slugs:
                continue
            # Practice-excluded objectives are reference-only (taught but not assessed);
            # never auto-expand the evidence scope onto them, or a student would accrue
            # mastery/misconception events for a topic the manager removed from practice.
            if getattr(obj, "practice_excluded", False):
                continue
            module = module_by_id.get(obj.module_id)
            if not whole_rubric and (
                _section_of(obj) not in observed_sections
                and obj.module_id not in observed_modules
            ):
                continue
            if module is None:
                if whole_rubric:
                    secondary[obj.slug] = obj
                continue
            if _module_started(module.starts_at, now):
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

    @staticmethod
    def _exercise_context(exercise, ta_topics: list | None = None) -> dict | None:
        if exercise is None:
            return None
        # ``ta_topics`` is the (per-session-scoped) topic list from the caller;
        # fall back to the exercise's full list only when unscoped.
        if ta_topics is None:
            ta_topics = Summarizer._decode_json_array(exercise.ta_topics_json)
        return {
            "id": exercise.id,
            "slug": exercise.slug,
            "title": exercise.title,
            "kind": exercise.kind,
            "description": exercise.description,
            "topics": exercise.topics,
            "ta_topics": ta_topics,
            "manager_prompt": exercise.manager_prompt,
            "starter_code_language": exercise.starter_code_language,
            "starter_code": exercise.starter_code,
            "objective_slugs": Summarizer._decode_json_list(exercise.objective_ids_json),
            "completion_criteria": exercise.completion_criteria,
            "has_hidden_tests": bool(exercise.hidden_tests),
            "has_checks": bool(decode_checks(exercise.hidden_checks_json)),
            # predict_run only: the ordered snippets the student predicted and ran,
            # so the grader can match each `[PREDICTION item-N]`/`[RUN OUTPUT item-N]`
            # pair in the transcript to the snippet (and the criterion) it exercises.
            "prediction_items": Summarizer._decode_json_array(exercise.prediction_items_json),
            # ai_assisted_dev only. The contract is how the tool is invoked, so it
            # is the standard a probe's well-formedness is judged against ("passed
            # --count where the contract says -c" is a bash observation, and an
            # unmakeable one without it). The decision points are what the brief
            # deliberately leaves open — the concepts the student has to discover
            # by experiment, and so the map from a probe to the criterion it
            # exercises. Neither is the hidden checks, which stay out: completion
            # is already deterministic and a check is a yes/no, not reasoning.
            "invocation_contract": exercise.invocation_contract,
            "decision_points": Summarizer._decode_json_array(exercise.decision_points_json),
        }

    @staticmethod
    def _objective_context(objective, criteria: list | None = None) -> dict:
        return {
            "slug": objective.slug,
            "label": objective.label,
            "description": objective.description,
            # The manager's structured mastery rubric. Tag each evidence item with
            # the matching criterion_uid; off-rubric signal omits it. Hidden
            # criteria are included for scoring (this is a pipeline worker, not a
            # persona) — never surface them to students.
            "criteria": [
                {
                    "criterion_uid": c.criterion_uid,
                    "label": c.label,
                    "verb": c.verb,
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
    def _normalize_ai_assisted_dev_completion(
        extracted: ExtractedLearningEvidence,
        input_json: dict,
        messages: list[Message],
    ) -> None:
        """Deterministic completion for an ``ai_assisted_dev`` session.

        The exercise is ``completed`` iff some submission passed every configured
        check, read from the ``[CHECKS p/t]`` transcript breadcrumb the live
        session writes. The student never sees which checks failed, so the
        extractor has no reliable narrative signal to fall back on — the
        breadcrumb is the only honest source.

        No-ops for any other session kind or when the exercise configures no
        checks, leaving those with an absent verdict rather than a false one.
        """
        if input_json.get("session_kind") != "ai_assisted_dev":
            return
        exercise = input_json.get("exercise") or {}
        if not exercise.get("has_checks"):
            return
        if all_checks_passed(messages):
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="completed",
                rationale="Every hidden check passed on a submission.",
            )
            return
        first = first_submission_counts(messages)
        if first is None:
            rationale = (
                "The student has not yet submitted the tool for checking "
                "(mastery of objectives is tracked separately)."
            )
        else:
            rationale = (
                "No submission has passed every check "
                "(mastery of objectives is tracked separately)."
            )
        extracted.exercise_outcome = ExtractedExerciseOutcome(
            status="in_progress", rationale=rationale,
        )

    @staticmethod
    def _normalize_predict_run_completion(
        extracted: ExtractedLearningEvidence,
        input_json: dict,
        messages: list[Message],
    ) -> None:
        """Deterministic completion for a predict_run session.

        The exercise is ``completed`` iff **every** configured prediction item was
        actually run — each has a matching ``[RUN OUTPUT item-<uid>]`` reveal in the
        transcript (the same deterministic breadcrumb the live session uses). Any
        item without a reveal caps the outcome at ``in_progress``, regardless of the
        LLM's narrative verdict.

        Applied *before* ``_apply_criterion_linked_completion``: when the exercise
        links completion criteria, that later override stays authoritative (matching
        session-06 ordering, so the criterion-linked rule wins). No-ops for any other
        session kind or when the exercise configures no prediction items.
        """
        if input_json.get("session_kind") != "predict_run":
            return
        exercise = input_json.get("exercise") or {}
        item_uids = {
            str(item.get("item_uid", ""))
            for item in exercise.get("prediction_items") or []
            if isinstance(item, dict)
        }
        item_uids.discard("")
        if not item_uids:
            return
        ran_uids = {
            run_output_item_uid(msg.content) for msg in messages if msg.role == "user"
        }
        ran_uids.discard(None)
        unrun = item_uids - ran_uids
        if not unrun:
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="completed",
                rationale="Every prediction item was predicted and run.",
            )
        else:
            extracted.exercise_outcome = ExtractedExerciseOutcome(
                status="in_progress",
                rationale=(
                    f"{len(unrun)} of {len(item_uids)} prediction items have not yet "
                    "been run (mastery of objectives is tracked separately)."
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
            expected_answers = [
                text
                for answer in configured.get("expected_answers", [])
                if isinstance(answer, str) and (text := answer.strip())
            ]
            extracted_by_text = {
                component.component.strip(): component for component in topic.components
            }
            components: list[ExtractedTaTopicComponentCompletion] = []
            for answer_text in expected_answers:
                component = extracted_by_text.get(answer_text)
                if component is None:
                    component = ExtractedTaTopicComponentCompletion(
                        component=answer_text,
                        status="unresolved",
                        evidence_excerpt="No direct evidence for this expected answer.",
                        interpretation="The session did not resolve this expected answer.",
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
    def _format_transcript(
        messages: list[Message],
        *,
        session_kind: str = "",
        popup_messages: list[dict] | None = None,
    ) -> str:
        """The session as the extractor reads it, mentor popups included.

        A popup is opened part-way through and closed again, so its turns are
        spliced in by timestamp and fenced with markers rather than appended:
        *when* the student got help is the whole point. Inside a popup the
        helper is labelled distinctly from the exercise's own persona — one is
        answering the student's questions, the other is asking them, and an
        extractor that cannot tell them apart cannot attribute anything.
        """
        def _label(role: str) -> str:
            return "HUMAN USER" if role == "user" else "AI PERSONA"

        def _popup_label(role: str) -> str:
            return "HUMAN USER" if role == "user" else "AI MENTOR (helping on request)"

        strip_code = session_kind == "ai_assisted_dev"

        def _content(msg: Message) -> str:
            return Summarizer._strip_tool_source(msg) if strip_code else msg.content

        # (sort key, popup conv id or None, message). Ties keep the exercise turn
        # first: a popup opened in response to it cannot precede it.
        ordered: list[tuple[tuple[str, int, int], str | None, Message]] = [
            ((msg.ts, 0, msg.id), None, msg) for msg in messages if not msg.hidden
        ]
        for row in popup_messages or []:
            msg = row["message"]
            if msg.hidden:
                continue
            ordered.append(((msg.ts, 1, msg.id), row["conv_id"], msg))
        ordered.sort(key=lambda entry: entry[0])

        lines: list[str] = []
        open_popup: str | None = None
        for _key, popup_conv, msg in ordered:
            if popup_conv != open_popup:
                if open_popup is not None:
                    lines.append(_POPUP_END_MARKER)
                if popup_conv is not None:
                    lines.append(_POPUP_START_MARKER)
                open_popup = popup_conv
            label = _popup_label(msg.role) if popup_conv else _label(msg.role)
            lines.append(f"{label}: {_content(msg)}")
        if open_popup is not None:
            lines.append(_POPUP_END_MARKER)
        return "\n\n".join(lines)

    @staticmethod
    def _strip_tool_source(msg: Message) -> str:
        """An ``ai_assisted_dev`` persona turn with its ``code`` field removed.

        Shares ``ai_assisted_dev.strip_tool_source`` with the mentor's
        ``get_session_transcript``, which drops the same block for the same
        reason — the tool's source is the largest thing in the transcript and
        useful to neither reader.
        """
        if msg.role != "assistant":
            return msg.content
        return strip_tool_source(msg.content)

    @staticmethod
    def _probe_run_context(run) -> dict:
        """One experiment, as the extractor reads it.

        A repeat keeps its pointer rather than being expanded: "ran the same
        probe again" is itself a fact about how the student worked, and expanding
        it would pay for the duplicate a second time.
        """
        if run.script is None and run.stdout is None and run.stderr is None:
            return {"seq": run.seq, "repeats_previous": True, "exit_code": run.exit_code}
        context: dict = {"seq": run.seq, "exit_code": run.exit_code}
        if run.script is None:
            context["repeats_previous_script"] = True
        else:
            context["script"] = _truncate_blob(run.script)
        if run.args:
            context["args"] = run.args
        if run.stdout is not None:
            context["stdout"] = _truncate_blob(run.stdout)
        if run.stderr is not None:
            context["stderr"] = _truncate_blob(run.stderr)
        return context

    @staticmethod
    def _decision_log(messages: list[Message]) -> list[dict]:
        """The persona's latest record of which decision points are settled.

        Held in memory during the live session, so the only durable copy is the
        one inside each stored persona turn. The last turn that carried a log
        wins: it is a running state, not an event stream.
        """
        for msg in reversed(messages):
            if msg.role != "assistant":
                continue
            try:
                payload = json.loads(msg.content)
            except (json.JSONDecodeError, TypeError):
                continue
            log = payload.get("decision_log") if isinstance(payload, dict) else None
            if isinstance(log, list) and log:
                return [entry for entry in log if isinstance(entry, dict)]
        return []
