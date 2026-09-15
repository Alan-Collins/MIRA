"""Derive current objective state from immutable learning evidence events."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from typing import Any

from ..storage.course_repository import CourseObjective, CourseRepository
from ..storage.evidence_repository import (
    EvidenceRepository,
    LearningEvidenceEvent,
    StudentObjectiveState,
)

MEANINGFUL_STATUSES = {"mastered", "partial", "misconception", "struggling"}
# `insufficient_evidence` is retired from the *writer* (see
# `summarizer._OBJECTIVE_STATUS_ENUM`) and retained here on purpose: the events
# table has no CHECK constraint, so rows written before the retirement are still
# read by this service. Dropping it from these two would silently start
# downgrading derived state built from those rows. Do not remove it without a
# data migration.
NON_DOWNGRADING_STATUSES = {"not_observed", "insufficient_evidence"}
REGRESSION_STATUSES = {"misconception", "struggling"}


@dataclass(frozen=True)
class StateTransition:
    event_id: int
    objective_id: int
    from_status: str
    to_status: str
    trend: str
    rationale: str


@dataclass(frozen=True)
class DerivedObjectiveState:
    user_id: str
    course_run_id: int
    objective_id: int
    current_status: str
    trend: str
    latest_evidence_event_id: int | None
    mastered_at: str | None
    regressed_at: str | None
    transitions: list[StateTransition]
    # True when the current `partial` state rests on a mentor-assisted mastery
    # demonstration that was capped pending an unassisted re-demonstration. Only
    # meaningful while `current_status == "partial"`. See `derive_objective`.
    pending_unassisted: bool = False


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _status_rank(status: str) -> int:
    return {
        "not_observed": 0,
        # Legacy only — see NON_DOWNGRADING_STATUSES above.
        "insufficient_evidence": 0,
        "struggling": 1,
        "misconception": 1,
        "partial": 2,
        "mastered": 3,
    }.get(status, 0)


def _progress_trend(previous: str, current: str) -> str:
    """The direction of the most recent change in derived status.

    A single, uniform rule used for both per-criterion/holistic streams and the
    objective roll-up, so the same status transition always yields the same trend.
    ``previous`` is the derived status *before* the latest meaningful event (or the
    rolled-up status excluding it); ``current`` is the status now. Ranks come from
    ``_status_rank`` (not_observed/insufficient 0, struggling/misconception 1,
    partial 2, mastered 3). Vocabulary:

    - ``unknown``    — no meaningful signal yet (``current`` is ``not_observed``).
    - ``new``        — the first meaningful observation (no prior state to compare).
    - ``improving``  — ``current`` rank above ``previous``.
    - ``declining``  — ``current`` rank below ``previous``, without prior mastery.
    - ``regression`` — ``current`` rank below ``previous`` and ``previous`` was
                       ``mastered`` (the contradictory-after-mastery case).
    - ``stable``     — unchanged rank (including re-confirmed mastery).
    """
    current_rank = _status_rank(current)
    if current_rank == 0:
        return "unknown"
    previous_rank = _status_rank(previous)
    if previous_rank == 0:
        return "new"
    if current_rank > previous_rank:
        return "improving"
    if current_rank < previous_rank:
        return "regression" if previous == "mastered" else "declining"
    return "stable"


# Brief/analytics surfacing order: most actionable first.
TREND_PRIORITY = {
    "regression": 0,
    "declining": 1,
    "stable": 2,
    "improving": 3,
    "new": 4,
    "unknown": 5,
}


# The assistance tags that cap mastery. Public because the manager analytics
# report on capped mastery has to agree with the rule that produced it, and a
# second copy of this set is exactly how the two would drift.
ASSISTED_CONTEXTS = {"mentor_popup", "mentor_standalone"}


def _is_popup_assisted(event: LearningEvidenceEvent) -> bool:
    """True iff this event reflects mentor-assisted (scaffolded) demonstration.

    Assisted mastery cannot drive `current_status` to `mastered` on its own — the
    student demonstrated the concept with help (a popup mentor mid-session, or a
    guided exchange in a standalone mentor chat), so we keep them at `partial` until
    an unassisted mastery event reinforces it. See
    `.scratch/in_progress/pedagogical_model.md`.
    """
    source = event.source_json or {}
    if not isinstance(source, dict):
        return False
    return source.get("assistance_context") in ASSISTED_CONTEXTS


class LearningStateService:
    def __init__(
        self,
        *,
        evidence_repo: EvidenceRepository,
        course_repo: CourseRepository,
    ) -> None:
        self._evidence_repo = evidence_repo
        self._course_repo = course_repo

    async def student_course_run_slugs(self, *, user_id: str) -> list[str]:
        """Distinct course-run slugs the student has learning evidence in.

        Derived from the student's evidence events (the same source the learning
        brief uses), deduplicated in first-seen order. The standalone mentor uses
        this to fill the ``course_run_slug`` its course tools require, instead of
        guessing — see ``MentorStandaloneToolExecutor``.
        """
        events = await self._evidence_repo.list_events(user_id=user_id)
        run_ids: list[int] = []
        seen: set[int] = set()
        for event in events:
            if event.course_run_id is not None and event.course_run_id not in seen:
                seen.add(event.course_run_id)
                run_ids.append(event.course_run_id)
        slugs: list[str] = []
        for run_id in run_ids:
            run = await self._course_repo.get_run(run_id)
            if run is not None:
                slugs.append(run.slug)
        return slugs

    async def resolve_course_run_slugs(self, *, user_id: str) -> list[str]:
        """The course-run slug(s) to address this student by: evidence, else the
        deployment's own run.

        ``student_course_run_slugs`` answers "where has this student been scored",
        which is empty for anyone who has not been summarized yet — every new
        student. Callers that need a slug to *work with* want this instead: the
        student's evidence runs, else every published run, else the sole run if
        there is exactly one. Several unpublished runs has no right answer, so it
        returns nothing rather than picking.

        The fallback matters because the standalone mentor's course tools require
        a ``course_run_slug``. With no block naming one it guesses, which in the
        live deployment produced ``get_objectives_overview(course_run_slug=
        "biol7200")`` against a run actually slugged ``biol7200-2026-imported``.
        Publish state is not enough on its own there: that run is unpublished and
        is the only one.
        """
        evidence = await self.student_course_run_slugs(user_id=user_id)
        if evidence:
            return evidence
        runs = await self._course_repo.list_runs()
        published = [r for r in runs if getattr(r, "published", False)]
        if published:
            return [r.slug for r in published]
        return [runs[0].slug] if len(runs) == 1 else []

    async def derive_for_student(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
    ) -> list[StudentObjectiveState]:
        events = await self._evidence_repo.list_events(
            user_id=user_id,
            course_run_id=course_run_id,
        )
        grouped: dict[tuple[int, int], list[LearningEvidenceEvent]] = {}
        for event in events:
            if event.course_run_id is None or event.objective_id is None:
                continue
            grouped.setdefault((event.course_run_id, event.objective_id), []).append(event)

        states: list[StudentObjectiveState] = []
        for (run_id, objective_id), objective_events in grouped.items():
            derived = await self._derive_objective_with_criteria(
                user_id=user_id,
                course_run_id=run_id,
                objective_id=objective_id,
                events=objective_events,
            )
            if derived.latest_evidence_event_id is None:
                continue
            state = await self._evidence_repo.upsert_objective_state(
                user_id=derived.user_id,
                course_run_id=derived.course_run_id,
                objective_id=derived.objective_id,
                current_status=derived.current_status,
                trend=derived.trend,
                latest_evidence_event_id=derived.latest_evidence_event_id,
                mastered_at=derived.mastered_at,
                regressed_at=derived.regressed_at,
                pending_unassisted=derived.pending_unassisted,
            )
            states.append(state)
        return states

    async def resettle_objective(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
    ) -> StudentObjectiveState | None:
        """Recompute one objective's cached roll-up after its rubric itself changed.

        ``derive_for_student`` runs when new evidence arrives and can only ever add to
        what is known, so it upserts. Deleting a criterion moves the other way: the
        roll-up is computed over the objective's *current* criteria, so removing one
        can promote a student (the criterion that held them at ``partial`` is gone) or
        remove the last signal entirely. The second case has to delete the row —
        leaving it would report a status derived from a criterion that no longer
        exists, and nothing would ever recompute it, since no future session produces
        evidence for a deleted criterion.
        """
        events = [
            event
            for event in await self._evidence_repo.list_events(
                user_id=user_id, course_run_id=course_run_id, objective_id=objective_id
            )
        ]
        derived = await self._derive_objective_with_criteria(
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
            events=events,
        )
        if derived.latest_evidence_event_id is None:
            await self._evidence_repo.delete_objective_state(
                user_id=user_id,
                course_run_id=course_run_id,
                objective_id=objective_id,
            )
            return None
        return await self._evidence_repo.upsert_objective_state(
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
            current_status=derived.current_status,
            trend=derived.trend,
            latest_evidence_event_id=derived.latest_evidence_event_id,
            mastered_at=derived.mastered_at,
            regressed_at=derived.regressed_at,
            pending_unassisted=derived.pending_unassisted,
        )

    async def _derive_objective_with_criteria(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
        events: list[LearningEvidenceEvent],
    ) -> DerivedObjectiveState:
        """Derive an objective's state, rolling up from per-criterion evidence.

        When the objective defines mastery criteria, evidence tagged with a
        ``criterion_id`` derives a per-criterion state (persisted to
        ``student_criterion_states``) and the objective verdict is a deterministic
        roll-up of those criteria. Criterion-less (off-rubric / legacy holistic)
        events form a virtual whole-objective signal that can stand in as a
        fallback, but cannot grant ``mastered`` on its own once a rubric exists.
        Objectives without criteria fall back to the holistic derivation (see
        ``derive_objective``).

        Misconceptions are a *separate* objective-level ledger, decoupled from
        criterion mastery: ``misconception`` and ``misconception_resolved`` events
        never feed the criterion/holistic state machine. A misconception is *open*
        until a later resolution event references its ``event_uid``; any open
        misconception forces the objective to ``misconception`` (it can never be
        ``mastered``). This means mastering a criterion a misconception happens to
        be tagged to does NOT clear it — only an explicit resolution does.
        """
        resolved_uids = {
            event.resolves_event_uid
            for event in events
            if event.status == "misconception_resolved" and event.resolves_event_uid
        }
        open_misconceptions = [
            event
            for event in events
            if event.status == "misconception" and event.event_uid not in resolved_uids
        ]
        base_events = [
            event
            for event in events
            if event.status not in ("misconception", "misconception_resolved")
        ]
        has_ledger_events = len(base_events) != len(events)
        # When the ledger is involved, the objective state must reference the most
        # recent event of any kind so a resolution (or fresh misconception)
        # re-derives and persists a row; otherwise keep the base's meaningful-only id.
        latest_event_id = max((event.id for event in events), default=None)

        base = await self._derive_base_state(
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
            base_events=base_events,
        )
        return self._apply_misconception_override(
            base=base,
            open_misconceptions=open_misconceptions,
            latest_event_id=latest_event_id,
            has_ledger_events=has_ledger_events,
        )

    def _apply_misconception_override(
        self,
        *,
        base: DerivedObjectiveState,
        open_misconceptions: list[LearningEvidenceEvent],
        latest_event_id: int | None,
        has_ledger_events: bool,
    ) -> DerivedObjectiveState:
        # Scope note: the regression veto and the `pending_unassisted` flag are
        # criterion-derivation concerns (see `derive_objective`). The
        # misconception-ledger overlay is a separate tracked workstream
        # (`.scratch/misconceptions_handling.md`) and is deliberately left
        # unchanged here — `replace` carries the base's derived fields through.
        if not open_misconceptions:
            if not has_ledger_events:
                return base
            return replace(
                base,
                latest_evidence_event_id=latest_event_id
                if latest_event_id is not None
                else base.latest_evidence_event_id,
            )
        # An open misconception after prior objective mastery is a regression.
        regressed = base.current_status == "mastered" or base.mastered_at is not None
        regressed_at = (
            max(event.created_at for event in open_misconceptions) if regressed else None
        )
        # Trend is the direction into `misconception`: from prior mastery that is a
        # `regression`; otherwise it is judged against the pre-misconception status.
        prev_status = "mastered" if regressed else base.current_status
        return replace(
            base,
            current_status="misconception",
            trend=_progress_trend(prev_status, "misconception"),
            latest_evidence_event_id=latest_event_id,
            regressed_at=regressed_at,
            transitions=[],
        )

    async def _derive_base_state(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
        base_events: list[LearningEvidenceEvent],
    ) -> DerivedObjectiveState:
        """Roll up the objective's per-criterion evidence, ignoring misconceptions.

        Every objective defines at least one mastery criterion (enforced at authoring
        time), so the objective is always scored from its criteria. Evidence not tagged
        to one of the objective's current criteria (a stale or criterion-less event) is
        ignored — MIRA never produces a holistic, rubric-less objective verdict.
        """
        criteria = await self._course_repo.list_criteria_for_objective(objective_id)
        criterion_ids = {c.id for c in criteria}
        by_criterion: dict[int, list[LearningEvidenceEvent]] = {}
        for event in base_events:
            if event.criterion_id in criterion_ids:
                by_criterion.setdefault(event.criterion_id, []).append(event)

        criterion_status_by_id: dict[int, str] = {}
        meaningful_event_ids: list[int] = []
        mastered_ats: list[str] = []
        regressed_ats: list[str] = []
        pending_unassisted_any = False
        for criterion_id, crit_events in by_criterion.items():
            derived = self.derive_objective(
                user_id=user_id,
                course_run_id=course_run_id,
                objective_id=objective_id,
                events=crit_events,
            )
            if derived.latest_evidence_event_id is None:
                continue
            criterion_status_by_id[criterion_id] = derived.current_status
            meaningful_event_ids.append(derived.latest_evidence_event_id)
            if derived.mastered_at is not None:
                mastered_ats.append(derived.mastered_at)
            if derived.regressed_at is not None:
                regressed_ats.append(derived.regressed_at)
            pending_unassisted_any = pending_unassisted_any or derived.pending_unassisted
            await self._evidence_repo.upsert_criterion_state(
                user_id=user_id,
                course_run_id=course_run_id,
                objective_id=objective_id,
                criterion_id=criterion_id,
                current_status=derived.current_status,
                trend=derived.trend,
                latest_evidence_event_id=derived.latest_evidence_event_id,
                mastered_at=derived.mastered_at,
                regressed_at=derived.regressed_at,
                pending_unassisted=derived.pending_unassisted,
            )

        # Statuses across the full rubric: untouched criteria count as not_observed.
        statuses = [
            criterion_status_by_id.get(c.id, "not_observed") for c in criteria
        ]

        status = self._rollup_status(statuses)
        # The objective's latest event is the most recent *meaningful* criterion event
        # (it set the current state). Failing that, fall back to the most recent
        # criterion-tagged event so an objective touched only by inconclusive signal
        # still gets a (not_observed) state row. Criterion-less events are ignored.
        latest_event_id = max(meaningful_event_ids, default=None)
        if latest_event_id is None:
            latest_event_id = max(
                (e.id for e in base_events if e.criterion_id in criterion_ids),
                default=None,
            )
        mastered_at = max(mastered_ats) if status == "mastered" and mastered_ats else None
        regressed_at = (
            max(regressed_ats)
            if status in REGRESSION_STATUSES and regressed_ats
            else None
        )
        # Trend = direction of the latest event's effect on the *objective* roll-up:
        # compare the roll-up now against the roll-up excluding the most recent event.
        prev_events = [e for e in base_events if e.id != latest_event_id]
        prev_status = self._rolled_status_from_events(
            criteria=criteria,
            base_events=prev_events,
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
        )
        trend = _progress_trend(prev_status, status)
        return DerivedObjectiveState(
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
            current_status=status,
            trend=trend,
            latest_evidence_event_id=latest_event_id,
            mastered_at=mastered_at,
            regressed_at=regressed_at,
            transitions=[],
            # The objective carries the flag when >=1 criterion does; a pending
            # criterion is `partial`, so the roll-up is `partial` too (guarded).
            pending_unassisted=pending_unassisted_any and status == "partial",
        )

    @staticmethod
    def _rollup_status(statuses: list[str]) -> str:
        """Deterministic objective status from its criterion statuses.

        ``statuses`` covers every rubric criterion (untouched → ``not_observed``)
        plus, when present, the holistic virtual-criterion status.
        """
        if any(s == "misconception" for s in statuses):
            return "misconception"
        observed = [s for s in statuses if s in MEANINGFUL_STATUSES]
        if observed and all(s == "mastered" for s in statuses):
            return "mastered"
        if any(s in {"mastered", "partial"} for s in statuses):
            return "partial"
        if any(s == "struggling" for s in statuses):
            return "struggling"
        return "not_observed"

    def _rolled_status_from_events(
        self,
        *,
        criteria: list,
        base_events: list[LearningEvidenceEvent],
        user_id: str,
        course_run_id: int,
        objective_id: int,
    ) -> str:
        """Objective roll-up status over an arbitrary event list, without persisting.

        Mirrors the per-criterion grouping in ``_derive_base_state`` but only returns
        the rolled-up status. Used to compute the *previous* roll-up (the events
        excluding the most recent one) so ``trend`` can be derived uniformly. Evidence
        not tagged to a current criterion is ignored, matching ``_derive_base_state``.
        """
        criterion_ids = {c.id for c in criteria}
        by_criterion: dict[int, list[LearningEvidenceEvent]] = {}
        for event in base_events:
            if event.criterion_id in criterion_ids:
                by_criterion.setdefault(event.criterion_id, []).append(event)
        statuses: list[str] = []
        for c in criteria:
            crit_events = by_criterion.get(c.id, [])
            if not crit_events:
                statuses.append("not_observed")
                continue
            derived = self.derive_objective(
                user_id=user_id,
                course_run_id=course_run_id,
                objective_id=objective_id,
                events=crit_events,
            )
            statuses.append(
                derived.current_status
                if derived.latest_evidence_event_id is not None
                else "not_observed"
            )
        return self._rollup_status(statuses)

    def derive_objective(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
        events: list[LearningEvidenceEvent],
    ) -> DerivedObjectiveState:
        current_status = "not_observed"
        trend = "unknown"
        latest_evidence_event_id: int | None = None
        mastered_at: str | None = None
        regressed_at: str | None = None
        pending_unassisted = False
        transitions: list[StateTransition] = []

        for event in sorted(events, key=lambda item: (item.created_at, item.id)):
            previous = current_status
            if event.status in NON_DOWNGRADING_STATUSES:
                transitions.append(
                    StateTransition(
                        event_id=event.id,
                        objective_id=objective_id,
                        from_status=previous,
                        to_status=current_status,
                        trend=trend,
                        rationale=f"Ignored {event.status}: it is not direct evidence of a changed current state.",
                    )
                )
                continue
            if event.status not in MEANINGFUL_STATUSES:
                transitions.append(
                    StateTransition(
                        event_id=event.id,
                        objective_id=objective_id,
                        from_status=previous,
                        to_status=current_status,
                        trend=trend,
                        rationale=f"Ignored unknown status {event.status}.",
                    )
                )
                continue

            if event.status == "mastered":
                if _is_popup_assisted(event):
                    if _status_rank(current_status) < _status_rank("partial"):
                        current_status = "partial"
                        rationale = (
                            "Popup-assisted mastery observed; capped at `partial` "
                            "pending unassisted reinforcement."
                        )
                    else:
                        rationale = (
                            "Popup-assisted mastery observed; current state already "
                            "at or above `partial`. No promotion."
                        )
                    # Flag the capped state so consumers can prompt a solo re-demo.
                    # Only meaningful while it holds at `partial`; a later mastered
                    # (below) clears it, and any plain non-assisted update resets it.
                    pending_unassisted = current_status == "partial"
                else:
                    current_status = "mastered"
                    mastered_at = event.created_at
                    pending_unassisted = False
                    rationale = "Direct positive evidence established mastery."
            elif current_status == "mastered" and event.status in REGRESSION_STATUSES:
                # Regression veto: mastery is the loudest signal in the system, so a
                # single low-/medium-confidence contradiction is not enough to unseat
                # it. Only `high`-confidence contradictory evidence regresses an
                # established mastery; weaker contradictions are retained in the ledger
                # (untouched) but do not move derived state. Below-mastery streams are
                # unaffected — the latest meaningful event still wins there regardless
                # of confidence (this branch only fires from `mastered`).
                if event.confidence == "high":
                    current_status = event.status
                    regressed_at = event.created_at
                    pending_unassisted = False
                    rationale = (
                        "Direct high-confidence contradictory evidence after mastery "
                        "marked a regression."
                    )
                else:
                    rationale = (
                        f"Contradiction below confidence floor ({event.confidence}) — "
                        "mastery retained. Only high-confidence contradictory evidence "
                        "regresses established mastery."
                    )
            elif current_status == "mastered":
                # A weaker, non-contradictory positive (`partial`) does not unseat
                # established mastery — it is an incomplete demonstration (e.g. a
                # navigator-mode session where the AI authored the code, or a mentor
                # chat), not evidence the skill was lost. Mastery is sticky; only
                # REGRESSION_STATUSES regress it.
                rationale = "Weaker non-contradictory evidence after mastery; mastery retained."
            else:
                current_status = event.status
                pending_unassisted = False
                rationale = "Direct evidence updated the current state."

            # One uniform rule for the whole codebase: the trend is the direction of
            # this (the latest meaningful) transition. See `_progress_trend`.
            trend = _progress_trend(previous, current_status)
            latest_evidence_event_id = event.id
            transitions.append(
                StateTransition(
                    event_id=event.id,
                    objective_id=objective_id,
                    from_status=previous,
                    to_status=current_status,
                    trend=trend,
                    rationale=rationale,
                )
            )

        return DerivedObjectiveState(
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
            current_status=current_status,
            trend=trend,
            latest_evidence_event_id=latest_evidence_event_id,
            mastered_at=mastered_at,
            regressed_at=regressed_at,
            transitions=transitions,
            # The flag only describes a *capped* state; guard it to `partial`.
            pending_unassisted=pending_unassisted and current_status == "partial",
        )

    async def learning_brief(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
        limit: int = 6,
    ) -> dict[str, Any]:
        states = await self._evidence_repo.list_objective_states(
            user_id=user_id,
            course_run_id=course_run_id,
        )
        if not states:
            await self.derive_for_student(user_id=user_id, course_run_id=course_run_id)
            states = await self._evidence_repo.list_objective_states(
                user_id=user_id,
                course_run_id=course_run_id,
            )
        enriched = [await self._state_payload(state) for state in states]
        enriched.sort(
            key=lambda item: (
                TREND_PRIORITY.get(str(item["trend"]), len(TREND_PRIORITY)),
                0 if item["current_status"] in {"misconception", "struggling"} else 1,
                str(item["objective_slug"]),
            )
        )
        return {
            "user_id": user_id,
            "generated_at": _now_iso(),
            "states": enriched[:limit],
            "omitted_state_count": max(0, len(enriched) - limit),
        }

    async def objective_history(
        self,
        *,
        user_id: str,
        objective_id: int,
    ) -> dict[str, Any]:
        objective = await self._course_repo.get_objective(objective_id)
        events = await self._evidence_repo.list_events(
            user_id=user_id,
            objective_id=objective_id,
        )
        state = None
        transitions: list[StateTransition] = []
        if objective is not None:
            derived = self.derive_objective(
                user_id=user_id,
                course_run_id=objective.course_run_id,
                objective_id=objective_id,
                events=events,
            )
            transitions = derived.transitions
            state = await self._evidence_repo.get_objective_state(
                user_id=user_id,
                course_run_id=objective.course_run_id,
                objective_id=objective_id,
            )
        return {
            "objective": asdict(objective) if objective else None,
            "state": asdict(state) if state else None,
            "events": [asdict(event) for event in events],
            "transitions": [asdict(transition) for transition in transitions],
        }

    async def _state_payload(self, state: StudentObjectiveState) -> dict[str, Any]:
        objective: CourseObjective | None = await self._course_repo.get_objective(
            state.objective_id
        )
        payload = asdict(state)
        payload.update(
            {
                "objective_slug": objective.slug if objective else None,
                "objective_label": objective.label if objective else None,
                "objective_description": objective.description if objective else None,
            }
        )
        return payload

    async def format_learning_brief(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
    ) -> str:
        brief = await self.learning_brief(user_id=user_id, course_run_id=course_run_id)
        states = brief["states"]
        if not states:
            return "No structured learning evidence has been observed yet."
        lines = ["Current learning brief:"]
        for state in states:
            label = state.get("objective_label") or state.get("objective_slug") or state["objective_id"]
            pending = (
                " — demonstrated with mentor help; needs an unassisted demonstration"
                if state.get("pending_unassisted")
                else ""
            )
            lines.append(
                f"- {label}: {state['current_status']} ({state['trend']}){pending}; "
                f"latest evidence event {state['latest_evidence_event_id']}"
            )
        omitted = brief.get("omitted_state_count", 0)
        if omitted:
            lines.append(f"- {omitted} additional lower-priority objective state(s) omitted.")
        return "\n".join(lines)
