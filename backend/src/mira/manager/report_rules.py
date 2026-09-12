"""The definitions every manager report shares.

A student used to read "mastered" in one section, "misconception" in another and
"no mastery" in a third, because each table re-derived what those words meant —
most of them from the stored objective status, which folds two independent facts
into one word: an open misconception *replaces* the criterion roll-up, and a
same-session contradiction is recorded as a regression.

The reports keep those facts apart. This module is where they are defined, as
pure functions over evidence and criterion states, so a table cannot quietly grow
its own variant. The stored state (``LearningStateService``) is deliberately left
alone: the student's My Skills view and the mentor brief read it too.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from ..learning.state_service import ASSISTED_CONTEXTS, _status_rank
from ..storage.evidence_repository import LearningEvidenceEvent

# Statuses that say something about what a student can do on a criterion.
# Misconceptions are their own ledger and never feed this; `not_observed` and the
# legacy `insufficient_evidence` are absences.
DEMONSTRATION_STATUSES = frozenset({"mastered", "partial", "struggling"})

# Contradictions that can undo earlier mastery.
_CONTRADICTIONS = frozenset({"misconception", "struggling"})


def is_assisted(event: LearningEvidenceEvent) -> bool:
    source = event.source_json if isinstance(event.source_json, dict) else {}
    return source.get("assistance_context") in ASSISTED_CONTEXTS


def effective_status(event: LearningEvidenceEvent) -> str:
    """The status an event counts for: mastery shown with a mentor's help is
    partial, the same cap the state machine applies."""
    if event.status == "mastered" and is_assisted(event):
        return "partial"
    return event.status


def _order(event: LearningEvidenceEvent) -> tuple[str, int]:
    return (event.created_at or "", event.id)


def best_criterion_statuses(
    events: Iterable[LearningEvidenceEvent], criterion_ids: set[int]
) -> dict[int, str]:
    """The best status reached on each targeted criterion, across every event.

    Best rather than latest: an exercise that drew out an idea in one session did
    so whatever a later session failed to reach, and "latest wins" let a later
    `not_observed` — or the misconception written just after the mastery events —
    erase it.
    """
    best: dict[int, str] = {}
    for event in events:
        if event.criterion_id not in criterion_ids:
            continue
        status = effective_status(event)
        if status not in DEMONSTRATION_STATUSES:
            continue
        current = best.get(event.criterion_id)
        if current is None or _status_rank(status) > _status_rank(current):
            best[event.criterion_id] = status
    return best


def demonstration(best: dict[int, str], criterion_ids: set[int]) -> str | None:
    """``all`` / ``some`` / ``none`` over the targeted criteria; None when there are none."""
    if not criterion_ids:
        return None
    statuses = [best.get(cid) for cid in criterion_ids]
    if all(status == "mastered" for status in statuses):
        return "all"
    if any(status in ("mastered", "partial") for status in statuses):
        return "some"
    return "none"


def criterion_progress(
    criterion_ids: list[int], status_by_criterion: dict[int, str]
) -> dict[str, object]:
    """The objective roll-up from its criterion states, with nothing overriding it.

    Mirrors ``LearningStateService._rollup_status`` minus the misconception
    override, which the reports show as its own column instead. Legacy criterion
    rows can carry `misconception` (read as struggling) or `insufficient_evidence`
    (read as not observed).
    """
    statuses = []
    for cid in criterion_ids:
        status = status_by_criterion.get(cid, "not_observed")
        if status == "misconception":
            status = "struggling"
        elif status not in DEMONSTRATION_STATUSES:
            status = "not_observed"
        statuses.append(status)
    mastered = sum(1 for status in statuses if status == "mastered")
    if statuses and mastered == len(statuses):
        rolled = "mastered"
    elif any(status in ("mastered", "partial") for status in statuses):
        rolled = "partial"
    elif any(status == "struggling" for status in statuses):
        rolled = "struggling"
    else:
        rolled = "not_observed"
    return {"status": rolled, "mastered": mastered, "total": len(statuses)}


def resolved_uids(events: Iterable[LearningEvidenceEvent]) -> set[str]:
    return {event.resolves_event_uid for event in events if event.resolves_event_uid}


def open_misconceptions(
    events: list[LearningEvidenceEvent], resolved: set[str] | None = None
) -> list[LearningEvidenceEvent]:
    resolved = resolved_uids(events) if resolved is None else resolved
    return [
        event
        for event in events
        if event.status == "misconception" and event.event_uid not in resolved
    ]


def find_regressions(
    events: list[LearningEvidenceEvent],
) -> dict[tuple[str, int], tuple[LearningEvidenceEvent, LearningEvidenceEvent]]:
    """(student, objective) → (the event that earned it, the event that lost it).

    A regression is mastery earned **unassisted** in one session and contradicted
    with **high confidence** in a *later* session, where the contradiction still
    stands: the misconception is unresolved, or nothing at partial or better has
    been shown on that criterion since the struggle.

    Same-session mastery plus a misconception is not one — nothing was held and
    then lost — and neither is a lone low-confidence contradiction, which is the
    floor the criterion state machine already applies before it lets anything
    unseat mastery.
    """
    resolved = resolved_uids(events)
    grouped: dict[tuple[str, int], list[LearningEvidenceEvent]] = defaultdict(list)
    for event in events:
        if event.objective_id is not None:
            grouped[(str(event.user_id), event.objective_id)].append(event)

    found = {}
    for key, history in grouped.items():
        history.sort(key=_order)
        for index in range(len(history) - 1, -1, -1):
            lost = history[index]
            if (
                lost.status not in _CONTRADICTIONS
                or lost.confidence != "high"
                or not lost.conv_id
            ):
                continue
            if lost.status == "misconception" and lost.event_uid in resolved:
                continue
            if lost.status == "struggling" and any(
                effective_status(later) in ("mastered", "partial")
                and later.criterion_id == lost.criterion_id
                for later in history[index + 1 :]
            ):
                continue
            earned = next(
                (
                    candidate
                    for candidate in reversed(history[:index])
                    if candidate.status == "mastered"
                    and not is_assisted(candidate)
                    and candidate.conv_id
                    and candidate.conv_id != lost.conv_id
                    and (
                        lost.status == "misconception"
                        or lost.criterion_id is None
                        or candidate.criterion_id is None
                        or candidate.criterion_id == lost.criterion_id
                    )
                ),
                None,
            )
            if earned is not None:
                found[key] = (earned, lost)
                break
    return found


def display_trend(stored: str, *, regressed: bool, progress_status: str) -> str:
    """The trend chip a report shows beside criterion progress.

    The stored trend says `regression` whenever an open misconception lands on an
    objective that ever held mastery, same session included. The reports define
    regression more strictly (see ``find_regressions``); where the two disagree
    the chip follows the progress it sits next to.
    """
    if regressed:
        return "regression"
    if stored == "regression":
        return "stable" if progress_status == "mastered" else "declining"
    return stored
