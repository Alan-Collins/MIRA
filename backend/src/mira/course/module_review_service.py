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
from datetime import datetime, timezone
import json
import logging
from typing import TYPE_CHECKING, Any

from .coverage import untargeted_criteria
from .criterion_lint import lint_criteria, lint_objective
from .module_review_fingerprint import compute_fingerprint
from .verb_kind_fit import evaluate_verb_kind_fit
from .verbs import infer_verb

if TYPE_CHECKING:
    from ..llm.anthropic_client import AnthropicClient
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
_MODEL_CONFIG_KEY = "module_review_model"
_EXTRACTION_PIPELINE = "course_objective_extraction"

# The deterministic + aggregated check codes owned by this session (the AI check
# ``exercise_evidence`` is added in session 03).
CHECK_CRITERION_LINT = "criterion_lint"
CHECK_ORPHAN_CRITERION = "orphan_criterion"
CHECK_VERB_KIND_FIT = "verb_kind_fit"
CHECK_DATE_WINDOW = "date_window"
CHECK_MATERIAL_SUPPORT = "material_support"
CHECK_PIPELINE_FRESHNESS = "pipeline_freshness"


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


class ModuleReviewService:
    def __init__(
        self,
        *,
        review_repo: "ModuleReviewRepository",
        course_repo: "CourseRepository",
        exercise_repo: "ExerciseRepository",
        audit_repo: "PipelineAuditRepository",
        llm: "AnthropicClient | None" = None,
        prompt_loader: "PromptLoader | None" = None,
        model: str | None = None,
        config_repo: "ConfigRepository | None" = None,
    ) -> None:
        self._review_repo = review_repo
        self._course_repo = course_repo
        self._exercise_repo = exercise_repo
        self._audit_repo = audit_repo
        self._llm = llm
        self._prompts = prompt_loader
        self._model = model
        self._config_repo = config_repo
        self._running_modules: set[tuple[str, str]] = set()
        self._running_guard = asyncio.Lock()

    async def _resolve_model(self) -> str | None:
        if self._config_repo is not None:
            value = await self._config_repo.get(_MODEL_CONFIG_KEY)
            if value:
                return value
        return self._model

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
            await self._check_verb_kind_fit(review_id, module.id, ctx, suppressions)
            await self._check_date_window(review_id, module.id, run, module, ctx, suppressions)
            await self._check_material_support(review_id, module.id, ctx, suppressions)
            await self._check_pipeline_freshness(
                review_id, module.id, run, module, ctx, suppressions
            )
            await self._run_ai_checks(review_id, ctx)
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

    async def _run_ai_checks(self, review_id: int, ctx: "_ReviewContext") -> None:
        """Hook point for the ``exercise_evidence`` AI check (session 03). No-op here."""
        return None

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
        for obj in objectives:
            crits = await self._course_repo.list_criteria_for_objective(obj.id)
            criteria_by_obj_id[obj.id] = crits
            criteria_by_slug[obj.slug] = crits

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
        exercises = [
            ex
            for ex in await self._exercise_repo.list_by_course_run(run.id)
            if ex.module_id == module.id
            and ex.status != "archived"
            and ex.archived_at is None
        ]
        return _ReviewContext(
            module_objectives=module_objectives,
            criteria_by_slug=criteria_by_slug,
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
        proposed_resolution: str | None = None,
        fix_kind: str | None = None,
        fix_payload: dict | None = None,
    ) -> None:
        fingerprint = compute_fingerprint(
            check_code, [ref["uid"] for ref in refs], salient
        )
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
                        proposed_resolution=warning["message"],
                    )
                per_criterion = lint_criteria(criteria, obj.label)
                for crit, warnings in zip(criteria, per_criterion):
                    crit_ref = _criterion_ref(crit.criterion_uid, crit.label)
                    for warning in warnings:
                        fix_kind = None
                        fix_payload = None
                        resolution = warning["message"]
                        if warning["code"] == "verb_label_mismatch":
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
                        proposed_resolution=_cap(issue.message),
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
        materials: list[Any],
        exercises: list[Any],
    ) -> None:
        self.module_objectives = module_objectives
        self.criteria_by_slug = criteria_by_slug
        self.materials = materials
        self.exercises = exercises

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
