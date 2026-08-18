"""The ``ai_assisted_dev`` exercise kind.

The student holds a specification; the persona never does. Its whole pedagogy
rests on that asymmetry, so the tests that matter most here are the negative
ones: the rendered system prompt must not carry the brief, the hidden checks, or
anything else that would let the persona infer what it is supposed to build.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from .conftest import seed_users
from mira.personas.ai_assisted_dev import RESPONSE_OUTPUT_CONFIG
from mira.personas.registry import build_default_registry, kind_for_conv_id
from mira.personas.prompt_loader import PromptLoader
from mira.execution.aidev_sandbox import (
    build_solution_install_script,
    compose_before_script,
    tool_name_from_contract,
)
from mira.execution.types import RunResult
from mira.orchestration.chat_service import (
    AIDEV_INTERFACE_CHANGED_MARKER,
    ChatService,
)
from mira.storage.base import ConversationRepository, Message, Session
from mira.storage.sqlite import SqliteRepository
from mira.storage.exercise_repository import Exercise, ExerciseRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


class _FakeExerciseRepo:
    def __init__(self, exercise: Exercise | None) -> None:
        self._exercise = exercise

    async def get(self, exercise_id: int) -> Exercise | None:
        return self._exercise


def make_chat_service(exercise: Exercise | None) -> ChatService:
    """A ChatService wired with just enough to render a system prompt."""
    llm = AsyncMock()
    return ChatService(
        repo=AsyncMock(),
        llm=llm,
        runner=AsyncMock(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=_FakeExerciseRepo(exercise),
    )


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


# ---------------------------------------------------------------------------
# persona + handler registration
# ---------------------------------------------------------------------------

def test_registry_resolves_persona_and_handler():
    registry = build_default_registry()
    assert registry.resolve("aidev-abc").prompt_template == "ai_assisted_dev_persona"
    assert registry.resolve_handler("aidev-abc") is not None


def test_output_schema_carries_decision_log_and_scratchpad():
    props = RESPONSE_OUTPUT_CONFIG["format"]["schema"]["properties"]
    assert "decision_log" in props
    assert "scratchpad" in props
    assert "response_message" in props
    assert "code" in props


def test_output_schema_has_no_planned_code():
    """`planned_code` is navigator's withhold-then-reveal mechanic. Here the code
    is *always* withheld, so a field for staging it would be meaningless."""
    props = RESPONSE_OUTPUT_CONFIG["format"]["schema"]["properties"]
    assert "planned_code" not in props


# ---------------------------------------------------------------------------
# the rendered system prompt — the asymmetry must survive a real exercise row
# ---------------------------------------------------------------------------

SECRET_BRIEF = "Count sequences longer than the threshold and print the total."
SECRET_CHECK_CODE = "seqstat empty.fa | grep -q '^0$'"


def _exercise_with_everything() -> Exercise:
    """An exercise carrying every field a manager could fill in, including the
    ones this kind must withhold from the persona."""
    return Exercise(
        id=1,
        kind="ai_assisted_dev",
        title="Sequence stats",
        description=SECRET_BRIEF,
        manager_prompt="Be terse.",
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode="cli",
        focus="high",
        starter_code="# probe the tool here",
        hidden_tests="assert False, 'legacy field'",
        invocation_contract="seqstat <file> [--min-length N]",
        decision_points_json=json.dumps(DECISION_POINTS),
        hidden_checks_json=json.dumps(
            [{"check_uid": "hc_1", "label": "empty file", "code": SECRET_CHECK_CODE}]
        ),
    )


def _render_system(exercise: Exercise) -> str:
    service = make_chat_service(exercise)
    service._session_exercise["aidev-abc"] = exercise
    return service._render_ai_assisted_dev_system("aidev-abc")


def test_rendered_system_includes_the_contract_and_decision_points():
    rendered = _render_system(_exercise_with_everything())
    assert "seqstat <file> [--min-length N]" in rendered
    assert "What happens when a line is blank?" in rendered
    assert "Are lowercase bases counted?" in rendered


def test_rendered_system_withholds_the_specification():
    """The exercise row *has* a description. The persona must never see it."""
    assert SECRET_BRIEF not in _render_system(_exercise_with_everything())


def test_rendered_system_withholds_the_hidden_checks():
    rendered = _render_system(_exercise_with_everything())
    assert SECRET_CHECK_CODE not in rendered
    assert "legacy field" not in rendered


def test_rendered_system_carries_the_manager_prompt():
    assert "Be terse." in _render_system(_exercise_with_everything())


def test_rendered_system_ignores_focus_placeholder():
    """`focus` is set to 'high' on the fixture; the kind has one behaviour and
    must not vary with it."""
    high = _render_system(_exercise_with_everything())
    ex_low = replace(_exercise_with_everything(), focus="low")
    assert _render_system(ex_low) == high


# ---------------------------------------------------------------------------
# the reply path — the code must never reach the client
# ---------------------------------------------------------------------------

SOLUTION = "import sys\nSECRET_IMPLEMENTATION = 1\nprint(len(sys.argv))\n"


def _reply_json(code: str | None = SOLUTION, message: str = "Done.") -> str:
    return json.dumps({
        "response_message": message,
        "code": (
            {"language": "python", "content": code}
            if code is not None
            else {"language": "none", "content": ""}
        ),
        "decision_log": [
            {
                "point_uid": "dp_blank",
                "reading": "blank lines counted as sequences",
                "pinned_by_student": False,
            }
        ],
    })


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class _FakeConvRepo(ConversationRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}

    async def ensure_session(
        self, conv_id: str, kind: str, parent_conv_id=None, user_id=None
    ) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="2024-01-01T00:00:00",
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id: str) -> Session | None:
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id: str) -> list[Message]:
        return list(self._messages.get(conv_id, []))

    async def append_message(
        self, conv_id: str, role: str, content: str, hidden: bool = False, **kw
    ) -> Message:
        m = Message(role=role, content=content, ts="2024-01-01T00:00:00", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id: str) -> None:
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None:
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        return self._snapshots.get(conv_id)

    async def has_any_mentor_messages(self, user_id: str) -> bool:
        return True


class _RecordingRunner:
    """Captures what each run was actually handed."""

    def __init__(self) -> None:
        self.scripts: list[str] = []
        self.before_scripts: list[str | None] = []

    async def run(self, script: str, language: str, args: str = "", **kwargs) -> RunResult:
        self.scripts.append(script)
        self.before_scripts.append(kwargs.get("before_script"))
        return RunResult(stdout="probe output", stderr="", exit_code=0)


def _greeting_then_solution() -> AsyncMock:
    """The persona's real opening turn writes no code (the prompt forbids it),
    so a fixture that answers with the tool on turn one would hide bugs in the
    "did the tool just change?" logic."""
    replies = [_reply_json(code=None, message="I don't know what we're building yet.")]

    async def _complete(**_kwargs):
        return replies.pop(0) if replies else _reply_json()

    return AsyncMock(side_effect=_complete)


async def _build_session(runner):
    exercise = _exercise_with_everything()
    llm = AsyncMock()
    llm.complete = _greeting_then_solution()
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
    # on_join writes straight to the socket; everything after it goes through
    # the connection manager, which the real ws route registers.
    service._conns.register("aidev-abc", ws)
    ws.sent.clear()
    return service, ws


@pytest.fixture
async def aidev_session_with_runner():
    runner = _RecordingRunner()
    service, ws = await _build_session(runner)
    return service, ws, runner


@pytest.fixture
async def aidev_session():
    """A joined session, past its (code-less) greeting, whose next reply is SOLUTION."""
    service, ws = await _build_session(_RecordingRunner())
    return service, ws


async def test_reply_never_broadcasts_the_code(aidev_session):
    service, ws = aidev_session
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    payloads = json.dumps(ws.sent)
    assert "SECRET_IMPLEMENTATION" not in payloads
    assert not [m for m in ws.sent if m.get("type") == "code_update"]


async def test_reply_still_broadcasts_the_message(aidev_session):
    service, ws = aidev_session
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    assert "Done." in json.dumps(ws.sent)


async def test_solution_is_retained_server_side(aidev_session):
    service, _ = aidev_session
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    assert service._aidev_solution_code("aidev-abc") == SOLUTION


async def test_decision_log_is_not_broadcast(aidev_session):
    """The log is the debrief's material — revealing it live would hand the
    student the very readings they are meant to discover by probing."""
    service, ws = aidev_session
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    assert "blank lines counted as sequences" not in json.dumps(ws.sent)


async def test_interface_changed_marker_broadcast_on_new_code(aidev_session):
    service, ws = aidev_session
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    assert AIDEV_INTERFACE_CHANGED_MARKER in json.dumps(ws.sent)


async def test_probe_script_never_reaches_the_persona(aidev_session):
    """The client rides the student's editor contents along with every chat turn
    (`[CODE CHANGE]`). Here that would hand the persona every edge case the
    student thought to test — a direct read on the spec it must not have."""
    service, _ = aidev_session
    await service.on_chat_message(
        conv_id="aidev-abc",
        content="[CODE CHANGE]\nDoes it handle blanks?\n\n```bash\nseqstat blank.fa  # PROBE_MARKER\n```",
    )
    sent = json.dumps(service._llm.complete.call_args.kwargs["messages"])
    assert "PROBE_MARKER" not in sent
    assert "Does it handle blanks?" in sent


async def test_terminal_output_never_reaches_the_persona(aidev_session):
    """Same rule, other channel: the client prefixes pending run output onto the
    next message. The student may paste output deliberately, but it must not
    ride along unasked."""
    service, _ = aidev_session
    await service.on_chat_message(
        conv_id="aidev-abc",
        content="[TERMINAL OUTPUT]\n```\nTRACEBACK_MARKER\n```\n\nWhy did that happen?",
    )
    sent = json.dumps(service._llm.complete.call_args.kwargs["messages"])
    assert "TRACEBACK_MARKER" not in sent
    assert "Why did that happen?" in sent


async def test_attachment_fields_never_reach_the_persona(aidev_session):
    """The parts now arrive as their own fields rather than pre-composed into the
    message. The rule is unchanged: neither is composed in for this kind."""
    service, _ = aidev_session
    await service.on_chat_message(
        conv_id="aidev-abc",
        content="Does it handle blanks?",
        code="seqstat blank.fa  # PROBE_MARKER",
        code_language="bash",
        terminal_output="TRACEBACK_MARKER",
    )
    sent = json.dumps(service._llm.complete.call_args.kwargs["messages"])
    assert "PROBE_MARKER" not in sent
    assert "TRACEBACK_MARKER" not in sent
    assert "Does it handle blanks?" in sent


async def test_pasted_output_still_reaches_the_persona(aidev_session):
    """Stripping the automatic rider must not stop a student quoting output
    themselves — that is the intended, deliberate channel."""
    service, _ = aidev_session
    await service.on_chat_message(
        conv_id="aidev-abc",
        content="I ran it and got: TRACEBACK_MARKER — why?",
    )
    sent = json.dumps(service._llm.complete.call_args.kwargs["messages"])
    assert "TRACEBACK_MARKER" in sent


# ---------------------------------------------------------------------------
# manager-facing session reconstruction
# ---------------------------------------------------------------------------

class _Msg:
    def __init__(self, role: str, content: str, ts: str = "2026-01-01T00:00:00") -> None:
        self.role = role
        self.content = content
        self.ts = ts


def _turn(message: str, code: str | None, log: list[dict] | None) -> str:
    payload: dict[str, Any] = {"response_message": message}
    if code is not None:
        payload["code"] = {"language": "python", "content": code}
    if log is not None:
        payload["decision_log"] = log
    return json.dumps(payload)


def test_tool_versions_records_each_rewrite():
    from mira.ai_assisted_dev import tool_versions

    messages = [
        _Msg("user", "Build it."),
        _Msg("assistant", _turn("v1", "print(1)", None), ts="t1"),
        _Msg("assistant", _turn("unchanged", "print(1)", None), ts="t2"),
        _Msg("assistant", _turn("v2", "print(2)", None), ts="t3"),
    ]
    versions = tool_versions(messages)
    assert [v["content"] for v in versions] == ["print(1)", "print(2)"]
    assert [v["ts"] for v in versions] == ["t1", "t3"]


def test_tool_versions_ignores_turns_that_wrote_no_code():
    from mira.ai_assisted_dev import tool_versions

    assert tool_versions([_Msg("assistant", _turn("just talking", None, None))]) == []


def test_decision_timeline_tracks_what_was_still_open_at_each_turn():
    """The single latest log says where they ended up. What a manager auditing
    the session needs is when each point got pinned — that is the shape of the
    student's instructions over time."""
    from mira.ai_assisted_dev import decision_timeline

    messages = [
        _Msg("assistant", _turn("v1", "c", [
            {"point_uid": "dp_1", "reading": "cheapest", "pinned_by_student": False},
            {"point_uid": "dp_2", "reading": "also cheapest", "pinned_by_student": False},
        ]), ts="t1"),
        _Msg("assistant", _turn("v2", "c", [
            {"point_uid": "dp_1", "reading": "counts partial", "pinned_by_student": True},
            {"point_uid": "dp_2", "reading": "also cheapest", "pinned_by_student": False},
        ]), ts="t2"),
    ]
    timeline = decision_timeline(messages)
    assert [t["ts"] for t in timeline] == ["t1", "t2"]
    assert [t["open_uids"] for t in timeline] == [["dp_1", "dp_2"], ["dp_2"]]
    assert timeline[1]["entries"][0]["reading"] == "counts partial"


def test_decision_timeline_skips_turns_that_logged_nothing():
    from mira.ai_assisted_dev import decision_timeline

    assert decision_timeline([_Msg("assistant", _turn("hi", None, None))]) == []


# ---------------------------------------------------------------------------
# sandbox composition — bytecode only, never source
# ---------------------------------------------------------------------------

def test_tool_name_read_from_the_contract():
    assert tool_name_from_contract("seqstat <file> [--min-length N]") == "seqstat"


def test_tool_name_none_for_empty_contract():
    assert tool_name_from_contract("") is None
    assert tool_name_from_contract(None) is None


def test_tool_name_rejects_shell_metacharacters():
    """The name is interpolated into the setup script; a contract is manager-
    authored but still text, and a bad one must yield no shim rather than a
    command."""
    assert tool_name_from_contract("foo;rm -rf / <file>") is None
    assert tool_name_from_contract("$(whoami)") is None


def test_install_script_compiles_then_deletes_the_source():
    script = build_solution_install_script("print(1)", "seqstat")
    assert "compileall -b" in script
    assert "rm -f /sandbox/bin/solution.py" in script
    # The `&&` is what stops a failed compile leaving readable source behind.
    assert "&& rm -f" in script


def test_tool_name_rejects_an_interpreter():
    """A contract written `python3 seqstat.py <file>` would name the shim
    `python3` and put it on PATH ahead of the real one — which the shim then
    re-resolves to itself, execing in a loop until the run times out."""
    assert tool_name_from_contract("python3 seqstat.py <file>") is None
    assert tool_name_from_contract("python seqstat.py") is None
    assert tool_name_from_contract("bash seqstat.sh") is None
    assert tool_name_from_contract("env seqstat") is None


def test_install_script_installs_the_shim_on_path():
    """The shim lands in the sandbox's one writable-and-executable directory,
    and reaches the probe by exported PATH — nothing may be written into a
    system bin dir, which the container's `nobody` cannot touch."""
    script = build_solution_install_script("print(1)", "seqstat")
    assert "/sandbox/bin/seqstat" in script
    assert 'export PATH="/sandbox/bin:$PATH"' in script


def test_install_script_runs_the_tool_under_its_contract_name():
    """`python3 solution.pyc` makes argparse call the tool `solution.pyc`, which
    is a name the student cannot type. The launcher sets argv[0] first."""
    script = build_solution_install_script("print(1)", "seqstat")
    assert '_TOOL = "seqstat"' in script
    assert "sys.argv[0] = _TOOL" in script
    assert "/sandbox/bin/seqstat" in script.split("MIRA_AIDEV_LAUNCH_EOF")[-1]


def test_install_script_launcher_keeps_argv0_through_runpy():
    """`runpy.run_path` resets argv[0] to the path it was given, silently
    undoing the fix; only `run_module(..., alter_sys=False)` leaves it alone."""
    script = build_solution_install_script("print(1)", "seqstat")
    assert "alter_sys=False" in script
    assert "run_path" not in script


def test_install_script_shim_calls_python_by_absolute_path():
    """Belt-and-braces against the shadowing loop: a shim that reaches python3
    through PATH can find itself, so the setup resolves it while PATH is still
    the image's own."""
    script = build_solution_install_script("print(1)", "seqstat")
    assert "command -v python3" in script
    assert script.index("command -v python3") < script.index('export PATH="/sandbox/bin')


def test_install_script_puts_the_bytecode_on_pythonpath():
    """Library mode: the .pyc is not in the working directory, so a sourceless
    `import solution` only resolves through an exported PYTHONPATH."""
    script = build_solution_install_script("print(1)", None)
    assert 'export PYTHONPATH="/sandbox/bin:$PYTHONPATH"' in script


def test_install_script_without_a_tool_name_installs_no_shim():
    script = build_solution_install_script("print(1)", None)
    assert "chmod" not in script
    assert "export PATH" not in script
    assert "compileall -b" in script


def test_compose_keeps_the_exercise_setup_first():
    composed = compose_before_script("mkdir -p seed", "print(1)", "seqstat <f>")
    assert composed.index("mkdir -p seed") < composed.index("compileall")


def test_compose_without_a_solution_leaves_setup_untouched():
    """Before the persona writes anything the student can still build inputs."""
    assert compose_before_script("mkdir -p seed", None, "seqstat <f>") == (
        "mkdir -p seed"
    )


async def test_run_installs_the_solution_out_of_sight(aidev_session_with_runner):
    service, ws, runner = aidev_session_with_runner
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    ws.sent.clear()
    await service.on_run_code(
        conv_id="aidev-abc", language="bash", content="seqstat reads.fa"
    )
    before = runner.before_scripts[-1] or ""
    assert "SECRET_IMPLEMENTATION" in before
    assert "/sandbox/bin/seqstat" in before
    # The probe itself is what executes; the tool arrives via setup.
    assert runner.scripts[-1] == "seqstat reads.fa"


async def test_run_output_never_carries_the_solution(aidev_session_with_runner):
    service, ws, runner = aidev_session_with_runner
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    ws.sent.clear()
    await service.on_run_code(
        conv_id="aidev-abc", language="bash", content="seqstat reads.fa"
    )
    assert "SECRET_IMPLEMENTATION" not in json.dumps(ws.sent)


async def test_no_marker_when_the_code_is_unchanged(aidev_session):
    """A turn that answers a question without rewriting the tool must not send
    the student back to re-read an interface that has not moved."""
    service, ws = aidev_session
    await service.on_chat_message(conv_id="aidev-abc", content="Count the lines.")
    ws.sent.clear()
    await service.on_chat_message(conv_id="aidev-abc", content="What about blanks?")
    assert AIDEV_INTERFACE_CHANGED_MARKER not in json.dumps(ws.sent)
