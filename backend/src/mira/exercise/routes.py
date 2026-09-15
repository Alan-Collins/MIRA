"""Exercise HTTP endpoints."""

from __future__ import annotations

import json
import asyncio
import zipfile
import io
import base64
import logging
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from ..code_change import split_code_change
from ..course.visibility import is_window_visible
from ..execution.aidev_checks import (
    build_check_script,
    generate_marker,
    parse_check_output,
    strip_check_markers,
)
from ..execution.aidev_sandbox import compose_before_script, tool_name_from_contract
from ..execution.resource_report import build_resource_report
from ..execution.types import is_setup_failure, strip_setup_marker
from ..learning.debrief_service import ExerciseDebrief, build_exercise_debrief
from ..storage.course_repository import CourseRepository
from ..storage.exercise_repository import Exercise
from ..storage.runner_image_repository import BUILTIN_IMAGE_SLUG
from .completion_service import (
    ExerciseCompletionResolver,
    completion_uids_from_exercise as _completion_uids_from_exercise,
    targeted_criterion_uids as _targeted_criterion_uids,
)
from .state_aggregation import CompletionSummary
from .state_aggregation import aggregate_state as _aggregate_state
from .state_aggregation import latest_attempt_conv_id as _latest_attempt_conv_id
from .state_aggregation import topic_uids_from_exercise as _topic_uids_from_exercise
from ..storage.user_exercise_state_repository import (
    UserExerciseState,
    UserExerciseStateRepository,
)
from .changelog_routes import started_scopes_from_rows, unread_entries
from .drafter import DraftError
from .edit_impact import EditImpact, classify_edit
from .evidence_scope import evidence_scope_to_storage, parse_evidence_scope
from .file_service import InvalidFilename, build_run_kwargs, sanitize_filename
from .exercise_package import (
    PackageError,
    build_package,
    plan_import,
    read_package,
)
from .prediction_items import first_duplicate_code, serialize_prediction_items
from .sandbox_files_service import refresh_exercise_listing
from .utils import (
    assign_persona_names as _assign_persona_names,
    assign_persona_names_for_ta_topics as _assign_persona_names_for_ta_topics,
)

router = APIRouter(prefix="/exercises")

logger = logging.getLogger(__name__)

# Testable exercise kinds → (session kind, conv_id prefix). Mirrors the relevant
# rows of conversations.routes._KIND_MAP; kept local to avoid importing a private
# name across packages. The prefix must match personas/registry.kind_for_conv_id.
_KIND_MAP: dict[str, tuple[str, str]] = {
    "ta_office_hours": ("student", "office_hours"),
    "pair_coding": ("pair_coder", "pair"),
    "broken_code": ("broken_code", "broken-code"),
    "predict_run": ("predict_run", "predict-run"),
    "ai_assisted_dev": ("ai_assisted_dev", "aidev"),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_at(at: str | None) -> datetime:
    if not at:
        return _now()
    try:
        parsed = datetime.fromisoformat(at.replace(" ", "+"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid datetime for 'at'") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


class ObjectiveReference(BaseModel):
    objective_slug: str
    # Selected subset of the objective's mastery criteria (by criterion_uid) this
    # exercise targets. Empty ⇒ all of the objective's criteria are in scope.
    criterion_uids: list[str] = Field(default_factory=list)


class EvidenceScope(BaseModel):
    """Sections and modules (by slug) whose started objectives are scored only
    when a session shows them. See ``exercise/evidence_scope.py``."""

    sections: list[str] = Field(default_factory=list)
    modules: list[str] = Field(default_factory=list)


def _evidence_scope_from_exercise(ex: Exercise) -> EvidenceScope:
    scope = parse_evidence_scope(ex.evidence_scope_json)
    return EvidenceScope(sections=scope.sections, modules=scope.modules)


async def _evidence_scope_to_storage(
    *, course_repo, course_run_id: int | None, scope: EvidenceScope | None
) -> str:
    """Validate a submitted scope against its course run; return storage JSON.

    Unknown slugs are refused rather than dropped: a scope is a deliberate
    choice, and a typo silently narrowing it would score nothing the manager
    meant to observe.
    """
    storage = evidence_scope_to_storage(
        scope.sections if scope else [], scope.modules if scope else []
    )
    parsed = parse_evidence_scope(storage)
    if parsed.is_empty:
        return storage
    if course_run_id is None or course_repo is None:
        raise HTTPException(
            status_code=422,
            detail="An evidence scope names sections and modules of a course run; set a course run first.",
        )
    section_slugs = {s.slug for s in await course_repo.list_sections(course_run_id)}
    module_slugs = {m.slug for m in await course_repo.list_modules(course_run_id)}
    for slug in parsed.sections:
        if slug not in section_slugs:
            raise HTTPException(
                status_code=422, detail=f"Unknown section slug for course run: {slug}"
            )
    for slug in parsed.modules:
        if slug not in module_slugs:
            raise HTTPException(
                status_code=422, detail=f"Unknown module slug for course run: {slug}"
            )
    return storage


class TaTopic(BaseModel):
    uid: Annotated[str, Field(max_length=120)]
    question: Annotated[str, Field(max_length=1000)]
    # Mastery scope for this topic's session: the objectives/criteria the extractor
    # scores against. Decoupled from `expected_answers` — an objective/criterion is
    # the instructor's sole source of truth for the evidence floor.
    objective_references: list[ObjectiveReference] = Field(default_factory=list)
    # Free-text answers the AI persona must hear before it stops probing, and the
    # basis of the per-topic completion flag. Never used for mastery scoring.
    expected_answers: list[Annotated[str, Field(max_length=500)]] = Field(
        default_factory=list
    )


class StudentTaTopic(BaseModel):
    uid: str
    question: str


class PredictionItem(BaseModel):
    """One predict_run snippet. ``item_uid`` is assigned server-side on save; an
    incoming item may omit it (new item) or carry an existing one (edit)."""

    item_uid: str | None = None
    language: Literal["python", "bash"] = "python"
    code: Annotated[str, Field(max_length=32000)]
    question: Annotated[str, Field(max_length=2000)] = ""
    # Optional per-snippet sandbox setup, run with bash before this snippet's code
    # (independent of any other snippet). Lets an author contrive the environment
    # a snippet is interpreted against. Never shown to students.
    before_script: Annotated[str | None, Field(max_length=32000)] = None


class DecisionPoint(BaseModel):
    """One point an ``ai_assisted_dev`` brief deliberately leaves open.

    Given to the persona, never to the student — noticing what a specification
    fails to settle is the skill being taught.
    """

    point_uid: str | None = None
    text: Annotated[str, Field(max_length=500)]
    # Optional. What a stuck student may buy with a reveal: it gestures at the
    # area without naming the behaviour, which is what ``text`` does and what the
    # student is being asked to work out. Absent means the point is counted among
    # the open ones but has nothing to sell.
    hint: Annotated[str, Field(max_length=500)] = ""


class HiddenCheck(BaseModel):
    """One completion check. ``label`` is shown only if the student spends a
    reveal on it after that check fails, so it should name the behaviour
    ("empty file") without giving away the expected value."""

    check_uid: str | None = None
    label: Annotated[str, Field(max_length=120)] = ""
    code: Annotated[str, Field(max_length=32000)]


def _uid_assigned_items(items: list, fields: tuple[str, ...], uid_field: str) -> str:
    """Serialize authored items, minting a stable uid for any that lack one.

    Shared by decision points and hidden checks: both are referenced later by uid
    (the debrief names a point; a reveal names a check), so a uid that changed on
    every save would break those references.
    """
    out: list[dict] = []
    seen: set[str] = set()
    for item in items or []:
        uid = (getattr(item, uid_field, None) or "").strip()
        while not uid or uid in seen:
            uid = secrets.token_hex(4)
        seen.add(uid)
        entry = {uid_field: uid}
        for field in fields:
            entry[field] = getattr(item, field) or ""
        out.append(entry)
    return json.dumps(out, separators=(",", ":"))


def _decode_uid_items(raw: str | None, model, uid_field: str) -> list:
    try:
        data = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [
        model(**{uid_field: entry.get(uid_field), **{
            k: entry.get(k) or "" for k in model.model_fields if k != uid_field
        }})
        for entry in data if isinstance(entry, dict)
    ]


def _validate_ai_assisted_dev(
    contract: str | None,
    points: list[DecisionPoint] | None,
    checks: list[HiddenCheck] | None,
    *,
    require_points: bool = True,
) -> None:
    """Enforce the authoring floor for ``ai_assisted_dev``.

    All three are load-bearing rather than nice-to-have. Without a contract the
    checks cannot name the tool they invoke; without decision points the persona
    has nothing to be literal about and a capable model simply writes correct
    code; without checks there is no completion.

    ``require_points`` is lowered only by the check diagnostic, which is about
    whether the checks run — decision points have no bearing on that, and
    demanding them would stop an author testing checks before the brief is
    finished. The contract and check rules still hold there, so the diagnostic
    can never bless a check the exercise could not be saved with.
    """
    tool = tool_name_from_contract(contract)
    if not tool:
        raise HTTPException(
            status_code=422,
            detail="AI-assisted development exercises need an invocation contract "
                   "starting with the tool's command name, e.g. 'seqstat <file>'. "
                   "Don't start it with an interpreter — MIRA installs the tool "
                   "under that first word and runs it for the student, so "
                   "'python3 seqstat.py <file>' would name the tool 'python3'.",
        )
    if require_points:
        if not points:
            raise HTTPException(
                status_code=422,
                detail="AI-assisted development exercises require at least one decision "
                       "point — the questions your brief deliberately leaves open.",
            )
        for i, point in enumerate(points, 1):
            if not (point.text or "").strip():
                raise HTTPException(status_code=422, detail=f"Decision point {i} is empty.")
    if not checks:
        raise HTTPException(
            status_code=422,
            detail="AI-assisted development exercises require at least one check.",
        )
    for i, check in enumerate(checks, 1):
        if not (check.code or "").strip():
            raise HTTPException(status_code=422, detail=f"Check {i} has empty code.")
        if tool not in check.code:
            raise HTTPException(
                status_code=422,
                detail=f"Check {i} never invokes '{tool}'. Checks must run the tool "
                       "named in the invocation contract.",
            )


# Fields ``ai_assisted_dev`` pins rather than accepts from the author, because
# each is quietly authoritative in a way the form cannot express.
#
# ``starter_code_language``: the student's probe editor is bash and only bash
# (``AiAssistedDevView`` hardcodes it), but a run resolves its language from the
# exercise row via ``ChatService._run_language``. A row saved as python — the old
# form default, and what the module/course copy-down supplied — therefore ran the
# student's bash probe through python3, killing every probe on a syntax error.
# A Python *library* mode may exist one day; until it does there is nothing to
# choose here.
#
# ``completion_criteria`` / ``completion_criterion_uids``: ticking any criterion
# makes ``summarizer._apply_criterion_linked_completion`` *replace* the checks
# verdict with an LLM-judged one (and ``completion_summary`` do the same for the
# card), so a tick did not add a requirement — it discarded the checks. For this
# kind the manager-authored checks are the whole completion definition. The
# free-text field goes too: it is never given to this persona (see
# ``_render_ai_assisted_dev_system``), so it could only mislead its author.
_AIDEV_PINNED_LANGUAGE = "bash"

# Slug is an exercise's identity in a course package, and the form lets a manager
# edit it by hand — so a unique title does not imply a unique slug. Two exercises
# sharing one in a run make that run's package fail its own import validation.
_DUPLICATE_SLUG_DETAIL = (
    "Exercise slug already exists in this course run. Rename to a unique slug."
)


def _pin_ai_assisted_dev_body(body) -> None:
    """Apply the pins to an incoming create/test-draft body, in place."""
    body.starter_code_language = _AIDEV_PINNED_LANGUAGE
    body.completion_criterion_uids = []
    body.completion_criteria = None


def _pin_ai_assisted_dev_fields(fields: dict) -> None:
    """Apply the pins to an update's storage fields, in place.

    Written unconditionally rather than only when the manager touched them, so
    that any save repairs a row stored before the pins existed — no migration.
    """
    fields.pop("completion_criterion_uids", None)
    fields["starter_code_language"] = _AIDEV_PINNED_LANGUAGE
    fields["completion_criterion_uids_json"] = "[]"
    fields["completion_criteria"] = None


def _prediction_items_to_storage(items: list[PredictionItem] | None) -> str:
    """Serialize predict_run items to the shared storage shape.

    The uid assignment lives in ``exercise/prediction_items.py`` because the
    mentor's ``create_exercise`` tool writes the same rows from raw dicts.
    """
    return serialize_prediction_items([
        {
            "item_uid": item.item_uid,
            "language": item.language,
            "code": item.code,
            "question": item.question,
            "before_script": item.before_script,
        }
        for item in (items or [])
    ])


def _prediction_items_from_exercise(ex: Exercise) -> list[PredictionItem]:
    try:
        data = json.loads(ex.prediction_items_json or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    items: list[PredictionItem] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        items.append(PredictionItem(
            item_uid=entry.get("item_uid"),
            language=entry.get("language") if entry.get("language") in ("python", "bash") else "python",
            code=entry.get("code") or "",
            question=entry.get("question") or "",
            before_script=entry.get("before_script") or None,
        ))
    return items


def _validate_prediction_items(items: list[PredictionItem] | None) -> None:
    """Enforce the predict_run authoring floor: at least one item, each runnable."""
    if not items:
        raise HTTPException(
            status_code=422,
            detail="Predict-then-run exercises require at least one prediction item.",
        )
    for i, item in enumerate(items, 1):
        if not (item.code or "").strip():
            raise HTTPException(
                status_code=422,
                detail=f"Prediction item {i} has empty code.",
            )
    duplicate = first_duplicate_code(item.code or "" for item in items)
    if duplicate is not None:
        first, second = duplicate
        raise HTTPException(
            status_code=422,
            detail=(
                f"Prediction items {first} and {second} contain the same code, so the "
                f"student predicts the same snippet twice. If item {second} was meant to "
                "vary the earlier one, write the variation into its code — a variation "
                "described only in the prompt is never run."
            ),
        )


def _references_to_storage(
    refs: list[ObjectiveReference] | None,
) -> tuple[str, str]:
    if refs is None:
        return "[]", "{}"
    slugs = [ref.objective_slug for ref in refs if ref.objective_slug.strip()]
    criterion_uids = {
        ref.objective_slug: ref.criterion_uids
        for ref in refs
        if ref.objective_slug.strip() and ref.criterion_uids
    }
    return (
        json.dumps(slugs, separators=(",", ":")),
        json.dumps(criterion_uids, separators=(",", ":"), sort_keys=True),
    )


def _dedupe_uids(completion_uids: list[str]) -> list[str]:
    deduped: list[str] = []
    for uid in completion_uids:
        uid = uid.strip()
        if uid and uid not in deduped:
            deduped.append(uid)
    return deduped


async def _validate_completion_subset(
    *,
    course_repo: CourseRepository,
    course_run_id: int | None,
    refs: list[ObjectiveReference] | None,
    completion_uids: list[str],
) -> str:
    """Validate manager-supplied completion criteria and return the storage JSON.

    Raises 422 when a completion uid is not among the exercise's targeted criteria.
    """
    deduped = _dedupe_uids(completion_uids)
    if not deduped:
        return "[]"
    allowed = await _targeted_criterion_uids(
        course_repo=course_repo, course_run_id=course_run_id, refs=refs
    )
    invalid = [uid for uid in deduped if uid not in allowed]
    if invalid:
        raise HTTPException(
            status_code=422,
            detail=(
                "completion_criterion_uids must be a subset of the exercise's targeted "
                f"criteria; not targeted: {', '.join(invalid)}"
            ),
        )
    return json.dumps(deduped, separators=(",", ":"))


async def _prune_completion_subset(
    *,
    course_repo: CourseRepository,
    course_run_id: int | None,
    refs: list[ObjectiveReference] | None,
    completion_uids: list[str],
) -> str:
    """Reconcile stored completion criteria after the targeted set changed.

    Silently drops uids no longer targeted (rather than erroring) so narrowing the
    targeted criteria in an update doesn't require resending completion criteria.
    """
    deduped = _dedupe_uids(completion_uids)
    if not deduped:
        return "[]"
    allowed = await _targeted_criterion_uids(
        course_repo=course_repo, course_run_id=course_run_id, refs=refs
    )
    return json.dumps([uid for uid in deduped if uid in allowed], separators=(",", ":"))


def _references_from_exercise(ex: Exercise) -> list[ObjectiveReference]:
    try:
        slugs = json.loads(ex.objective_ids_json or "[]")
    except json.JSONDecodeError:
        slugs = []
    try:
        criterion_uids = json.loads(ex.objective_criteria_uids_json or "{}")
    except json.JSONDecodeError:
        criterion_uids = {}
    if not isinstance(slugs, list):
        slugs = []
    if not isinstance(criterion_uids, dict):
        criterion_uids = {}
    return [
        ObjectiveReference(
            objective_slug=str(slug),
            criterion_uids=list(criterion_uids.get(str(slug), [])),
        )
        for slug in slugs
    ]


def _ta_topics_from_storage(text: str | None) -> list[TaTopic]:
    try:
        raw = json.loads(text or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    result: list[TaTopic] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            result.append(TaTopic.model_validate(item))
        except Exception:
            continue
    return result


def _student_ta_topics_from_storage(text: str | None) -> list[StudentTaTopic]:
    return [
        StudentTaTopic(uid=topic.uid, question=topic.question)
        for topic in _ta_topics_from_storage(text)
    ]


def _ta_topics_to_storage(topics: list[TaTopic]) -> str:
    return json.dumps(
        [topic.model_dump() for topic in topics],
        separators=(",", ":"),
    )


async def _ta_topics_to_reference_storage(
    *,
    course_repo: CourseRepository,
    course_run_id: int | None,
    topics: list[TaTopic],
) -> tuple[str, str]:
    """Validate a TA office-hours exercise's topics and derive the exercise-level
    objective storage columns from their per-topic objective references.

    Each topic carries its own mastery scope (``objective_references``) and its own
    free-text ``expected_answers``. The extractor scopes a topic's *session* to that
    topic's references, but exercise-level consumers (coverage, module review,
    verb-fit, reporting) read the aggregate — so the returned
    ``(objective_ids_json, objective_criteria_uids_json)`` is the union across topics:
    a slug any topic targets whole (empty ``criterion_uids``) is whole at exercise
    level; otherwise its criteria are the union of the per-topic subsets.
    """
    if not topics:
        raise HTTPException(status_code=422, detail="TA office hours require at least one topic")
    if course_run_id is None:
        raise HTTPException(
            status_code=422,
            detail="TA office hours topics require a course_run_id",
        )
    seen_uids: set[str] = set()
    # slug -> (targets_whole, ordered criterion_uids) accumulated across topics.
    aggregated: dict[str, tuple[bool, list[str]]] = {}
    order: list[str] = []
    for topic in topics:
        uid = topic.uid.strip()
        question = topic.question.strip()
        if not uid:
            raise HTTPException(status_code=422, detail="TA topic uid is required")
        if uid in seen_uids:
            raise HTTPException(status_code=422, detail=f"Duplicate TA topic uid: {uid}")
        seen_uids.add(uid)
        if not question:
            raise HTTPException(status_code=422, detail=f"TA topic {uid} question is required")
        if not any(answer.strip() for answer in topic.expected_answers):
            raise HTTPException(
                status_code=422,
                detail=f"TA topic {uid} requires at least one expected answer",
            )
        for ref in topic.objective_references:
            objective_slug = ref.objective_slug.strip()
            if not objective_slug:
                raise HTTPException(
                    status_code=422,
                    detail=f"TA topic {uid} objective reference requires an objective_slug",
                )
            objective = await course_repo.get_objective_by_slug(course_run_id, objective_slug)
            if objective is None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown objective_slug for course run: {objective_slug}",
                )
            if getattr(objective, "status", None) != "approved":
                raise HTTPException(
                    status_code=422,
                    detail=f"TA topic objective_slug must reference an approved objective: {objective_slug}",
                )
            if objective_slug not in aggregated:
                aggregated[objective_slug] = (False, [])
                order.append(objective_slug)
            whole, uids = aggregated[objective_slug]
            if not ref.criterion_uids:
                whole = True
            else:
                for cuid in ref.criterion_uids:
                    if cuid not in uids:
                        uids.append(cuid)
            aggregated[objective_slug] = (whole, uids)
    merged = [
        ObjectiveReference(
            objective_slug=slug,
            criterion_uids=[] if aggregated[slug][0] else aggregated[slug][1],
        )
        for slug in order
    ]
    return _references_to_storage(merged)


class ExerciseResponse(BaseModel):
    id: int
    kind: str
    title: str
    description: str | None
    manager_prompt: str | None
    topics: str | None
    ta_topics: list[TaTopic] = Field(default_factory=list)
    created_at: str
    updated_at: str
    mode: str | None = None
    focus: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    persona_names: str | None = None
    created_by_user_id: int | None = None
    target_user_id: int | None = None
    exercise_uid: str | None = None
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    status: str = "draft"
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None
    objective_references: list[ObjectiveReference] = Field(default_factory=list)
    # Subset of the targeted criteria (by uid) whose demonstration defines
    # completion. Empty ⇒ legacy free-text completion.
    completion_criterion_uids: list[str] = Field(default_factory=list)
    completion_criteria: str | None = None
    hidden_tests: str | None = None
    prediction_items: list[PredictionItem] = Field(default_factory=list)
    invocation_contract: str | None = None
    decision_points: list[DecisionPoint] = Field(default_factory=list)
    hidden_checks: list[HiddenCheck] = Field(default_factory=list)
    submission_limit: int = 3
    # Manager-only authoring scaffolding: the worked solution the form runs the
    # checks (or hidden tests) against, kept so reopening the exercise does not
    # mean pasting it in again. Deliberately absent from
    # ``StudentExerciseResponse`` — see the note on its ``from_exercise``.
    reference_solution: str | None = None
    before_script: str | None = None
    run_mem_limit_mb: int | None = None
    run_timeout_s: int | None = None
    # The sandbox image this exercise runs in. Concrete, copied down from the
    # module/section at save; None = the deployment's default image.
    runner_image_id: int | None = None
    # The mentor-authored exercise this one was promoted from, if any.
    promoted_from_exercise_id: int | None = None
    evidence_scope: EvidenceScope = Field(default_factory=EvidenceScope)

    @classmethod
    def from_exercise(cls, ex: Exercise) -> "ExerciseResponse":
        return cls(
            id=ex.id,
            kind=ex.kind,
            title=ex.title,
            description=ex.description,
            manager_prompt=ex.manager_prompt,
            topics=ex.topics,
            ta_topics=_ta_topics_from_storage(ex.ta_topics_json),
            created_at=ex.created_at,
            updated_at=ex.updated_at,
            mode=ex.mode,
            focus=ex.focus,
            starter_code=ex.starter_code,
            starter_code_language=ex.starter_code_language,
            allow_student_reset=ex.allow_student_reset,
            persona_names=ex.persona_names,
            created_by_user_id=ex.created_by_user_id,
            target_user_id=ex.target_user_id,
            exercise_uid=ex.exercise_uid,
            slug=ex.slug,
            course_run_id=ex.course_run_id,
            module_id=ex.module_id,
            status=ex.status,
            available_from=ex.available_from,
            available_until=ex.available_until,
            archived_at=ex.archived_at,
            objective_references=_references_from_exercise(ex),
            completion_criterion_uids=_completion_uids_from_exercise(ex),
            completion_criteria=ex.completion_criteria,
            hidden_tests=ex.hidden_tests,
            prediction_items=_prediction_items_from_exercise(ex),
            invocation_contract=ex.invocation_contract,
            decision_points=_decode_uid_items(
                ex.decision_points_json, DecisionPoint, "point_uid"
            ),
            hidden_checks=_decode_uid_items(
                ex.hidden_checks_json, HiddenCheck, "check_uid"
            ),
            submission_limit=ex.submission_limit,
            reference_solution=ex.reference_solution,
            before_script=ex.before_script,
            run_mem_limit_mb=ex.run_mem_limit_mb,
            run_timeout_s=ex.run_timeout_s,
            runner_image_id=ex.runner_image_id,
            promoted_from_exercise_id=ex.promoted_from_exercise_id,
            evidence_scope=_evidence_scope_from_exercise(ex),
        )


class StudentExerciseResponse(BaseModel):
    id: int
    kind: str
    title: str
    description: str | None
    topics: str | None
    ta_topics: list[StudentTaTopic] = Field(default_factory=list)
    created_at: str
    updated_at: str
    mode: str | None = None
    focus: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    persona_names: str | None = None
    created_by_user_id: int | None = None
    target_user_id: int | None = None
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    status: str = "draft"
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None
    objective_references: list[ObjectiveReference] = Field(default_factory=list)
    completion_criteria: str | None = None

    @classmethod
    def from_exercise(cls, ex: Exercise) -> "StudentExerciseResponse":
        return cls(
            id=ex.id,
            kind=ex.kind,
            title=ex.title,
            description=ex.description,
            topics=ex.topics,
            ta_topics=_student_ta_topics_from_storage(ex.ta_topics_json),
            created_at=ex.created_at,
            updated_at=ex.updated_at,
            mode=ex.mode,
            focus=ex.focus,
            starter_code=ex.starter_code,
            starter_code_language=ex.starter_code_language,
            allow_student_reset=ex.allow_student_reset,
            persona_names=ex.persona_names,
            created_by_user_id=ex.created_by_user_id,
            target_user_id=ex.target_user_id,
            slug=ex.slug,
            course_run_id=ex.course_run_id,
            module_id=ex.module_id,
            status=ex.status,
            available_from=ex.available_from,
            available_until=ex.available_until,
            archived_at=ex.archived_at,
            # Grading rubric fields are never sent to students: the evidence
            # extractor scores against them (W7 — applies to every kind).
            # `reference_solution` is absent for the same reason and one more —
            # it is the answer, so it has no field on this model at all rather
            # than a nulled-out one.
            objective_references=[],
            completion_criteria=None,
        )


class CustomExerciseReportItem(BaseModel):
    """One mentor-authored exercise, as its manager meets it.

    ``exercise`` is the *whole* authoring payload — the same ``ExerciseResponse``
    the manager form edits, not a summary of it. Two reasons it is embedded whole
    rather than flattened into named fields here: a manager cannot judge an
    exercise they can only half see (the hidden tests and completion criteria are
    exactly what decides whether it is any good), and the promote flow prefills
    the authoring form straight from this, so a field missing here is a field
    that cannot cross over. A flattened copy would drift from the form's shape
    the first time a kind gains a column.

    The rest is what the report knows and the exercise row does not: who it was
    built for, whether they ever opened it, and whether it can score at all.
    """

    exercise_id: int
    created_at: str
    kind: str
    mode: str | None
    user_id: str
    # The target student's username. The column showed a bare numeric id, which
    # is not something a manager deciding whether to promote can act on.
    username: str | None
    interacted: bool
    details: str | None
    exercise: ExerciseResponse
    # Targeted objective slug → label, resolved through the exercise's own run.
    # Slugs are the storage key; labels are what a manager reads.
    objective_labels: dict[str, str] = Field(default_factory=dict)
    runner_image_title: str | None = None
    # False when the exercise has no course run. Every criterion an exercise
    # targets is resolved through ``course_run_id``, and the resolver
    # early-returns on a NULL one — so such an exercise banks no evidence
    # whatever the student does in it. That makes it a poor promotion source,
    # and it is invisible without saying so.
    scoreable: bool = True
    # The course exercise a manager already promoted this one into, if any — so
    # the same exercise is not adopted twice.
    promoted_to_exercise_id: int | None = None


class ExerciseCountsResponse(BaseModel):
    counts: dict[str, int]


class CreateExerciseRequest(BaseModel):
    kind: str
    title: Annotated[str, Field(max_length=200)]
    description: Annotated[str | None, Field(max_length=2000)] = None
    manager_prompt: Annotated[str | None, Field(max_length=4000)] = None
    topics: Annotated[str | None, Field(max_length=8000)] = None
    ta_topics: list[TaTopic] = Field(default_factory=list)
    mode: str | None = None
    focus: str | None = None
    starter_code: Annotated[str | None, Field(max_length=32000)] = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    status: str = "draft"
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None
    objective_references: list[ObjectiveReference] = Field(default_factory=list)
    completion_criterion_uids: list[str] = Field(default_factory=list)
    completion_criteria: Annotated[str | None, Field(max_length=4000)] = None
    hidden_tests: Annotated[str | None, Field(max_length=32000)] = None
    prediction_items: list[PredictionItem] = Field(default_factory=list)
    invocation_contract: Annotated[str | None, Field(max_length=500)] = None
    decision_points: list[DecisionPoint] = Field(default_factory=list)
    hidden_checks: list[HiddenCheck] = Field(default_factory=list)
    # 0 means unlimited. Caps hidden-check runs only; probing the tool is
    # never metered.
    submission_limit: Annotated[int, Field(ge=0, le=99)] = 3
    # The manager's worked solution, for the authoring form's own test runs.
    reference_solution: Annotated[str | None, Field(max_length=32000)] = None
    before_script: Annotated[str | None, Field(max_length=32000)] = None
    run_mem_limit_mb: Annotated[int | None, Field(ge=64, le=4096)] = None
    run_timeout_s: Annotated[int | None, Field(ge=1, le=120)] = None
    runner_image_id: int | None = None
    # When a brand-new exercise was test-driven before its first save, the test
    # draft holding its pre-save test sessions is linked to the new row so those
    # sessions remain visible when the exercise is edited later.
    adopt_test_draft_id: int | None = None
    # Set when this exercise is being promoted from a mentor-authored one: the
    # student's original it was copied from. Recorded on the copy (the same
    # direction as `test_draft_source_id`), and the trigger for archiving this
    # copy for that one student.
    promoted_from_exercise_id: int | None = None
    evidence_scope: EvidenceScope | None = None
    # The manager has seen, and accepted, that this exercise reaches students
    # while targeting no objective. See `_untargeted_confirmation_detail`.
    confirm_untargeted: bool = False


class UpdateExerciseRequest(BaseModel):
    title: Annotated[str | None, Field(max_length=200)] = None
    description: Annotated[str | None, Field(max_length=2000)] = None
    manager_prompt: Annotated[str | None, Field(max_length=4000)] = None
    topics: Annotated[str | None, Field(max_length=8000)] = None
    ta_topics: list[TaTopic] | None = None
    mode: str | None = None
    focus: str | None = None
    starter_code: Annotated[str | None, Field(max_length=32000)] = None
    starter_code_language: str | None = None
    allow_student_reset: bool | None = None
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    status: str | None = None
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None
    objective_references: list[ObjectiveReference] | None = None
    completion_criterion_uids: list[str] | None = None
    completion_criteria: Annotated[str | None, Field(max_length=4000)] = None
    hidden_tests: Annotated[str | None, Field(max_length=32000)] = None
    prediction_items: list[PredictionItem] | None = None
    invocation_contract: Annotated[str | None, Field(max_length=500)] = None
    decision_points: list[DecisionPoint] | None = None
    hidden_checks: list[HiddenCheck] | None = None
    submission_limit: Annotated[int | None, Field(ge=0, le=99)] = None
    reference_solution: Annotated[str | None, Field(max_length=32000)] = None
    before_script: Annotated[str | None, Field(max_length=32000)] = None
    run_mem_limit_mb: Annotated[int | None, Field(ge=64, le=4096)] = None
    run_timeout_s: Annotated[int | None, Field(ge=1, le=120)] = None
    runner_image_id: int | None = None
    evidence_scope: EvidenceScope | None = None
    confirm_untargeted: bool = False
    # Changelog authoring, carried on the save rather than posted separately so
    # the entry and the edit it describes can never diverge.
    changelog_student_note: Annotated[str | None, Field(max_length=4000)] = None
    changelog_internal_note: Annotated[str | None, Field(max_length=4000)] = None
    # Whether to end the sessions this edit affects. Defaults to keeping them:
    # most edits are safe for a running session, and the ones that are not are
    # named by the impact preview so the manager chooses deliberately.
    reset_sessions: bool = False


def _exercise_repo(request: Request):
    return request.app.state.exercise_repo


def _runner_image_repo(request: Request):
    """The image repository, when wired. Optional so route tests that build a
    partial app still resolve to the runner's default image."""
    return getattr(request.app.state, "runner_image_repo", None)


async def _check_runner_image(request: Request, image_id: int | None) -> None:
    """Reject a selection naming an image this deployment does not have.

    A dangling FK would silently fall back to the default image at run time,
    which reads as the picker having lied rather than as a misconfiguration.
    """
    if image_id is None:
        return
    repo = _runner_image_repo(request)
    if repo is None:
        return
    if await repo.get(image_id) is None:
        raise HTTPException(status_code=422, detail="Runner image not found")


def _exercise_file_store(request: Request):
    return request.app.state.exercise_file_store


def _user_state_repo(request: Request) -> UserExerciseStateRepository:
    return request.app.state.user_exercise_state_repo


def _issue_report_repo(request: Request):
    return request.app.state.issue_report_repo


def _shared_exercise_repo(request: Request):
    return request.app.state.shared_exercise_repo


def _course_repo(request: Request):
    return request.app.state.course_repo


def _ui_state_repo(request: Request):
    return getattr(request.app.state, "ui_state_repo", None)


def _changelog_repo(request: Request):
    """Optional so route tests that build a partial app still save."""
    return getattr(request.app.state, "exercise_changelog_repo", None)


def _conv_repo(request: Request):
    return request.app.state.conv_repo


def _chat_service(request: Request):
    return request.app.state.chat_service


def _exercise_drafter(request: Request):
    return request.app.state.exercise_drafter


def _evidence_repo(request: Request):
    return request.app.state.evidence_repo


async def _debrief_summary_for(
    request: Request,
    exercise: Exercise,
    user_id: str,
    cleared_event_id: int = 0,
) -> DebriefSummaryResponse | None:
    if exercise.kind != "ta_office_hours":
        return None
    debrief = await build_exercise_debrief(
        evidence_repo=_evidence_repo(request),
        course_repo=_course_repo(request),
        conv_repo=_conv_repo(request),
        exercise=exercise,
        user_id=user_id,
        include_materials=False,
    )
    if debrief is None:
        return None
    # Whole review-flag policy lives here so the client ships no logic: show the
    # badge only when there is something to review AND newer evidence exists than
    # the student has already cleared (dismiss / mentor review).
    show_review_badge = (
        debrief.needs_review and debrief.latest_event_id > cleared_event_id
    )
    return DebriefSummaryResponse(
        needs_review=debrief.needs_review,
        flagged_count=sum(len(topic.flagged) for topic in debrief.topics),
        latest_event_id=debrief.latest_event_id,
        show_review_badge=show_review_badge,
    )


async def _clear_review_flag(request: Request, exercise_id: int, user_id: str) -> None:
    """Snapshot the current evidence watermark as "seen" for this student × exercise.

    Reused by the explicit dismiss endpoint and by starting a mentor review, so the
    "Review suggested" badge clears only on those deliberate actions (note 21). A
    no-op when the student has no evidence yet.
    """
    latest = await _evidence_repo(request).max_event_id(
        user_id=user_id, exercise_id=exercise_id
    )
    if latest is None:
        return
    await _user_state_repo(request).clear_review_flag(
        user_id, exercise_id, event_id=latest
    )


class TopicStateResponse(BaseModel):
    topic_uid: str
    status: str
    # Per-topic changelog badge. TA edits are almost always about one topic, and
    # a badge on the topics that did not change would assert something false.
    changelog: "ChangelogBadge | None" = None


class ChangelogBadge(BaseModel):
    """What the "Updated" / "Session reset" badge should say, or None for no badge.

    Computed here rather than in the client because the answer depends on rows
    the client cannot see: entries scoped to TA topics this student has never
    opened are withheld entirely, so a count taken client-side would badge a
    change the student is not allowed to read.
    """

    unread_count: int
    # The newest unread entry's timestamp (UTC). The client renders it in the
    # course run's zone; it is what answers "since I last worked on this?".
    latest_at: str
    # The newest unread entry ended sessions, so the badge reads "Session reset"
    # rather than "Updated" — a different message with a different urgency.
    sessions_reset: bool


class DebriefSummaryResponse(BaseModel):
    needs_review: bool
    flagged_count: int
    latest_event_id: int
    # Server-computed badge decision; the client renders the "Review suggested"
    # badge purely from this (no localStorage seen-state policy).
    show_review_badge: bool = False


class CompletionSummaryResponse(BaseModel):
    """The assessed half of the card's two completion indicators.

    Deliberately separate from ``state``: that is the student's own claim, this
    is the verdict against the manager's completion definition. See
    ``state_aggregation`` for why the two are never merged.
    """

    state: str  # 'not_applicable' | 'none' | 'partial' | 'met'
    met_count: int = 0
    total_count: int = 0


class StudentExerciseListItem(BaseModel):
    exercise: StudentExerciseResponse
    display_title: str
    original_title: str
    state: str
    completion: CompletionSummaryResponse
    # The session the assessed verdict came from, so the card can open its
    # summary. None until the pipeline has produced evidence.
    latest_conv_id: str | None = None
    manual_status: str | None = None
    pinned: bool = False
    topic_states: list[TopicStateResponse] = Field(default_factory=list)
    archived_at: str | None = None
    manager_archived: bool = False
    student_archived: bool = False
    debrief: DebriefSummaryResponse | None = None
    # Exercise-level changelog badge. For TA office hours this counts only the
    # entries scoped to topics this student has started, plus exercise-wide
    # ones — see `_changelog_badges`.
    changelog: ChangelogBadge | None = None
    # TA office hours: how many of this student's started topics carry an unread
    # entry, so the parent card can say "2 topics updated" rather than a bare
    # "Updated" that none of the topics would bear out.
    changelog_topic_count: int = 0
    # Module the exercise belongs to, for grouping the student list. None for
    # custom (mentor-created) exercises, which carry no module_id.
    module_title: str | None = None
    module_position: int | None = None
    # Section (group of modules) the exercise's module belongs to, for the
    # section-level collapse in the student list. None for custom exercises.
    section_id: int | None = None
    section_title: str | None = None
    section_position: int | None = None


class StudentListResponse(BaseModel):
    active: list[StudentExerciseListItem]
    archived: list[StudentExerciseListItem]
    # The course run's timezone, so a changelog badge dates its newest entry the
    # same way the changelog itself will.
    timezone: str = "UTC"


class StudentStatePatchRequest(BaseModel):
    display_title: Annotated[str | None, Field(max_length=200)] = None
    manual_status: Literal["not_started", "in_progress", "finished"] | None = None
    pinned: bool | None = None
    topic_uid: Annotated[str | None, Field(max_length=120)] = None
    status: Literal["not_started", "in_progress", "finished"] | None = None


class StudentIssueReportRequest(BaseModel):
    title: Annotated[str, Field(max_length=200)]
    description: Annotated[str | None, Field(max_length=4000)] = None
    conv_id: str | None = None
    topic_uid: str | None = None


class StudentRestartRequest(BaseModel):
    conv_id: str


class StudentShareWithMentorRequest(BaseModel):
    topic_uid: Annotated[str | None, Field(max_length=120)] = None
    conv_id: Annotated[str | None, Field(max_length=200)] = None


def _badge_from(unread: list) -> ChangelogBadge | None:
    """The badge for a set of unread entries, or None when there are none.

    The badge *is* the unread signal — there is deliberately no read/unread
    styling, because encoding "already read" as a paler pill puts real meaning
    back onto colour. Once read the badge goes; the changelog stays reachable
    from the card menu.
    """
    if not unread:
        return None
    newest = max(unread, key=lambda e: e.id)
    return ChangelogBadge(
        unread_count=len(unread),
        latest_at=newest.created_at,
        sessions_reset=newest.sessions_reset,
    )


async def _changelog_badges(
    request: Request,
    *,
    user_id: str,
    exercises: list[Exercise],
    started_by_exercise: dict[int, set[str]],
) -> dict[int, tuple[ChangelogBadge | None, dict[str, ChangelogBadge], int]]:
    """Badge data for a whole list of exercises, in two queries rather than 2N.

    Returns, per exercise id: the parent-card badge, a badge per TA topic, and
    how many started topics carry one. The topic count is what keeps the parent
    card honest — "1 topic updated" instead of an "Updated" that only one of
    four topics would bear out.
    """
    repo = _changelog_repo(request)
    if repo is None or not exercises:
        return {}
    ui_state_repo = _ui_state_repo(request)
    ui_state = await ui_state_repo.get_all(user_id) if ui_state_repo else {}
    grouped = await repo.list_for_exercises([ex.id for ex in exercises])

    result: dict[int, tuple[ChangelogBadge | None, dict[str, ChangelogBadge], int]] = {}
    for ex in exercises:
        started = started_by_exercise.get(ex.id, set())
        if not started:
            # Never worked on it: a changelog would be noise, and for TA office
            # hours it would give away a question they have not been asked yet.
            continue
        entries = [
            e for e in grouped.get(ex.id, [])
            if e.student_visible and e.topic_uid in started
        ]
        if not entries:
            continue
        unread = unread_entries(entries, ui_state, ex.id)
        parent = _badge_from(unread)
        by_topic: dict[str, ChangelogBadge] = {}
        for topic_uid in {e.topic_uid for e in unread if e.topic_uid}:
            badge = _badge_from([e for e in unread if e.topic_uid == topic_uid])
            if badge is not None:
                by_topic[topic_uid] = badge
        result[ex.id] = (parent, by_topic, len(by_topic))
    return result


@router.get("/student-list", response_model=StudentListResponse)
async def get_student_list(
    kind: str,
    request: Request,
    at: Annotated[str | None, Query()] = None,
    user: User = Depends(require_auth),
) -> StudentListResponse:
    exercise_repo = _exercise_repo(request)
    state_repo = _user_state_repo(request)
    course_repo = _course_repo(request)
    # `at` is a manager-only preview; students must not see scheduled exercises early.
    now = _parse_at(at if user.role == "manager" else None)
    visibility_records = await exercise_repo.list_visibility_by_kind(
        kind, now=now, user_id=user.id
    )

    # Resolve module title/position (and its section) once per distinct module for
    # list grouping.
    module_meta: dict[int, tuple[str, int]] = {}
    module_section: dict[int, int] = {}
    section_meta: dict[int, tuple[str, int]] = {}
    for module_id in {r.exercise.module_id for r in visibility_records if r.exercise.module_id}:
        module = await course_repo.get_module(module_id)
        if module is not None:
            module_meta[module_id] = (module.title, module.position)
            module_section[module_id] = module.section_id
            if module.section_id not in section_meta:
                section = await course_repo.get_section(module.section_id)
                if section is not None:
                    section_meta[module.section_id] = (section.title, section.position)

    # Assessed-completion inputs, fetched once for the whole list rather than
    # per card: one events query for this student, then a uid→criterion cache
    # shared across exercises that tick the same criteria.
    completion = await ExerciseCompletionResolver.build(
        course_repo=course_repo,
        evidence_repo=getattr(request.app.state, "evidence_repo", None),
        user_id=str(user.id),
    )

    # Hoisted out of the loop below so the changelog badges can be computed for
    # the whole list at once — a query per card would be one per exercise on
    # every list load.
    state_by_exercise = {
        r.exercise.id: await state_repo.list_states_for_exercise(user.id, r.exercise.id)
        for r in visibility_records
    }
    badges = await _changelog_badges(
        request,
        user_id=user.id,
        exercises=[r.exercise for r in visibility_records],
        started_by_exercise={
            ex_id: started_scopes_from_rows(rows)
            for ex_id, rows in state_by_exercise.items()
        },
    )

    active: list[StudentExerciseListItem] = []
    archived: list[StudentExerciseListItem] = []
    for record in visibility_records:
        ex = record.exercise
        meta = module_meta.get(ex.module_id) if ex.module_id else None
        section_id = module_section.get(ex.module_id) if ex.module_id else None
        sec_meta = section_meta.get(section_id) if section_id is not None else None
        state_rows = state_by_exercise[ex.id]
        parent_badge, topic_badges, topic_badge_count = badges.get(ex.id, (None, {}, 0))
        parent = next((r for r in state_rows if r.topic_uid == ""), None)
        student_archived = parent is not None and parent.archived_at is not None
        manager_archived = not record.visible
        if not student_archived and not manager_archived:
            bucket = active
            archived_at: str | None = None
        elif student_archived:
            bucket = archived
            archived_at = parent.archived_at  # student archive timestamp, sticky
        elif manager_archived and state_rows:
            # User has interacted but exercise is no longer visible.
            bucket = archived
            archived_at = ex.archived_at  # fall back to course-wide archive timestamp
        else:
            # manager_archived with no interaction → omit entirely
            continue

        bucket.append(
            StudentExerciseListItem(
                exercise=StudentExerciseResponse.from_exercise(ex),
                display_title=_display_title_for(ex, parent),
                original_title=ex.title,
                state=_aggregate_state(ex, state_rows),
                completion=CompletionSummaryResponse(
                    **vars(await completion.summarize(ex))
                ),
                latest_conv_id=_latest_attempt_conv_id(completion.events_for(ex.id)),
                manual_status=parent.manual_status if parent is not None else None,
                pinned=parent.pinned if parent is not None else False,
                topic_states=[
                    TopicStateResponse(
                        topic_uid=r.topic_uid,
                        status=r.status,
                        changelog=topic_badges.get(r.topic_uid),
                    )
                    for r in state_rows if r.topic_uid
                ],
                changelog=parent_badge,
                changelog_topic_count=topic_badge_count,
                archived_at=archived_at,
                manager_archived=manager_archived,
                student_archived=student_archived,
                debrief=await _debrief_summary_for(
                    request,
                    ex,
                    user.id,
                    cleared_event_id=(
                        parent.review_flag_cleared_event_id if parent is not None else 0
                    ),
                ),
                module_title=meta[0] if meta else None,
                module_position=meta[1] if meta else None,
                section_id=section_id,
                section_title=sec_meta[0] if sec_meta else None,
                section_position=sec_meta[1] if sec_meta else None,
            )
        )

    active.sort(key=lambda item: (not item.pinned, item.display_title.casefold()))
    archived.sort(
        key=lambda item: (
            -(_iso_to_sort_key(item.archived_at)),
            item.display_title.casefold(),
        )
    )
    from ..usage.periods import resolve_usage_timezone_name

    return StudentListResponse(
        active=active,
        archived=archived,
        timezone=await resolve_usage_timezone_name(
            request.app.state.config_repo, course_repo
        ),
    )


def _iso_to_sort_key(value: str | None) -> float:
    """Return a numeric sort key for an ISO timestamp; None sorts last."""
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(value.replace(" ", "+")).timestamp()
    except ValueError:
        return 0.0


def _display_title_for(exercise: Exercise, parent: UserExerciseState | None) -> str:
    value = parent.display_title if parent is not None else None
    return value.strip() if value and value.strip() else exercise.title


@router.get("/active-list", response_model=list[StudentExerciseResponse])
async def list_active_exercises(
    kind: str,
    request: Request,
    at: Annotated[str | None, Query()] = None,
    user: User = Depends(require_auth),
) -> list[StudentExerciseResponse]:
    repo = _exercise_repo(request)
    # `at` is a manager-only preview; students must not see scheduled exercises early.
    now = _parse_at(at if user.role == "manager" else None)
    exercises = await repo.list_available_by_kind(kind, user_id=user.id, now=now)
    return [StudentExerciseResponse.from_exercise(ex) for ex in exercises]


async def _student_visible_exercise(
    request: Request, exercise_id: int, user: User
) -> Exercise:
    """One exercise, if this student may see it at all.

    A user-scoped custom exercise is visible only to its target student; a shared
    manager exercise only while its availability window is open (managers may
    preview outside it). A hidden/unauthorized id returns 404 rather than leaking
    its existence.
    """
    ex = await _exercise_repo(request).get(exercise_id)
    if ex is None or ex.is_test_draft:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if ex.target_user_id is not None:
        if str(ex.target_user_id) != str(user.id):
            raise HTTPException(status_code=404, detail="Exercise not found")
    elif user.role != "manager":
        visible, _reason = is_window_visible(
            status=ex.status,
            available_from=ex.available_from,
            available_until=ex.available_until,
            archived_at=ex.archived_at,
            now=_now(),
        )
        if not visible:
            raise HTTPException(status_code=404, detail="Exercise not found")
    return ex


@router.get("/{exercise_id}/student-view", response_model=StudentExerciseResponse)
async def get_student_exercise_view(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> StudentExerciseResponse:
    """Fetch a single exercise in the student-facing shape, for launching it.

    Backs the clickable exercise links the mentor emits in chat (a link carries
    only the exercise id, not its kind, so the client resolves the full record
    here before routing to the right session view).
    """
    return StudentExerciseResponse.from_exercise(
        await _student_visible_exercise(request, exercise_id, user)
    )


class TopicProgressItem(BaseModel):
    """Both completion axes for one TA topic, in the shape the topic card draws.

    The same pair the exercise card carries: ``state`` is the student's own
    claim, ``completion`` the assessed verdict. See ``state_aggregation``.
    """

    topic_uid: str
    state: str
    completion: CompletionSummaryResponse


@router.get("/{exercise_id}/topic-progress", response_model=list[TopicProgressItem])
async def get_topic_progress(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> list[TopicProgressItem]:
    """Per-topic progress for the requesting student (own data only).

    The topic picker is reached with a snapshot of the exercise captured when it
    was launched, and returns to it after a session — so without a live read it
    shows a status the student has already changed, and can never show an
    assessed verdict, which only lands once the pipeline has run. Empty for an
    exercise with no topics rather than an error: "no topics" is an answer.
    """
    ex = await _student_visible_exercise(request, exercise_id, user)
    topic_uids = _topic_uids_from_exercise(ex)
    if not topic_uids:
        return []
    state_rows = await _user_state_repo(request).list_states_for_exercise(user.id, ex.id)
    status_by_uid = {row.topic_uid: row.status for row in state_rows if row.topic_uid}
    completion = await ExerciseCompletionResolver.build(
        course_repo=_course_repo(request),
        evidence_repo=getattr(request.app.state, "evidence_repo", None),
        user_id=str(user.id),
    )
    completions = await completion.topic_completions(ex)
    return [
        TopicProgressItem(
            topic_uid=uid,
            state=status_by_uid.get(uid, "not_started"),
            completion=CompletionSummaryResponse(
                **vars(completions.get(uid, CompletionSummary(state="none")))
            ),
        )
        for uid in topic_uids
    ]


async def _usernames_by_id(request: Request) -> dict[int, str]:
    """``user_id → username`` for resolving the student a custom exercise targets."""
    user_repo = getattr(request.app.state, "user_repo", None)
    if user_repo is None:
        return {}
    try:
        return {user.id: user.username for user in await user_repo.list_users()}
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning("could not load usernames for the custom report: %s", exc)
        return {}


async def _objective_labels_by_run(
    request: Request, exercises: list[Exercise]
) -> dict[tuple[int, str], str]:
    """``(course_run_id, slug) → label`` for every objective these exercises target.

    Batched one query per distinct run rather than one per targeted slug: the
    report is a whole-deployment listing, and a per-slug lookup would issue a
    query per objective per exercise.
    """
    course_repo = _course_repo(request)
    if course_repo is None:
        return {}
    run_ids = {ex.course_run_id for ex in exercises if ex.course_run_id is not None}
    labels: dict[tuple[int, str], str] = {}
    for run_id in run_ids:
        try:
            for objective in await course_repo.list_objectives(run_id):
                labels[(run_id, objective.slug)] = objective.label
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("could not load objectives for run %s: %s", run_id, exc)
    return labels


async def _image_titles(request: Request, exercises: list[Exercise]) -> dict[int, str]:
    """``runner_image_id → title`` for the images these exercises run in."""
    image_repo = _runner_image_repo(request)
    if image_repo is None:
        return {}
    titles: dict[int, str] = {}
    for image_id in {ex.runner_image_id for ex in exercises if ex.runner_image_id}:
        try:
            image = await image_repo.get(image_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("could not load runner image %s: %s", image_id, exc)
            continue
        if image is not None:
            titles[image_id] = image.title
    return titles


@router.get("/custom-report", response_model=list[CustomExerciseReportItem])
async def list_custom_exercises(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[CustomExerciseReportItem]:
    """Every mentor-authored exercise, with the full design a manager needs to
    judge it — and, via ``ExerciseResponse``, to promote it."""
    repo = _exercise_repo(request)
    records = await repo.list_all_custom_exercises()
    exercises = [r.exercise for r in records]
    labels_by_run = await _objective_labels_by_run(request, exercises)
    image_titles = await _image_titles(request, exercises)
    usernames = await _usernames_by_id(request)
    promoted_targets = await repo.promoted_targets_by_source()

    result = []
    for r in records:
        ex = r.exercise
        if ex.kind == "ta_office_hours":
            details = "\n".join(topic.question for topic in _ta_topics_from_storage(ex.ta_topics_json))
        else:
            details = ex.description
        objective_labels = {}
        if ex.course_run_id is not None:
            for ref in _references_from_exercise(ex):
                label = labels_by_run.get((ex.course_run_id, ref.objective_slug))
                if label is not None:
                    objective_labels[ref.objective_slug] = label
        result.append(CustomExerciseReportItem(
            exercise_id=ex.id,
            created_at=ex.created_at,
            kind=ex.kind,
            mode=ex.mode,
            user_id=str(ex.target_user_id or ""),
            username=usernames.get(ex.target_user_id) if ex.target_user_id else None,
            interacted=r.interacted,
            details=details,
            exercise=ExerciseResponse.from_exercise(ex),
            objective_labels=objective_labels,
            runner_image_title=(
                image_titles.get(ex.runner_image_id) if ex.runner_image_id else None
            ),
            scoreable=ex.course_run_id is not None,
            promoted_to_exercise_id=promoted_targets.get(ex.id),
        ))
    return result


class ExercisePackageImportRequest(BaseModel):
    package_base64: str
    course_run_id: int
    # Optional: the module the imported drafts belong to, which is what selects
    # their sandbox image. Left unset they inherit the deployment default, which
    # a manager can change in the form before publishing.
    module_id: int | None = None


async def _image_recipes(
    request: Request, exercises: list[Exercise]
) -> tuple[list[dict], dict[int, str]]:
    """The image recipes these exercises need, and ``image_id -> slug``.

    Recipes, never images: a tarball is GB-scale and built for one host's
    architecture, a Dockerfile is a few hundred bytes and builds for whatever
    host receives it. The built-in image is referenced by slug but never
    exported — every deployment already has it.
    """
    image_repo = _runner_image_repo(request)
    recipes: list[dict] = []
    slug_by_id: dict[int, str] = {}
    if image_repo is None:
        return recipes, slug_by_id
    for image_id in sorted(
        {ex.runner_image_id for ex in exercises if ex.runner_image_id is not None}
    ):
        image = await image_repo.get(image_id)
        if image is None:
            continue
        slug_by_id[image.id] = image.slug
        if image.is_builtin:
            continue
        recipes.append(
            {
                "slug": image.slug,
                "title": image.title,
                "description": image.description,
                "packages": image.packages,
                "dockerfile": image.dockerfile,
                "default_mem_limit_mb": image.default_mem_limit_mb,
                "platform": image.platform,
                "tool_checks": image.tool_checks,
            }
        )
    return recipes, slug_by_id


async def _import_image_recipes(request: Request, manifest: dict) -> dict[str, int]:
    """Create rows for the package's images; return ``{slug: id}``.

    Imported images arrive as drafts — the package carries a Dockerfile, not an
    image, so nothing is runnable until the receiving manager builds it. An
    exercise pointing at an unbuilt image falls back to the default at run time
    rather than failing, so it is usable immediately and gets its real
    environment once the build is done.

    An image whose slug already exists is **reused, never overwritten**: a second
    package sharing an image must not reset a working build back to draft or
    replace a Dockerfile the local manager has since edited. Same rule as the
    course importer, for the same reasons.
    """
    image_repo = _runner_image_repo(request)
    by_slug: dict[str, int] = {}
    if image_repo is None:
        return by_slug
    for payload in manifest.get("runner_images") or []:
        slug = str(payload.get("slug") or "").strip()
        if not slug:
            continue
        existing = await image_repo.get_by_slug(slug)
        if existing is not None:
            by_slug[slug] = existing.id
            continue
        image = await image_repo.create(
            slug=slug,
            title=payload.get("title") or slug,
            dockerfile=payload.get("dockerfile") or "",
            description=payload.get("description") or "",
            packages=list(payload.get("packages") or []),
            default_mem_limit_mb=payload.get("default_mem_limit_mb"),
            platform=payload.get("platform"),
            tool_checks=list(payload.get("tool_checks") or []),
        )
        by_slug[slug] = image.id
    builtin = await image_repo.get_by_slug(BUILTIN_IMAGE_SLUG)
    if builtin is not None:
        by_slug.setdefault(BUILTIN_IMAGE_SLUG, builtin.id)
    return by_slug


def _package_bytes_or_422(raw: str) -> bytes:
    try:
        return base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail="package_base64 must be valid base64"
        ) from exc


async def _exercise_package_plan(request: Request, body: ExercisePackageImportRequest):
    """The shared read-validate-plan half of preview and import.

    One code path so the preview cannot promise something the import then does
    differently — the two would otherwise drift precisely where it matters, in
    renames and unmatched objectives.
    """
    course_repo = _course_repo(request)
    run = await course_repo.get_run(body.course_run_id) if course_repo else None
    if run is None:
        raise HTTPException(status_code=404, detail="Course run not found")
    try:
        manifest = read_package(_package_bytes_or_422(body.package_base64))
    except PackageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    repo = _exercise_repo(request)
    run_slugs = {o.slug for o in await course_repo.list_objectives(run.id)}
    taken_titles: dict[str, set[str]] = {}
    for existing in await repo.list_by_course_run(run.id):
        taken_titles.setdefault(existing.kind, set())
    # Titles are unique per kind across the whole deployment, not per run.
    for kind in {str(e.get("kind")) for e in manifest["exercises"]}:
        taken_titles[kind] = {
            ex.title.strip().casefold() for ex in await repo.list_by_kind(kind)
        }
    taken_slugs = {
        ex.slug for ex in await repo.list_by_course_run(run.id) if ex.slug
    }
    plan = plan_import(
        manifest,
        run_objective_slugs=run_slugs,
        taken_titles_by_kind=taken_titles,
        taken_slugs=taken_slugs,
        run_section_slugs={s.slug for s in await course_repo.list_sections(run.id)},
        run_module_slugs={m.slug for m in await course_repo.list_modules(run.id)},
    )
    return run, plan


@router.get("/package")
async def export_exercise_package(
    request: Request,
    exercise_ids: str,
    _user: User = Depends(require_role("manager")),
) -> Response:
    """Export mentor-authored exercises as a package another deployment can read."""
    try:
        ids = [int(part) for part in exercise_ids.split(",") if part.strip()]
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail="exercise_ids must be a comma-separated list of ids"
        ) from exc
    if not ids:
        raise HTTPException(status_code=422, detail="No exercises selected")

    repo = _exercise_repo(request)
    exercises = []
    for exercise_id in ids:
        exercise = await repo.get(exercise_id)
        if exercise is None:
            raise HTTPException(
                status_code=404, detail=f"Exercise not found: {exercise_id}"
            )
        if exercise.is_test_draft:
            # A scratch row holding a manager's in-progress config so a test
            # session can run against it — not an exercise anyone can adopt.
            raise HTTPException(
                status_code=422,
                detail=f"Exercise {exercise_id} is a test draft, not an exercise.",
            )
        exercises.append(exercise)

    source_run_slug = None
    course_repo = _course_repo(request)
    run_ids = {ex.course_run_id for ex in exercises if ex.course_run_id is not None}
    if course_repo is not None and len(run_ids) == 1:
        run = await course_repo.get_run(next(iter(run_ids)))
        source_run_slug = run.slug if run is not None else None

    # Data files are bytes and travel in the zip; the image travels as a recipe.
    # Both are read here rather than in the package module, which has no
    # repository or filesystem handles by design.
    file_store = _exercise_file_store(request)
    data_files: dict[int, list[tuple[str, bytes]]] = {}
    for exercise in exercises:
        carried: list[tuple[str, bytes]] = []
        for filename, host_path in await file_store.files_for_run(exercise.id):
            try:
                carried.append((filename, Path(host_path).read_bytes()))
            except OSError as exc:  # pragma: no cover - defensive
                logger.warning(
                    "skipping unreadable data file %s for exercise %s: %s",
                    filename,
                    exercise.id,
                    exc,
                )
        if carried:
            data_files[exercise.id] = carried

    runner_images, image_slug_by_id = await _image_recipes(request, exercises)

    payload = build_package(
        exercises,
        source_run_slug=source_run_slug,
        data_files=data_files,
        runner_images=runner_images,
        image_slug_by_id=image_slug_by_id,
    )
    return Response(
        content=payload,
        media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="mentor-exercises.zip"'
        },
    )


@router.post("/package/preview")
async def preview_exercise_package_import(
    body: ExercisePackageImportRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """What importing this package into the run would produce. Creates nothing."""
    _run, plan = await _exercise_package_plan(request, body)
    return {
        "exercises": [
            {key: value for key, value in item.items() if key != "payload"}
            for item in plan
        ]
    }


@router.post("/package/import")
async def execute_exercise_package_import(
    body: ExercisePackageImportRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """Adopt the packaged exercises into an existing run, as drafts.

    Drafts because this is promotion across a deployment boundary: the receiving
    manager did not author these and should see them in the form before a cohort
    does — and because an exercise whose objectives did not all match must be
    scoped before it can be published at all.
    """
    run, plan = await _exercise_package_plan(request, body)
    repo = _exercise_repo(request)
    package = _package_bytes_or_422(body.package_base64)
    manifest = read_package(package)
    image_id_by_slug = await _import_image_recipes(request, manifest)
    file_store = _exercise_file_store(request)
    imported = []
    for item in plan:
        payload = item["payload"]
        created = await repo.create(
            kind=item["kind"],
            title=item["title"],
            slug=item["slug"],
            course_run_id=run.id,
            module_id=body.module_id,
            description=payload.get("description"),
            manager_prompt=payload.get("manager_prompt"),
            topics=payload.get("topics"),
            ta_topics_json=json.dumps(
                payload.get("ta_topics") or [], separators=(",", ":")
            ),
            mode=payload.get("mode"),
            focus=payload.get("focus"),
            starter_code=payload.get("starter_code"),
            starter_code_language=payload.get("starter_code_language"),
            allow_student_reset=bool(payload.get("allow_student_reset", True)),
            # Always a draft, never the source's status — see the docstring.
            status="draft",
            objective_ids_json=json.dumps(
                item["objective_slugs"], separators=(",", ":")
            ),
            objective_criteria_uids_json=json.dumps(
                {
                    slug: uids
                    for slug, uids in (payload.get("objective_criteria_uids") or {}).items()
                    if slug in item["objective_slugs"]
                },
                separators=(",", ":"),
                sort_keys=True,
            ),
            completion_criterion_uids_json=json.dumps(
                payload.get("completion_criterion_uids") or [], separators=(",", ":")
            ),
            evidence_scope_json=evidence_scope_to_storage(
                item["evidence_scope"]["sections"], item["evidence_scope"]["modules"]
            ),
            completion_criteria=payload.get("completion_criteria"),
            hidden_tests=payload.get("hidden_tests"),
            before_script=payload.get("before_script"),
            prediction_items_json=json.dumps(
                payload.get("prediction_items") or [], separators=(",", ":")
            ),
            invocation_contract=payload.get("invocation_contract"),
            decision_points_json=json.dumps(
                payload.get("decision_points") or [], separators=(",", ":")
            ),
            hidden_checks_json=json.dumps(
                payload.get("hidden_checks") or [], separators=(",", ":")
            ),
            submission_limit=(
                payload["submission_limit"]
                if isinstance(payload.get("submission_limit"), int)
                else 3
            ),
            reference_solution=payload.get("reference_solution"),
            run_mem_limit_mb=payload.get("run_mem_limit_mb"),
            run_timeout_s=payload.get("run_timeout_s"),
            runner_image_id=(
                image_id_by_slug.get(payload.get("runner_image_slug"))
                if body.module_id is None
                else None
            ),
        )
        # Data files are part of what the exercise *is* — its setup script and
        # hidden tests are often written against them, and one that arrives
        # without them breaks only when a student runs it.
        with zipfile.ZipFile(io.BytesIO(package)) as zf:
            for data_file in payload.get("data_files") or []:
                filename = data_file.get("filename")
                path = data_file.get("path")
                if not filename or not path:
                    continue
                try:
                    raw = zf.read(path)
                except KeyError:
                    logger.warning(
                        "package names a data file it does not contain: %s", path
                    )
                    continue
                await file_store.add(
                    exercise_id=created.id, filename=filename, data=raw
                )
        imported.append(
            {
                "exercise_id": created.id,
                "title": created.title,
                "slug": created.slug,
                "kind": created.kind,
                "renamed_from": item["renamed_from"],
                "unmatched_objective_slugs": item["unmatched_objective_slugs"],
                "unmatched_evidence_scope": item["unmatched_evidence_scope"],
            }
        )
    return {"imported": imported}


class DraftExerciseRequest(BaseModel):
    kind: str
    course_run_id: int
    objective_slugs: list[str] = Field(default_factory=list)
    # Per-objective subset of mastery-criteria UIDs to target ({slug: [uid]}).
    criterion_uids: dict[str, list[str]] = Field(default_factory=dict)
    subject: Annotated[str | None, Field(max_length=500)] = None


@router.post("/draft")
async def draft_exercise(
    body: DraftExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """AI-draft a candidate exercise to populate the creation form (no persistence)."""
    if body.kind not in _KIND_MAP:
        raise HTTPException(status_code=422, detail="Unknown exercise kind")
    if not [s for s in body.objective_slugs if s.strip()] and not (body.subject or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Pick an objective to target, or describe the exercise in the subject hint",
        )
    drafter = _exercise_drafter(request)
    try:
        return await drafter.draft(
            kind=body.kind,
            course_run_id=body.course_run_id,
            objective_slugs=body.objective_slugs,
            criterion_uids=body.criterion_uids,
            subject=body.subject,
            user_id=_user.id,
        )
    except DraftError as exc:
        raise HTTPException(status_code=502, detail=f"Drafting failed: {exc}") from exc


# Statuses from which students can reach an exercise. `draft` and `archived` are
# the two that keep it away from them, and are the two the publish guard lets
# through unchecked.
_STUDENT_REACHABLE_STATUSES = {"available", "scheduled"}


def _unscoreable_reason(*, status: str | None, course_run_id: int | None) -> str | None:
    """Why an exercise in this state would bank no evidence, or None.

    **No course run** makes an exercise unscoreable: every objective it targets
    or observes is resolved through ``course_run_id``, and
    ``_tiered_objectives_for_exercise`` early-returns on a NULL one. The student
    does the work and banks nothing.

    Targeting no objective is *not* in this list any more. An untargeted
    exercise is scored, observed-only, against its evidence scope — a choice a
    manager may make, confirmed rather than refused (see
    ``_untargeted_confirmation_detail``).

    Only ever a problem for an exercise students can *reach*: a draft may lack a
    run for as long as its author needs — that is what a draft is for — and an
    archived one has been taken away from students already.
    """
    if status not in _STUDENT_REACHABLE_STATUSES:
        return None
    if course_run_id is None:
        return (
            "An exercise students can reach must belong to a course run — without "
            "one it targets no criteria and records no mastery evidence, however "
            "well a student does in it. Set a course run, or leave it as a draft."
        )
    return None


def _publish_guard_error(
    *,
    status: str | None,
    course_run_id: int | None,
    existing: Exercise | None = None,
) -> str | None:
    """Refuse an edit that would newly expose an unscoreable exercise to students.

    Deliberately "do not make it worse" rather than "must be valid". An exercise
    that is *already* published without a course run predates this rule, and a
    flat validity check would freeze it solid: the manager could not rename it,
    fix its description, or edit it toward compliance, because every save would
    re-fail on a state the save did not introduce. Refusing only *new* violations
    keeps those exercises editable — including editable into a state that passes
    — while closing the transition that creates the problem.

    ``existing`` is None on the create path, where there is no prior state and
    every violation is therefore new.
    """
    reason = _unscoreable_reason(status=status, course_run_id=course_run_id)
    if reason is None:
        return None
    if existing is not None and _unscoreable_reason(
        status=existing.status, course_run_id=existing.course_run_id
    ):
        return None
    return reason


UNTARGETED_CONFIRMATION_CODE = "untargeted_confirmation_required"


def _reachable_and_untargeted(status: str | None, objective_ids_json: str | None) -> bool:
    if status not in _STUDENT_REACHABLE_STATUSES:
        return False
    try:
        slugs = json.loads(objective_ids_json or "[]")
    except json.JSONDecodeError:
        slugs = []
    return not (isinstance(slugs, list) and any(str(s).strip() for s in slugs))


async def _observed_scope_description(
    course_repo, *, course_run_id: int | None, module_id: int | None, evidence_scope_json: str
) -> str:
    """What an untargeted exercise's sessions will be scored against, in words.

    Mirrors the fallback order of ``Summarizer._tiered_objectives_for_exercise``:
    the explicit scope, else the exercise's own section, else the whole run.
    """
    scope = parse_evidence_scope(evidence_scope_json)
    if course_repo is not None and course_run_id is not None:
        if not scope.is_empty:
            sections = {s.slug: s.title for s in await course_repo.list_sections(course_run_id)}
            modules = {m.slug: m.title for m in await course_repo.list_modules(course_run_id)}
            names = [
                f"the “{sections[slug]}” section" for slug in scope.sections if slug in sections
            ] + [
                f"the “{modules[slug]}” module" for slug in scope.modules if slug in modules
            ]
            if names:
                return ", ".join(names)
        elif module_id is not None:
            module = await course_repo.get_module(module_id)
            section = (
                await course_repo.get_section(module.section_id) if module is not None else None
            )
            if section is not None:
                return f"the “{section.title}” section"
    return "every active objective in the course run"


async def _untargeted_confirmation_detail(
    request: Request,
    *,
    status: str | None,
    course_run_id: int | None,
    module_id: int | None,
    objective_ids_json: str,
    evidence_scope_json: str,
    confirmed: bool,
    existing: Exercise | None = None,
) -> dict | None:
    """The 409 detail asking a manager to confirm an untargeted exercise, or None.

    Targeting no objective is allowed — an AI-assisted development exercise is
    assessed on whatever Bash the student happens to write, and no single
    criterion describes that. But it is also what an exercise looks like after an
    accident: a package import whose objectives did not match, or the last target
    unticked by mistake. So it is asked once, when the exercise *newly* becomes
    reachable-and-untargeted, and never again for a save that did not introduce it.
    """
    if confirmed or not _reachable_and_untargeted(status, objective_ids_json):
        return None
    if course_run_id is None:
        return None  # The course-run guard refuses this outright.
    if existing is not None and _reachable_and_untargeted(
        existing.status, existing.objective_ids_json
    ):
        return None
    observed = await _observed_scope_description(
        _course_repo(request),
        course_run_id=course_run_id,
        module_id=module_id,
        evidence_scope_json=evidence_scope_json,
    )
    return {
        "code": UNTARGETED_CONFIRMATION_CODE,
        "message": (
            "This exercise targets no objectives, so no objective is scored in every "
            "session. Students' sessions will be scored only on what they actually "
            f"show, against {observed}."
        ),
    }


async def _archive_promoted_copy_for_source_student(
    request: Request, *, promoted: Exercise, source_id: int
) -> None:
    """Hide a freshly promoted exercise from the student it was promoted from.

    That student already has this exercise — the mentor built it for them, and
    they have progress on it. Handing them a second, identical copy reading
    `not_started` is noise at best, and at worst it splits their practice across
    two exercise ids, double-counting the same work against the same criteria.

    Only their copy is hidden, only for them, and reversibly: this is the same
    per-user archive behind the student's own "archive" button, so the exercise
    lands in their Archived list rather than vanishing, and they can pull it back
    if they want it. Their original is left completely alone.

    Best-effort — a promotion that succeeded must not be reported as failed
    because the tidy-up did not.
    """
    repo = _exercise_repo(request)
    source = await repo.get(source_id)
    if source is None or source.target_user_id is None:
        return
    try:
        await _user_state_repo(request).archive_for_user(
            str(source.target_user_id), promoted.id
        )
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(
            "could not archive promoted exercise %s for student %s: %s",
            promoted.id,
            source.target_user_id,
            exc,
        )


@router.post("", status_code=201, response_model=ExerciseResponse)
async def create_exercise(
    body: CreateExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    repo = _exercise_repo(request)
    if await repo.title_exists_for_kind(kind=body.kind, title=body.title):
        raise HTTPException(status_code=409, detail="Exercise title already exists for this kind")
    if await repo.slug_exists_for_run(course_run_id=body.course_run_id, slug=body.slug):
        raise HTTPException(status_code=409, detail=_DUPLICATE_SLUG_DETAIL)
    if body.kind == "broken_code":
        if not (body.starter_code or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Broken-code exercises require starter_code (the buggy program).",
            )
        if not (body.hidden_tests or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Broken-code exercises require hidden_tests asserting the expected behavior.",
            )
    if body.kind == "predict_run":
        _validate_prediction_items(body.prediction_items)
    if body.kind == "ai_assisted_dev":
        _validate_ai_assisted_dev(
            body.invocation_contract, body.decision_points, body.hidden_checks
        )
        _pin_ai_assisted_dev_body(body)
    topics = body.topics
    ta_topics_json = "[]"
    await _check_runner_image(request, body.runner_image_id)
    persona_names = _assign_persona_names(body.topics)
    if body.kind == "ta_office_hours":
        if body.topics is not None:
            raise HTTPException(status_code=422, detail="Use ta_topics for TA office hours")
        objective_ids_json, objective_criteria_uids_json = (
            await _ta_topics_to_reference_storage(
                course_repo=_course_repo(request),
                course_run_id=body.course_run_id,
                topics=body.ta_topics,
            )
        )
        # TA office-hours completion is topic-based, not criterion-linked.
        completion_criterion_uids_json = "[]"
        ta_topics_json = _ta_topics_to_storage(body.ta_topics)
        persona_names = _assign_persona_names_for_ta_topics(ta_topics_json)
        topics = None
    else:
        objective_ids_json, objective_criteria_uids_json = (
            _references_to_storage(body.objective_references)
        )
        completion_criterion_uids_json = await _validate_completion_subset(
            course_repo=_course_repo(request),
            course_run_id=body.course_run_id,
            refs=body.objective_references,
            completion_uids=body.completion_criterion_uids,
        )
    # No `existing` to compare against: on create every violation is new, so an
    # exercise cannot be born straight into a student-reachable status while
    # unscoreable. Without this the guard is trivially bypassed — the authoring
    # form's Status select offers "Available" on a brand-new exercise, which
    # never passes through the draft transition at all.
    guard_error = _publish_guard_error(
        status=body.status,
        course_run_id=body.course_run_id,
    )
    if guard_error is not None:
        raise HTTPException(status_code=422, detail=guard_error)
    evidence_scope_json = await _evidence_scope_to_storage(
        course_repo=_course_repo(request),
        course_run_id=body.course_run_id,
        scope=body.evidence_scope,
    )
    confirmation = await _untargeted_confirmation_detail(
        request,
        status=body.status,
        course_run_id=body.course_run_id,
        module_id=body.module_id,
        objective_ids_json=objective_ids_json,
        evidence_scope_json=evidence_scope_json,
        confirmed=body.confirm_untargeted,
    )
    if confirmation is not None:
        raise HTTPException(status_code=409, detail=confirmation)
    ex = await repo.create(
        kind=body.kind,
        title=body.title,
        description=body.description,
        manager_prompt=body.manager_prompt,
        topics=topics,
        ta_topics_json=ta_topics_json,
        mode=body.mode,
        focus=body.focus,
        starter_code=body.starter_code,
        starter_code_language=body.starter_code_language,
        allow_student_reset=body.allow_student_reset,
        persona_names=persona_names,
        slug=body.slug,
        course_run_id=body.course_run_id,
        module_id=body.module_id,
        status=body.status,
        available_from=body.available_from,
        available_until=body.available_until,
        archived_at=body.archived_at,
        objective_ids_json=objective_ids_json,
        objective_criteria_uids_json=objective_criteria_uids_json,
        completion_criterion_uids_json=completion_criterion_uids_json,
        completion_criteria=body.completion_criteria,
        hidden_tests=body.hidden_tests,
        prediction_items_json=_prediction_items_to_storage(body.prediction_items),
        invocation_contract=body.invocation_contract,
        decision_points_json=_uid_assigned_items(
            body.decision_points, ("text", "hint"), "point_uid"
        ),
        hidden_checks_json=_uid_assigned_items(
            body.hidden_checks, ("label", "code"), "check_uid"
        ),
        submission_limit=body.submission_limit,
        reference_solution=body.reference_solution,
        before_script=body.before_script,
        run_mem_limit_mb=body.run_mem_limit_mb,
        run_timeout_s=body.run_timeout_s,
        runner_image_id=body.runner_image_id,
        promoted_from_exercise_id=body.promoted_from_exercise_id,
        evidence_scope_json=evidence_scope_json,
    )
    if body.promoted_from_exercise_id is not None:
        await _archive_promoted_copy_for_source_student(
            request, promoted=ex, source_id=body.promoted_from_exercise_id
        )
    if body.adopt_test_draft_id is not None:
        draft = await repo.get(body.adopt_test_draft_id)
        if draft is not None and draft.is_test_draft:
            await repo.update(draft.id, test_draft_source_id=ex.id)
            # Data files staged while the exercise had no id of its own yet.
            # Without this the manager has to save a deliberately minimal
            # exercise, reopen it, and only then attach the files that its setup
            # script and checks were written against.
            await _exercise_file_store(request).copy_all(
                source_exercise_id=draft.id, target_exercise_id=ex.id
            )
    await _refresh_sandbox_listing(request, ex.id)
    return ExerciseResponse.from_exercise(ex)


@router.get("", response_model=list[ExerciseResponse])
async def list_exercises(
    kind: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[ExerciseResponse]:
    repo = _exercise_repo(request)
    exercises = await repo.list_by_kind(kind)
    return [ExerciseResponse.from_exercise(ex) for ex in exercises]


@router.get("/counts", response_model=ExerciseCountsResponse)
async def get_exercise_counts(
    request: Request,
    user: User = Depends(require_auth),
) -> ExerciseCountsResponse:
    conv_repo = _conv_repo(request)
    counts = await conv_repo.get_exercise_counts(user_id=user.id)
    return ExerciseCountsResponse(counts=counts)


async def _prepare_update_fields(
    request: Request, exercise_id: int, body: "UpdateExerciseRequest", existing: Exercise
) -> dict:
    """Validate an update payload and convert it to repository storage kwargs.

    Extracted so the save and the pre-save impact preview run the *same*
    conversions: the impact classifier compares storage fields (`*_json` and
    all), so a preview built from the raw payload would disagree with the save
    it is previewing — most visibly on the objective/criteria reconciliation,
    which can change fields the manager never touched.
    """
    fields = body.model_dump(exclude_unset=True)
    # Changelog authoring rides on the same payload but is not an exercise field.
    for key in (
        "changelog_student_note", "changelog_internal_note", "reset_sessions",
        "confirm_untargeted",
    ):
        fields.pop(key, None)
    repo = _exercise_repo(request)
    if "runner_image_id" in fields:
        await _check_runner_image(request, fields["runner_image_id"])
    next_kind = fields.get("kind", existing.kind)
    if existing.kind == "broken_code":
        if "starter_code" in fields and not (fields["starter_code"] or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Broken-code exercises require starter_code (the buggy program).",
            )
        if "hidden_tests" in fields and not (fields["hidden_tests"] or "").strip():
            raise HTTPException(
                status_code=422,
                detail="Broken-code exercises require hidden_tests asserting the expected behavior.",
            )
    if existing.kind == "predict_run" and "prediction_items" in fields:
        _validate_prediction_items(body.prediction_items)
    # Convert the parsed items to storage JSON and drop the raw field (repo.update
    # only accepts prediction_items_json).
    if "prediction_items" in fields:
        fields["prediction_items_json"] = _prediction_items_to_storage(body.prediction_items)
        fields.pop("prediction_items", None)
    if existing.kind == "ai_assisted_dev" and (
        "invocation_contract" in fields or "decision_points" in fields
        or "hidden_checks" in fields
    ):
        # Validate the whole trio against the merged result, not just the edited
        # field: renaming the tool in the contract invalidates checks that were
        # already saved against the old name.
        _validate_ai_assisted_dev(
            fields.get("invocation_contract", existing.invocation_contract),
            body.decision_points if "decision_points" in fields
            else _decode_uid_items(existing.decision_points_json, DecisionPoint, "point_uid"),
            body.hidden_checks if "hidden_checks" in fields
            else _decode_uid_items(existing.hidden_checks_json, HiddenCheck, "check_uid"),
        )
    if "decision_points" in fields:
        fields["decision_points_json"] = _uid_assigned_items(
            body.decision_points, ("text", "hint"), "point_uid"
        )
        fields.pop("decision_points", None)
    if "hidden_checks" in fields:
        fields["hidden_checks_json"] = _uid_assigned_items(
            body.hidden_checks, ("label", "code"), "check_uid"
        )
        fields.pop("hidden_checks", None)
    next_title = fields.get("title")
    if next_title is not None and await repo.title_exists_for_kind(
        kind=next_kind, title=next_title, exclude_id=exercise_id
    ):
        raise HTTPException(status_code=409, detail="Exercise title already exists for this kind")
    if ("slug" in fields or "course_run_id" in fields) and not existing.is_test_draft:
        if await repo.slug_exists_for_run(
            course_run_id=fields.get("course_run_id", existing.course_run_id),
            slug=fields.get("slug", existing.slug),
            exclude_id=exercise_id,
        ):
            raise HTTPException(status_code=409, detail=_DUPLICATE_SLUG_DETAIL)
    if existing.kind == "ta_office_hours":
        if "topics" in fields and fields["topics"] is not None:
            raise HTTPException(status_code=422, detail="Use ta_topics for TA office hours")
        fields.pop("topics", None)
        ta_topics = body.ta_topics if body.ta_topics is not None else _ta_topics_from_storage(existing.ta_topics_json)
        course_run_id = fields.get("course_run_id", existing.course_run_id)
        if "ta_topics" in fields or "course_run_id" in fields:
            objective_ids_json, objective_criteria_uids_json = (
                await _ta_topics_to_reference_storage(
                    course_repo=_course_repo(request),
                    course_run_id=course_run_id,
                    topics=ta_topics,
                )
            )
            fields["objective_ids_json"] = objective_ids_json
            fields["objective_criteria_uids_json"] = objective_criteria_uids_json
        if "ta_topics" in fields:
            fields["ta_topics_json"] = _ta_topics_to_storage(ta_topics)
            fields["persona_names"] = _assign_persona_names_for_ta_topics(fields["ta_topics_json"])
            fields["topics"] = None
        fields.pop("ta_topics", None)
        fields.pop("objective_references", None)
        fields.pop("completion_criterion_uids", None)
    else:
        refs_changed = "objective_references" in fields
        next_refs = (
            body.objective_references
            if refs_changed
            else _references_from_exercise(existing)
        )
        next_run_id = fields.get("course_run_id", existing.course_run_id)
        if refs_changed:
            objective_ids_json, objective_criteria_uids_json = (
                _references_to_storage(body.objective_references)
            )
            fields["objective_ids_json"] = objective_ids_json
            fields["objective_criteria_uids_json"] = objective_criteria_uids_json
            fields.pop("objective_references", None)
        if "completion_criterion_uids" in fields:
            # Manager supplied a completion selection — validate it strictly.
            fields["completion_criterion_uids_json"] = await _validate_completion_subset(
                course_repo=_course_repo(request),
                course_run_id=next_run_id,
                refs=next_refs,
                completion_uids=fields.pop("completion_criterion_uids") or [],
            )
        elif refs_changed:
            # Targeted set changed without a fresh completion selection — reconcile
            # the stored selection so it stays a subset (drop de-targeted uids).
            fields["completion_criterion_uids_json"] = await _prune_completion_subset(
                course_repo=_course_repo(request),
                course_run_id=next_run_id,
                refs=next_refs,
                completion_uids=_completion_uids_from_exercise(existing),
            )
    if "topics" in fields and existing.kind != "ta_office_hours":
        fields["persona_names"] = _assign_persona_names(fields["topics"])
    if next_kind == "ai_assisted_dev":
        # Last, so it overrides whatever the completion-criteria reconciliation
        # above decided: for this kind the checks are the completion definition.
        _pin_ai_assisted_dev_fields(fields)
    # Guarded against the *merged* result rather than the submitted fields:
    # publishing is usually a lone `status` edit, and what matters is whether the
    # exercise ends up reachable while unscoreable — not which half of that
    # arrived in this request. Placed after the objective-reference conversions
    # above, which are what populate `objective_ids_json` when the manager edits
    # the targets and publishes in one save.
    guard_error = _publish_guard_error(
        status=fields.get("status", existing.status),
        course_run_id=fields.get("course_run_id", existing.course_run_id),
        existing=existing,
    )
    if guard_error is not None:
        raise HTTPException(status_code=422, detail=guard_error)
    if "evidence_scope" in fields:
        fields.pop("evidence_scope")
        fields["evidence_scope_json"] = await _evidence_scope_to_storage(
            course_repo=_course_repo(request),
            course_run_id=fields.get("course_run_id", existing.course_run_id),
            scope=body.evidence_scope,
        )
    confirmation = await _untargeted_confirmation_detail(
        request,
        status=fields.get("status", existing.status),
        course_run_id=fields.get("course_run_id", existing.course_run_id),
        module_id=fields.get("module_id", existing.module_id),
        objective_ids_json=fields.get("objective_ids_json", existing.objective_ids_json),
        evidence_scope_json=fields.get("evidence_scope_json", existing.evidence_scope_json),
        confirmed=body.confirm_untargeted,
        existing=existing,
    )
    if confirmation is not None:
        raise HTTPException(status_code=409, detail=confirmation)
    return fields


@router.put("/{exercise_id}", response_model=ExerciseResponse)
async def update_exercise(
    exercise_id: int,
    body: UpdateExerciseRequest,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> ExerciseResponse:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    fields = await _prepare_update_fields(request, exercise_id, body, existing)
    impact = classify_edit(existing, fields)

    conv_repo = _conv_repo(request)
    chat_service = _chat_service(request)
    sessions = await conv_repo.get_active_sessions_for_exercise(exercise_id)
    affected = _sessions_affected_by(sessions, existing, impact)

    # A reset with no explanation is the version of this that students hate: they
    # return to a blank transcript and are told nothing. A keep-sessions save may
    # go without a note (that is how a typo fix stays silent), but ending
    # someone's work may not.
    if body.reset_sessions and affected and not (body.changelog_student_note or "").strip():
        raise HTTPException(
            status_code=422,
            detail=(
                "A note to students is required when resetting their sessions. "
                "Say what changed and whether they need to start over."
            ),
        )

    ex = await repo.update(exercise_id, **fields)

    if body.reset_sessions:
        for session in affected:
            # Summarise before archiving. An archived session drops out of the
            # backstop sweep's window (`list_sessions_with_unsummarised_messages`
            # filters on `archived = 0`), so whatever the pipeline has not yet
            # extracted becomes unreachable for good. The student's own restart
            # already does this — see `restart_student_conversation`.
            asyncio.create_task(
                chat_service.maybe_run_pipeline(
                    session.conv_id, session.user_id, request.app.state.summarizer
                )
            )
            await conv_repo.archive_session(session.conv_id)
        await chat_service.notify_exercise_reset([s.conv_id for s in affected])
    elif affected:
        # The session lives on and will pick up the new exercise at its next
        # join. Tell the student so, rather than letting the brief change under
        # them unannounced.
        await chat_service.notify_exercise_updated(
            [s.conv_id for s in affected], severity=impact.severity
        )

    await _write_changelog_entries(
        request,
        exercise_id=exercise_id,
        impact=impact,
        student_note=(body.changelog_student_note or "").strip(),
        internal_note=(body.changelog_internal_note or "").strip(),
        sessions_reset=bool(body.reset_sessions and affected),
        author_user_id=user.id,
    )
    await _refresh_sandbox_listing(request, exercise_id)
    return ExerciseResponse.from_exercise(ex)


def _sessions_affected_by(sessions: list, existing: Exercise, impact: EditImpact) -> list:
    """The sessions this edit actually reaches.

    For every kind but TA office hours that is all of them. TA sessions are
    bound to one topic, and TA edits are almost always about one topic, so a
    rewrite of topic 4 must leave the sessions in topics 1-3 alone — resetting
    them would destroy work over a change that never touched it.
    """
    if impact.severity == "silent":
        return []
    if existing.kind != "ta_office_hours" or impact.exercise_scoped:
        return list(sessions)
    scoped = set(impact.topic_uids)
    return [s for s in sessions if (s.topic_uid or "") in scoped]


async def _write_changelog_entries(
    request: Request,
    *,
    exercise_id: int,
    impact: EditImpact,
    student_note: str,
    internal_note: str,
    sessions_reset: bool,
    author_user_id: int | None,
) -> None:
    """Record the edit — one entry per scope it touched.

    A TA edit spanning two topics writes the manager's one note against each of
    them, because that is what lets a student's topic card carry its own
    changelog without naming (and so revealing) the others.

    Nothing is written for a save that changed nothing student-facing and
    carried no note: pre-release iteration on an untouched exercise should not
    accumulate history.
    """
    if not student_note and not internal_note and impact.severity == "silent":
        return
    repo = _changelog_repo(request)
    if repo is None:
        return
    scopes: list[str] = list(impact.topic_uids)
    if impact.exercise_scoped or not scopes:
        scopes.append("")
    for topic_uid in scopes:
        await repo.add(
            exercise_id,
            severity=impact.severity,
            topic_uid=topic_uid,
            sessions_reset=sessions_reset,
            student_note=student_note,
            internal_note=internal_note,
            author_user_id=author_user_id,
        )


class EditImpactFieldResponse(BaseModel):
    field: str
    label: str
    severity: str
    reason: str
    topic_uid: str | None = None
    concealed: bool = False


class EditImpactResponse(BaseModel):
    severity: str
    fields: list[EditImpactFieldResponse]
    topic_uids: list[str]
    exercise_scoped: bool
    # The edit touched content the student is never shown (an answer key, a
    # hidden check). The form uses this to leave the student-visible note empty
    # by default: it is the field a manager most wants to describe and most must
    # not quote.
    conceals_content: bool
    # Every live session for the exercise, and the subset this edit reaches.
    # They differ only for TA office hours, where an edit is scoped to a topic.
    active_session_count: int
    affected_session_count: int
    # Whether any student has ever worked on this exercise. False means the save
    # needs no changelog prompt at all — pre-release iteration writes no history.
    students_touched: bool


@router.post("/{exercise_id}/edit-impact", response_model=EditImpactResponse)
async def preview_edit_impact(
    exercise_id: int,
    body: UpdateExerciseRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> EditImpactResponse:
    """What saving this payload would do to the sessions running in the exercise.

    Runs the same validation and conversions the save does, so a preview cannot
    promise something the save then does differently — and a payload that would
    be rejected is rejected here too, before the manager has written a
    changelog note for a save that was never going to land.
    """
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    fields = await _prepare_update_fields(request, exercise_id, body, existing)
    impact = classify_edit(existing, fields)

    conv_repo = _conv_repo(request)
    sessions = await conv_repo.get_active_sessions_for_exercise(exercise_id)
    affected = _sessions_affected_by(sessions, existing, impact)
    state_rows = await _user_state_repo(request).list_states_for_exercise_all_users(
        exercise_id
    )
    return EditImpactResponse(
        severity=impact.severity,
        fields=[
            EditImpactFieldResponse(
                field=f.field,
                label=f.label,
                severity=f.severity,
                reason=f.reason,
                topic_uid=f.topic_uid,
                concealed=f.concealed,
            )
            for f in impact.fields
        ],
        topic_uids=impact.topic_uids,
        exercise_scoped=impact.exercise_scoped,
        conceals_content=impact.conceals_content,
        active_session_count=len(sessions),
        affected_session_count=len(affected),
        students_touched=bool(sessions or state_rows),
    )


class TestDraftRequest(CreateExerciseRequest):
    # The already-saved exercise being edited (None for a brand-new exercise).
    source_exercise_id: int | None = None
    # An existing test-draft row to overwrite in place (avoids creating a new
    # draft on every test).
    draft_exercise_id: int | None = None


class TestDraftResponse(BaseModel):
    draft_exercise_id: int


async def _test_draft_storage(request: Request, body: TestDraftRequest) -> dict:
    """Translate a test-draft payload into repository storage kwargs (mirrors the
    create path, minus content screening and title-uniqueness — a draft is never
    shown to students)."""
    if body.kind == "ai_assisted_dev":
        # Pinned here too: a test session runs against the draft row, so a draft
        # that kept the form's language would run the probe in the wrong one.
        _pin_ai_assisted_dev_body(body)
    topics = body.topics
    ta_topics_json = "[]"
    await _check_runner_image(request, body.runner_image_id)
    persona_names = _assign_persona_names(body.topics)
    if body.kind == "ta_office_hours":
        objective_ids_json, objective_criteria_uids_json = (
            await _ta_topics_to_reference_storage(
                course_repo=_course_repo(request),
                course_run_id=body.course_run_id,
                topics=body.ta_topics,
            )
        )
        completion_criterion_uids_json = "[]"
        ta_topics_json = _ta_topics_to_storage(body.ta_topics)
        persona_names = _assign_persona_names_for_ta_topics(ta_topics_json)
        topics = None
    else:
        objective_ids_json, objective_criteria_uids_json = (
            _references_to_storage(body.objective_references)
        )
        completion_criterion_uids_json = await _validate_completion_subset(
            course_repo=_course_repo(request),
            course_run_id=body.course_run_id,
            refs=body.objective_references,
            completion_uids=body.completion_criterion_uids,
        )
    return dict(
        title=body.title or "Test draft",
        description=body.description,
        manager_prompt=body.manager_prompt,
        topics=topics,
        ta_topics_json=ta_topics_json,
        mode=body.mode,
        focus=body.focus,
        starter_code=body.starter_code,
        starter_code_language=body.starter_code_language,
        allow_student_reset=body.allow_student_reset,
        persona_names=persona_names,
        slug=body.slug,
        course_run_id=body.course_run_id,
        module_id=body.module_id,
        available_from=body.available_from,
        available_until=body.available_until,
        archived_at=body.archived_at,
        objective_ids_json=objective_ids_json,
        objective_criteria_uids_json=objective_criteria_uids_json,
        completion_criterion_uids_json=completion_criterion_uids_json,
        completion_criteria=body.completion_criteria,
        hidden_tests=body.hidden_tests,
        prediction_items_json=_prediction_items_to_storage(body.prediction_items),
        invocation_contract=body.invocation_contract,
        decision_points_json=_uid_assigned_items(
            body.decision_points, ("text", "hint"), "point_uid"
        ),
        hidden_checks_json=_uid_assigned_items(
            body.hidden_checks, ("label", "code"), "check_uid"
        ),
        submission_limit=body.submission_limit,
        reference_solution=body.reference_solution,
        before_script=body.before_script,
        run_mem_limit_mb=body.run_mem_limit_mb,
        run_timeout_s=body.run_timeout_s,
        runner_image_id=body.runner_image_id,
        evidence_scope_json=await _evidence_scope_to_storage(
            course_repo=_course_repo(request),
            course_run_id=body.course_run_id,
            scope=body.evidence_scope,
        ),
    )


@router.post("/test-draft", response_model=TestDraftResponse)
async def upsert_test_draft(
    body: TestDraftRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> TestDraftResponse:
    """Persist the manager's in-progress exercise config as a reusable test-draft
    row so a test session can run against it. Reuses a single draft per editing
    context (overwritten in place) to avoid accumulating rows."""
    repo = _exercise_repo(request)
    storage = await _test_draft_storage(request, body)
    draft = None
    if body.draft_exercise_id is not None:
        candidate = await repo.get(body.draft_exercise_id)
        if candidate is not None and candidate.is_test_draft:
            draft = candidate
    if draft is None and body.source_exercise_id is not None:
        draft = await repo.find_test_draft_for_source(body.source_exercise_id)
    if draft is not None:
        ex = await repo.update(
            draft.id,
            status="draft",
            is_test_draft=True,
            test_draft_source_id=body.source_exercise_id,
            **storage,
        )
    else:
        ex = await repo.create(
            kind=body.kind,
            status="draft",
            is_test_draft=True,
            test_draft_source_id=body.source_exercise_id,
            **storage,
        )
    # A test session should show the same Files panel a student would see, so the
    # draft gets its own listing: whatever its setup script creates, on top of the
    # data files the run mounts — the source exercise's, plus anything staged on
    # the draft itself (see ``file_service.data_file_exercise_ids``).
    await _refresh_sandbox_listing(request, ex.id)
    return TestDraftResponse(draft_exercise_id=ex.id)


class CreateTestSessionRequest(BaseModel):
    topic_index: int | None = None


class TestSessionItem(BaseModel):
    conv_id: str
    seq: int
    name: str
    created_at: str


def _test_session_name(seq: int | None) -> str:
    return f"test_session_{seq}" if seq is not None else "test_session"


@router.post("/{exercise_id}/test-sessions", response_model=TestSessionItem)
async def create_test_session(
    exercise_id: int,
    body: CreateTestSessionRequest,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> TestSessionItem:
    """Create a manager test session bound to a test-draft exercise. The session
    is pre-flagged is_test_run with a sequential test_seq; the WebSocket join then
    binds the exercise and starts the persona as usual."""
    repo = _exercise_repo(request)
    draft = await repo.get(exercise_id)
    if draft is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if draft.kind not in _KIND_MAP:
        raise HTTPException(status_code=422, detail="Exercise kind is not testable")
    session_kind, prefix = _KIND_MAP[draft.kind]
    conv_id = f"{prefix}-{secrets.token_urlsafe(16)}"
    conv_repo = _conv_repo(request)
    session = await conv_repo.create_test_session(
        conv_id,
        kind=session_kind,
        user_id=user.id,
        exercise_id=draft.id,
    )
    return TestSessionItem(
        conv_id=conv_id,
        seq=session.test_seq or 0,
        name=_test_session_name(session.test_seq),
        created_at=session.created_at,
    )


async def _test_session_exercise_ids(repo, exercise_id: int) -> list[int]:
    """The exercise ids whose test sessions belong to this editing context: the
    exercise itself plus any test-draft clone of it."""
    ids = [exercise_id]
    clone = await repo.find_test_draft_for_source(exercise_id)
    if clone is not None:
        ids.append(clone.id)
    return ids


@router.get("/{exercise_id}/test-sessions", response_model=list[TestSessionItem])
async def list_test_sessions(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[TestSessionItem]:
    repo = _exercise_repo(request)
    if await repo.get(exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    ids = await _test_session_exercise_ids(repo, exercise_id)
    conv_repo = _conv_repo(request)
    sessions = await conv_repo.list_test_sessions(ids)
    return [
        TestSessionItem(
            conv_id=s.conv_id,
            seq=s.test_seq or 0,
            name=_test_session_name(s.test_seq),
            created_at=s.created_at,
        )
        for s in sessions
    ]


@router.delete("/test-sessions/{conv_id}", status_code=204)
async def delete_test_session(
    conv_id: str,
    request: Request,
    user: User = Depends(require_role("manager")),
) -> None:
    conv_repo = _conv_repo(request)
    session = await conv_repo.get_session(conv_id)
    if session is None or not session.is_test_run:
        raise HTTPException(status_code=404, detail="Test session not found")
    if str(session.user_id) != str(user.id):
        raise HTTPException(status_code=403, detail="Not the owner of this test session")
    await conv_repo.delete_session_hard(conv_id)


@router.get("/{exercise_id}/debug/availability")
async def debug_exercise_availability(
    exercise_id: int,
    request: Request,
    at: Annotated[str | None, Query()] = None,
    _user: User = Depends(require_role("manager")),
) -> dict:
    repo = _exercise_repo(request)
    exercise = await repo.get(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    at_dt = _parse_at(at)
    visible, reason = is_window_visible(
        status=exercise.status,
        available_from=exercise.available_from,
        available_until=exercise.available_until,
        archived_at=exercise.archived_at,
        now=at_dt,
    )
    return {
        "exercise_id": exercise.id,
        "at": at_dt.isoformat(),
        "visible": visible,
        "reason": reason,
        "status": exercise.status,
        "available_from": exercise.available_from,
        "available_until": exercise.available_until,
        "archived_at": exercise.archived_at,
        "objective_references": [
            item.model_dump() for item in _references_from_exercise(exercise)
        ],
        "completion_criteria": exercise.completion_criteria,
        "hidden_tests_present": bool(exercise.hidden_tests),
    }


class HiddenTestsDebugBody(BaseModel):
    candidate_solution: Annotated[str, Field(min_length=1, max_length=32000)]


class AdhocHiddenTestsDebugBody(BaseModel):
    hidden_tests: Annotated[str, Field(min_length=1, max_length=32000)]
    candidate_solution: Annotated[str, Field(min_length=1, max_length=32000)]
    language: str = "python"
    before_script: Annotated[str | None, Field(max_length=32000)] = None
    # When editing a saved exercise, its id lets the diagnostic mount that
    # exercise's uploaded data files (and resource overrides), so a setup script
    # or test that reads them can actually be exercised. Absent while creating
    # (no exercise row, and no persisted files, exist yet).
    exercise_id: int | None = None


async def _run_hidden_tests_debug(
    *,
    request: Request,
    hidden_tests: str,
    candidate: str,
    language: str,
    before_script: str | None = None,
    exercise: Exercise | None = None,
) -> dict:
    """Concatenate a candidate solution with hidden tests and run it sandboxed.

    Shared by both the saved-exercise and ad-hoc debug endpoints. Mirrors the
    pair-coder ``run_hidden_tests`` tool path (minus evidence persistence) and
    returns raw stdout/stderr/exit code so a manager can iterate on tests.

    ``before_script`` is passed explicitly by the caller — the stored value for
    the saved-exercise path, the editor's current (possibly unsaved) text for
    the ad-hoc path — so the diagnostic runs the same setup script the real
    session runs, rather than silently skipping it.
    """
    from ..execution.hidden_tests import (
        build_hidden_test_script,
        generate_nonce,
        hidden_test_status,
        strip_sentinel,
    )
    from ..execution.types import strip_setup_marker

    if not candidate.strip():
        raise HTTPException(status_code=422, detail="candidate_solution must not be blank.")
    if not hidden_tests.strip():
        raise HTTPException(status_code=422, detail="hidden_tests must not be blank.")
    if language not in ("python", "bash"):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported hidden test language: {language}",
        )

    nonce = generate_nonce()
    script = build_hidden_test_script(candidate, hidden_tests, language, nonce=nonce)
    runner = request.app.state.runner
    # Data files + resource overrides come from the exercise; the setup script
    # is supplied explicitly (so the ad-hoc path can use the editor's unsaved
    # text). ``build_run_kwargs`` may add the exercise's stored before_script —
    # override it with the caller's value so the two paths behave identically.
    run_kwargs = await build_run_kwargs(
        exercise, _exercise_file_store(request), _runner_image_repo(request)
    )
    if before_script:
        run_kwargs["before_script"] = before_script
    else:
        run_kwargs.pop("before_script", None)
    result = await runner.run(script, language, "", collect_metrics=True, **run_kwargs)
    return {
        "status": hidden_test_status(result, nonce=nonce),
        "exit_code": result.exit_code,
        "stdout": strip_setup_marker(strip_sentinel(result.stdout, nonce)),
        "stderr": strip_setup_marker(strip_sentinel(result.stderr, nonce)),
        "language": language,
        "resources": build_resource_report(
            result,
            mem_limit_mb=run_kwargs.get("mem_limit_mb"),
            timeout_s=run_kwargs.get("timeout_s"),
        ),
    }


@router.post("/debug/hidden-tests")
async def debug_hidden_tests_adhoc(
    body: AdhocHiddenTestsDebugBody,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """Run manager-supplied hidden tests against a candidate solution.

    Unlike the saved-exercise variant, this needs no persisted exercise — it lets
    the exercise editor offer the diagnostic while *creating* an exercise (and uses
    the editor's current, unsaved hidden-test text rather than the stored value).
    When ``exercise_id`` is supplied (editing a saved exercise), that exercise's
    uploaded data files and resource overrides are mounted too, while the editor's
    ``before_script`` still wins over any stored value — so a setup script that
    reads the data files can be verified end to end.
    """
    exercise = None
    if body.exercise_id is not None:
        exercise = await _exercise_repo(request).get(body.exercise_id)
        if exercise is None:
            raise HTTPException(status_code=404, detail="Exercise not found")
    return await _run_hidden_tests_debug(
        request=request,
        hidden_tests=body.hidden_tests,
        candidate=body.candidate_solution,
        language=body.language or "python",
        before_script=body.before_script,
        exercise=exercise,
    )


class AidevChecksDebugBody(BaseModel):
    invocation_contract: Annotated[str, Field(min_length=1, max_length=500)]
    # A candidate for what the persona would write. The manager supplies it
    # because the persona's own tool does not exist until a student session has
    # produced one — and waiting for that is exactly the loop this replaces.
    candidate_solution: Annotated[str, Field(min_length=1, max_length=32000)]
    hidden_checks: list[HiddenCheck]
    before_script: Annotated[str | None, Field(max_length=32000)] = None
    # The saved exercise — or the test draft holding files staged before the
    # first save — whose data files, image and resource overrides to run under.
    exercise_id: int | None = None


class AidevCheckResult(BaseModel):
    check_uid: str
    label: str
    passed: bool
    # Everything the check printed on stdout and stderr. Shown to the manager in
    # full; a student only ever sees this by spending a reveal on a failed check.
    message: str


@router.post("/debug/aidev-checks")
async def debug_aidev_checks(
    body: AidevChecksDebugBody,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """Run the authored checks against a candidate tool, reporting each verdict.

    Without this, a check could only be validated by playing the exercise to a
    submission — and the submission reports "3 of 7 failed" by design, which is
    the one thing that cannot tell an author which check is wrong.

    The sandbox is composed exactly as ``ChatService.on_aidev_submit`` composes
    it: the candidate is compiled to bytecode, its source deleted, and a shim
    installed under the contract's command name, after the exercise's own setup
    script. That fidelity is the point — checks certified against a
    nearly-identical environment would still fail in a student's session.
    """
    _validate_ai_assisted_dev(body.invocation_contract, None, body.hidden_checks, require_points=False)
    if not body.candidate_solution.strip():
        raise HTTPException(status_code=422, detail="candidate_solution must not be blank.")

    exercise = None
    if body.exercise_id is not None:
        exercise = await _exercise_repo(request).get(body.exercise_id)
        if exercise is None:
            raise HTTPException(status_code=404, detail="Exercise not found")

    checks = [
        {"check_uid": c.check_uid or f"check_{i}", "label": c.label, "code": c.code}
        for i, c in enumerate(body.hidden_checks, 1)
    ]
    marker = generate_marker()
    run_kwargs = await build_run_kwargs(
        exercise, _exercise_file_store(request), _runner_image_repo(request)
    )
    # The editor's current setup script wins over the stored one, so an unsaved
    # edit is what gets exercised — same rule as the other authoring diagnostics.
    run_kwargs["before_script"] = compose_before_script(
        body.before_script if body.before_script is not None
        else run_kwargs.get("before_script"),
        body.candidate_solution,
        body.invocation_contract,
    )
    result = await request.app.state.runner.run(
        build_check_script(checks, marker), "bash", "", collect_metrics=True, **run_kwargs
    )
    outcomes = parse_check_output(result.stdout, checks, marker)
    return {
        "results": [
            AidevCheckResult(
                check_uid=o.check_uid, label=o.label, passed=o.passed,
                message=strip_setup_marker(o.message),
            ).model_dump()
            for o in outcomes
        ],
        "passed_count": sum(1 for o in outcomes if o.passed),
        "total_count": len(outcomes),
        # A failing setup script means no tool was installed, so every check
        # failed for the same uninteresting reason. Say so, rather than letting
        # the manager read seven identical "command not found" messages.
        "setup_failed": is_setup_failure(result),
        # The whole run's raw output, as the hidden-tests diagnostic reports it.
        # The per-check messages cover only what a check printed between its own
        # markers, which leaves out the two failures hardest to guess at: a
        # setup script that died (its stderr is captured here, and is the only
        # statement of *why* no tool was installed) and a check script that
        # never got as far as emitting a marker.
        "exit_code": result.exit_code,
        "stdout": strip_check_markers(strip_setup_marker(result.stdout), marker),
        "stderr": strip_setup_marker(result.stderr),
        "resources": build_resource_report(
            result,
            mem_limit_mb=run_kwargs.get("mem_limit_mb"),
            timeout_s=run_kwargs.get("timeout_s"),
        ),
    }


class PredictRunSnippetDebugBody(BaseModel):
    code: Annotated[str, Field(min_length=1, max_length=32000)]
    language: str = "python"
    before_script: Annotated[str | None, Field(max_length=32000)] = None
    # When editing a saved exercise, its id lets the diagnostic mount that
    # exercise's uploaded data files (and resource overrides), so a snippet that
    # reads them can actually be tested. Absent while creating (no files yet).
    exercise_id: int | None = None


@router.post("/debug/predict-run-snippet")
async def debug_predict_run_snippet(
    body: PredictRunSnippetDebugBody,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """Run a single predict-run snippet against its own setup script.

    Manager-only authoring diagnostic. Mirrors the per-item execution path in
    ``ChatService._handle_predict_run_run`` (setup script → snippet, same
    sandbox) but needs no saved exercise, so an author can confirm a snippet and
    its ``before_script`` behave as expected while still creating the exercise —
    using the editor's current, unsaved text. When ``exercise_id`` is supplied
    (editing a saved exercise), the exercise's uploaded data files and resource
    overrides are mounted too, while the editor's ``before_script`` still wins
    over any stored value. Raw stdout/stderr/exit code are returned;
    ``setup_failed`` distinguishes a failing setup script from a failing snippet.
    """
    from ..execution.types import is_setup_failure, strip_setup_marker

    language = body.language or "python"
    if not body.code.strip():
        raise HTTPException(status_code=422, detail="code must not be blank.")
    if language not in ("python", "bash"):
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported snippet language: {language}",
        )
    exercise = None
    if body.exercise_id is not None:
        exercise = await _exercise_repo(request).get(body.exercise_id)
        if exercise is None:
            raise HTTPException(status_code=404, detail="Exercise not found")
    # Data files + resource overrides come from the saved exercise (if any); the
    # setup script is supplied explicitly so the editor's unsaved per-snippet
    # text overrides any exercise-level before_script build_run_kwargs adds.
    run_kwargs = await build_run_kwargs(
        exercise, _exercise_file_store(request), _runner_image_repo(request)
    )
    if body.before_script and body.before_script.strip():
        run_kwargs["before_script"] = body.before_script
    else:
        run_kwargs.pop("before_script", None)
    runner = request.app.state.runner
    result = await runner.run(body.code, language, "", collect_metrics=True, **run_kwargs)
    return {
        "exit_code": result.exit_code,
        "stdout": strip_setup_marker(result.stdout),
        "stderr": strip_setup_marker(result.stderr),
        "language": language,
        "setup_failed": is_setup_failure(result),
        "resources": build_resource_report(
            result,
            mem_limit_mb=run_kwargs.get("mem_limit_mb"),
            timeout_s=run_kwargs.get("timeout_s"),
        ),
    }


@router.post("/{exercise_id}/debug/hidden-tests")
async def debug_hidden_tests(
    exercise_id: int,
    body: HiddenTestsDebugBody,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """Run an exercise's stored hidden tests against a manager-supplied solution.

    Manager-only diagnostic tool. The candidate solution is concatenated with the
    stored ``hidden_tests`` text and run through the standard sandboxed code
    runner — exactly the path that the pair-coder ``run_hidden_tests`` tool
    follows in a real session, minus the evidence-row persistence. Raw stdout,
    stderr, and exit code are returned so the manager can iterate on tests.
    """
    repo = _exercise_repo(request)
    exercise = await repo.get(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if not exercise.hidden_tests:
        raise HTTPException(
            status_code=400,
            detail="Exercise has no hidden tests configured.",
        )

    return await _run_hidden_tests_debug(
        request=request,
        hidden_tests=exercise.hidden_tests,
        candidate=body.candidate_solution,
        language=exercise.starter_code_language or "python",
        before_script=exercise.before_script,
        exercise=exercise,
    )


@router.delete("/{exercise_id}", status_code=204)
async def delete_exercise(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    # DB rows in exercise_files cascade with the exercise; the on-disk bytes do
    # not, so remove them explicitly before dropping the row.
    store = _exercise_file_store(request)
    store.remove_exercise_dir(exercise_id)
    # Cascade manager test sessions (and any test-draft clone) for this exercise.
    conv_repo = _conv_repo(request)
    clone = await repo.find_test_draft_for_source(exercise_id)
    ids = [exercise_id] + ([clone.id] if clone is not None else [])
    for session in await conv_repo.list_test_sessions(ids):
        await conv_repo.delete_session_hard(session.conv_id)
    if clone is not None:
        # The clone holds its own copy of the data files since they can now be
        # staged on a draft, so its bytes need the same explicit removal.
        store.remove_exercise_dir(clone.id)
        await repo.delete(clone.id)
    await repo.delete(exercise_id)


@router.get("/{exercise_id}/session-count")
async def get_session_count(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    repo = _exercise_repo(request)
    existing = await repo.get(exercise_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    conv_repo = _conv_repo(request)
    sessions = await conv_repo.get_active_sessions_for_exercise(exercise_id)
    return {"active_count": len(sessions)}


class ExerciseFileResponse(BaseModel):
    id: int
    filename: str
    size_bytes: int


async def _require_exercise_visible_to_user(
    request: Request, ex: Exercise, user_id: str
) -> None:
    """Raise 404 unless the exercise is currently visible to this (non-manager) user."""
    if ex.target_user_id is not None and ex.target_user_id != user_id:
        raise HTTPException(status_code=404, detail="Exercise not found")
    for record in await _exercise_repo(request).list_visibility_by_kind(
        ex.kind, now=_now(), user_id=user_id
    ):
        if record.exercise.id == ex.id:
            if record.visible:
                return
            break
    raise HTTPException(status_code=404, detail="Exercise not found")


@router.post(
    "/{exercise_id}/files", status_code=201, response_model=ExerciseFileResponse
)
async def upload_exercise_file(
    exercise_id: int,
    request: Request,
    file: UploadFile = File(...),
    _user: User = Depends(require_role("manager")),
) -> ExerciseFileResponse:
    repo = _exercise_repo(request)
    if await repo.get(exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    try:
        filename = sanitize_filename(file.filename or "")
    except InvalidFilename as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    settings = request.app.state.settings
    store = _exercise_file_store(request)
    existing = next(
        (f for f in await store.list(exercise_id) if f.filename == filename), None
    )
    existing_size = existing.size_bytes if existing else 0
    current_total = await store.total_bytes(exercise_id)

    data = bytearray()
    while chunk := await file.read(1024 * 1024):
        data.extend(chunk)
        if len(data) > settings.max_single_file_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File exceeds the {settings.max_single_file_bytes} byte per-file limit."
                ),
            )
        if current_total - existing_size + len(data) > settings.max_exercise_files_bytes:
            raise HTTPException(
                status_code=413,
                detail=(
                    "Adding this file would exceed the exercise's total data-file"
                    f" budget of {settings.max_exercise_files_bytes} bytes."
                ),
            )
    rec = await store.add(exercise_id=exercise_id, filename=filename, data=bytes(data))
    await _refresh_sandbox_listing(request, exercise_id)
    return ExerciseFileResponse(
        id=rec.id, filename=rec.filename, size_bytes=rec.size_bytes
    )


@router.get("/{exercise_id}/files", response_model=list[ExerciseFileResponse])
async def list_exercise_files(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> list[ExerciseFileResponse]:
    ex = await _exercise_repo(request).get(exercise_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if user.role != "manager":
        await _require_exercise_visible_to_user(request, ex, user.id)
    files = await _exercise_file_store(request).list(exercise_id)
    return [
        ExerciseFileResponse(id=f.id, filename=f.filename, size_bytes=f.size_bytes)
        for f in files
    ]


# ---- Sandbox working-directory listing -----------------------------------
#
# What a student finds in the working directory: the uploaded data files above
# plus whatever `before_script` creates. Derived at authoring time and cached
# (see exercise/sandbox_files_service.py) so student reads and persona prompts
# never pay for a container run.


class SandboxFileResponse(BaseModel):
    name: str
    size_bytes: int
    is_dir: bool
    # True for a manager-uploaded data file, False for one the setup script made.
    # Only uploaded files are deletable, so the editor needs to tell them apart.
    uploaded: bool
    # Manager-authored one-liner saying what the file is for ("" when unset).
    note: str


class SandboxListingResponse(BaseModel):
    # "ok" — the listing is trustworthy; "unknown" — it could not be established
    # (a failing setup script, or no runner), so the UI must not claim the
    # directory is empty.
    status: str
    files: list[SandboxFileResponse]
    computed_at: str


class SandboxNotesRequest(BaseModel):
    notes: dict[str, Annotated[str, Field(max_length=200)]]


def _exercise_sandbox_repo(request: Request):
    return getattr(request.app.state, "exercise_sandbox_repo", None)


async def _refresh_sandbox_listing(
    request: Request, exercise_id: int, *, force: bool = False
):
    """Bring the cached listing up to date after an authoring change.

    Best-effort: a broken setup script or an unavailable runner records an
    ``unknown`` listing instead of failing the manager's save or upload.
    """
    exercise = await _exercise_repo(request).get(exercise_id)
    if exercise is None:
        return None
    return await refresh_exercise_listing(
        exercise=exercise,
        runner=getattr(request.app.state, "runner", None),
        file_store=_exercise_file_store(request),
        sandbox_repo=_exercise_sandbox_repo(request),
        image_repo=_runner_image_repo(request),
        force=force,
    )


async def _listing_response(
    request: Request, exercise_id: int, listing
) -> SandboxListingResponse:
    uploaded = {
        f.filename for f in await _exercise_file_store(request).list(exercise_id)
    }
    if listing is None:
        return SandboxListingResponse(status="unknown", files=[], computed_at="")
    return SandboxListingResponse(
        status=listing.status,
        files=[
            SandboxFileResponse(
                name=f.name,
                size_bytes=f.size_bytes,
                is_dir=f.is_dir,
                uploaded=f.name in uploaded,
                note=listing.notes.get(f.name, ""),
            )
            for f in listing.files
        ],
        computed_at=listing.computed_at,
    )


@router.get("/{exercise_id}/sandbox-files", response_model=SandboxListingResponse)
async def get_sandbox_files(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> SandboxListingResponse:
    """The exercise's working-directory listing, for the student-facing Files panel."""
    ex = await _exercise_repo(request).get(exercise_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if user.role != "manager":
        await _require_exercise_visible_to_user(request, ex, user.id)
    repo = _exercise_sandbox_repo(request)
    listing = await repo.get(exercise_id) if repo is not None else None
    return await _listing_response(request, exercise_id, listing)


@router.put("/{exercise_id}/sandbox-files/notes", response_model=SandboxListingResponse)
async def set_sandbox_file_notes(
    exercise_id: int,
    body: SandboxNotesRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> SandboxListingResponse:
    """Replace the per-file purpose notes shown next to each filename."""
    if await _exercise_repo(request).get(exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    repo = _exercise_sandbox_repo(request)
    if repo is None:
        raise HTTPException(status_code=503, detail="Sandbox listing store unavailable")
    await repo.set_notes(
        exercise_id, {k: v.strip() for k, v in body.notes.items() if v.strip()}
    )
    return await _listing_response(request, exercise_id, await repo.get(exercise_id))


@router.post(
    "/{exercise_id}/sandbox-files/refresh", response_model=SandboxListingResponse
)
async def refresh_sandbox_files(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> SandboxListingResponse:
    """Re-run the sandbox probe now, even if the exercise's inputs look unchanged.

    The escape hatch for a setup script whose output depends on something outside
    the fingerprint (the clock, a random seed), and for recovering from a probe
    that failed while Docker was down.
    """
    if await _exercise_repo(request).get(exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    listing = await _refresh_sandbox_listing(request, exercise_id, force=True)
    return await _listing_response(request, exercise_id, listing)


@router.delete("/{exercise_id}/files/{file_id}", status_code=204)
async def delete_exercise_file(
    exercise_id: int,
    file_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> None:
    store = _exercise_file_store(request)
    rec = await store.get(file_id)
    if rec is None or rec.exercise_id != exercise_id:
        raise HTTPException(status_code=404, detail="File not found")
    await store.remove_file(rec)
    await _refresh_sandbox_listing(request, exercise_id)


async def _resolve_student_archive_target(
    request: Request, exercise_id: int, user_id: str
) -> Exercise:
    """Look up an exercise the student is allowed to archive/unarchive for themselves."""
    repo = _exercise_repo(request)
    ex = await repo.get(exercise_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    # A user-scoped exercise belonging to someone else should look as if it doesn't exist.
    if ex.target_user_id is not None and ex.target_user_id != user_id:
        raise HTTPException(status_code=404, detail="Exercise not found")
    return ex


async def _student_visible_display_title_exists(
    request: Request,
    *,
    user_id: str,
    kind: str,
    title: str,
    exclude_exercise_id: int,
) -> bool:
    exercise_repo = _exercise_repo(request)
    state_repo = _user_state_repo(request)
    target = title.strip().casefold()
    for record in await exercise_repo.list_visibility_by_kind(
        kind, now=_now(), user_id=user_id
    ):
        ex = record.exercise
        if ex.id == exclude_exercise_id:
            continue
        state_rows = await state_repo.list_states_for_exercise(user_id, ex.id)
        parent = next((r for r in state_rows if r.topic_uid == ""), None)
        student_archived = parent is not None and parent.archived_at is not None
        manager_archived = not record.visible
        if manager_archived and not student_archived and not state_rows:
            continue
        display_title = _display_title_for(ex, parent)
        if display_title.strip().casefold() == target:
            return True
    return False


def _validate_ta_topic_uid(exercise: Exercise, topic_uid: str | None) -> str:
    if not topic_uid:
        raise HTTPException(status_code=422, detail="Topic is required")
    if exercise.kind != "ta_office_hours":
        raise HTTPException(status_code=422, detail="Topics are only available for TA office hours")
    if topic_uid not in set(_topic_uids_from_exercise(exercise)):
        raise HTTPException(status_code=422, detail="Topic does not belong to this exercise")
    return topic_uid


@router.patch("/{exercise_id}/student-state", status_code=204)
async def update_student_exercise_state(
    exercise_id: int,
    body: StudentStatePatchRequest,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    ex = await _resolve_student_archive_target(request, exercise_id, user.id)
    if "topic_uid" in body.model_fields_set or "status" in body.model_fields_set:
        if (
            "display_title" in body.model_fields_set
            or "manual_status" in body.model_fields_set
            or "pinned" in body.model_fields_set
        ):
            raise HTTPException(status_code=422, detail="Topic status cannot be combined with parent state")
        topic_uid = _validate_ta_topic_uid(ex, body.topic_uid)
        if body.status is None:
            raise HTTPException(status_code=422, detail="Status is required")
        await _user_state_repo(request).set_status(
            user.id, exercise_id, topic_uid=topic_uid, status=body.status
        )
        return

    kwargs: dict = {}
    if "display_title" in body.model_fields_set:
        display_title = body.display_title.strip() if body.display_title else None
        effective_title = display_title or ex.title
        if await _student_visible_display_title_exists(
            request,
            user_id=user.id,
            kind=ex.kind,
            title=effective_title,
            exclude_exercise_id=exercise_id,
        ):
            raise HTTPException(status_code=409, detail="Exercise name already exists")
        kwargs["display_title"] = display_title
    if "manual_status" in body.model_fields_set:
        kwargs["manual_status"] = body.manual_status
    if kwargs:
        await _user_state_repo(request).set_student_state(
            user.id, exercise_id, **kwargs
        )
    if "pinned" in body.model_fields_set:
        await _user_state_repo(request).set_pinned(
            user.id, exercise_id, pinned=bool(body.pinned)
        )


def _session_kind_for_exercise(exercise: Exercise) -> str | None:
    if exercise.kind == "pair_coding":
        return "pair_coder"
    if exercise.kind == "ta_office_hours":
        return "student"
    return None


@router.post("/{exercise_id}/restart", status_code=204)
async def restart_student_conversation(
    exercise_id: int,
    body: StudentRestartRequest,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    ex = await _resolve_student_archive_target(request, exercise_id, user.id)
    if ex.allow_student_reset is False:
        raise HTTPException(status_code=403, detail="Student reset is disabled for this exercise")

    conv_repo = _conv_repo(request)
    session = await conv_repo.get_session(body.conv_id)
    expected_kind = _session_kind_for_exercise(ex)
    if (
        session is None
        or session.user_id != user.id
        or (expected_kind is not None and session.kind != expected_kind)
        or (session.exercise_id is not None and session.exercise_id != exercise_id)
    ):
        raise HTTPException(status_code=404, detail="Conversation not found")

    asyncio.create_task(
        request.app.state.chat_service.maybe_run_pipeline(
            body.conv_id,
            user.id,
            request.app.state.summarizer,
        )
    )
    await conv_repo.archive_session(body.conv_id)


@router.get("/{exercise_id}/debrief", response_model=ExerciseDebrief)
async def get_exercise_debrief(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
):
    """Post-session debrief for the requesting student (own data only)."""
    ex = await _exercise_repo(request).get(exercise_id)
    if ex is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    debrief = await build_exercise_debrief(
        evidence_repo=_evidence_repo(request),
        course_repo=_course_repo(request),
        conv_repo=_conv_repo(request),
        exercise=ex,
        user_id=user.id,
    )
    if debrief is None:
        return Response(status_code=204)
    return debrief


@router.post("/{exercise_id}/share-with-mentor", status_code=204)
async def share_exercise_with_mentor(
    exercise_id: int,
    body: StudentShareWithMentorRequest,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    ex = await _resolve_student_archive_target(request, exercise_id, user.id)
    topic_uid = body.topic_uid
    if topic_uid:
        topic_uid = _validate_ta_topic_uid(ex, topic_uid)
    await _shared_exercise_repo(request).record_share(
        user_id=user.id,
        exercise_id=exercise_id,
        topic_uid=topic_uid,
        conv_id=body.conv_id,
    )
    # Sharing is the moment a summary starts to matter, and nothing else forces
    # one: the pipeline fires when a session ends or when the backstop sweep
    # reaches it, so a student who shares and opens the review immediately could
    # otherwise meet a mentor with nothing to ground itself in. Idempotent under
    # the watermark, so a share of an already-summarised session costs nothing.
    if body.conv_id:
        asyncio.create_task(
            request.app.state.chat_service.maybe_run_pipeline(
                body.conv_id,
                user.id,
                request.app.state.summarizer,
            )
        )
    # Starting a mentor review is a deliberate "I've seen the flag" action.
    await _clear_review_flag(request, exercise_id, user.id)


@router.post("/{exercise_id}/review-flag/clear", status_code=204)
async def clear_review_flag(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    """Dismiss the "Review suggested" flag for this student × exercise by recording
    the current evidence watermark. Newer evidence (a larger event id) re-raises it.
    """
    await _resolve_student_archive_target(request, exercise_id, user.id)
    await _clear_review_flag(request, exercise_id, user.id)


def _issue_report_payload(report) -> dict:
    return {
        "id": report.id,
        "user_id": report.user_id,
        "username": report.username or report.user_id,
        "exercise_id": report.exercise_id,
        "exercise_title": report.exercise_title,
        "conv_id": report.conv_id,
        "topic_uid": report.topic_uid,
        "title": report.title,
        "description": report.description,
        "read_at": report.read_at,
        "created_at": report.created_at,
    }


@router.post("/{exercise_id}/issue-reports", status_code=201)
async def create_issue_report(
    exercise_id: int,
    body: StudentIssueReportRequest,
    request: Request,
    user: User = Depends(require_auth),
) -> dict:
    ex = await _resolve_student_archive_target(request, exercise_id, user.id)
    title = body.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Issue title is required")
    description = body.description.strip() if body.description and body.description.strip() else None
    conv_id = body.conv_id
    topic_uid = body.topic_uid
    conv_repo = _conv_repo(request)
    if conv_id:
        session = await conv_repo.get_session(conv_id)
        if (
            session is None
            or session.user_id != user.id
            or session.exercise_id != exercise_id
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")
        if topic_uid and session.topic_uid and topic_uid != session.topic_uid:
            raise HTTPException(status_code=422, detail="Topic does not match the conversation")
        topic_uid = topic_uid or session.topic_uid
    else:
        sessions = await conv_repo.list_sessions_for_exercise_user(
            user.id, exercise_id
        )
        if topic_uid:
            sessions = [session for session in sessions if session.topic_uid == topic_uid]
        if sessions:
            latest = sessions[-1]
            conv_id = latest.conv_id
            topic_uid = topic_uid or latest.topic_uid

    if topic_uid:
        topic_uid = _validate_ta_topic_uid(ex, topic_uid)

    report = await _issue_report_repo(request).create(
        user_id=user.id,
        exercise_id=exercise_id,
        conv_id=conv_id,
        topic_uid=topic_uid,
        title=title,
        description=description,
    )
    return _issue_report_payload(report)


def _fenced(language: str, content: str) -> str:
    return f"```{language}\n{content.rstrip()}\n```"


def _user_message_parts(content: str) -> tuple[str, tuple[str, str] | None]:
    return split_code_change(content)


def _assistant_message_parts(content: str) -> tuple[str, tuple[str, str] | None]:
    try:
        data = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return content.strip(), None
    if not isinstance(data, dict):
        return content.strip(), None
    text = str(data.get("response_message") or "").strip()
    code = data.get("code")
    if isinstance(code, dict):
        language = code.get("language")
        code_content = code.get("content")
        if isinstance(language, str) and isinstance(code_content, str) and code_content.strip():
            return text, (language, code_content.strip("\n"))
    return text or content.strip(), None


def _transcript_role_label(session_kind: str, role: str) -> str:
    if role == "user":
        return "Student"
    if session_kind == "pair_coder":
        return "Pair Coder"
    if session_kind in ("student", "ta_office_hours"):
        return "Persona"
    if session_kind == "mentor":
        return "Mentor"
    return "Assistant"


def _message_markdown(session_kind: str, role: str, content: str) -> str:
    if role == "user":
        text, code = _user_message_parts(content)
    else:
        text, code = _assistant_message_parts(content)
    parts = [f"### {_transcript_role_label(session_kind, role)}"]
    if text:
        parts.append(text)
    if code is not None:
        parts.append(_fenced(code[0], code[1]))
    return "\n\n".join(parts)


def _topic_labels(exercise: Exercise) -> tuple[list[str], dict[str, str]]:
    topics = _student_ta_topics_from_storage(exercise.ta_topics_json)
    order = [topic.uid for topic in topics]
    labels = {topic.uid: topic.question for topic in topics}
    return order, labels


@router.get("/{exercise_id}/student-transcript.md")
async def download_student_transcript(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> PlainTextResponse:
    exercise = await _resolve_student_archive_target(request, exercise_id, user.id)
    conv_repo = _conv_repo(request)
    state_rows = await _user_state_repo(request).list_states_for_exercise(
        user.id, exercise_id
    )
    parent = next((row for row in state_rows if row.topic_uid == ""), None)
    sessions = await conv_repo.list_sessions_for_exercise_user(user.id, exercise_id)
    title = _display_title_for(exercise, parent)
    lines = [f"# {title}"]
    if title != exercise.title:
        lines.append(f"_Original title: {exercise.title}_")

    rendered_any = False
    if exercise.kind == "ta_office_hours":
        order, labels = _topic_labels(exercise)
        sessions_by_topic: dict[str, list] = {}
        for session in sessions:
            sessions_by_topic.setdefault(session.topic_uid or "", []).append(session)
        ordered_keys = [uid for uid in order if uid in sessions_by_topic]
        ordered_keys.extend(
            uid for uid in sessions_by_topic
            if uid not in set(ordered_keys)
        )
        for topic_uid in ordered_keys:
            header = labels.get(topic_uid) or topic_uid or "General exercise"
            topic_blocks: list[str] = []
            for session in sessions_by_topic[topic_uid]:
                messages = [
                    msg for msg in await conv_repo.list_messages(session.conv_id)
                    if not msg.hidden and msg.role != "tool"
                ]
                topic_blocks.extend(
                    _message_markdown(session.kind, msg.role, msg.content)
                    for msg in messages
                    if msg.role in ("user", "assistant")
                )
            if topic_blocks:
                lines.append(f"## {header}")
                lines.extend(topic_blocks)
                rendered_any = True
    else:
        for index, session in enumerate(sessions, start=1):
            messages = [
                msg for msg in await conv_repo.list_messages(session.conv_id)
                if not msg.hidden and msg.role != "tool"
            ]
            blocks = [
                _message_markdown(session.kind, msg.role, msg.content)
                for msg in messages
                if msg.role in ("user", "assistant")
            ]
            if blocks:
                lines.append(f"## Session {index}")
                lines.extend(blocks)
                rendered_any = True

    if not rendered_any:
        lines.append("_No transcript available._")
    return PlainTextResponse("\n\n".join(lines) + "\n", media_type="text/markdown")


@router.post("/{exercise_id}/student-archive", status_code=204)
async def student_archive_exercise(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    await _resolve_student_archive_target(request, exercise_id, user.id)
    await _user_state_repo(request).archive_for_user(user.id, exercise_id)


@router.post("/{exercise_id}/student-unarchive", status_code=204)
async def student_unarchive_exercise(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    await _resolve_student_archive_target(request, exercise_id, user.id)
    await _user_state_repo(request).unarchive_for_user(user.id, exercise_id)
