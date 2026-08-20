"""Defect 10 — notes carried no objective, criterion, or excerpt.

All 48 `student_learning_notes` rows in the UAT corpus have NULL `objective_id`,
NULL `criterion_id` and NULL `evidence_excerpt`, so a mentor cannot scope 43 open
threads to the objective in front of them. The writer was never the problem —
`_persist_learning_notes`'s inner `_add()` already accepted all three. The output
schema emitted bare strings, so there was nothing to pass.

Anchors are deliberately course-run-level and will often have no objective; open
threads and observations usually will.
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
from mira.summarization.summarizer import (
    LEARNING_EVIDENCE_OUTPUT_CONFIG,
    Summarizer,
)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

_MESSAGES = [
    Message(role="user", content="Does * match a slash?", ts="t1"),
    Message(role="assistant", content="Try it.", ts="t2"),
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
    async with aiosqlite.connect(tmp_path / "notes.sqlite") as db:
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


async def _seed(conn) -> int:
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1", template_id=None, slug="biol7200", title="BIOL 7200"
    )
    module = await course_repo.create_module(
        module_uid="mod_1", course_run_id=run.id, slug="bash-1", title="Bash 1"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_1", course_run_id=run.id, module_id=module.id,
        slug="globbing", label="Match filenames with globs",
    )
    await course_repo.create_criterion(
        objective.id, position=0, label="Student writes a glob pattern."
    )
    exercise = await ExerciseRepository(conn).create(
        kind="pair_coding", title="Globs", course_run_id=run.id, module_id=module.id,
        objective_ids_json=json.dumps(["globbing"]),
    )
    await conn.execute(
        "UPDATE sessions SET exercise_id = ? WHERE conv_id = 'conv-1'", (exercise.id,)
    )
    await conn.commit()
    return objective.id


def _note(body: str, *, slug=None, excerpt=None) -> dict:
    return {
        "body": body,
        "objective_slug": slug,
        "evidence_excerpt": excerpt,
    }


def _response(*, anchors=(), threads=(), observations=()) -> str:
    return json.dumps({
        "exercise_outcome": {"status": "completed", "rationale": "done"},
        "objective_evidence": [],
        "anchors": list(anchors),
        "open_threads": list(threads),
        "freeform_observations": list(observations),
    })


# ---------------------------------------------------------------------------
# Schema shape
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "channel", ["anchors", "open_threads", "freeform_observations"]
)
def test_each_channel_emits_objects(channel: str) -> None:
    items = LEARNING_EVIDENCE_OUTPUT_CONFIG["format"]["schema"]["properties"][channel]["items"]
    assert items["type"] == "object"
    assert set(items["properties"]) == {"body", "objective_slug", "evidence_excerpt"}


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------


async def test_an_open_thread_resolves_its_objective(conn) -> None:
    objective_id = await _seed(conn)
    summarizer = _summarizer(conn, [_response(threads=[
        _note(
            "asked whether * can match across a / and the session moved on",
            slug="globbing",
            excerpt="Does * match a slash?",
        )
    ])])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    notes = await EvidenceRepository(conn).list_learning_notes(user_id="alice")
    assert len(notes) == 1
    assert notes[0].objective_id == objective_id
    assert notes[0].evidence_excerpt == "Does * match a slash?"


async def test_an_anchor_without_an_objective_still_persists(conn) -> None:
    """Anchors are course-run-level by design and usually have no objective."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response(anchors=[
        _note("reaches for Java analogies to reason about types")
    ])])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    notes = await EvidenceRepository(conn).list_learning_notes(user_id="alice")
    assert len(notes) == 1
    assert notes[0].kind == "anchor"
    assert notes[0].objective_id is None
    assert notes[0].evidence_excerpt is None


async def test_an_unresolvable_slug_does_not_lose_the_note(conn) -> None:
    """A note is off-rubric signal by definition; an unknown slug must cost the
    scoping, never the note."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response(observations=[
        _note("asked for a hint on brace grouping", slug="no-such-objective")
    ])])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    notes = await EvidenceRepository(conn).list_learning_notes(user_id="alice")
    assert len(notes) == 1
    assert notes[0].objective_id is None


async def test_notes_still_dedupe_by_body(conn) -> None:
    await _seed(conn)
    summarizer = _summarizer(conn, [
        _response(threads=[_note("same thread", slug="globbing")]),
        _response(threads=[_note("same thread", slug="globbing")]),
    ])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)
    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    assert len(await EvidenceRepository(conn).list_learning_notes(user_id="alice")) == 1


# ---------------------------------------------------------------------------
# Readers of the old string shape
# ---------------------------------------------------------------------------


async def test_prior_notes_read_both_the_old_and_new_shapes(conn) -> None:
    """`_prior_summary_lists` feeds earlier passes back so a re-run does not
    re-emit them. It reads `parsed_output_json` off audit rows already in the
    database — which hold the *old* bare-string shape — so it has to understand
    both. Getting this wrong fails silently: a stringified dict never matches a
    prior body, and the dedupe just stops working.
    """
    await _seed(conn)
    audit_repo = PipelineAuditRepository(conn)
    await audit_repo.create_log(
        audit_uid="aud_legacy",
        pipeline_name="learning_evidence_extraction",
        status="succeeded",
        conv_id="conv-1",
        parsed_output_json={
            "anchors": ["a legacy anchor"],
            "open_threads": ["a legacy thread"],
            "freeform_observations": ["a legacy observation"],
        },
    )
    await audit_repo.create_log(
        audit_uid="aud_new",
        pipeline_name="learning_evidence_extraction",
        status="succeeded",
        conv_id="conv-1",
        parsed_output_json={
            "anchors": [{"body": "a new anchor", "objective_slug": None,
                         "evidence_excerpt": None}],
            "open_threads": [],
            "freeform_observations": [],
        },
    )
    summarizer = _summarizer(conn, [])

    anchors, freeform, threads = await summarizer._prior_summary_lists("conv-1")

    assert anchors == ["a legacy anchor", "a new anchor"]
    assert threads == ["a legacy thread"]
    assert freeform == ["a legacy observation"]


def test_the_debug_summary_renders_note_bodies() -> None:
    """The markdown summary is what a manager reads; a repr of a dict there would
    be a visible regression rather than a silent one, but still a regression."""
    from mira.summarization.summarizer import (
        ExtractedExerciseOutcome,
        ExtractedLearningEvidence,
        ExtractedNote,
    )

    extracted = ExtractedLearningEvidence(
        exercise_outcome=ExtractedExerciseOutcome(status="completed", rationale="ok"),
        objective_evidence=[],
        anchors=[ExtractedNote(body="reaches for Java analogies")],
        open_threads=[ExtractedNote(body="wanted to revisit globbing")],
        freeform_observations=[ExtractedNote(body="asked for a hint")],
    )

    md = Summarizer.render_markdown_debug_summary(
        extracted=extracted, session_id="s1", persona_name="pair_coder"
    )

    assert "- reaches for Java analogies" in md
    assert "- wanted to revisit globbing" in md
    assert "- asked for a hint" in md
    assert "ExtractedNote" not in md


def test_the_prompt_describes_the_note_object_shape() -> None:
    prompt = (
        PROMPTS_DIR / "pipeline_workers" / "extract_learning_evidence.md"
    ).read_text(encoding="utf-8")
    section = prompt[prompt.index("## Anchors, open threads and observations"):]
    assert "is an object" in section
    assert "`objective_slug`" in section
    assert "`evidence_excerpt`" in section
    # Anchors are the exception and must be called out, or every anchor arrives
    # force-fitted to whichever objective the session happened to touch.
    assert "course-run-level by design" in section
