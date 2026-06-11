"""Tests for ChatService.maybe_run_pipeline watermark + threshold + lock behaviour."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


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
    try:
        yield r
    finally:
        await r.close()


def _make_chat_service(repo: SqliteRepository) -> ChatService:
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


async def test_skips_when_watermark_is_at_or_above_latest_message(
    repo: SqliteRepository,
) -> None:
    """If everything has already been summarised, nothing fires."""
    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
    last_id = await _seed_user_turns(repo, "office_hours-a", count=5)
    await repo.set_last_summarized_message_id("office_hours-a", last_id)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", "alice", summarizer)

    assert summarizer.calls == []


# ---------------------------------------------------------------------------
# Watermark behaviour: advance after a successful run
# ---------------------------------------------------------------------------


async def test_advances_watermark_to_last_message_id_after_run(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
    last_id = await _seed_user_turns(repo, "office_hours-a", count=4)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", "alice", summarizer)

    # Summarizer was called.
    assert len(summarizer.calls) == 1
    # Watermark advanced to the latest message id.
    assert await repo.get_last_summarized_message_id("office_hours-a") == last_id


# ---------------------------------------------------------------------------
# Threshold: under-threshold new user turns skip
# ---------------------------------------------------------------------------


async def test_skips_when_new_user_turns_below_threshold(
    repo: SqliteRepository,
) -> None:
    """With only 1 new user turn since watermark (below min_turns=3 for student),
    do not fire."""
    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
    await _seed_user_turns(repo, "office_hours-a", count=1)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", "alice", summarizer)

    assert summarizer.calls == []


# ---------------------------------------------------------------------------
# Re-fire safety: second call after new messages passes prior_events
# ---------------------------------------------------------------------------


async def test_second_run_includes_prior_events_from_first_pass(
    repo: SqliteRepository,
) -> None:
    """A second maybe_run_pipeline after the first run completes should pass
    the events the first pass wrote as prior_events to the summarizer."""
    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
    await _seed_user_turns(repo, "office_hours-a", count=3)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", "alice", summarizer)
    assert len(summarizer.calls) == 1
    assert summarizer.calls[0]["prior_events"] == []

    # Simulate evidence written by the first pass.
    evidence_repo = EvidenceRepository(repo._conn)
    await evidence_repo.append_event(
        event_uid="ev_test",
        user_id="alice",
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
    await service.maybe_run_pipeline("office_hours-a", "alice", summarizer)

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
    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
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
        await service.maybe_run_pipeline("office_hours-a", "alice", summarizer)
    finally:
        service._pipeline_started.discard("office_hours-a")

    assert summarizer.entered == 0


# ---------------------------------------------------------------------------
# Periodic trigger from on_chat_message
# ---------------------------------------------------------------------------


async def test_on_chat_message_schedules_summarisation_when_summarizer_present(
    repo: SqliteRepository,
) -> None:
    """After a user turn, on_chat_message should fire maybe_run_pipeline as a
    background task so periodic summarisation tracks the live conversation
    (subject to the watermark + threshold gate inside maybe_run_pipeline)."""
    import asyncio

    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    service._summarizer = summarizer
    # Stub the LLM dispatch so we don't need a full persona setup.
    service._dispatch_llm = AsyncMock()

    fire_calls: list[dict[str, Any]] = []

    real_maybe_run_pipeline = service.maybe_run_pipeline

    async def recording_maybe_run_pipeline(
        conv_id: str,
        user_id: str,
        s: Any,
        *,
        numeric_user_id: int | None = None,
    ) -> None:
        fire_calls.append({
            "conv_id": conv_id,
            "user_id": user_id,
            "summarizer_is_service_summarizer": s is service._summarizer,
        })
        await real_maybe_run_pipeline(
            conv_id, user_id, s, numeric_user_id=numeric_user_id
        )

    service.maybe_run_pipeline = recording_maybe_run_pipeline  # type: ignore[assignment]

    await service.on_chat_message(
        conv_id="office_hours-a", content="hi", user_id="alice"
    )
    # Yield so the background task can run.
    await asyncio.sleep(0.05)

    assert len(fire_calls) == 1
    assert fire_calls[0]["conv_id"] == "office_hours-a"
    assert fire_calls[0]["user_id"] == "alice"
    assert fire_calls[0]["summarizer_is_service_summarizer"] is True


async def test_on_chat_message_does_not_fire_when_summarizer_unset(
    repo: SqliteRepository,
) -> None:
    """No summarizer wired ⇒ no firing attempt (legacy / test-only contexts)."""
    import asyncio

    await repo.ensure_session("office_hours-a", kind="student", user_id="alice")
    service = _make_chat_service(repo)
    service._dispatch_llm = AsyncMock()
    assert service._summarizer is None

    fire_count = 0

    async def recording(*a, **k):
        nonlocal fire_count
        fire_count += 1

    service.maybe_run_pipeline = recording  # type: ignore[assignment]

    await service.on_chat_message(
        conv_id="office_hours-a", content="hi", user_id="alice"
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
    await repo.ensure_session(conv_id, kind="student", user_id="alice")
    await _seed_user_turns(repo, conv_id, 3)
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()

    await asyncio.gather(
        service.maybe_run_pipeline(conv_id, "alice", summarizer),
        service.maybe_run_pipeline(conv_id, "alice", summarizer),
    )

    assert len(summarizer.calls) == 1, "pipeline must run exactly once for concurrent triggers"


async def test_lock_released_after_early_return(repo: SqliteRepository):
    """An early return (nothing new) must release the in-flight lock so a
    later trigger with new messages still fires."""
    conv_id = "office_hours-early"
    await repo.ensure_session(conv_id, kind="student", user_id="alice")
    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()

    # No messages yet: early return.
    await service.maybe_run_pipeline(conv_id, "alice", summarizer)
    assert summarizer.calls == []

    await _seed_user_turns(repo, conv_id, 3)
    await service.maybe_run_pipeline(conv_id, "alice", summarizer)
    assert len(summarizer.calls) == 1


# ---------------------------------------------------------------------------
# Spend attribution: numeric user id resolved when triggers omit it (sweep path)
# ---------------------------------------------------------------------------


async def test_numeric_user_id_resolved_from_username_when_missing(repo: SqliteRepository):
    conv_id = "office_hours-attrib"
    await repo.ensure_session(conv_id, kind="student", user_id="alice")
    await _seed_user_turns(repo, conv_id, 3)
    service = _make_chat_service(repo)

    class FakeUserRepo:
        async def get_by_username(self, username):
            from types import SimpleNamespace
            return SimpleNamespace(id=42, username=username) if username == "alice" else None

    service._user_repo = FakeUserRepo()
    summarizer = RecordingSummarizer2()

    await service.maybe_run_pipeline(conv_id, "alice", summarizer)

    assert summarizer.calls[0]["numeric_user_id"] == 42


class RecordingSummarizer2:
    """Records numeric_user_id passed through to run_pipeline."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def run_pipeline(self, conv_id, user_id, persona_name, messages, *,
                           numeric_user_id=None, prior_events=None) -> None:
        self.calls.append({"conv_id": conv_id, "numeric_user_id": numeric_user_id})
