"""``ai_assisted_dev`` session mechanics: greeting, code surface, submit, reveal.

The rules under test are the ones that keep the exercise honest — the persona
opens knowing nothing, the help panel reports the tool that actually exists, the
submission budget is spent only on checks (never on probing), and a failing
submission hands over counts rather than assertions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from mira.ai_assisted_dev import all_checks_passed, checks_counts, checks_marker
from mira.execution.aidev_checks import (
    build_check_script,
    decode_checks,
    generate_marker,
    parse_check_output,
)
from mira.execution.types import RunResult
from mira.orchestration.chat_service import ChatService, _to_llm_history
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager

from .test_ai_assisted_dev import (
    _FakeConvRepo,
    _FakeExerciseRepo,
    _FakeWS,
    _reply_json,
    PROMPTS_DIR,
    SOLUTION,
)

CHECKS = [
    {"check_uid": "hc_1", "label": "empty file", "code": "seqstat empty.fa"},
    {"check_uid": "hc_2", "label": "blank lines", "code": "seqstat blanks.fa"},
    {"check_uid": "hc_3", "label": "lowercase bases", "code": "seqstat lower.fa"},
]


# ---------------------------------------------------------------------------
# check script composition + parsing (pure)
# ---------------------------------------------------------------------------

def test_decode_checks_drops_codeless_entries():
    raw = json.dumps([{"check_uid": "a", "code": "true"}, {"check_uid": "b", "code": "  "}])
    assert [c["check_uid"] for c in decode_checks(raw)] == ["a"]


def test_decode_checks_survives_malformed_json():
    assert decode_checks("{not json") == []


def test_check_script_fences_every_check():
    marker = "MARK"
    script = build_check_script(CHECKS, marker)
    for check in CHECKS:
        assert f"BEGIN {check['check_uid']}" in script
        assert f"END {check['check_uid']}" in script


def test_check_script_isolates_each_check():
    """A check that exits must not take the remaining checks down with it."""
    script = build_check_script(CHECKS, "MARK")
    assert script.count("__mira_rc=$?") == len(CHECKS)
    assert script.rstrip().endswith("exit 0")


def test_parse_reads_pass_and_fail_per_check():
    marker = "MARK"
    stdout = (
        f"{marker} BEGIN hc_1 PASS\n\n{marker} END hc_1\n"
        f"{marker} BEGIN hc_2 FAIL\nexpected 0 got 3\n{marker} END hc_2\n"
        f"{marker} BEGIN hc_3 PASS\n\n{marker} END hc_3\n"
    )
    outcomes = parse_check_output(stdout, CHECKS, marker)
    assert [o.passed for o in outcomes] == [True, False, True]
    assert outcomes[1].message == "expected 0 got 3"
    assert outcomes[1].label == "blank lines"


def test_parse_counts_a_missing_check_as_failed():
    """A run that died partway must not shrink the denominator — that would tell
    the student they passed everything that happened to run."""
    marker = "MARK"
    stdout = f"{marker} BEGIN hc_1 PASS\n\n{marker} END hc_1\n"
    outcomes = parse_check_output(stdout, CHECKS, marker)
    assert [o.passed for o in outcomes] == [True, False, False]
    assert "did not run to completion" in outcomes[1].message


def test_marker_is_unpredictable():
    """A check printing the marker itself must not be able to forge a pass."""
    assert generate_marker() != generate_marker()


# ---------------------------------------------------------------------------
# session harness
# ---------------------------------------------------------------------------

class _ScriptedRunner:
    """Returns a queued result per run, recording what it was handed."""

    def __init__(self) -> None:
        self.scripts: list[str] = []
        self.before_scripts: list[str | None] = []
        self.languages: list[str] = []
        self.queue: list[RunResult] = []
        self.default = RunResult(stdout="", stderr="", exit_code=0)

    async def run(self, script: str, language: str, args: str = "", **kwargs) -> RunResult:
        self.scripts.append(script)
        self.before_scripts.append(kwargs.get("before_script"))
        self.languages.append(language)
        if self.queue:
            return self.queue.pop(0)
        return self.default


def _exercise(
    *,
    submission_limit: int = 3,
    checks: list[dict] | None = None,
    starter_code_language: str | None = None,
    decision_points: list[dict] | None = None,
) -> Exercise:
    return Exercise(
        id=1,
        starter_code_language=starter_code_language,
        kind="ai_assisted_dev",
        title="Sequence stats",
        description="Count sequences longer than the threshold.",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode="cli",
        starter_code="# probe here",
        invocation_contract="seqstat <file> [--min-length N]",
        decision_points_json=json.dumps(decision_points if decision_points is not None else [
            {"point_uid": "dp_blank", "text": "What happens when a line is blank?"},
        ]),
        hidden_checks_json=json.dumps(CHECKS if checks is None else checks),
        submission_limit=submission_limit,
    )


async def _session(exercise: Exercise, runner: _ScriptedRunner):
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=_reply_json())
    service = ChatService(
        repo=_FakeConvRepo(),
        llm=llm,
        runner=runner,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=_FakeExerciseRepo(exercise),
    )
    ws = _FakeWS()
    await service.on_join(
        conv_id="aidev-abc", is_popup=False, parent_conv_id=None,
        user=None, ws=ws, exercise_id=1,
    )
    service._conns.register("aidev-abc", ws)
    return service, ws


def _states(ws: _FakeWS) -> list[dict[str, Any]]:
    return [m for m in ws.sent if m.get("type") == "aidev_state"]


def _all_check_output(marker: str, statuses: dict[str, str]) -> RunResult:
    body = "".join(
        f"{marker} BEGIN {uid} {status}\nmessage for {uid}\n{marker} END {uid}\n"
        for uid, status in statuses.items()
    )
    return RunResult(stdout=body, stderr="", exit_code=0)


# ---------------------------------------------------------------------------
# greeting
# ---------------------------------------------------------------------------

async def test_join_sends_state_with_the_contract():
    service, ws = await _session(_exercise(), _ScriptedRunner())
    states = _states(ws)
    assert states
    assert states[-1]["invocation_contract"] == "seqstat <file> [--min-length N]"
    assert states[-1]["tool_exists"] is False


async def test_greeting_prompt_tells_the_persona_it_knows_nothing():
    """The opening turn sets the frame for the whole exercise."""
    service, ws = await _session(_exercise(), _ScriptedRunner())
    system = service._render_ai_assisted_dev_system("aidev-abc")
    assert "have **not** been told what this tool is supposed to do" in system


# ---------------------------------------------------------------------------
# code surface
# ---------------------------------------------------------------------------

async def test_help_is_captured_by_running_the_tool():
    """The panel must show the tool that exists, not a description of it."""
    runner = _ScriptedRunner()
    runner.queue = [RunResult(stdout="usage: seqstat <file>", stderr="", exit_code=0)]
    service, ws = await _session(_exercise(), runner)
    ws.sent.clear()
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    state = _states(ws)[-1]
    assert state["help_text"] == "usage: seqstat <file>"
    assert state["tool_exists"] is True
    # It was produced by actually invoking --help against the installed tool.
    assert "--help" in runner.scripts[-1]
    assert "SECRET_IMPLEMENTATION" in (runner.before_scripts[-1] or "")


async def test_help_capture_never_leaks_the_source_to_the_client():
    runner = _ScriptedRunner()
    runner.queue = [RunResult(stdout="usage: seqstat <file>", stderr="", exit_code=0)]
    service, ws = await _session(_exercise(), runner)
    ws.sent.clear()
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    assert "SECRET_IMPLEMENTATION" not in json.dumps(ws.sent)


# ---------------------------------------------------------------------------
# submit + budget
# ---------------------------------------------------------------------------

async def _write_tool(service, ws, runner):
    runner.queue = [RunResult(stdout="usage: seqstat", stderr="", exit_code=0)]
    await service.on_chat_message(conv_id="aidev-abc", content="Build it.")
    ws.sent.clear()


async def test_submit_reports_counts_not_assertions():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "FAIL", "hc_3": "FAIL"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    state = _states(ws)[-1]
    assert state["checks_total"] == 3
    assert state["checks_failed"] == 2
    assert state["complete"] is False
    # The failing checks' messages stay server-side until a reveal is spent.
    assert "message for hc_2" not in json.dumps(ws.sent)


async def test_submit_completes_when_every_check_passes():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "PASS", "hc_3": "PASS"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    state = _states(ws)[-1]
    assert state["checks_failed"] == 0
    assert state["complete"] is True


async def test_budget_is_spent_and_then_refused():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(submission_limit=2), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    for _ in range(3):
        runner.queue = [_all_check_output("MARK", {"hc_1": "FAIL", "hc_2": "FAIL", "hc_3": "FAIL"})]
        await service.on_aidev_submit(conv_id="aidev-abc")
    assert _states(ws)[-1]["submissions_used"] == 2
    assert "no submissions left" in json.dumps(ws.sent).lower()


async def test_zero_limit_means_unlimited():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(submission_limit=0), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    for _ in range(4):
        runner.queue = [_all_check_output("MARK", {"hc_1": "FAIL", "hc_2": "FAIL", "hc_3": "FAIL"})]
        await service.on_aidev_submit(conv_id="aidev-abc")
    assert _states(ws)[-1]["submissions_used"] == 4
    assert "no submissions left" not in json.dumps(ws.sent).lower()


async def test_probe_runs_as_bash_whatever_the_row_says():
    """The probe editor is bash-only, but the run resolves its language from the
    exercise row — so a row saved as python (the old form default, and what the
    module copy-down supplied) ran bash source through python3 and killed every
    probe on a syntax error. Pinned in the session too, so rows saved before the
    authoring pin are repaired without a migration."""
    runner = _ScriptedRunner()
    service, _ws = await _session(_exercise(starter_code_language="python"), runner)
    await service.on_run_code(
        conv_id="aidev-abc", language="bash", content="seqstat x.fa"
    )
    assert runner.languages[-1] == "bash"


async def test_probing_never_spends_a_submission():
    """Running your own script against the tool is the interrogation loop."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(submission_limit=1), runner)
    await _write_tool(service, ws, runner)
    for _ in range(5):
        await service.on_run_code(
            conv_id="aidev-abc", language="bash", content="seqstat x.fa"
        )
    states = _states(ws)
    assert not states or states[-1]["submissions_used"] == 0


async def test_submit_refused_before_the_tool_exists():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await service.on_aidev_submit(conv_id="aidev-abc")
    assert _states(ws)[-1]["submissions_used"] == 0
    assert "hasn't written" in json.dumps(ws.sent).lower()


# ---------------------------------------------------------------------------
# reveal
# ---------------------------------------------------------------------------

async def _submit_with_failures(service, ws, runner):
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "FAIL", "hc_3": "FAIL"})]
    await service.on_aidev_submit(conv_id="aidev-abc")


async def test_reveal_exposes_one_failing_check_at_a_time():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    await _submit_with_failures(service, ws, runner)

    await service.on_aidev_reveal(conv_id="aidev-abc")
    revealed = _states(ws)[-1]["revealed"]
    assert len(revealed) == 1
    assert revealed[0]["label"] == "blank lines"
    assert revealed[0]["message"] == "message for hc_2"

    await service.on_aidev_reveal(conv_id="aidev-abc")
    assert len(_states(ws)[-1]["revealed"]) == 2


async def test_reveal_never_exposes_a_passing_check():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    await _submit_with_failures(service, ws, runner)
    for _ in range(5):
        await service.on_aidev_reveal(conv_id="aidev-abc")
    uids = {r["check_uid"] for r in _states(ws)[-1]["revealed"]}
    assert uids == {"hc_2", "hc_3"}


async def test_reveal_does_not_spend_a_submission():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(submission_limit=1), runner)
    await _write_tool(service, ws, runner)
    await _submit_with_failures(service, ws, runner)
    await service.on_aidev_reveal(conv_id="aidev-abc")
    await service.on_aidev_reveal(conv_id="aidev-abc")
    assert _states(ws)[-1]["submissions_used"] == 1


async def test_reveal_before_a_submission_does_nothing():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    await service.on_aidev_reveal(conv_id="aidev-abc")
    states = _states(ws)
    assert not states or states[-1]["revealed"] == []


# ---------------------------------------------------------------------------
# open decision points: the count, and its hints
#
# Checks answer "is the tool right"; they cannot answer "what have you still not
# told it", and for an exercise whose decision points compose into one output
# (each divergence changing the same numbers) no arrangement of checks can. The
# persona already tracks that in its decision log, so a submission reports how
# many points remain unpinned, and a reveal buys the authored hint for one.
#
# It is a *count*, never the point's own text: the text names the behaviour, and
# naming it is the whole exercise.
# ---------------------------------------------------------------------------

TWO_POINTS = [
    {
        "point_uid": "dp_blank",
        "text": "What happens when a line is blank?",
        "hint": "Consider what the tool does with lines carrying no sequence.",
    },
    {
        "point_uid": "dp_case",
        "text": "Is lowercase sequence counted?",
        "hint": "Sequence files are not consistent about case.",
    },
]


def _reply_with_log(log: list[dict], code: str | None = SOLUTION) -> str:
    return json.dumps({
        "response_message": "Done.",
        "code": (
            {"language": "python", "content": code} if code is not None
            else {"language": "none", "content": ""}
        ),
        "decision_log": log,
    })


async def _turn(service, ws, runner, log: list[dict]) -> None:
    """One persona turn carrying a specific decision log.

    Clears the socket *before* the turn, so the state the turn broadcasts is the
    last one on the wire and a test can read it.
    """
    service._llm.complete = AsyncMock(return_value=_reply_with_log(log))
    runner.queue = [RunResult(stdout="usage: seqstat", stderr="", exit_code=0)]
    ws.sent.clear()
    await service.on_chat_message(conv_id="aidev-abc", content="Build it.")


async def test_submission_reports_how_many_points_are_still_open():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": True},
        {"point_uid": "dp_case", "reading": "ignored", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)

    state = _states(ws)[-1]
    assert state["decisions_total"] == 2
    assert state["decisions_open"] == 1


async def test_a_point_the_persona_never_logged_counts_as_open():
    """"Not recorded" is not "settled" — the debrief already treats it that way."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": True},
    ])
    await _submit_with_failures(service, ws, runner)
    assert _states(ws)[-1]["decisions_open"] == 1


async def test_the_count_is_withheld_until_a_submission():
    """Shown live it would be a counter to hill-climb: talk until it hits zero,
    no probing required. It costs a submission, like every other verdict here."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
    ])
    assert _states(ws)[-1]["decisions_open"] is None
    assert _states(ws)[-1]["decisions_total"] is None


async def test_the_count_is_a_snapshot_of_the_last_submission():
    """Pinning a point after submitting must not tick the counter down live —
    that would restore the hill-climb the submission cost exists to prevent."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
        {"point_uid": "dp_case", "reading": "ignored", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)
    assert _states(ws)[-1]["decisions_open"] == 2

    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": True},
        {"point_uid": "dp_case", "reading": "ignored", "pinned_by_student": True},
    ])
    assert _states(ws)[-1]["decisions_open"] == 2


async def test_reveal_buys_one_hint_at_a_time():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
        {"point_uid": "dp_case", "reading": "ignored", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)

    await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    hints = _states(ws)[-1]["revealed_hints"]
    assert [h["hint"] for h in hints] == [TWO_POINTS[0]["hint"]]

    await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    assert len(_states(ws)[-1]["revealed_hints"]) == 2


async def test_a_revealed_hint_never_carries_the_point_itself():
    """The hint gestures at the area; the text names the behaviour, which is the
    answer the student is being asked to find."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)
    await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    assert TWO_POINTS[0]["text"] not in json.dumps(ws.sent)


async def test_reveal_skips_a_point_the_student_has_pinned():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": True},
        {"point_uid": "dp_case", "reading": "ignored", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)
    for _ in range(4):
        await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    uids = [h["point_uid"] for h in _states(ws)[-1]["revealed_hints"]]
    assert uids == ["dp_case"]


async def test_a_point_with_no_hint_is_counted_but_not_revealable():
    """Hints are optional, so an exercise authored before them still counts its
    open points — it just has nothing to sell."""
    runner = _ScriptedRunner()
    points = [{"point_uid": "dp_blank", "text": "Blank lines?", "hint": ""}]
    service, ws = await _session(_exercise(decision_points=points), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)
    assert _states(ws)[-1]["decisions_open"] == 1

    await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    assert _states(ws)[-1]["revealed_hints"] == []


async def test_a_bought_hint_survives_the_next_submission():
    """Unlike a check message, a hint is not a verdict on one run — the point it
    points at is either settled by now or still open, and either way the student
    paid for the words."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(decision_points=TWO_POINTS), runner)
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)
    await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    await _submit_with_failures(service, ws, runner)
    assert len(_states(ws)[-1]["revealed_hints"]) == 1
    # A check reveal is a verdict on one run, so it is still cleared.
    assert _states(ws)[-1]["revealed"] == []


async def test_revealing_a_hint_does_not_spend_a_submission():
    runner = _ScriptedRunner()
    service, ws = await _session(
        _exercise(submission_limit=1, decision_points=TWO_POINTS), runner
    )
    await _turn(service, ws, runner, [
        {"point_uid": "dp_blank", "reading": "counted", "pinned_by_student": False},
    ])
    await _submit_with_failures(service, ws, runner)
    await service.on_aidev_reveal(conv_id="aidev-abc", target="decision")
    assert _states(ws)[-1]["submissions_used"] == 1


# ---------------------------------------------------------------------------
# the debrief
# ---------------------------------------------------------------------------

async def test_decisions_withheld_until_complete():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    await _submit_with_failures(service, ws, runner)
    assert _states(ws)[-1]["decisions"] == []


async def test_submit_writes_a_transcript_breadcrumb():
    """Completion is decided from the transcript, so a refresh, a resumed session
    and the summarizer all read the same source of truth."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "FAIL", "hc_3": "FAIL"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    stored = await service._repo.list_messages("aidev-abc")
    assert any(checks_counts(m.content) == (1, 3) for m in stored)


async def test_breadcrumb_records_a_clean_pass():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "PASS", "hc_3": "PASS"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    stored = await service._repo.list_messages("aidev-abc")
    assert all_checks_passed(stored)


async def test_a_refused_submission_writes_no_breadcrumb():
    """A submission that never ran must not look like a failed attempt."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await service.on_aidev_submit(conv_id="aidev-abc")  # no tool yet
    stored = await service._repo.list_messages("aidev-abc")
    assert not any(checks_counts(m.content) for m in stored)


async def test_first_submission_gap_is_retained_for_the_debrief():
    """The coverage gap is what was still wrong when the student first said they
    were done — a later clean pass must not erase it."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "FAIL", "hc_3": "FAIL"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "PASS", "hc_3": "PASS"})]
    await service.on_aidev_submit(conv_id="aidev-abc")

    state = _states(ws)[-1]
    assert state["complete"] is True
    assert sorted(state["missed_first_time"]) == ["blank lines", "lowercase bases"]


async def test_nothing_missed_when_the_first_submission_passes():
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "PASS", "hc_3": "PASS"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    assert _states(ws)[-1]["missed_first_time"] == []


async def test_decisions_revealed_once_complete():
    """A student who missed a decision point learns what they missed."""
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await _write_tool(service, ws, runner)
    service._aidev_marker = "MARK"
    runner.queue = [_all_check_output("MARK", {"hc_1": "PASS", "hc_2": "PASS", "hc_3": "PASS"})]
    await service.on_aidev_submit(conv_id="aidev-abc")
    decisions = _states(ws)[-1]["decisions"]
    assert len(decisions) == 1
    assert decisions[0]["text"] == "What happens when a line is blank?"
    assert decisions[0]["reading"] == "blank lines counted as sequences"


# ---------------------------------------------------------------------------
# history replay
# ---------------------------------------------------------------------------


async def test_history_replay_shows_only_the_response_message():
    """A rejoin must render the same bubble the live turn streamed.

    The persona's turn is *stored* as the raw JSON — the LLM has to see its own
    reply as it wrote it — so every replay path has to unwrap it. Here the stakes
    are higher than elsewhere: the JSON carries the tool's source in `code`, the
    one thing this exercise kind exists to keep out of the student's hands.
    """
    runner = _ScriptedRunner()
    service, ws = await _session(_exercise(), runner)
    await service.on_chat_message(conv_id="aidev-abc", content="Build it.")

    rejoined = _FakeWS()
    await service.on_join(
        conv_id="aidev-abc", is_popup=False, parent_conv_id=None,
        user=None, ws=rejoined, exercise_id=1,
    )
    snapshot = next(m for m in rejoined.sent if m.get("type") == "history_snapshot")
    assistant = [m for m in snapshot["messages"] if m["role"] == "assistant"]
    assert assistant, "the persona's turn should be replayed"
    assert [m["content"] for m in assistant] == ["Done."]
    assert "SECRET_IMPLEMENTATION" not in json.dumps(rejoined.sent)
    assert "decision_log" not in json.dumps(rejoined.sent)


# ---------------------------------------------------------------------------
# the checks breadcrumb never reaches the persona
# ---------------------------------------------------------------------------


def test_checks_breadcrumb_is_kept_out_of_the_persona_history():
    """`[CHECKS p/t]` is written for the summariser, not for the persona.

    `hidden=True` means "not shown to the student"; it has never meant "not sent
    to the model" — `_to_llm_history` replays hidden rows deliberately, because
    tool round-trips and the auto-greeting seed live in them. So the breadcrumb
    was reaching the persona, telling it a hidden suite exists, how many checks
    it holds, and how many currently fail. This kind's whole premise is that the
    persona never learns the specification; a graded distance-to-spec signal is
    the closest thing to handing it over.
    """
    history = _to_llm_history([
        Message(role="user", content="Build a word counter.", ts="t1"),
        Message(role="assistant", content='{"response_message": "Done."}', ts="t2"),
        Message(role="user", content=checks_marker(1, 3), ts="t3", hidden=True),
    ])

    assert [m["content"] for m in history] == [
        "Build a word counter.",
        '{"response_message": "Done."}',
    ]


def test_other_hidden_rows_still_reach_the_persona():
    """The filter is the marker, not the flag.

    Four other writers set `hidden=True` and every one of them must keep being
    replayed: tool round-trips (which also hold the cached prefix together), the
    auto-greeting seed the persona is literally answering, and the mentor share
    marker. Filtering on `hidden` would break all of them.
    """
    history = _to_llm_history([
        Message(role="user", content="[greeting seed]", ts="t1", hidden=True),
        Message(role="assistant", content="", ts="t2", hidden=True,
                content_json=json.dumps([{"type": "tool_use", "name": "run_hidden_tests"}])),
        Message(role="user", content="", ts="t3", hidden=True,
                content_json=json.dumps([{"type": "tool_result", "content": "ok"}])),
    ])

    assert len(history) == 3
    assert history[0]["content"] == "[greeting seed]"
    assert history[1]["content"] == [{"type": "tool_use", "name": "run_hidden_tests"}]
