"""Assemble the rubric a test-out session assesses.

A test-out should only re-assess the items that currently *block* an objective's
mastery: completion criteria the student has not yet mastered, plus open
misconceptions linked to that objective. Already-mastered criteria are skipped so
the student is not re-quizzed on proven skills; the deterministic objective roll-up
(``learning.state_service``) still sees their prior mastered events and flips the
objective to ``mastered`` once the remaining criteria are demonstrated.

The same rubric feeds both the live assessor's private checklist
(``orchestration/handlers/assessor.py``) and the post-session extractor
(``summarization/summarizer.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..storage.course_repository import (
        CourseObjective,
        CourseRepository,
        MasteryCriterion,
    )
    from ..storage.evidence_repository import EvidenceRepository, LearningEvidenceEvent


@dataclass(frozen=True)
class TestoutRubric:
    """The items a test-out session must assess for one objective.

    ``criteria`` are unmastered, ``visible_to_persona`` criteria in position order.
    ``misconceptions`` are open misconception *events* linked to the objective (the
    source-of-truth ledger); read each one's ``interpretation`` for the belief gap.
    ``fell_back`` is True only in the bug case where nothing blocks mastery: the
    objective is not mastered yet exposes no unmastered criterion and no open
    misconception. Callers then assess the full visible rubric and raise a manager
    concern.
    """

    criteria: list["MasteryCriterion"]
    misconceptions: list["LearningEvidenceEvent"]
    fell_back: bool


async def build_testout_rubric(
    *,
    user_id: str,
    objective: "CourseObjective",
    course_repo: "CourseRepository",
    evidence_repo: "EvidenceRepository",
) -> TestoutRubric:
    """Return the unmastered criteria + linked misconceptions blocking ``objective``."""
    all_criteria = await course_repo.list_criteria_for_objective(objective.id)
    visible = [c for c in all_criteria if c.visible_to_persona]
    states = await evidence_repo.list_criterion_states(
        user_id=str(user_id),
        course_run_id=objective.course_run_id,
        objective_id=objective.id,
    )
    status_by_criterion = {s.criterion_id: s.current_status for s in states}
    unmastered = [
        c for c in visible if status_by_criterion.get(c.id) != "mastered"
    ]
    misconceptions = await evidence_repo.list_open_misconceptions(
        user_id=str(user_id),
        course_run_id=objective.course_run_id,
        objective_id=objective.id,
    )
    if not unmastered and not misconceptions:
        if visible:
            # Bug: the objective has criteria yet none are unmastered and no
            # misconception is linked, but it isn't mastered. Assess the full visible
            # rubric so the checklist isn't empty; callers raise a manager concern.
            return TestoutRubric(criteria=visible, misconceptions=[], fell_back=True)
        # Every criterion is hidden from the persona (no visible rubric to probe);
        # there is nothing for the assessor to surface. Not a bug.
        return TestoutRubric(criteria=[], misconceptions=[], fell_back=False)
    return TestoutRubric(
        criteria=unmastered, misconceptions=misconceptions, fell_back=False
    )
