"""Derive current objective state from immutable learning evidence events."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from ..storage.course_repository import CourseObjective, CourseRepository
from ..storage.evidence_repository import (
    EvidenceRepository,
    LearningEvidenceEvent,
    StudentObjectiveState,
)

MEANINGFUL_STATUSES = {"mastered", "partial", "misconception", "struggling"}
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


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _status_rank(status: str) -> int:
    return {
        "not_observed": 0,
        "insufficient_evidence": 0,
        "struggling": 1,
        "misconception": 1,
        "partial": 2,
        "mastered": 3,
    }.get(status, 0)


def _infer_trend(previous: str, current: str) -> str:
    previous_rank = _status_rank(previous)
    current_rank = _status_rank(current)
    if current_rank > previous_rank:
        return "improving"
    if current_rank < previous_rank:
        return "worsening"
    return "stable"


def _is_popup_assisted(event: LearningEvidenceEvent) -> bool:
    """True iff this event was emitted from a popup mentor session.

    Popup-derived mastery cannot drive `current_status` to `mastered`
    on its own - the student demonstrated the concept with assistance,
    so we keep them at `partial` until an unassisted mastery event
    reinforces it. See `.scratch/in_progress/pedagogical_model.md`.
    """
    source = event.source_json or {}
    if not isinstance(source, dict):
        return False
    return source.get("assistance_context") == "mentor_popup"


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
            derived = self.derive_objective(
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
            )
            states.append(state)
        return states

    def derive_objective(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
        events: list[LearningEvidenceEvent],
    ) -> DerivedObjectiveState:
        current_status = "not_observed"
        trend = "insufficient_evidence"
        latest_evidence_event_id: int | None = None
        mastered_at: str | None = None
        regressed_at: str | None = None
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
                        trend = _infer_trend(previous, "partial")
                        rationale = (
                            "Popup-assisted mastery observed; capped at `partial` "
                            "pending unassisted reinforcement."
                        )
                    else:
                        trend = "stable"
                        rationale = (
                            "Popup-assisted mastery observed; current state already "
                            "at or above `partial`. No promotion."
                        )
                else:
                    current_status = "mastered"
                    mastered_at = event.created_at
                    trend = "improving"
                    rationale = "Direct positive evidence established mastery."
            elif current_status == "mastered" and event.status in REGRESSION_STATUSES:
                current_status = event.status
                regressed_at = event.created_at
                trend = "regression"
                rationale = "Direct contradictory evidence after mastery marked a regression."
            else:
                current_status = event.status
                trend = _infer_trend(previous, event.status)
                rationale = "Direct evidence updated the current state."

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
        priority = {"regression": 0, "worsening": 1, "stable": 2, "improving": 3, "insufficient_evidence": 4}
        enriched.sort(
            key=lambda item: (
                priority.get(str(item["trend"]), 5),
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
                "success_criteria": objective.success_criteria if objective else None,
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
            lines.append(
                f"- {label}: {state['current_status']} ({state['trend']}); "
                f"latest evidence event {state['latest_evidence_event_id']}"
            )
        omitted = brief.get("omitted_state_count", 0)
        if omitted:
            lines.append(f"- {omitted} additional lower-priority objective state(s) omitted.")
        return "\n".join(lines)
