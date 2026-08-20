"""Defect 9 — `freeform_observations` reached nothing queryable.

The extractor emits four freeform channels and only two became notes. Across 51
summaries the corpus holds 43 observations and not one persisted row: the channel
existed solely as prose inside `session_summaries.summary_text`.

It is the richest of the four. It already carries an assistance/struggle signal
nothing else in the system records — "the learner explicitly reported struggling
with shell command grouping and requested a hint" — and reads on whether a
prediction was made before the reveal.
"""

from __future__ import annotations

import json
from pathlib import Path

import aiosqlite
import pytest

from mira.storage.base import Message
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

_MESSAGES = [
    Message(role="user", content="I got stuck on the braces.", ts="t1"),
    Message(role="assistant", content="Let's look at it.", ts="t2"),
]


class MockLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self._index = 0

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        response = self._responses[self._index]
        self._index += 1
        return response

    async def current_model(self) -> str:
        return "tier-model"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "obs.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
            " VALUES ('conv-1', 'pair_coder', 'alice', '2024-01-01T00:00:00')"
        )
        await db.commit()
        yield db


def _summarizer(conn, responses: list[str]) -> Summarizer:
    return Summarizer(
        llm=MockLLM(responses),
        profile_repo=ProfileRepository(conn),
        prompts_dir=PROMPTS_DIR,
        evidence_repo=EvidenceRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        audit_repo=PipelineAuditRepository(conn),
        model="test-model",
    )


def _note(body: str) -> dict:
    """One note in the object shape the channels carry (see defect 10)."""
    return {"body": body, "objective_slug": None, "evidence_excerpt": None}


def _response(observations: list[str], *, anchors=(), threads=()) -> str:
    return json.dumps({
        "exercise_outcome": {"status": "completed", "rationale": "done"},
        "objective_evidence": [],
        "freeform_observations": [_note(o) for o in observations],
        "anchors": [_note(a) for a in anchors],
        "open_threads": [_note(t) for t in threads],
    })


async def _notes(conn, kind: str | None = None):
    return await EvidenceRepository(conn).list_learning_notes(
        user_id="alice", kind=kind
    )


async def test_observations_become_queryable_notes(conn) -> None:
    summarizer = _summarizer(conn, [_response([
        "The learner reported struggling with shell command grouping and asked for a hint.",
        "The learner correctly predicted four of six outputs before running.",
    ])])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    bodies = [n.body for n in await _notes(conn, "observation")]
    assert len(bodies) == 2
    assert any("asked for a hint" in b for b in bodies)


async def test_observations_do_not_disturb_the_other_channels(conn) -> None:
    summarizer = _summarizer(conn, [_response(
        ["an observation"], anchors=["reaches for Java analogies"],
        threads=["wanted to revisit globbing"],
    )])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    by_kind = {n.kind: n.body for n in await _notes(conn)}
    assert by_kind["anchor"] == "reaches for Java analogies"
    assert by_kind["open_thread"] == "wanted to revisit globbing"
    assert by_kind["observation"] == "an observation"


async def test_a_repeated_observation_is_not_written_twice(conn) -> None:
    """These passes are cumulative and re-run constantly; the reader sees the
    union, so a repeat is a duplicate."""
    summarizer = _summarizer(conn, [_response(["same note"]), _response(["same note"])])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert len(await _notes(conn, "observation")) == 1


async def test_a_whitespace_only_observation_is_skipped(conn) -> None:
    """A blank body is not a note. An outright empty string is rejected earlier,
    by the schema's `minLength`; whitespace gets through it and is dropped here."""
    summarizer = _summarizer(conn, [_response(["   ", "real one"])])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert [n.body for n in await _notes(conn, "observation")] == ["real one"]


async def test_observations_reach_the_mentor_payload(conn) -> None:
    """A note nothing reads is the defect in a different place."""
    import inspect

    from mira.learning import mentor_tools

    source = inspect.getsource(mentor_tools.get_objectives_overview)
    # The payload passes note.kind straight through, so the new kind flows without
    # a per-kind branch — assert the pass-through has not grown a filter.
    assert "learning_notes" in source
    notes_source = inspect.getsource(mentor_tools)
    assert 'kind="anchor"' not in notes_source, (
        "a per-kind filter here would silently drop observations"
    )


def _prompt() -> str:
    return (PROMPTS_DIR / "pipeline_workers" / "extract_learning_evidence.md").read_text(
        encoding="utf-8"
    )


def test_the_prompt_stops_open_threads_restating_a_criterion_score() -> None:
    """`open_threads` drifted: many in the corpus read as a `partial` verdict
    rephrased, which inflates the mentor's loose-ends list with things that are
    not loose ends."""
    prompt = _prompt()
    assert "paste" in prompt and "join" in prompt
    assert "restatement of a criterion score" in prompt


def test_the_prompt_describes_what_an_observation_is_for() -> None:
    """The channel had one line and no examples, which is part of why what came
    back was uneven."""
    prompt = _prompt()
    start = prompt.index("- `freeform_observations` —")
    section = prompt[start:start + 1200]
    assert "GOOD:" in section
    assert "assistance signal" in section
