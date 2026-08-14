"""Tests for ChatService.maybe_run_pipeline watermark + threshold + lock behaviour."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


class RecordingSummarizer:
    """Stub summarizer that records run_pipeline invocations without doing work."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run_pipeline(
        self,
        conv_id: str,
        user_id: str,
        persona_name: str,
        messages: list,
        *,
        numeric_user_id: int | None = None,
        prior_events: list[dict] | None = None,
    ) -> None:
        self.calls.append(
            {
                "conv_id": conv_id,
                "user_id": user_id,
                "persona_name": persona_name,
                "message_count": len(messages),
                "message_ids": [m.id for m in messages],
                "prior_events": list(prior_events or []),
            }
        )


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    from .conftest import seed_users
    await seed_users(r._conn, (1, "alice"))
    try:
        yield r
    finally:
        await r.close()


def _make_chat_service(
    repo: SqliteRepository, *, user_repo: Any | None = None
) -> ChatService:
    profile_repo = ProfileRepository(repo._conn)
    evidence_repo = EvidenceRepository(repo._conn)
    return ChatService(
        repo=repo,
        llm=AsyncMock(),
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        profile_repo=profile_repo,
        evidence_repo=evidence_repo,
        user_repo=user_repo,
    )


async def _seed_user_turns(repo: SqliteRepository, conv_id: str, count: int) -> int:
    """Append ``count`` user/assistant pairs; return the last message id."""
    last_id = 0
    for i in range(count):
        u = await repo.append_message(conv_id, "user", f"user-{i}")
        a = await repo.append_message(conv_id, "assistant", f"assistant-{i}")
        last_id = max(last_id, u.id, a.id)
    return last_id


# ---------------------------------------------------------------------------
# Watermark behaviour: skip when no new messages
# ---------------------------------------------------------------------------


async def test_skips_manager_test_run_sessions(repo: SqliteRepository) -> None:
    """Manager "test exercise" sessions never feed the summarization pipeline,
    even with plenty of new turns."""
    await repo.create_test_session(
        "office_hours-test", kind="student", user_id=1, exercise_id=99
    )
    await _seed_user_turns(repo, "office_hours-test", count=5)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-test", 1, summarizer)

    assert summarizer.calls == []


async def test_skips_manager_owned_impersonation_session(repo: SqliteRepository) -> None:
    """A manager "view as user" (impersonation) session is owned by the manager's
    own account. A manager is an instructor, not a tracked learner, so their
    practice must never write student learning evidence — even though the session
    carries no is_test_run flag."""
    from mira.auth.repository import UserRepository
    from .conftest import seed_users

    await seed_users(repo._conn, (2, "instructor"), role="manager")
    await repo.ensure_session("office_hours-imp", kind="student", user_id=2)
    await _seed_user_turns(repo, "office_hours-imp", count=5)

    service = _make_chat_service(repo, user_repo=UserRepository(repo._conn))
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-imp", 2, summarizer)

    assert summarizer.calls == []


async def test_skips_manager_owned_popup_mentor_session(repo: SqliteRepository) -> None:
    """A mentor popup opened during a manager test-exercise run is owned by the
    manager and carries no is_test_run flag of its own, but must still be skipped."""
    from mira.auth.repository import UserRepository
    from .conftest import seed_users

    await seed_users(repo._conn, (2, "instructor"), role="manager")
    await repo.create_test_session(
        "office_hours-test", kind="student", user_id=2, exercise_id=99
    )
    await repo.ensure_session(
        "mentor-pop", kind="mentor", parent_conv_id="office_hours-test", user_id=2
    )
    await repo.append_message("mentor-pop", "user", "Why a colon here?")
    await repo.append_message("mentor-pop", "assistant", "It starts a block.")

    service = _make_chat_service(repo, user_repo=UserRepository(repo._conn))
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("mentor-pop", 2, summarizer)

    assert summarizer.calls == []


async def test_runs_for_student_owned_session_with_user_repo(
    repo: SqliteRepository,
) -> None:
    """The manager-owner gate must not suppress a genuine student session when a
    user repo is wired (regression guard for the role check)."""
    from mira.auth.repository import UserRepository

    await repo.ensure_session("office_hours-stud", kind="student", user_id=1)
    await _seed_user_turns(repo, "office_hours-stud", count=3)

    service = _make_chat_service(repo, user_repo=UserRepository(repo._conn))
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-stud", 1, summarizer)

    assert len(summarizer.calls) == 1


async def test_skips_when_watermark_is_at_or_above_latest_message(
    repo: SqliteRepository,
) -> None:
    """If everything has already been summarised, nothing fires."""
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    last_id = await _seed_user_turns(repo, "office_hours-a", count=5)
    await repo.set_last_summarized_message_id("office_hours-a", last_id)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    assert summarizer.calls == []


# ---------------------------------------------------------------------------
# Watermark behaviour: advance after a successful run
# ---------------------------------------------------------------------------


async def test_advances_watermark_to_last_message_id_after_run(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    last_id = await _seed_user_turns(repo, "office_hours-a", count=4)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    # Summarizer was called.
    assert len(summarizer.calls) == 1
    # Watermark advanced to the latest message id.
    assert await repo.get_last_summarized_message_id("office_hours-a") == last_id


# ---------------------------------------------------------------------------
# Threshold: under-threshold new user turns skip
# ---------------------------------------------------------------------------


async def test_office_hours_fires_at_one_turn(repo: SqliteRepository) -> None:
    """The floor is one genuine human turn for every kind, office hours included.

    It used to be three, on the assumption that open-ended dialogue spends a
    couple of exchanges on pleasantries. User testing says otherwise: students
    jump straight into informative messages, so the higher floor mostly dropped
    real sessions.
    """
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await _seed_user_turns(repo, "office_hours-a", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    assert len(summarizer.calls) == 1


async def test_hidden_seed_turn_alone_does_not_clear_the_floor(
    repo: SqliteRepository,
) -> None:
    """A hidden system-written user row is not a human turn.

    The auto-greeting seed and the ``[SHARED EXERCISE]`` marker are stored as
    hidden ``user`` rows. With a floor of one they would otherwise clear it on
    their own, summarising a session the student never spoke in.
    """
    await repo.ensure_session("office_hours-seed", kind="student", user_id=1)
    await repo.append_message("office_hours-seed", "user", "greeting", hidden=True)
    await repo.append_message("office_hours-seed", "assistant", "Hello!")

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-seed", 1, summarizer)

    assert summarizer.calls == []


async def test_fires_once_the_student_answers_the_seeded_greeting(
    repo: SqliteRepository,
) -> None:
    """One real turn on top of the hidden seed clears the floor."""
    await repo.ensure_session("office_hours-seed2", kind="student", user_id=1)
    await repo.append_message("office_hours-seed2", "user", "greeting", hidden=True)
    await repo.append_message("office_hours-seed2", "assistant", "Hello!")
    await _seed_user_turns(repo, "office_hours-seed2", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-seed2", 1, summarizer)

    assert len(summarizer.calls) == 1


# ---------------------------------------------------------------------------
# Threshold counts the WHOLE conversation, not just the delta since watermark
# ---------------------------------------------------------------------------


async def test_threshold_counts_total_conversation_not_delta(
    repo: SqliteRepository,
) -> None:
    """A short trailing burst after an earlier summary must still fire: the
    warm-up floor is measured against the whole conversation, not the turns
    since the watermark."""
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await _seed_user_turns(repo, "office_hours-a", count=3)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)
    assert len(summarizer.calls) == 1

    # One trailing turn — well past any preamble, so it may carry real signal.
    await _seed_user_turns(repo, "office_hours-a", count=1)
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)
    assert len(summarizer.calls) == 2


# ---------------------------------------------------------------------------
# Convergent exercises (broken_code, predict_run, ai_assisted_dev) fire on a
# single real attempt
# ---------------------------------------------------------------------------


async def test_broken_code_fires_at_one_turn(repo: SqliteRepository) -> None:
    """A broken_code session where the student fixes it in one turn is a
    high-value fast-solve signal and must be summarised (floor = 1)."""
    await repo.ensure_session("broken-code-a", kind="broken_code", user_id=1)
    await _seed_user_turns(repo, "broken-code-a", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("broken-code-a", 1, summarizer)

    assert len(summarizer.calls) == 1


async def test_predict_run_fires_at_one_turn(repo: SqliteRepository) -> None:
    """A predict_run session with a single prediction turn must be summarised
    (floor = 1); reveals ride content_json rows and are excluded already."""
    await repo.ensure_session("predict-run-a", kind="predict_run", user_id=1)
    await _seed_user_turns(repo, "predict-run-a", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("predict-run-a", 1, summarizer)

    assert len(summarizer.calls) == 1


async def test_ai_assisted_dev_is_summarised(repo: SqliteRepository) -> None:
    """``ai_assisted_dev`` must reach the pipeline at all.

    The kind shipped with its whole extraction half built — scenario framing,
    deterministic completion, an unlinked completion event — but was never added
    to the dispatch allow-list, so no aidev session ever produced evidence.
    """
    await repo.ensure_session("aidev-a", kind="ai_assisted_dev", user_id=1)
    await _seed_user_turns(repo, "aidev-a", count=4)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("aidev-a", 1, summarizer)

    assert len(summarizer.calls) == 1
    assert summarizer.calls[0]["persona_name"] == "ai_assisted_dev"


async def test_ai_assisted_dev_fires_at_one_turn(repo: SqliteRepository) -> None:
    """Floor = 1, like the other convergent kinds.

    Chat volume is the wrong measure here: the evidence is the probe runs, and a
    student who specifies the tool in one instruction and then probes it fifteen
    times has produced a full session's worth of signal the turn count cannot
    see.
    """
    await repo.ensure_session("aidev-b", kind="ai_assisted_dev", user_id=1)
    await _seed_user_turns(repo, "aidev-b", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("aidev-b", 1, summarizer)

    assert len(summarizer.calls) == 1


# ---------------------------------------------------------------------------
# pair_coding: floor of 2, with a hidden-test completion bypass
# ---------------------------------------------------------------------------


async def test_pair_coder_with_no_human_turn_and_no_passing_tests_skips(
    repo: SqliteRepository,
) -> None:
    """Nothing to summarise: no human turn, and no passing hidden-test run to
    bypass the floor with."""
    await repo.ensure_session("pair-a", kind="pair_coder", user_id=1)
    await repo.append_message("pair-a", "user", "greeting", hidden=True)
    await repo.append_message("pair-a", "assistant", "Hi, shall we start?")

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("pair-a", 1, summarizer)

    assert summarizer.calls == []


async def test_pair_coder_fires_at_one_turn(repo: SqliteRepository) -> None:
    """One turn clears the pair_coding floor."""
    await repo.ensure_session("pair-a", kind="pair_coder", user_id=1)
    await _seed_user_turns(repo, "pair-a", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("pair-a", 1, summarizer)

    assert len(summarizer.calls) == 1


async def test_pair_coder_completion_bypass_fires_below_floor(
    repo: SqliteRepository,
) -> None:
    """A pair_coding session solved in a single turn but whose latest hidden-test
    run PASSED bypasses the floor and is summarised — the task is verifiably
    complete, which is exactly the evidence we want to keep."""
    await repo.ensure_session("pair-a", kind="pair_coder", user_id=1)
    await repo.append_message("pair-a", "user", "greeting", hidden=True)
    await repo.append_message("pair-a", "assistant", "Done.")

    ex = await ExerciseRepository(repo._conn).create(kind="pair_coding", title="P")
    evidence_repo = EvidenceRepository(repo._conn)
    await evidence_repo.create_hidden_test_run(
        run_uid="run-pass", conv_id="pair-a", exercise_id=ex.id, user_id="1",
        code_snapshot="print(1)", test_code="assert True", exit_code=0,
        status="passed",
    )

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("pair-a", 1, summarizer)

    assert len(summarizer.calls) == 1


async def test_pair_coder_completion_bypass_requires_passed(
    repo: SqliteRepository,
) -> None:
    """A failing hidden-test run does NOT trigger the bypass: a pair_coding
    session with no human turn and only a failed run stays below the floor."""
    await repo.ensure_session("pair-a", kind="pair_coder", user_id=1)
    await repo.append_message("pair-a", "user", "greeting", hidden=True)
    await repo.append_message("pair-a", "assistant", "Trying something.")

    ex = await ExerciseRepository(repo._conn).create(kind="pair_coding", title="P")
    evidence_repo = EvidenceRepository(repo._conn)
    await evidence_repo.create_hidden_test_run(
        run_uid="run-fail", conv_id="pair-a", exercise_id=ex.id, user_id="1",
        code_snapshot="print(1)", test_code="assert False", exit_code=1,
        status="failed",
    )

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("pair-a", 1, summarizer)

    assert summarizer.calls == []


# ---------------------------------------------------------------------------
# Re-fire safety: second call after new messages passes prior_events
# ---------------------------------------------------------------------------


async def test_second_run_includes_prior_events_from_first_pass(
    repo: SqliteRepository,
) -> None:
    """A second maybe_run_pipeline after the first run completes should pass
    the events the first pass wrote as prior_events to the summarizer."""
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await _seed_user_turns(repo, "office_hours-a", count=3)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)
    assert len(summarizer.calls) == 1
    assert summarizer.calls[0]["prior_events"] == []

    # Simulate evidence written by the first pass.
    evidence_repo = EvidenceRepository(repo._conn)
    await evidence_repo.append_event(
        event_uid="ev_test",
        user_id=1,
        course_run_id=None,
        objective_id=None,
        exercise_id=None,
        conv_id="office_hours-a",
        session_id="alice_student_1",
        status="partial",
        evidence_kind="student_statement",
        evidence_excerpt="I'm starting to see it.",
        interpretation="Partial uptake.",
        confidence="medium",
        source_json={},
    )

    # Add more turns and re-fire.
    await _seed_user_turns(repo, "office_hours-a", count=3)
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    assert len(summarizer.calls) == 2
    prior = summarizer.calls[1]["prior_events"]
    assert len(prior) == 1
    assert prior[0]["evidence_excerpt"] == "I'm starting to see it."


# ---------------------------------------------------------------------------
# In-flight lock prevents concurrent re-fires
# ---------------------------------------------------------------------------


async def test_in_flight_lock_prevents_concurrent_runs(
    repo: SqliteRepository,
) -> None:
    """If maybe_run_pipeline is invoked while a run is in flight for the same
    conv_id, the second call no-ops."""
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await _seed_user_turns(repo, "office_hours-a", count=3)

    service = _make_chat_service(repo)

    class SlowSummarizer:
        def __init__(self) -> None:
            self.calls: list[Any] = []
            self.entered = 0

        async def run_pipeline(self, *args, **kwargs):
            self.entered += 1
            # First entry: park here while a second invocation tries to claim
            # the same conv. The lock should prevent the second from running.
            self.calls.append(kwargs.get("prior_events", []))

    summarizer = SlowSummarizer()
    # Manually pre-occupy the in-flight lock to simulate concurrent fire.
    service._pipeline_started.add("office_hours-a")
    try:
        await service.maybe_run_pipeline("office_hours-a", 1, summarizer)
    finally:
        service._pipeline_started.discard("office_hours-a")

    assert summarizer.entered == 0


# ---------------------------------------------------------------------------
# Periodic trigger from on_chat_message
# ---------------------------------------------------------------------------


async def test_on_chat_message_does_not_schedule_summarisation_mid_session(
    repo: SqliteRepository,
) -> None:
    """A live chat turn must NOT fire the pipeline: summarisation now runs only on
    session end (end_session / disconnect / archive), so mid-session turns leave
    maybe_run_pipeline untouched no matter how many messages have accumulated."""
    import asyncio

    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    service._summarizer = summarizer
    # Stub the LLM dispatch so we don't need a full persona setup.
    service._dispatch_llm = AsyncMock()

    fire_calls: list[dict[str, Any]] = []

    async def recording_maybe_run_pipeline(
        conv_id: str,
        user_id: int | None,
        s: Any,
    ) -> None:
        fire_calls.append({"conv_id": conv_id, "user_id": user_id})

    service.maybe_run_pipeline = recording_maybe_run_pipeline  # type: ignore[assignment]

    for _ in range(4):
        await service.on_chat_message(
            conv_id="office_hours-a", content="hi", user=UserRef(id=1, username="alice")
        )
    # Yield in case a stray background task was scheduled.
    await asyncio.sleep(0.05)

    assert fire_calls == []


async def test_on_chat_message_does_not_fire_when_summarizer_unset(
    repo: SqliteRepository,
) -> None:
    """No summarizer wired ⇒ no firing attempt (legacy / test-only contexts)."""
    import asyncio

    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    service = _make_chat_service(repo)
    service._dispatch_llm = AsyncMock()
    assert service._summarizer is None

    fire_count = 0

    async def recording(*a, **k):
        nonlocal fire_count
        fire_count += 1

    service.maybe_run_pipeline = recording  # type: ignore[assignment]

    await service.on_chat_message(
        conv_id="office_hours-a", content="hi", user=UserRef(id=1, username="alice")
    )
    await asyncio.sleep(0.05)

    assert fire_count == 0


# ---------------------------------------------------------------------------
# In-flight lock: concurrent triggers must not double-run the pipeline
# ---------------------------------------------------------------------------


async def test_concurrent_triggers_run_pipeline_once(repo: SqliteRepository):
    """Two near-simultaneous triggers (e.g. disconnect + end_session) must not
    both pass the in-flight check during the pre-lock awaits."""
    import asyncio

    conv_id = "office_hours-race"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    await _seed_user_turns(repo, conv_id, 3)
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()

    await asyncio.gather(
        service.maybe_run_pipeline(conv_id, 1, summarizer),
        service.maybe_run_pipeline(conv_id, 1, summarizer),
    )

    assert len(summarizer.calls) == 1, "pipeline must run exactly once for concurrent triggers"


async def test_lock_released_after_early_return(repo: SqliteRepository):
    """An early return (nothing new) must release the in-flight lock so a
    later trigger with new messages still fires."""
    conv_id = "office_hours-early"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()

    # No messages yet: early return.
    await service.maybe_run_pipeline(conv_id, 1, summarizer)
    assert summarizer.calls == []

    await _seed_user_turns(repo, conv_id, 3)
    await service.maybe_run_pipeline(conv_id, 1, summarizer)
    assert len(summarizer.calls) == 1


# ---------------------------------------------------------------------------
# Spend attribution: the numeric user id is threaded straight to the pipeline
# (A1 — the sweep reads it from sessions, so no username→id resolution is needed)
# ---------------------------------------------------------------------------


async def test_numeric_user_id_passed_through_to_pipeline(repo: SqliteRepository):
    conv_id = "office_hours-attrib"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    await _seed_user_turns(repo, conv_id, 3)
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer2()

    await service.maybe_run_pipeline(conv_id, 1, summarizer)

    assert summarizer.calls[0]["user_id"] == 1


class RecordingSummarizer2:
    """Records the numeric user_id passed through to run_pipeline."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def run_pipeline(self, conv_id, user_id, persona_name, messages, *,
                           prior_events=None) -> None:
        self.calls.append({"conv_id": conv_id, "user_id": user_id})


# ---------------------------------------------------------------------------
# Daily-cap deferral (Issue 9)
# ---------------------------------------------------------------------------


class CapThenSucceedSummarizer:
    """Raises SpendLimitExceededError on the first run, then records normally."""

    def __init__(self) -> None:
        self.calls = 0

    async def run_pipeline(self, conv_id, user_id, persona_name, messages, *,
                           prior_events=None) -> None:
        self.calls += 1
        if self.calls == 1:
            from mira.llm.base import SpendLimitExceededError
            raise SpendLimitExceededError()


async def test_daily_cap_defers_without_advancing_watermark(
    repo: SqliteRepository,
) -> None:
    conv_id = "office_hours-cap"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    await _seed_user_turns(repo, conv_id, 3)
    service = _make_chat_service(repo)
    summarizer = CapThenSucceedSummarizer()

    # First pass: capped -> deferred, watermark stays at 0, status != failed.
    await service.maybe_run_pipeline(conv_id, 1, summarizer)
    assert await repo.get_last_summarized_message_id(conv_id) == 0
    assert await _pipeline_status(repo, conv_id) == "deferred_cap"

    # Second pass (cap reset): succeeds, watermark advances, status complete.
    await service.maybe_run_pipeline(conv_id, 1, summarizer)
    assert await repo.get_last_summarized_message_id(conv_id) > 0
    assert await _pipeline_status(repo, conv_id) == "complete"


async def test_parent_drives_child_popups_before_itself_real_repo(
    repo: SqliteRepository,
) -> None:
    """Against real SQLite: a parent exercise summary summarises its mentor
    popups (found via the real parent_conv_id query) before itself."""
    await repo.ensure_session("office_hours-p", kind="student", user_id=1)
    await _seed_user_turns(repo, "office_hours-p", 3)
    # An in-session mentor popup linked to the parent, with one user turn.
    await repo.ensure_session(
        "mentor-pop", kind="mentor", parent_conv_id="office_hours-p", user_id=1
    )
    await repo.append_message("mentor-pop", "user", "Why a colon here?")
    await repo.append_message("mentor-pop", "assistant", "It starts a block.")

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-p", 1, summarizer)

    order = [c["conv_id"] for c in summarizer.calls]
    assert order == ["mentor-pop", "office_hours-p"]
    # Both watermarks advanced, so neither will be re-summarised by the sweep.
    assert await repo.get_last_summarized_message_id("mentor-pop") > 0
    assert await repo.get_last_summarized_message_id("office_hours-p") > 0


async def test_ai_assisted_dev_drives_its_child_popups_first(
    repo: SqliteRepository,
) -> None:
    """``AiAssistedDevView`` carries the mentor modal like the other exercise
    views, so its popups must be summarised before the parent reads their
    evidence — the same ordering every other exercise kind gets."""
    await repo.ensure_session("aidev-p", kind="ai_assisted_dev", user_id=1)
    await _seed_user_turns(repo, "aidev-p", 3)
    await repo.ensure_session(
        "mentor-pop", kind="mentor", parent_conv_id="aidev-p", user_id=1
    )
    await repo.append_message("mentor-pop", "user", "What does exit 2 mean?")
    await repo.append_message("mentor-pop", "assistant", "A command signalled an error.")

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("aidev-p", 1, summarizer)

    assert [c["conv_id"] for c in summarizer.calls] == ["mentor-pop", "aidev-p"]


async def _pipeline_status(repo: SqliteRepository, conv_id: str) -> str | None:
    async with repo._conn.execute(
        "SELECT pipeline_status FROM sessions WHERE conv_id = ?", (conv_id,)
    ) as cur:
        row = await cur.fetchone()
    return row[0] if row else None
