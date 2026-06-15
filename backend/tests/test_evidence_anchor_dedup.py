"""Issue 3: prior anchors / freeform / open threads are fed back into the
extraction context so re-runs don't re-emit duplicates."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.summarization.summarizer import LEARNING_EVIDENCE_PIPELINE_NAME, Summarizer
from .conftest import seed_users

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"))
    try:
        yield r
    finally:
        await r.close()


def _summarizer(repo: SqliteRepository) -> Summarizer:
    return Summarizer(
        llm=AsyncMock(),
        profile_repo=ProfileRepository(repo._conn),
        prompts_dir=PROMPTS_DIR,
        evidence_repo=EvidenceRepository(repo._conn),
        audit_repo=PipelineAuditRepository(repo._conn),
    )


async def _write_prior_extraction(repo: SqliteRepository, conv_id: str, parsed: dict) -> None:
    audit = PipelineAuditRepository(repo._conn)
    await audit.create_log(
        audit_uid=f"a-{parsed.get('_n', 0)}",
        pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME,
        status="succeeded",
        conv_id=conv_id,
        parsed_output_json=parsed,
    )


async def test_context_includes_prior_anchors_from_audit_log(repo: SqliteRepository) -> None:
    conv_id = "office_hours-dedup"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    await _write_prior_extraction(repo, conv_id, {
        "_n": 1,
        "anchors": ["Alan recognised i was vestigial"],
        "freeform_observations": ["Tried hardcoding i=19"],
        "open_threads": ["why is i undefined"],
    })

    summarizer = _summarizer(repo)
    from mira.storage.base import Message
    ctx = await summarizer._build_learning_evidence_context(
        conv_id=conv_id, user_id=1, messages=[Message(role="user", content="hi", ts="t")],
        persona_name="student", session_id="s1", scenario_description="x",
    )
    assert ctx["prior_anchors"] == ["Alan recognised i was vestigial"]
    assert ctx["prior_freeform_observations"] == ["Tried hardcoding i=19"]
    assert ctx["prior_open_threads"] == ["why is i undefined"]


async def test_prior_lists_union_across_runs_and_dedupe(repo: SqliteRepository) -> None:
    conv_id = "office_hours-dedup2"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    await _write_prior_extraction(repo, conv_id, {"_n": 1, "anchors": ["A", "B"]})
    await _write_prior_extraction(repo, conv_id, {"_n": 2, "anchors": ["B", "C"]})

    summarizer = _summarizer(repo)
    from mira.storage.base import Message
    ctx = await summarizer._build_learning_evidence_context(
        conv_id=conv_id, user_id=1, messages=[Message(role="user", content="hi", ts="t")],
        persona_name="student", session_id="s1", scenario_description="x",
    )
    # Union across both runs, deduped, order preserved.
    assert ctx["prior_anchors"] == ["A", "B", "C"]


async def test_prior_lists_empty_when_no_prior_runs(repo: SqliteRepository) -> None:
    conv_id = "office_hours-fresh"
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    summarizer = _summarizer(repo)
    from mira.storage.base import Message
    ctx = await summarizer._build_learning_evidence_context(
        conv_id=conv_id, user_id=1, messages=[Message(role="user", content="hi", ts="t")],
        persona_name="student", session_id="s1", scenario_description="x",
    )
    assert ctx["prior_anchors"] == []
    assert ctx["prior_freeform_observations"] == []
    assert ctx["prior_open_threads"] == []
