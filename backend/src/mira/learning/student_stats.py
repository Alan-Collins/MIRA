"""Student dashboard summary stats: completed-vs-available exercises and
mastered-vs-total objectives. Computed deterministically from the same sources as
the exercise list and the "My Skills" view so the dashboard numbers match those
pages exactly."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from ..exercise.state_aggregation import aggregate_state
from ..storage.exercise_repository import ExerciseRepository
from ..storage.user_exercise_state_repository import UserExerciseStateRepository

# The four practice exercise kinds a student progresses through. Mentor chat has
# no completion state, so it is excluded.
_EXERCISE_KINDS = (
    "ta_office_hours", "pair_coding", "broken_code", "predict_run", "ai_assisted_dev",
)


async def get_exercise_progress(
    *,
    exercise_repo: ExerciseRepository,
    state_repo: UserExerciseStateRepository,
    user_id: str,
    at: datetime,
) -> dict[str, int]:
    """{'completed': N, 'total': M} over the exercises currently available to the
    student. `completed` counts available exercises whose aggregate state is
    'finished', so it is always <= total."""
    states = await state_repo.list_for_user(user_id)
    states_by_exercise: dict[int, list] = defaultdict(list)
    for row in states:
        states_by_exercise[row.exercise_id].append(row)

    total = 0
    completed = 0
    for kind in _EXERCISE_KINDS:
        available = await exercise_repo.list_available_by_kind(
            kind, now=at, user_id=user_id
        )
        for exercise in available:
            total += 1
            if aggregate_state(exercise, states_by_exercise.get(exercise.id, [])) == "finished":
                completed += 1
    return {"completed": completed, "total": total}


def summarize_objective_mastery(objectives_view: dict[str, Any]) -> dict[str, int]:
    """{'mastered': X, 'total': Y} from a `get_student_objectives_view` payload.

    Opted-out objectives are excluded from both counts (they are not skills the
    student is currently working toward), matching how the "My Skills" page marks
    them aside."""
    mastered = 0
    total = 0
    for section in objectives_view.get("sections", []):
        for module in section.get("modules", []):
            for objective in module.get("objectives", []):
                if objective.get("opted_out"):
                    continue
                total += 1
                if objective.get("student_state") == "mastered":
                    mastered += 1
    return {"mastered": mastered, "total": total}
