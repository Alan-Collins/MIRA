"""Tests for ManagerAnalyticsRepository and storage migrations."""

from __future__ import annotations

from pathlib import Path

import aiosqlite
import pytest

from mira.storage.manager_analytics_repository import (
    ManagerAnalyticsRepository,
    ManagerConcernEventInput,
    ManagerConcernFlagInput,
)
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"), (2, "bob"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
async def db(sqlite_repo: SqliteRepository):
    return sqlite_repo._conn


@pytest.fixture
def repo(db) -> ManagerAnalyticsRepository:
    return ManagerAnalyticsRepository(db)


async def _insert_session(
    db: aiosqlite.Connection,
    *,
    conv_id: str,
    kind: str = "student",
    user_id: str = 1,
    exercise_id: int | None = None,
) -> None:
    await db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES (?, ?, ?, ?, '2024-01-01T00:00:00+00:00')",
        (conv_id, kind, user_id, exercise_id),
    )
    await db.commit()


async def test_connect_creates_manager_analytics_tables_and_indexes(db) -> None:
    async with db.execute(
        "SELECT name, type FROM sqlite_master"
        " WHERE name IN ("
        "   'manager_session_insights',"
        "   'manager_concern_flags',"
        "   'manager_concerns',"
        "   'manager_concern_events',"
        "   'manager_student_profiles',"
        "   'idx_manager_session_insights_user_id',"
        "   'idx_manager_session_insights_exercise_id',"
        "   'idx_manager_concern_flags_conv_id',"
        "   'idx_manager_concern_flags_user_id',"
        "   'idx_manager_concern_flags_exercise_id'"
        " )"
    ) as cur:
        rows = await cur.fetchall()
    found = {(row[0], row[1]) for row in rows}
    assert ("manager_session_insights", "table") in found
    assert ("manager_concern_flags", "table") in found
    assert ("manager_concerns", "table") in found
    assert ("manager_concern_events", "table") in found
    assert ("manager_student_profiles", "table") in found
    assert ("idx_manager_session_insights_user_id", "index") in found
    assert ("idx_manager_session_insights_exercise_id", "index") in found
    assert ("idx_manager_concern_flags_conv_id", "index") in found
    assert ("idx_manager_concern_flags_user_id", "index") in found
    assert ("idx_manager_concern_flags_exercise_id", "index") in found


async def test_upsert_session_insight_creates_and_updates_one_row_per_conv_id(
    db, repo: ManagerAnalyticsRepository
) -> None:
    await _insert_session(db, conv_id="conv-1", exercise_id=7)

    await repo.upsert_session_insight(
        conv_id="conv-1",
        user_id=1,
        session_kind="student",
        exercise_id=7,
        summary_text="Initial summary",
        exercise_outcome={"status": "completed"},
        effectiveness={"rating": "strong"},
        difficulty_topics=["recursion"],
        topic_progress=[
            {
                "topic": "recursion",
                "initial_state": "struggling",
                "end_state": "partial",
                "improvement": "some",
                "evidence_excerpt": "I think I can trace it now.",
            }
        ],
        concerns=[{"category": "stress"}],
        support_recommendations=[
            {
                "topic": "recursion",
                "recommendation": "Review base cases.",
                "evidence_excerpt": "base case",
            }
        ],
        engagement_signals={"participation": "high"},
        extraction_version=2,
    )
    created = await repo.get_session_insight("conv-1")
    assert created is not None
    assert created.conv_id == "conv-1"
    assert created.user_id == 1
    assert created.session_kind == "student"
    assert created.exercise_id == 7
    assert created.summary_text == "Initial summary"
    assert created.exercise_outcome == {"status": "completed"}
    assert created.effectiveness == {"rating": "strong"}
    assert created.difficulty_topics == ["recursion"]
    assert created.topic_progress[0]["improvement"] == "some"
    assert created.concerns == [{"category": "stress"}]
    assert created.support_recommendations[0]["recommendation"] == "Review base cases."
    assert created.engagement_signals == {"participation": "high"}
    assert created.extraction_version == 2

    first_created_at = created.created_at

    await repo.upsert_session_insight(
        conv_id="conv-1",
        user_id=1,
        session_kind="student",
        exercise_id=7,
        summary_text="Updated summary",
        exercise_outcome={"status": "abandoned"},
        effectiveness={"rating": "mixed"},
        difficulty_topics=["loops", "conditionals"],
        concerns=[{"category": "self_doubt"}],
        engagement_signals={"participation": "low"},
    )
    updated = await repo.get_session_insight("conv-1")
    assert updated is not None
    assert updated.summary_text == "Updated summary"
    assert updated.exercise_outcome == {"status": "abandoned"}
    assert updated.effectiveness == {"rating": "mixed"}
    assert updated.difficulty_topics == ["loops", "conditionals"]
    assert updated.concerns == [{"category": "self_doubt"}]
    assert updated.engagement_signals == {"participation": "low"}
    assert updated.created_at == first_created_at
    assert updated.updated_at >= updated.created_at

    async with db.execute(
        "SELECT COUNT(*) FROM manager_session_insights WHERE conv_id = 'conv-1'"
    ) as cur:
        row = await cur.fetchone()
    assert row[0] == 1


async def test_apply_concern_events_preserves_history_and_reduces_without_deleting(
    db, repo: ManagerAnalyticsRepository
) -> None:
    await _insert_session(db, conv_id="conv-open", exercise_id=1)
    await _insert_session(db, conv_id="conv-reduced", exercise_id=1)

    await repo.apply_concern_events(
        user_id=1,
        conv_id="conv-open",
        exercise_id=1,
        events=[
            ManagerConcernEventInput(
                event_type="opened",
                category="self_doubt",
                topic="recursion",
                severity="medium",
                description="Student doubted their ability on recursion.",
                evidence_excerpt="I can't do recursion.",
            )
        ],
    )
    await repo.apply_concern_events(
        user_id=1,
        conv_id="conv-reduced",
        exercise_id=1,
        events=[
            ManagerConcernEventInput(
                event_type="reduced",
                category="self_doubt",
                topic="recursion",
                severity="low",
                description="Student showed more confidence tracing recursion.",
                evidence_excerpt="I can trace the calls now.",
            )
        ],
    )

    concerns = await repo.list_concerns("all")
    assert len(concerns) == 1
    assert concerns[0].status == "reduced"
    assert concerns[0].latest_conv_id == "conv-reduced"

    events = await repo.list_concern_events(concerns[0].id)
    assert [event.event_type for event in events] == ["opened", "reduced"]
    assert events[0].evidence_excerpt == "I can't do recursion."


async def test_mark_concern_reviewed_hides_from_default_list_but_keeps_queryable(
    db, repo: ManagerAnalyticsRepository
) -> None:
    await _insert_session(db, conv_id="conv-open", exercise_id=1)
    await repo.apply_concern_events(
        user_id=1,
        conv_id="conv-open",
        exercise_id=1,
        events=[
            ManagerConcernEventInput(
                event_type="opened",
                category="stress",
                topic="recursion",
                severity="high",
                description="Overwhelmed by recursion.",
                evidence_excerpt="I give up.",
            )
        ],
    )
    concern_id = (await repo.list_concerns("all"))[0].id

    # Before review: visible in the default (manager UI) list.
    assert [c.id for c in await repo.list_concerns("active")] == [concern_id]

    await repo.mark_concern_reviewed(concern_id)

    # Default list (manager UI) hides reviewed concerns...
    assert await repo.list_concerns("active") == []
    # ...but the concern is still queryable (for the manager assistant) and flagged.
    with_reviewed = await repo.list_concerns("active", include_reviewed=True)
    assert [c.id for c in with_reviewed] == [concern_id]
    assert with_reviewed[0].reviewed_at is not None
    # Status is orthogonal: a reviewed concern can still be active.
    assert with_reviewed[0].status == "active"


async def test_replace_concern_flags_removes_stale_rows_and_preserves_new_values_exactly(
    db, repo: ManagerAnalyticsRepository
) -> None:
    await _insert_session(db, conv_id="conv-2", exercise_id=12)

    await repo.replace_concern_flags(
        "conv-2",
        [
            ManagerConcernFlagInput(
                user_id=1,
                conv_id="conv-2",
                exercise_id=12,
                category="stress",
                severity="medium",
                description="Student sounded overwhelmed.",
                evidence_excerpt="I can't keep up with this pace.\nPlease slow down.",
            ),
            ManagerConcernFlagInput(
                user_id=1,
                conv_id="conv-2",
                exercise_id=12,
                category="repetition",
                severity="low",
                description="Repeated the same misunderstanding.",
                evidence_excerpt="Wait, so the base case runs first?",
            ),
        ],
    )

    original = await repo.get_concern_flags("conv-2")
    assert [flag.category for flag in original] == ["stress", "repetition"]

    replacement = [
        ManagerConcernFlagInput(
            user_id=1,
            conv_id="conv-2",
            exercise_id=12,
            category="self_doubt",
            severity="high",
            description="Student explicitly doubted their ability.",
            evidence_excerpt="I'm just bad at this. Maybe I shouldn't be here.",
        )
    ]
    await repo.replace_concern_flags("conv-2", replacement)

    flags = await repo.get_concern_flags("conv-2")
    assert len(flags) == 1
    assert flags[0].conv_id == "conv-2"
    assert flags[0].category == "self_doubt"
    assert flags[0].severity == "high"
    assert flags[0].description == "Student explicitly doubted their ability."
    assert flags[0].evidence_excerpt == "I'm just bad at this. Maybe I shouldn't be here."


async def test_replace_concern_flags_rejects_mismatched_conv_id(
    db, repo: ManagerAnalyticsRepository
) -> None:
    await _insert_session(db, conv_id="conv-3")

    with pytest.raises(ValueError, match="conv_id"):
        await repo.replace_concern_flags(
            "conv-3",
            [
                ManagerConcernFlagInput(
                    user_id=1,
                    conv_id="different-conv",
                    exercise_id=None,
                    category="other",
                    severity="low",
                    description="Mismatch",
                    evidence_excerpt="exact evidence",
                )
            ],
        )


async def test_list_methods_return_persisted_records_with_parsed_json(
    db, repo: ManagerAnalyticsRepository
) -> None:
    await _insert_session(db, conv_id="conv-a", exercise_id=1)
    await _insert_session(db, conv_id="conv-b", exercise_id=2, user_id=2)

    await repo.upsert_session_insight(
        conv_id="conv-a",
        user_id=1,
        session_kind="student",
        exercise_id=1,
        summary_text="A summary",
        exercise_outcome={"status": "completed"},
        effectiveness={"score": 0.9},
        difficulty_topics=["graphs"],
        concerns=[],
        engagement_signals={"asked_for_help": False},
    )
    await repo.upsert_session_insight(
        conv_id="conv-b",
        user_id=2,
        session_kind="mentor_standalone",
        exercise_id=2,
        summary_text="B summary",
        exercise_outcome={"status": "insufficient_evidence"},
        effectiveness={"score": 0.1},
        difficulty_topics=["sorting"],
        concerns=[{"category": "other"}],
        engagement_signals={"asked_for_help": True},
    )
    await repo.replace_concern_flags(
        "conv-b",
        [
            ManagerConcernFlagInput(
                user_id=2,
                conv_id="conv-b",
                exercise_id=2,
                category="other",
                severity="medium",
                description="Needed repeated reassurance.",
                evidence_excerpt="Can you explain that one more time?",
            )
        ],
    )

    insights = await repo.list_session_insights()
    flags = await repo.list_concern_flags()

    assert {insight.conv_id for insight in insights} == {"conv-a", "conv-b"}
    by_conv_id = {insight.conv_id: insight for insight in insights}
    assert by_conv_id["conv-a"].exercise_outcome == {"status": "completed"}
    assert by_conv_id["conv-b"].engagement_signals == {"asked_for_help": True}

    assert len(flags) == 1
    assert flags[0].conv_id == "conv-b"
    assert flags[0].evidence_excerpt == "Can you explain that one more time?"


