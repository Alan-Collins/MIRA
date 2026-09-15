"""Module-review pipeline: lifecycle + deterministic & aggregated checks.

See ``.scratch/module_review/design.md`` §2, §5, §6. A manager triggers a review of one
module; ``start_review`` creates the ``module_reviews`` row and spawns the run in the
background (the codebase's first background-spawn + poll pipeline — the review row's own
``status`` is the poll target). ``_run_review`` runs the four deterministic checks and the
two aggregated checks, persisting findings immediately per check and updating
``check_status_json`` as each finishes. Each check is isolated in its own try/except: a
failing check marks only its own code ``failed`` and the run ends ``partial``. The single
AI check (``exercise_evidence``) is session 03 — the ``_run_ai_checks`` hook here is a stub.
Pipeline worker: never ``cache=True``.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import re
from time import perf_counter
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from .coverage import untargeted_criteria
from ..exercise.evidence_scope import describe_observed_scope
from .criterion_lint import lint_criteria, lint_objective
from .module_review_fingerprint import compute_fingerprint
from .verb_kind_fit import evaluate_verb_kind_fit
from .verbs import infer_verb

if TYPE_CHECKING:
    from ..execution.base import CodeRunner
    from ..exercise.file_service import ExerciseFileStore
    from ..llm.service import LLMService
    from ..personas.prompt_loader import PromptLoader
    from ..storage.config_repository import ConfigRepository
    from ..storage.course_repository import (
        CourseModule,
        CourseObjective,
        CourseRepository,
        CourseRun,
        MasteryCriterion,
    )
    from ..storage.exercise_repository import ExerciseRepository
    from ..storage.module_review_repository import ModuleReview, ModuleReviewRepository
    from ..storage.pipeline_audit_repository import PipelineAuditRepository

logger = logging.getLogger(__name__)

PIPELINE_NAME = "module_review"
_EXTRACTION_PIPELINE = "course_objective_extraction"

# The deterministic + aggregated check codes owned by this session (the AI check
# ``exercise_evidence`` is added in session 03).
CHECK_CRITERION_LINT = "criterion_lint"
CHECK_ORPHAN_CRITERION = "orphan_criterion"
CHECK_DANGLING_REFERENCE = "dangling_reference"
CHECK_UNTARGETED_EXERCISE = "untargeted_exercise"
CHECK_SANDBOX_SETUP = "sandbox_setup"
CHECK_VERB_KIND_FIT = "verb_kind_fit"
CHECK_DATE_WINDOW = "date_window"
CHECK_MATERIAL_SUPPORT = "material_support"
CHECK_PIPELINE_FRESHNESS = "pipeline_freshness"

# Sandbox snapshot: after mounting data files and running the exercise's before-script,
# /sandbox/data is the working directory, so this lists the tree the student would start
# from. Directories get a trailing slash; output is sorted and capped.
_SNAPSHOT_FIND_SCRIPT = (
    r"find . -mindepth 1 \( -type d -printf '%p/\n' -o -printf '%p\n' \)"
    r" 2>/dev/null | LC_ALL=C sort"
)
_SNAPSHOT_MAX_PATHS = 300

# The single AI check (session 03): one small LLM call per non-archived exercise.
CHECK_EXERCISE_EVIDENCE = "exercise_evidence"
_EXERCISE_EVIDENCE_PROMPT = "review_exercise_evidence"
_AI_USER_TURN = "Review this exercise's evidence outlook now."
# max_tokens is a runaway-model guard ONLY — never sized to expected output. The API
# hard-truncates at max_tokens and a truncated structured-output response is invalid JSON.
_AI_MAX_TOKENS = 16384


# -- AI-check output model + schema (design §6) --------------------------------


class CriterionEvidenceOutlook(BaseModel):
    criterion_uid: str
    outlook: Literal["clear", "capped_partial", "unlikely"]
    note: str = ""


class ExerciseEvidenceReview(BaseModel):
    verdict: Literal["strong", "adequate", "weak"]
    explanation: str = ""
    per_criterion: list[CriterionEvidenceOutlook] = Field(default_factory=list)
    suggested_changes: list[str] = Field(default_factory=list)
    # criteria of already-targeted objectives this exercise plausibly already elicits
    add_criterion_uids: list[str] = Field(default_factory=list)
    # targeted criteria the exercise structurally cannot elicit
    remove_criterion_uids: list[str] = Field(default_factory=list)


EXERCISE_EVIDENCE_OUTPUT_CONFIG: dict[str, Any] = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": ["strong", "adequate", "weak"]},
                "explanation": {"type": "string"},
                "per_criterion": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "criterion_uid": {"type": "string"},
                            "outlook": {
                                "type": "string",
                                "enum": ["clear", "capped_partial", "unlikely"],
                            },
                            "note": {"type": "string"},
                        },
                        "required": ["criterion_uid", "outlook"],
                        "additionalProperties": False,
                    },
                },
                "suggested_changes": {"type": "array", "items": {"type": "string"}},
                "add_criterion_uids": {"type": "array", "items": {"type": "string"}},
                "remove_criterion_uids": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "verdict",
                "explanation",
                "per_criterion",
                "suggested_changes",
                "add_criterion_uids",
                "remove_criterion_uids",
            ],
            "additionalProperties": False,
        },
    }
}


class ModuleReviewAlreadyRunning(RuntimeError):
    """Raised when a review for the same module is already in flight (route -> 409)."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(value: str | None) -> datetime | None:
    """Parse an ISO timestamp to a UTC-aware datetime, or ``None`` if unparseable.

    Naive values are assumed UTC so mixed naive/aware windows still compare. Fails soft:
    a value we cannot parse is treated as absent rather than crashing the check.
    """
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, TypeError, AttributeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _decode_list(value: str | None) -> list:
    try:
        parsed = json.loads(value or "[]")
    except (ValueError, TypeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _decode_dict(value: str | None) -> dict:
    try:
        parsed = json.loads(value or "{}")
    except (ValueError, TypeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


# Criterion uids are ``crit_<uuid4 hex>`` (see CourseRepository.create_criterion). The AI
# reviewer is told to refer to criteria by label in prose, but as a safety net we also
# rewrite any raw uid it emits — optionally wrapped in backticks — into the quoted label.
_CRIT_UID_RE = re.compile(r"`?(crit_[0-9a-f]{32})`?")


def _substitute_criterion_labels(
    text: str | None, label_by_uid: dict[str, str]
) -> str | None:
    """Replace ``crit_<hash>`` uids in human-facing text with the quoted criterion label.

    Unknown uids (not in ``label_by_uid``) are left untouched — recover, don't discard.
    """
    if not text:
        return text

    def _repl(match: "re.Match[str]") -> str:
        uid = match.group(1)
        label = label_by_uid.get(uid)
        return f"“{label}”" if label else match.group(0)

    return _CRIT_UID_RE.sub(_repl, text)


@dataclass
class _SandboxSnapshot:
    """The result of preparing an exercise's sandbox (mount data files + run before-script).

    ``ran`` is False only when there was nothing to prepare (no before-script and no data
    files) or no runner is wired. ``setup_failed`` means the before-script exited nonzero —
    students would open the exercise in a broken environment. ``error`` holds an
    infrastructure failure (container/transport), which is logged, not blamed on the author.
    """

    ran: bool = False
    setup_failed: bool = False
    setup_error: str = ""
    tree: list[str] = field(default_factory=list)
    truncated: bool = False
    data_filenames: list[str] = field(default_factory=list)
    error: str = ""


# -- Entity-ref snapshots (uid + label; not FKs, so the report survives deletion) ------


def _objective_ref(obj: "CourseObjective") -> dict[str, str]:
    return {"type": "objective", "uid": obj.objective_uid, "label": obj.label}


def _criterion_ref(uid: str, label: str) -> dict[str, str]:
    return {"type": "criterion", "uid": uid, "label": label}


def _material_ref(material: Any) -> dict[str, str]:
    return {"type": "material", "uid": material.material_uid, "label": material.title}


def _exercise_ref(exercise: Any) -> dict[str, str]:
    return {"type": "exercise", "uid": exercise.exercise_uid, "label": exercise.title}


def _module_ref(module: "CourseModule") -> dict[str, str]:
    return {"type": "module", "uid": module.module_uid, "label": module.title}


def _sandbox_input(snapshot: "_SandboxSnapshot | None") -> dict | None:
    """The AI-input ``sandbox`` block: what the student's environment actually contains
    after setup runs. ``None`` when we didn't run a sandbox (no runner, or nothing to set
    up)."""
    if snapshot is None or not snapshot.ran:
        return None
    if snapshot.error:
        return {"available": False, "note": "The sandbox could not be prepared for review."}
    if snapshot.setup_failed:
        return {
            "available": False,
            "setup_failed": True,
            "note": (
                "The exercise's setup script exited nonzero, so the environment could not "
                "be prepared. Judge the exercise as if the student has no data files."
            ),
        }
    return {
        "available": True,
        "data_files": snapshot.data_filenames,
        "file_tree": snapshot.tree,
        "file_tree_truncated": snapshot.truncated,
    }


def _build_ai_input(
    exercise: Any,
    targeted: list[dict],
    module: "CourseModule",
    snapshot: "_SandboxSnapshot | None" = None,
) -> dict:
    """The ``review_exercise_evidence`` input: the exercise's actual content + its resolved
    targeted objectives/criteria + module context + (when available) a live snapshot of the
    sandbox the student starts from. No material bodies — criterion labels carry the
    evidence bar (design §6)."""
    return {
        "module": {"slug": module.slug, "title": module.title},
        "exercise": {
            "kind": exercise.kind,
            "mode": exercise.mode,
            "focus": exercise.focus,
            "title": exercise.title,
            "description": exercise.description,
            "manager_prompt": exercise.manager_prompt,
            "starter_code": exercise.starter_code,
            "starter_code_language": exercise.starter_code_language,
            "before_script": exercise.before_script,
            "hidden_tests": exercise.hidden_tests,
            "prediction_items": _decode_list(exercise.prediction_items_json),
            "ta_topics": _decode_list(exercise.ta_topics_json),
            "completion_criteria": exercise.completion_criteria,
            "completion_criterion_uids": _decode_list(
                exercise.completion_criterion_uids_json
            ),
        },
        "sandbox": _sandbox_input(snapshot),
        "targeted_objectives": targeted,
    }


class ModuleReviewService:
    def __init__(
        self,
        *,
        review_repo: "ModuleReviewRepository",
        course_repo: "CourseRepository",
        exercise_repo: "ExerciseRepository",
        audit_repo: "PipelineAuditRepository",
        llm: "LLMService | None" = None,
        prompt_loader: "PromptLoader | None" = None,
        model: str | None = None,
        config_repo: "ConfigRepository | None" = None,
        runner: "CodeRunner | None" = None,
        file_store: "ExerciseFileStore | None" = None,
        image_repo=None,
    ) -> None:
        self._review_repo = review_repo
        self._course_repo = course_repo
        self._exercise_repo = exercise_repo
        self._audit_repo = audit_repo
        self._llm = llm
        self._prompts = prompt_loader
        self._model = model
        self._config_repo = config_repo
        self._runner = runner
        self._image_repo = image_repo
        self._file_store = file_store
        self._running_modules: set[tuple[str, str]] = set()
        self._running_guard = asyncio.Lock()

    async def _resolve_model(self) -> str:
        # A single deployment-wide quality tier (resolved by LLMService against
        # the active provider) governs model choice; an explicit constructor
        # model still pins it for tests/advanced use.
        return self._model or await self._llm.current_model()

    # -- Lifecycle ---------------------------------------------------------

    async def start_review(
        self,
        *,
        course_run_slug: str,
        module_id: int,
        triggered_by_user_id: int | None = None,
    ) -> "ModuleReview":
        """In-flight guard -> create the review row -> spawn the run -> return the row.

        Returns immediately with a ``running`` review; the caller polls the row's status.
        The guard is held for the whole background run and released in ``_run_review``'s
        ``finally`` (or here if row creation fails before the task is spawned).
        """
        run = await self._course_repo.get_run_by_slug(course_run_slug)
        if run is None:
            raise ValueError(f"Course run not found: {course_run_slug}")
        module = await self._course_repo.get_module(module_id)
        if module is None or module.course_run_id != run.id:
            raise ValueError(f"Module not found in run {course_run_slug}: {module_id}")

        key = (run.slug, module.module_uid)
        await self._mark_running(key)
        try:
            model = await self._resolve_model()
            review = await self._review_repo.create_review(
                course_run_id=run.id,
                module_id=module.id,
                model=model,
                triggered_by_user_id=triggered_by_user_id,
            )
        except Exception:
            await self._mark_finished(key)
            raise

        from ..tasks import spawn

        spawn(
            self._run_review(review_id=review.id, key=key, run=run, module=module),
            name=f"module-review-{review.review_uid}",
        )
        return review

    async def fail_orphaned_running(self) -> int:
        """Flip every still-``running`` review to ``failed`` (server-restart recovery)."""
        return await self._review_repo.fail_orphaned_running()

    async def _mark_running(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            if key in self._running_modules:
                raise ModuleReviewAlreadyRunning(
                    "A review is already running for this module."
                )
            self._running_modules.add(key)

    async def _mark_finished(self, key: tuple[str, str]) -> None:
        async with self._running_guard:
            self._running_modules.discard(key)

    # -- Background run ----------------------------------------------------

    async def _run_review(
        self,
        *,
        review_id: int,
        key: tuple[str, str],
        run: "CourseRun",
        module: "CourseModule",
    ) -> None:
        """Run every check, isolating failures; never raises. Final status + guard release
        + ``finished_at`` in the ``finally`` so an unexpected crash still terminates the row.
        """
        error_top: str | None = None
        try:
            ctx = await self._load_context(run, module)
            suppressions = await self._review_repo.list_suppression_fingerprints(module.id)
            await self._check_criterion_lint(review_id, module.id, ctx, suppressions)
            await self._check_orphan_criterion(review_id, module.id, ctx, suppressions)
            await self._check_dangling_references(review_id, module.id, ctx, suppressions)
            await self._check_untargeted_exercises(review_id, run, ctx, suppressions)
            await self._check_sandbox_setup(review_id, ctx, suppressions)
            await self._check_verb_kind_fit(review_id, module.id, ctx, suppressions)
            await self._check_date_window(review_id, module.id, run, module, ctx, suppressions)
            await self._check_material_support(review_id, module.id, ctx, suppressions)
            await self._check_pipeline_freshness(
                review_id, module.id, run, module, ctx, suppressions
            )
            await self._run_ai_checks(review_id, ctx, suppressions, run, module)
        except Exception as exc:  # noqa: BLE001 - background task must never propagate
            error_top = str(exc)
            logger.exception("module review %s crashed", review_id)
        finally:
            review = await self._review_repo.get_review(review_id)
            statuses = review.check_status if review is not None else {}
            await self._review_repo.update_review_status(
                review_id,
                self._final_status(statuses, error_top),
                error=error_top,
                finished_at=_now_iso(),
            )
            await self._mark_finished(key)

    async def _run_ai_checks(
        self,
        review_id: int,
        ctx: "_ReviewContext",
        suppressions: set[str],
        run: "CourseRun",
        module: "CourseModule",
    ) -> None:
        """The single AI check: one small ``review_exercise_evidence`` call per non-archived
        exercise, judging per targeted criterion whether the exercise's actual content can
        elicit clear mastery evidence. Pipeline worker — never ``cache=True``. Each call is
        isolated: a failed call writes a failed audit row, marks ``exercise_evidence``
        failed, and the loop continues so other exercises' findings survive (design §6).
        """
        code = CHECK_EXERCISE_EVIDENCE
        if self._llm is None or self._prompts is None:
            # AI check not wired (deterministic-only construction) — not part of this run.
            return
        if not ctx.exercises:
            await self._review_repo.record_check(review_id, code, "skipped")
            return

        review = await self._review_repo.get_review(review_id)
        user_id = review.triggered_by_user_id if review is not None else None
        model = await self._resolve_model()
        verb_standards = self._prompts.load("verb_evidence_standards")
        kind_evidence = self._prompts.load("exercise_kind_evidence")

        any_failed = False
        last_error: str | None = None
        for ex in ctx.exercises:
            targeted = ctx.targeted_objectives(ex)
            targeted_uids = {
                crit["criterion_uid"] for obj in targeted for crit in obj["criteria"]
            }
            if not targeted_uids:
                # Exercise targets no resolvable criteria — nothing to judge, no call.
                continue
            addable_uids = {
                crit.criterion_uid
                for slug in _decode_list(ex.objective_ids_json)
                for crit in ctx.criteria_by_slug.get(slug, [])
            }
            # Run-wide map: resolves display labels for flagged criteria and rewrites any
            # raw uid the model leaks into prose (superset of this exercise's targeted set).
            label_by_uid = ctx.criterion_label_by_uid()
            input_json = _build_ai_input(
                ex, targeted, module, ctx.sandbox_snapshots.get(ex.exercise_uid)
            )
            rendered = self._prompts.render(
                _EXERCISE_EVIDENCE_PROMPT,
                input_json=json.dumps(input_json, indent=2, sort_keys=True),
                verb_evidence_standards=verb_standards,
                exercise_kind_evidence=kind_evidence,
            )
            started = perf_counter()
            raw: str | None = None
            parsed: Any = None
            try:
                raw = await self._llm.complete(
                    system=rendered,
                    messages=[{"role": "user", "content": _AI_USER_TURN}],
                    output_config=EXERCISE_EVIDENCE_OUTPUT_CONFIG,
                    max_tokens=_AI_MAX_TOKENS,
                    label=code,
                    model=model,
                    user_id=user_id,
                )
                parsed = json.loads(raw.strip())
                evaluated = ExerciseEvidenceReview.model_validate(parsed)
            except Exception as exc:  # noqa: BLE001 - isolate one exercise's failure
                any_failed = True
                last_error = str(exc)
                logger.exception(
                    "exercise_evidence call failed for review %s exercise %s",
                    review_id,
                    ex.exercise_uid,
                )
                await self._write_ai_audit(
                    status="failed", run=run, module=module, exercise=ex, model=model,
                    rendered=rendered, input_json=input_json, raw=raw, parsed=parsed,
                    validation_error=last_error, started=started, user_id=user_id,
                )
                continue
            await self._write_ai_audit(
                status="succeeded", run=run, module=module, exercise=ex, model=model,
                rendered=rendered, input_json=input_json, raw=raw, parsed=parsed,
                validation_error=None, started=started, user_id=user_id,
            )
            await self._emit_exercise_evidence(
                review_id, suppressions, ex, evaluated,
                targeted_uids=targeted_uids, addable_uids=addable_uids,
                label_by_uid=label_by_uid,
            )

        if any_failed:
            await self._review_repo.record_check(
                review_id, code, "failed", error=last_error
            )
        else:
            await self._review_repo.record_check(review_id, code, "succeeded")

    async def _emit_exercise_evidence(
        self,
        review_id: int,
        suppressions: set[str],
        exercise: Any,
        review: "ExerciseEvidenceReview",
        *,
        targeted_uids: set[str],
        addable_uids: set[str],
        label_by_uid: dict[str, str],
    ) -> None:
        """Emit one ``exercise_evidence`` finding when the exercise's outlook is weak.

        Fires when the overall verdict is ``weak`` or any *targeted* criterion is
        ``unlikely``. Unknown criterion uids the model invents are dropped ("recover, don't
        discard"). The fingerprint keys on the exercise uid alone (design §4) so which
        criteria are flagged this run does not re-fire an accepted finding.
        """
        # Drop unknown criterion uids (recover, don't discard).
        per = [p for p in review.per_criterion if p.criterion_uid in targeted_uids]
        unlikely = [p for p in per if p.outlook == "unlikely"]
        if review.verdict != "weak" and not unlikely:
            return

        affected = [p for p in per if p.outlook in ("unlikely", "capped_partial")]
        refs = [_exercise_ref(exercise)]
        for p in affected:
            refs.append(
                _criterion_ref(p.criterion_uid, label_by_uid.get(p.criterion_uid, p.criterion_uid))
            )

        add = [
            u
            for u in dict.fromkeys(review.add_criterion_uids)
            if u in addable_uids and u not in targeted_uids
        ]
        remove = [u for u in dict.fromkeys(review.remove_criterion_uids) if u in targeted_uids]
        fix_kind: str | None = None
        fix_payload: dict | None = None
        if add or remove:
            fix_kind = "update_exercise_targeting"
            fix_payload = {
                "exercise_uid": exercise.exercise_uid,
                "add_criterion_uids": add,
                "remove_criterion_uids": remove,
                # Precondition snapshot: apply only if targeting is still unchanged (§7).
                "expected_criteria_uids_json": exercise.objective_criteria_uids_json,
            }

        explanation = review.explanation.strip() or (
            f"This exercise formally targets criteria it may not let a student demonstrate; "
            f"{len(affected) or 'some'} of its targeted criteria have a weak evidence outlook."
        )
        resolution = "\n".join(f"- {c}" for c in review.suggested_changes if c.strip()) or None
        # Safety net: the model is told to name criteria by label, but rewrite any raw uid
        # it still leaks so managers never see a bare crit_<hash> in the report.
        explanation = _substitute_criterion_labels(explanation, label_by_uid)
        resolution = _substitute_criterion_labels(resolution, label_by_uid)
        await self._emit(
            review_id,
            suppressions,
            check_code=CHECK_EXERCISE_EVIDENCE,
            source="ai",
            severity="medium",
            title=f"Exercise “{exercise.title}” may not elicit clear evidence for its criteria",
            explanation=explanation,
            refs=refs,
            fingerprint_uids=[exercise.exercise_uid],
            proposed_resolution=resolution,
            fix_kind=fix_kind,
            fix_payload=fix_payload,
        )

    async def _write_ai_audit(
        self,
        *,
        status: str,
        run: "CourseRun",
        module: "CourseModule",
        exercise: Any,
        model: str | None,
        rendered: str,
        input_json: dict,
        raw: str | None,
        parsed: Any,
        validation_error: str | None,
        started: float,
        user_id: int | None,
    ) -> None:
        await self._audit_repo.create_log(
            audit_uid=f"aud_{uuid4().hex}",
            pipeline_name=PIPELINE_NAME,
            entity_type="course_module",
            entity_id=f"{run.slug}/{module.slug}/exercise:{exercise.exercise_uid}",
            user_id=user_id,
            model=model,
            label=CHECK_EXERCISE_EVIDENCE,
            rendered_prompt=rendered,
            input_json=input_json,
            output_config_json=EXERCISE_EVIDENCE_OUTPUT_CONFIG,
            raw_output=raw,
            parsed_output_json=parsed if isinstance(parsed, (dict, list)) else None,
            validation_error=validation_error,
            status=status,
            duration_ms=int((perf_counter() - started) * 1000),
        )

    @staticmethod
    def _final_status(statuses: dict[str, dict], error_top: str | None) -> str:
        values = [entry.get("status") for entry in statuses.values()]
        has_succeeded = any(v == "succeeded" for v in values)
        all_ok = bool(values) and all(v in ("succeeded", "skipped") for v in values)
        if all_ok and not error_top:
            return "complete"
        if not has_succeeded:
            return "failed"
        return "partial"

    # -- Context -----------------------------------------------------------

    async def _load_context(
        self, run: "CourseRun", module: "CourseModule"
    ) -> "_ReviewContext":
        objectives = await self._course_repo.list_objectives(run.id)
        criteria_by_obj_id: dict[int, list] = {}
        criteria_by_slug: dict[str, list] = {}
        objectives_by_slug: dict[str, Any] = {}
        for obj in objectives:
            crits = await self._course_repo.list_criteria_for_objective(obj.id)
            criteria_by_obj_id[obj.id] = crits
            criteria_by_slug[obj.slug] = crits
            objectives_by_slug[obj.slug] = obj

        module_objectives = [
            (obj, criteria_by_obj_id[obj.id])
            for obj in objectives
            if obj.module_id == module.id and obj.status == "approved"
        ]

        materials = [
            m
            for m in await self._course_repo.list_materials(run.id)
            if m.module_id == module.id and m.archived_at is None
        ]
        # Test-draft clones copy their source's objectives and criteria, so reviewing
        # them would duplicate every exercise a manager has test-run.
        exercises = [
            ex
            for ex in await self._exercise_repo.list_by_course_run(run.id)
            if ex.module_id == module.id
            and ex.status != "archived"
            and ex.archived_at is None
            and not ex.is_test_draft
        ]
        return _ReviewContext(
            module_objectives=module_objectives,
            criteria_by_slug=criteria_by_slug,
            objectives_by_slug=objectives_by_slug,
            materials=materials,
            exercises=exercises,
        )

    # -- Finding emission --------------------------------------------------

    async def _emit(
        self,
        review_id: int,
        suppressions: set[str],
        *,
        check_code: str,
        source: str,
        severity: str,
        title: str,
        explanation: str,
        refs: list[dict],
        salient: str = "",
        fingerprint_uids: list[str] | None = None,
        proposed_resolution: str | None = None,
        fix_kind: str | None = None,
        fix_payload: dict | None = None,
    ) -> None:
        # ``fingerprint_uids`` lets a check pin the suppression identity to a coarser set
        # of uids than the display refs (exercise_evidence keys on the exercise uid alone
        # so which criteria the model flags this run doesn't re-fire an accepted finding).
        uids = fingerprint_uids if fingerprint_uids is not None else [ref["uid"] for ref in refs]
        # A proposed resolution must add information beyond the explanation; when a check
        # passes the same text for both (several deterministic lints already state their own
        # fix), drop it so the UI doesn't render the identical paragraph twice.
        if (
            proposed_resolution is not None
            and proposed_resolution.strip() == explanation.strip()
        ):
            proposed_resolution = None
        fingerprint = compute_fingerprint(check_code, uids, salient)
        state = "suppressed" if fingerprint in suppressions else "open"
        await self._review_repo.create_finding(
            review_id=review_id,
            check_code=check_code,
            source=source,
            severity=severity,
            title=title,
            explanation=explanation,
            fingerprint=fingerprint,
            entity_refs=refs,
            proposed_resolution=proposed_resolution,
            fix_kind=fix_kind,
            fix_payload=fix_payload,
            state=state,
        )

    # -- Deterministic checks ---------------------------------------------

    async def _check_criterion_lint(
        self, review_id: int, module_id: int, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        code = CHECK_CRITERION_LINT
        if not ctx.module_objectives:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            for obj, criteria in ctx.module_objectives:
                # Practice-excluded objectives are reference-only (taught but not
                # assessed): no exercise can target them and no mastery is scored, so
                # linting their labels/criteria for masterability is noise. Material
                # support still runs on them (that check does not skip here) because
                # indexed material support is the reason they are kept.
                if getattr(obj, "practice_excluded", False):
                    continue
                obj_ref = _objective_ref(obj)
                for warning in lint_objective(obj.label, criteria):
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="deterministic",
                        severity="low",
                        title=f"Objective lint: {warning['code']}",
                        explanation=warning["message"],
                        refs=[obj_ref],
                        salient=warning["code"],
                    )
                per_criterion = lint_criteria(criteria, obj.label)
                for crit, warnings in zip(criteria, per_criterion):
                    crit_ref = _criterion_ref(crit.criterion_uid, crit.label)
                    for warning in warnings:
                        fix_kind = None
                        fix_payload = None
                        # No distinct resolution by default — the lint message already
                        # states the remedy, so the equality guard in ``_emit`` drops it.
                        resolution: str | None = None
                        if warning["code"] in ("verb_label_mismatch", "verb_label_conflict"):
                            inferred = infer_verb(crit.label)
                            fix_kind = "set_criterion_verb"
                            fix_payload = {
                                "criterion_uid": crit.criterion_uid,
                                "verb": inferred,
                                "expected_verb": crit.verb,
                                "expected_label": crit.label,
                            }
                            resolution = (
                                f"Set the criterion's verb to `{inferred}` so the right "
                                "evidence standard applies."
                            )
                        await self._emit(
                            review_id,
                            suppressions,
                            check_code=code,
                            source="deterministic",
                            severity="low",
                            title=f"Criterion lint: {warning['code']}",
                            explanation=warning["message"],
                            refs=[obj_ref, crit_ref],
                            salient=warning["code"],
                            proposed_resolution=resolution,
                            fix_kind=fix_kind,
                            fix_payload=fix_payload,
                        )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001 - isolate per-check failure
            logger.exception("criterion_lint check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _check_orphan_criterion(
        self, review_id: int, module_id: int, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        code = CHECK_ORPHAN_CRITERION
        if not ctx.module_objectives or not ctx.exercises:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            for obj, criteria in ctx.module_objectives:
                targeting = [
                    ex
                    for ex in ctx.exercises
                    if obj.slug in _decode_list(ex.objective_ids_json)
                ]
                for orphan in untargeted_criteria(obj.slug, criteria, targeting):
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="deterministic",
                        severity="high",
                        title=f"Orphan criterion in “{obj.label}”",
                        explanation=(
                            f"No active exercise targets the criterion “{orphan['label']}”, "
                            "so students can never be observed mastering it — a permanent "
                            "mastery blocker even though the objective is otherwise covered."
                        ),
                        refs=[
                            _objective_ref(obj),
                            _criterion_ref(orphan["criterion_uid"], orphan["label"]),
                        ],
                        proposed_resolution=(
                            "Add or edit an exercise so it targets this criterion, or remove "
                            "the criterion if it is not required for mastery."
                        ),
                    )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("orphan_criterion check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _check_dangling_references(
        self, review_id: int, module_id: int, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        """Flag exercises whose targeting/completion JSON references entities that no longer
        exist, or whose completion set names a criterion the exercise does not target.

        Dangling references are otherwise invisible: every consumer silently filters
        unknown slugs/uids, so a criterion that was regenerated (new uid) or an objective
        that was deleted leaves the exercise quietly mis-wired — a criterion may go
        unscored or an exercise may never mark complete. No one-click fix: stripping a
        stale uid from a per-objective subset can flip it to the empty-means-all sentinel
        and silently widen scope, so the remedy is left to the manager.
        """
        code = CHECK_DANGLING_REFERENCE
        if not ctx.exercises:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            valid_slugs = set(ctx.objectives_by_slug)
            valid_uids = set(ctx.criterion_label_by_uid())
            for ex in ctx.exercises:
                obj_slugs = _decode_list(ex.objective_ids_json)
                subset_map = _decode_dict(ex.objective_criteria_uids_json)
                completion = _decode_list(ex.completion_criterion_uids_json)

                unknown_slugs = sorted(
                    {s for s in obj_slugs if s not in valid_slugs}
                    | {s for s in subset_map if s not in valid_slugs}
                )
                subset_uids = {u for uids in subset_map.values() for u in uids}
                unknown_uids = sorted(
                    {u for u in subset_uids if u not in valid_uids}
                    | {u for u in completion if u not in valid_uids}
                )

                if unknown_slugs or unknown_uids:
                    bits = []
                    if unknown_slugs:
                        bits.append(
                            "objective"
                            + ("s" if len(unknown_slugs) > 1 else "")
                            + " "
                            + ", ".join(f"“{s}”" for s in unknown_slugs)
                        )
                    if unknown_uids:
                        bits.append(
                            f"{len(unknown_uids)} mastery criterion"
                            + ("s" if len(unknown_uids) > 1 else "")
                        )
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="deterministic",
                        severity="high",
                        title=f"Exercise “{ex.title}” references entities that no longer exist",
                        explanation=(
                            f"Its targeting or completion wiring points at {' and '.join(bits)} "
                            "that no longer exist (deleted, or a criterion regenerated under a "
                            "new id). Every consumer silently drops these, so the exercise is "
                            "quietly mis-wired: a criterion may go unscored, or the exercise may "
                            "never be marked complete."
                        ),
                        refs=[_exercise_ref(ex)],
                        salient="stale",
                        proposed_resolution=(
                            "Re-open the exercise's objective/criterion targeting and re-select "
                            "the intended criteria; stale references cannot be resolved "
                            "automatically because the original targets are gone."
                        ),
                    )

                # Completion references a criterion that still exists but the exercise does
                # not target: the completion override can never see evidence for it, so the
                # exercise may never auto-complete via that path.
                targeted_uids = {
                    crit["criterion_uid"]
                    for obj in ctx.targeted_objectives(ex)
                    for crit in obj["criteria"]
                }
                untargeted_completion = sorted(
                    u for u in completion if u in valid_uids and u not in targeted_uids
                )
                if untargeted_completion:
                    label_by_uid = ctx.criterion_label_by_uid()
                    names = ", ".join(
                        f"“{label_by_uid[u]}”" for u in untargeted_completion
                    )
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="deterministic",
                        severity="medium",
                        title=(
                            f"Exercise “{ex.title}” completion names a criterion it does not target"
                        ),
                        explanation=(
                            f"Its completion definition requires {names}, but the exercise does "
                            "not target that criterion, so no evidence is ever gathered for it. "
                            "Completion may therefore never trigger."
                        ),
                        refs=[_exercise_ref(ex)],
                        salient="completion_untargeted",
                        proposed_resolution=(
                            "Either target this criterion in the exercise, or remove it from the "
                            "completion definition."
                        ),
                    )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("dangling_reference check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _check_untargeted_exercises(
        self, review_id: int, run: Any, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        """Name each exercise that targets no objective.

        Low severity by design: targeting nothing is a legitimate choice for an
        exercise no single criterion describes. But it is also exactly what lost
        targeting looks like, and every other check here — orphan criteria, verb
        fit, the AI evidence check — reasons from targets, so without this an
        untargeted exercise passes the whole review in silence.
        """
        code = CHECK_UNTARGETED_EXERCISE
        if not ctx.exercises:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            for ex in ctx.exercises:
                if any(str(s).strip() for s in _decode_list(ex.objective_ids_json)):
                    continue
                observed = await describe_observed_scope(
                    self._course_repo,
                    course_run_id=ex.course_run_id,
                    module_id=ex.module_id,
                    evidence_scope_json=ex.evidence_scope_json,
                )
                await self._emit(
                    review_id,
                    suppressions,
                    check_code=code,
                    source="deterministic",
                    severity="low",
                    title=f"Exercise “{ex.title}” targets no objectives",
                    explanation=(
                        "Its sessions are scored only on what they actually show, against "
                        f"{observed}. No objective is scored in every session, and the "
                        "verb-fit and evidence checks have no target to judge it by. That is "
                        "right for an exercise no single criterion describes; if it was meant "
                        "to target something, its targeting has been lost."
                    ),
                    refs=[_exercise_ref(ex)],
                    salient="untargeted",
                    proposed_resolution=(
                        "Nothing, if untargeted is intended — suppress this finding. Otherwise "
                        "re-open the exercise and pick the objectives it targets."
                    ),
                )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("untargeted_exercise check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _sandbox_snapshot(self, exercise: Any) -> _SandboxSnapshot:
        """Prepare the exercise's sandbox and list the tree the student would start from.

        Runs the exercise's before-script with its data files mounted (reusing the exact
        runner path a live session uses), then lists ``/sandbox/data``. Distinguishes a
        failed setup script (author's problem → a finding) from an infrastructure failure
        (logged, not blamed). ``ran=False`` when there is nothing to prepare.
        """
        from ..exercise.file_service import build_run_kwargs
        from ..execution.types import is_setup_failure, strip_setup_marker

        if self._runner is None:
            return _SandboxSnapshot(ran=False)
        run_kwargs = await build_run_kwargs(exercise, self._file_store, self._image_repo)
        before = run_kwargs.get("before_script")
        data_files = run_kwargs.get("data_files") or []
        if not before and not data_files:
            # Nothing seeds the sandbox: no snapshot adds information.
            return _SandboxSnapshot(ran=False)
        filenames = sorted(arcname for arcname, _host in data_files)
        try:
            result = await self._runner.run(
                _SNAPSHOT_FIND_SCRIPT, "bash", "", **run_kwargs
            )
        except Exception as exc:  # noqa: BLE001 - infra failure, not the author's fault
            logger.exception("sandbox snapshot run failed for %s", exercise.exercise_uid)
            return _SandboxSnapshot(ran=True, error=str(exc), data_filenames=filenames)
        if is_setup_failure(result):
            return _SandboxSnapshot(
                ran=True,
                setup_failed=True,
                setup_error=strip_setup_marker(result.stderr).strip(),
                data_filenames=filenames,
            )
        paths = [p for p in result.stdout.splitlines() if p.strip()]
        return _SandboxSnapshot(
            ran=True,
            tree=paths[:_SNAPSHOT_MAX_PATHS],
            truncated=len(paths) > _SNAPSHOT_MAX_PATHS,
            data_filenames=filenames,
        )

    async def _check_sandbox_setup(
        self, review_id: int, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        """Run each exercise's sandbox once, caching the snapshot for the AI check, and flag
        exercises whose setup script fails — students would open them in a broken sandbox.

        Skipped when no runner is wired or no exercise seeds its sandbox. An infrastructure
        failure is logged (not a finding) so a flaky container doesn't blame the author.
        """
        code = CHECK_SANDBOX_SETUP
        if self._runner is None or not ctx.exercises:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            any_ran = False
            for ex in ctx.exercises:
                snapshot = await self._sandbox_snapshot(ex)
                ctx.sandbox_snapshots[ex.exercise_uid] = snapshot
                if not snapshot.ran:
                    continue
                any_ran = True
                if snapshot.setup_failed:
                    detail = snapshot.setup_error or "(no error output captured)"
                    if len(detail) > 500:
                        detail = detail[:500] + " …"
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="deterministic",
                        severity="high",
                        title=f"Exercise “{ex.title}” setup script fails",
                        explanation=(
                            "Its before-script exited nonzero when run in a fresh sandbox, so "
                            "every student would start this exercise in a broken environment "
                            "(missing data files, unset variables). The setup output was:\n\n"
                            f"```\n{detail}\n```"
                        ),
                        refs=[_exercise_ref(ex)],
                        salient="setup_failed",
                        proposed_resolution=(
                            "Fix the exercise's setup (before-script) so it runs cleanly, then "
                            "re-run the review."
                        ),
                    )
            await self._review_repo.record_check(
                review_id, code, "succeeded" if any_ran else "skipped"
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("sandbox_setup check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _check_verb_kind_fit(
        self, review_id: int, module_id: int, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        code = CHECK_VERB_KIND_FIT
        if not ctx.exercises:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            for ex in ctx.exercises:
                verbs = ctx.exercise_verbs(ex)
                for issue in evaluate_verb_kind_fit(ex.kind, ex.mode, verbs):
                    severity = "high" if issue.severity == "blocking" else "medium"
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="deterministic",
                        severity=severity,
                        title=f"Verb/kind mismatch in “{ex.title}”",
                        explanation=_cap(issue.message),
                        refs=[_exercise_ref(ex)],
                    )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("verb_kind_fit check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _check_date_window(
        self,
        review_id: int,
        module_id: int,
        run: "CourseRun",
        module: "CourseModule",
        ctx: "_ReviewContext",
        suppressions: set[str],
    ) -> None:
        code = CHECK_DATE_WINDOW
        has_module_window = bool(module.starts_at or module.ends_at)
        if not ctx.materials and not ctx.exercises and not has_module_window:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            await self._date_module_vs_run(review_id, run, module, suppressions)
            for material in ctx.materials:
                await self._date_entity(
                    review_id, module, suppressions, material, _material_ref(material), "material"
                )
            for ex in ctx.exercises:
                await self._date_entity(
                    review_id, module, suppressions, ex, _exercise_ref(ex), "exercise"
                )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("date_window check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _date_module_vs_run(
        self,
        review_id: int,
        run: "CourseRun",
        module: "CourseModule",
        suppressions: set[str],
    ) -> None:
        run_start, run_end = _parse_dt(run.starts_at), _parse_dt(run.ends_at)
        mod_start, mod_end = _parse_dt(module.starts_at), _parse_dt(module.ends_at)
        outside = (run_start and mod_start and mod_start < run_start) or (
            run_end and mod_end and mod_end > run_end
        )
        if not outside:
            return
        await self._emit(
            review_id,
            suppressions,
            check_code=CHECK_DATE_WINDOW,
            source="deterministic",
            severity="medium",
            title="Module window falls outside the course run window",
            explanation=(
                f"The module “{module.title}” is scheduled ({module.starts_at} → "
                f"{module.ends_at}) partly outside its course run window "
                f"({run.starts_at} → {run.ends_at}), so some of its content would never be "
                "visible during the run."
            ),
            refs=[_module_ref(module)],
            proposed_resolution=(
                "Adjust the module or run dates so the module window sits inside the run."
            ),
        )

    async def _date_entity(
        self,
        review_id: int,
        module: "CourseModule",
        suppressions: set[str],
        entity: Any,
        ref: dict,
        kind_label: str,
    ) -> None:
        frm, until = entity.available_from, entity.available_until
        parsed_from, parsed_until = _parse_dt(frm), _parse_dt(until)

        if parsed_from and parsed_until and parsed_until < parsed_from:
            await self._emit(
                review_id,
                suppressions,
                check_code=CHECK_DATE_WINDOW,
                source="deterministic",
                severity="medium",
                title=f"{_cap(kind_label)} “{ref['label']}” closes before it opens",
                explanation=(
                    f"Its availability ends ({until}) before it begins ({frm}), so it is "
                    "never visible to students."
                ),
                refs=[ref],
                proposed_resolution="Fix the availability window so it opens before it closes.",
            )

        if getattr(entity, "status", None) == "scheduled" and not frm:
            await self._emit(
                review_id,
                suppressions,
                check_code=CHECK_DATE_WINDOW,
                source="deterministic",
                severity="medium",
                title=f"Scheduled {kind_label} “{ref['label']}” has no start date",
                explanation=(
                    "It is marked scheduled but has no available_from date, so the gating is "
                    "ambiguous and it may appear immediately or never."
                ),
                refs=[ref],
                proposed_resolution="Set an available_from date or change the status.",
            )

        new_from, new_until = self._clamp_to_module(frm, until, module)
        if (new_from, new_until) != (frm, until):
            await self._emit(
                review_id,
                suppressions,
                check_code=CHECK_DATE_WINDOW,
                source="deterministic",
                severity="medium",
                title=f"{_cap(kind_label)} “{ref['label']}” window falls outside the module window",
                explanation=(
                    f"Its availability ({frm} → {until}) extends outside the module window "
                    f"({module.starts_at} → {module.ends_at}); clamp it to the module."
                ),
                refs=[ref],
                fix_kind="set_entity_window",
                fix_payload={
                    "entity_type": kind_label,
                    "entity_uid": ref["uid"],
                    "expected_available_from": frm,
                    "expected_available_until": until,
                    "proposed_available_from": new_from,
                    "proposed_available_until": new_until,
                },
                proposed_resolution=(
                    f"Clamp the availability window to the module window "
                    f"({module.starts_at} → {module.ends_at})."
                ),
            )

    @staticmethod
    def _clamp_to_module(
        frm: str | None, until: str | None, module: "CourseModule"
    ) -> tuple[str | None, str | None]:
        mod_start, mod_end = _parse_dt(module.starts_at), _parse_dt(module.ends_at)
        new_from, new_until = frm, until
        parsed_from = _parse_dt(frm)
        if mod_start and parsed_from and parsed_from < mod_start:
            new_from = module.starts_at
        parsed_until = _parse_dt(until)
        if mod_end and parsed_until and parsed_until > mod_end:
            new_until = module.ends_at
        return new_from, new_until

    # -- Aggregated checks -------------------------------------------------

    async def _check_material_support(
        self, review_id: int, module_id: int, ctx: "_ReviewContext", suppressions: set[str]
    ) -> None:
        code = CHECK_MATERIAL_SUPPORT
        if not ctx.module_objectives:
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            any_summary = False
            groups: list[tuple[Any, Any, list]] = []
            for obj, criteria in ctx.module_objectives:
                summaries = await self._course_repo.list_summaries_for_objective(obj.id)
                if summaries:
                    any_summary = True
                crit_by_id = {c.id: c for c in criteria}
                by_criterion: dict[int | None, list] = defaultdict(list)
                for summary in summaries:
                    by_criterion[summary.criterion_id].append(summary)
                for criterion_id, group in by_criterion.items():
                    crit = crit_by_id.get(criterion_id) if criterion_id is not None else None
                    groups.append((obj, crit, group))

            if not any_summary:
                # Indexing has never produced a summary for this module — nothing to
                # aggregate. pipeline_freshness explains the gap; this check is skipped.
                await self._review_repo.record_check(review_id, code, "skipped")
                return

            for obj, crit, group in groups:
                refs = [_objective_ref(obj)]
                target = f"objective “{obj.label}”"
                if crit is not None:
                    refs.append(_criterion_ref(crit.criterion_uid, crit.label))
                    target = f"criterion “{crit.label}”"
                latest_date = max(summary.created_at for summary in group)[:10]
                note = f" (generated by indexing on {latest_date})"
                supports = {summary.support_status for summary in group}

                if "supported" not in supports:
                    if "weak" in supports:
                        await self._emit(
                            review_id,
                            suppressions,
                            check_code=code,
                            source="aggregated",
                            severity="medium",
                            title=f"Materials weakly support {target}",
                            explanation=(
                                f"Indexing found only weak material support for {target}"
                                f"{note}, so a student working only from the materials may "
                                "not reach the mastery bar."
                            ),
                            refs=refs,
                            proposed_resolution=(
                                "Add or extend material that teaches this, revise the "
                                "objective/criterion, or mark it practice_excluded."
                            ),
                        )
                    else:
                        await self._emit(
                            review_id,
                            suppressions,
                            check_code=code,
                            source="aggregated",
                            severity="high",
                            title=f"Materials do not support {target}",
                            explanation=(
                                f"Indexing found the materials do not teach {target}"
                                f"{note}, so students cannot learn it from this module."
                            ),
                            refs=refs,
                            proposed_resolution=(
                                "Add or extend material that teaches this, revise the "
                                "objective/criterion, or mark it practice_excluded."
                            ),
                        )

                if any(summary.status == "flagged" for summary in group):
                    await self._emit(
                        review_id,
                        suppressions,
                        check_code=code,
                        source="aggregated",
                        severity="medium",
                        title=f"Indexing summary flagged for {target}",
                        explanation=(
                            f"A material summary for {target} was flagged during indexing"
                            f"{note} and needs manager review."
                        ),
                        refs=refs,
                        proposed_resolution=(
                            "Review the flagged summary on the indexing surface and resolve it."
                        ),
                    )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("material_support check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _check_pipeline_freshness(
        self,
        review_id: int,
        module_id: int,
        run: "CourseRun",
        module: "CourseModule",
        ctx: "_ReviewContext",
        suppressions: set[str],
    ) -> None:
        code = CHECK_PIPELINE_FRESHNESS
        if not ctx.materials:
            # No materials ⇒ nothing to index/extract, so no staleness to report.
            await self._review_repo.record_check(review_id, code, "skipped")
            return
        try:
            # Latest indexing timestamp across the module's objectives (None ⇒ never run).
            latest_index: str | None = None
            for obj, _criteria in ctx.module_objectives:
                for summary in await self._course_repo.list_summaries_for_objective(obj.id):
                    if latest_index is None or summary.created_at > latest_index:
                        latest_index = summary.created_at

            if ctx.module_objectives and latest_index is None:
                await self._emit(
                    review_id,
                    suppressions,
                    check_code=code,
                    source="aggregated",
                    severity="low",
                    title="Indexing has never run for this module",
                    explanation=(
                        "This module has materials but no indexing summaries, so material "
                        "support cannot be validated (the material_support check is skipped)."
                    ),
                    refs=[_module_ref(module)],
                    salient="indexing",
                    proposed_resolution=(
                        "Run material indexing from the module's Materials surface."
                    ),
                )

            if not await self._extraction_ran(run, module):
                await self._emit(
                    review_id,
                    suppressions,
                    check_code=code,
                    source="aggregated",
                    severity="low",
                    title="Objective extraction has never run for this module",
                    explanation=(
                        "This module has materials but objective extraction has not been run, "
                        "so extracted objective candidates and reconciliation findings are "
                        "unavailable."
                    ),
                    refs=[_module_ref(module)],
                    salient="extraction",
                    proposed_resolution=(
                        "Run objective extraction from the module's Objectives surface."
                    ),
                )

            if latest_index is not None:
                parsed_index = _parse_dt(latest_index)
                for material in ctx.materials:
                    parsed_updated = _parse_dt(material.updated_at)
                    if parsed_index and parsed_updated and parsed_updated > parsed_index:
                        await self._emit(
                            review_id,
                            suppressions,
                            check_code=code,
                            source="aggregated",
                            severity="low",
                            title=f"Material “{material.title}” changed after the last indexing run",
                            explanation=(
                                f"“{material.title}” was modified ({material.updated_at}) after "
                                f"the last indexing run ({latest_index}), so its support signals "
                                "may be stale."
                            ),
                            refs=[_material_ref(material)],
                            salient="indexing",
                            proposed_resolution=(
                                "Re-run material indexing to refresh the support signals."
                            ),
                        )
            await self._review_repo.record_check(review_id, code, "succeeded")
        except Exception as exc:  # noqa: BLE001
            logger.exception("pipeline_freshness check failed for review %s", review_id)
            await self._review_repo.record_check(review_id, code, "failed", error=str(exc))

    async def _extraction_ran(self, run: "CourseRun", module: "CourseModule") -> bool:
        candidates = await self._course_repo.list_objective_candidates(
            course_run_id=run.id, module_id=module.id
        )
        if candidates:
            return True
        entity_id = f"{run.slug}/{module.slug}"
        for log in await self._audit_repo.list_logs(pipeline_name=_EXTRACTION_PIPELINE):
            if log.entity_id == entity_id:
                return True
        return False


class _ReviewContext:
    """Everything the checks read, loaded once per run."""

    def __init__(
        self,
        *,
        module_objectives: list[tuple["CourseObjective", list["MasteryCriterion"]]],
        criteria_by_slug: dict[str, list["MasteryCriterion"]],
        objectives_by_slug: dict[str, "CourseObjective"],
        materials: list[Any],
        exercises: list[Any],
    ) -> None:
        self.module_objectives = module_objectives
        self.criteria_by_slug = criteria_by_slug
        self.objectives_by_slug = objectives_by_slug
        self.materials = materials
        self.exercises = exercises
        # Populated by the sandbox_setup check (exercise_uid -> snapshot) and reused by
        # the AI check so each exercise's sandbox is prepared at most once per review.
        self.sandbox_snapshots: dict[str, _SandboxSnapshot] = {}

    def targeted_objectives(self, exercise: Any) -> list[dict]:
        """Resolve an exercise's targeted objectives/criteria to dicts for the AI prompt.

        ``objective_ids_json`` holds objective **slugs**; ``objective_criteria_uids_json`` is
        ``{slug: [criterion_uid]}`` where an empty/absent subset means *all* criteria of that
        targeted objective. Objectives the exercise targets that no longer exist are skipped.
        """
        subset_map = _decode_dict(exercise.objective_criteria_uids_json)
        result: list[dict] = []
        for slug in _decode_list(exercise.objective_ids_json):
            obj = self.objectives_by_slug.get(slug)
            if obj is None:
                continue
            selected = set(subset_map.get(slug) or [])
            criteria = [
                {"criterion_uid": crit.criterion_uid, "label": crit.label, "verb": crit.verb}
                for crit in self.criteria_by_slug.get(slug, [])
                if not selected or crit.criterion_uid in selected
            ]
            result.append(
                {
                    "slug": obj.slug,
                    "label": obj.label,
                    "description": obj.description,
                    "criteria": criteria,
                }
            )
        return result

    def criterion_label_by_uid(self) -> dict[str, str]:
        """Run-wide ``criterion_uid -> label`` map (every criterion loaded this run).

        Used to rewrite any raw uid the AI reviewer leaks into prose back to its label,
        and to resolve display labels for flagged criteria.
        """
        return {
            crit.criterion_uid: crit.label
            for crits in self.criteria_by_slug.values()
            for crit in crits
        }

    def exercise_verbs(self, exercise: Any) -> set[str]:
        """Distinct criterion verb classes an exercise targets.

        Respects the per-objective criteria subset in ``objective_criteria_uids_json`` (an
        empty/absent subset for a targeted objective means all of its criteria).
        """
        subset_map = _decode_dict(exercise.objective_criteria_uids_json)
        verbs: set[str] = set()
        for slug in _decode_list(exercise.objective_ids_json):
            selected = set(subset_map.get(slug) or [])
            for crit in self.criteria_by_slug.get(slug, []):
                if selected and crit.criterion_uid not in selected:
                    continue
                verbs.add(crit.verb)
        return verbs
