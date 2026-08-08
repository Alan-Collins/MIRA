"""The ``ai_assisted_dev`` exercise kind.

The student holds a specification; the persona never does. Its whole pedagogy
rests on that asymmetry, so the tests that matter most here are the negative
ones: the rendered system prompt must not carry the brief, the hidden checks, or
anything else that would let the persona infer what it is supposed to build.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from .conftest import seed_users
from mira.personas.registry import kind_for_conv_id
from mira.personas.prompt_loader import PromptLoader
from mira.storage.sqlite import SqliteRepository
from mira.storage.exercise_repository import ExerciseRepository

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, 1), (2, 2))
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def repo(sqlite_repo: SqliteRepository):
    return ExerciseRepository(sqlite_repo._conn)


DECISION_POINTS = [
    {"point_uid": "dp_blank", "text": "What happens when a line is blank?"},
    {"point_uid": "dp_case", "text": "Are lowercase bases counted?"},
]
HIDDEN_CHECKS = [
    {"check_uid": "hc_1", "label": "empty file", "code": "seqstat empty.fa"},
]


# ---------------------------------------------------------------------------
# storage
# ---------------------------------------------------------------------------

async def test_create_round_trips_ai_assisted_dev_fields(repo: ExerciseRepository):
    ex = await repo.create(
        kind="ai_assisted_dev",
        title="Sequence stats",
        mode="cli",
        invocation_contract="seqstat <file> [--min-length N]",
        decision_points_json=json.dumps(DECISION_POINTS),
        hidden_checks_json=json.dumps(HIDDEN_CHECKS),
        submission_limit=3,
    )
    assert ex.kind == "ai_assisted_dev"
    assert ex.mode == "cli"
    assert ex.invocation_contract == "seqstat <file> [--min-length N]"
    assert json.loads(ex.decision_points_json) == DECISION_POINTS
    assert json.loads(ex.hidden_checks_json) == HIDDEN_CHECKS
    assert ex.submission_limit == 3


async def test_new_fields_default_for_other_kinds(repo: ExerciseRepository):
    """Every other kind must be unaffected by the new columns."""
    ex = await repo.create(kind="ta_office_hours", title="Intro")
    assert ex.invocation_contract is None
    assert json.loads(ex.decision_points_json) == []
    assert json.loads(ex.hidden_checks_json) == []
    assert ex.submission_limit == 3


async def test_submission_limit_zero_means_unlimited(repo: ExerciseRepository):
    """0 is a real stored value, not a missing one — it means unlimited."""
    ex = await repo.create(
        kind="ai_assisted_dev", title="Unlimited", submission_limit=0
    )
    assert ex.submission_limit == 0


async def test_update_persists_new_fields(repo: ExerciseRepository):
    ex = await repo.create(kind="ai_assisted_dev", title="Sequence stats")
    updated = await repo.update(
        ex.id,
        invocation_contract="wordcount <file>",
        decision_points_json=json.dumps(DECISION_POINTS),
        submission_limit=0,
    )
    assert updated.invocation_contract == "wordcount <file>"
    assert json.loads(updated.decision_points_json) == DECISION_POINTS
    assert updated.submission_limit == 0


# ---------------------------------------------------------------------------
# persona routing
# ---------------------------------------------------------------------------

def test_conv_id_prefix_resolves_to_kind():
    assert kind_for_conv_id("aidev-abc123") == "ai_assisted_dev"


def test_prefix_does_not_shadow_other_kinds():
    assert kind_for_conv_id("pair-abc") == "pair_coder"
    assert kind_for_conv_id("predict-run-abc") == "predict_run"


# ---------------------------------------------------------------------------
# the system prompt — what it must and must not contain
# ---------------------------------------------------------------------------

def _render(**overrides) -> str:
    kwargs = {
        "invocation_contract": "seqstat <file> [--min-length N]",
        "decision_points": "- What happens when a line is blank?",
        "manager_prompt": "",
    }
    kwargs.update(overrides)
    return PromptLoader(PROMPTS_DIR).render("ai_assisted_dev_persona", **kwargs)


def test_prompt_carries_the_invocation_contract():
    assert "seqstat <file> [--min-length N]" in _render()


def test_prompt_carries_the_decision_points():
    assert "What happens when a line is blank?" in _render()


def test_prompt_has_no_specification_placeholder():
    """The brief must be structurally absent — not merely left empty at the
    render site. A ``{exercise_description}`` placeholder in the template would
    be one careless render kwarg away from handing the persona the answer."""
    template = (PROMPTS_DIR / "exercise_personas" / "ai_assisted_dev_persona.md").read_text()
    for forbidden in ("{exercise_description}", "{hidden_tests}", "{hidden_checks}", "{focus}"):
        assert forbidden not in template, f"{forbidden} must not appear in this persona's template"


def test_prompt_has_no_focus_blocks():
    """The kind has a single behaviour: cheapest defensible reading, always."""
    template = (PROMPTS_DIR / "exercise_personas" / "ai_assisted_dev_persona.md").read_text()
    assert "<!--focus:" not in template


def test_prompt_states_the_cheapest_reading_rule_once():
    """The rule was contradictory while it lived in two places (a global
    statement plus per-focus overrides). It must be stated once, absolutely."""
    rendered = _render().lower()
    assert "cheapest reading" in rendered
    assert "defensible" in rendered


def test_prompt_forbids_showing_code():
    rendered = _render().lower()
    assert "never show" in rendered


def test_prompt_restricts_to_the_standard_library():
    assert "standard library" in _render().lower()
