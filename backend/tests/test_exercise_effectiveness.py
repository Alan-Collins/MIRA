"""Unit tests for ManagerAnalyticsService._build_exercise_effectiveness.

These exercise the "room-to-improve" definitions directly, without a DB:
- Improvement = of topic-entries the student entered non-mastered with real evidence
  (initial_state in {struggling, partial}), the share that improved.
- Mastery = of evidence-backed topic-entries, the share ending at mastery.
Both are None (-> rendered "—") when their denominator is 0, and never exceed 1.0.
"""

from __future__ import annotations

from mira.manager.analytics_service import ManagerAnalyticsService, _ExerciseSummary
from mira.storage.manager_analytics_repository import ManagerSessionInsight


def _service() -> ManagerAnalyticsService:
    # _build_exercise_effectiveness only uses static helpers, so the repos are unused.
    return ManagerAnalyticsService(
        repo=None,  # type: ignore[arg-type]
        manager_analytics_repo=None,  # type: ignore[arg-type]
        profile_repo=None,  # type: ignore[arg-type]
    )


def _insight(conv_id: str, exercise_id: int, topic_progress: list[dict]) -> ManagerSessionInsight:
    return ManagerSessionInsight(
        conv_id=conv_id,
        user_id="1",
        session_kind="student",
        exercise_id=exercise_id,
        summary_text="",
        exercise_outcome={"status": "completed"},
        effectiveness={"rating": "effective"},
        difficulty_topics=[],
        topic_progress=topic_progress,
        concerns=[],
        support_recommendations=[],
        engagement_signals=[],
        extraction_version=1,
        created_at="2026-06-01T00:00:00+00:00",
        updated_at="2026-06-01T00:00:00+00:00",
    )


_EXERCISES = {1: _ExerciseSummary(exercise_id=1, title="Python filter odd")}


def test_single_session_multiple_improved_topics_never_exceeds_100pct():
    """The old bug: 3 improved topics in 1 session reported 300%. Now capped at 1.0."""
    insight = _insight(
        "c1",
        1,
        [
            {"topic": "a", "initial_state": "struggling", "end_state": "partial", "improvement": "some"},
            {"topic": "b", "initial_state": "struggling", "end_state": "mastered", "improvement": "mastered"},
            {"topic": "c", "initial_state": "partial", "end_state": "mastered", "improvement": "some"},
        ],
    )
    result = _service()._build_exercise_effectiveness([insight], _EXERCISES)
    row = result[0]
    # All 3 topics entered non-mastered with evidence and all improved -> 100%.
    assert row["improvement_rate"] == 1.0
    assert row["mastery_rate"] <= 1.0


def test_improvement_denominator_excludes_already_mastered_and_blank_entries():
    """Only topics entered struggling/partial count toward the improvement denominator."""
    insight = _insight(
        "c1",
        1,
        [
            # Entered already mastered -> no room, excluded from improvement denominator.
            {"topic": "a", "initial_state": "mastered", "end_state": "mastered", "improvement": "none"},
            # No evidence -> excluded from both denominators.
            {"topic": "b", "initial_state": "not_observed", "end_state": "not_observed", "improvement": "insufficient_evidence"},
            # Entered struggling and improved -> the only improvable topic, improved.
            {"topic": "c", "initial_state": "struggling", "end_state": "partial", "improvement": "some"},
        ],
    )
    row = _service()._build_exercise_effectiveness([insight], _EXERCISES)[0]
    # Denominator = 1 (topic c); numerator = 1 -> 100%.
    assert row["improvement_rate"] == 1.0


def test_improvement_rate_is_none_when_no_room_to_improve():
    """When every topic entered mastered/blank, improvement has no denominator -> None."""
    insight = _insight(
        "c1",
        1,
        [
            {"topic": "a", "initial_state": "mastered", "end_state": "mastered", "improvement": "none"},
        ],
    )
    row = _service()._build_exercise_effectiveness([insight], _EXERCISES)[0]
    assert row["improvement_rate"] is None


def test_mastery_rate_is_share_of_evidenced_topics_ending_mastered():
    insight = _insight(
        "c1",
        1,
        [
            {"topic": "a", "initial_state": "struggling", "end_state": "mastered", "improvement": "mastered"},
            {"topic": "b", "initial_state": "partial", "end_state": "partial", "improvement": "none"},
            # No-evidence entry excluded from the mastery denominator.
            {"topic": "c", "initial_state": "insufficient_evidence", "end_state": "insufficient_evidence", "improvement": "insufficient_evidence"},
        ],
    )
    row = _service()._build_exercise_effectiveness([insight], _EXERCISES)[0]
    # 1 of 2 evidenced topics ended mastered.
    assert row["mastery_rate"] == 0.5


def test_partial_improvement_across_two_topics_gives_50pct():
    insight = _insight(
        "c1",
        1,
        [
            {"topic": "a", "initial_state": "struggling", "end_state": "partial", "improvement": "some"},
            {"topic": "b", "initial_state": "struggling", "end_state": "struggling", "improvement": "none"},
        ],
    )
    row = _service()._build_exercise_effectiveness([insight], _EXERCISES)[0]
    assert row["improvement_rate"] == 0.5
