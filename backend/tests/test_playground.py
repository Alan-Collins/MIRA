"""Code playground (manager-only scratch runner) behavior.

The playground reuses the existing run_code / terminal_output path but has no
persona, no exercise, and no chat. It only needs:
- a conv_id prefix that maps to the ``playground`` kind
- ``on_run_code`` to execute against the Docker runner with no exercise bound
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from mira.auth.models import UserRef
from mira.execution.types import SETUP_FAILED_MARKER, RunResult
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry, kind_for_conv_id
from mira.storage.base import Message, Session
from mira.ws.connection_manager import ConnectionManager


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id) -> Session | None:
        return self._sessions.get(conv_id)

    async def get_session_owner(self, conv_id) -> str | None:
        s = self._sessions.get(conv_id)
        return s.user_id if s else None

    async def list_messages(self, conv_id) -> list[Message]:
        return list(self._messages.get(conv_id, []))

    async def save_code_snapshot(self, conv_id, language, content) -> None:
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id) -> tuple[str, str] | None:
        return self._snapshots.get(conv_id)


class FakeRunner:
    def __init__(self, result: RunResult | None = None) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.kwargs: list[dict[str, Any]] = []
        self._result = result or RunResult(stdout="ok", stderr="", exit_code=0)

    async def run(self, script, language, args="", **kwargs) -> RunResult:
        self.calls.append((script, language, args))
        self.kwargs.append(kwargs)
        return self._result


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def test_kind_for_conv_id_maps_playground_prefix():
    assert kind_for_conv_id("playground-abc123") == "playground"


def _make_playground_service(
    *, file_store=None, result: RunResult | None = None
) -> tuple[ChatService, FakeWS, FakeRunner]:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    runner = FakeRunner(result)
    service = ChatService(
        repo=FakeRepo(),
        llm=None,
        runner=runner,
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=None,
        playground_file_store=file_store,
    )
    return service, FakeWS(), runner


async def test_playground_run_code_executes_without_exercise():
    service, ws, runner = _make_playground_service()
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc", language="python", content="print(42)", args=""
    )

    assert runner.calls == [("print(42)", "python", "")]
    terminal = [m for m in ws.sent if m.get("type") == "terminal_output"]
    assert len(terminal) == 1


async def test_playground_join_registers_and_sends_history_snapshot():
    service, ws, _ = _make_playground_service()

    joined = await service.on_join(
        conv_id="playground-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
    )

    assert joined is True
    snapshots = [m for m in ws.sent if m.get("type") == "history_snapshot"]
    assert len(snapshots) == 1
    assert snapshots[0]["messages"] == []


# --- Mounted files and setup script ------------------------------------------
#
# The playground has no exercise, so both come from the manager's own scratch
# area: files from a per-user store, the setup script off the run_code frame
# (the editor's current text, like every authoring diagnostic).


async def test_playground_run_mounts_scratch_files_and_setup_script(tmp_path):
    from mira.playground.file_service import PlaygroundFileStore

    store = PlaygroundFileStore(tmp_path)
    store.add(user_id=3, filename="data.csv", data=b"a,b\n")
    service, ws, runner = _make_playground_service(file_store=store)
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="print(open('data.csv').read())",
        args="",
        before_script="echo seeded > seed.txt",
        user=UserRef(id=3, username="admin", role="manager"),
    )

    assert runner.kwargs[0]["before_script"] == "echo seeded > seed.txt"
    assert runner.kwargs[0]["data_files"] == [
        ("data.csv", str(store.path_for(3, "data.csv")))
    ]


async def test_playground_run_passes_neither_when_there_is_nothing_to_pass(tmp_path):
    from mira.playground.file_service import PlaygroundFileStore

    service, ws, runner = _make_playground_service(
        file_store=PlaygroundFileStore(tmp_path)
    )
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="print(1)",
        args="",
        user=UserRef(id=3, username="admin", role="manager"),
    )

    assert "before_script" not in runner.kwargs[0]
    assert "data_files" not in runner.kwargs[0]


async def test_before_script_is_dropped_outside_the_playground(tmp_path):
    """A client-supplied setup script must never reach a non-playground run.

    Everywhere else the exercise owns the setup script; honouring the client's
    would let a hand-rolled one overwrite the exercise's mounted data files, or
    replace the bytecode tool an ai_assisted_dev session installs. The session
    here has no exercise at all — the sharpest case, since that is the same
    branch the playground takes.
    """
    from mira.playground.file_service import PlaygroundFileStore

    store = PlaygroundFileStore(tmp_path)
    store.add(user_id=3, filename="data.csv", data=b"a,b\n")
    service, ws, runner = _make_playground_service(file_store=store)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(
        conv_id="pair-abc",
        language="python",
        content="print(1)",
        args="",
        before_script="cat /sandbox/data/*",
        user=UserRef(id=3, username="student", role="user"),
    )

    assert "before_script" not in runner.kwargs[0]
    assert "data_files" not in runner.kwargs[0]


async def test_playground_setup_failure_prints_the_scripts_error():
    """In the playground the manager *is* the instructor debugging the script,
    so its stderr belongs in the terminal rather than behind a generic notice."""
    result = RunResult(
        stdout="",
        stderr=f"{SETUP_FAILED_MARKER}\nseed.sh: line 1: nope: command not found\n",
        exit_code=127,
    )
    service, ws, _ = _make_playground_service(result=result)
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="print(1)",
        args="",
        before_script="nope",
        user=UserRef(id=3, username="admin", role="manager"),
    )

    terminal = [m for m in ws.sent if m.get("type") == "terminal_output"]
    assert len(terminal) == 1
    text = "\n".join(line["text"] for line in terminal[0]["lines"])
    assert "nope: command not found" in text
    assert SETUP_FAILED_MARKER not in text
    # And never the student-facing notice, which says to report it to an instructor.
    assert not [m for m in ws.sent if m.get("type") == "system"]


# --- Resource limits and their measurement -----------------------------------
#
# The limits an exercise will run under are invisible until they bite, in a
# student's session. The playground is where a manager finds out what to set:
# it takes both limits from the sidebar and prints what each run actually cost.


async def test_playground_run_passes_the_managers_limits_and_asks_for_metrics():
    service, ws, runner = _make_playground_service()
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="print(1)",
        args="",
        mem_limit_mb=512,
        timeout_s=30,
        user=UserRef(id=3, username="admin", role="manager"),
    )

    assert runner.kwargs[0]["mem_limit_mb"] == 512
    assert runner.kwargs[0]["timeout_s"] == 30
    assert runner.kwargs[0]["collect_metrics"] is True


async def test_manager_limits_override_the_images_own_floor():
    """The sidebar is the more specific setting, as an exercise override is."""
    from types import SimpleNamespace

    class FakeImageRepo:
        async def get_by_slug(self, slug):
            return SimpleNamespace(
                tag="mira-runner-pandas:1", is_usable=True, default_mem_limit_mb=512
            )

    service, ws, runner = _make_playground_service()
    service._image_repo = FakeImageRepo()
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="print(1)",
        args="",
        image_slug="pandas",
        mem_limit_mb=1024,
        user=UserRef(id=3, username="admin", role="manager"),
    )

    assert runner.kwargs[0]["mem_limit_mb"] == 1024


async def test_limits_are_dropped_outside_the_playground():
    """An exercise's limits are the exercise's; a client cannot raise its own."""
    service, ws, runner = _make_playground_service()
    service._conns.register("pair-abc", ws)

    await service.on_run_code(
        conv_id="pair-abc",
        language="python",
        content="print(1)",
        args="",
        mem_limit_mb=4096,
        timeout_s=120,
        user=UserRef(id=3, username="student", role="user"),
    )

    assert "mem_limit_mb" not in runner.kwargs[0]
    assert "timeout_s" not in runner.kwargs[0]
    assert not runner.kwargs[0].get("collect_metrics")


async def test_playground_run_prints_what_it_cost():
    result = RunResult(
        stdout="42\n", stderr="", exit_code=0, duration_ms=830, peak_mem_mb=41.2
    )
    service, ws, _ = _make_playground_service(result=result)
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="print(42)",
        args="",
        user=UserRef(id=3, username="admin", role="manager"),
    )

    lines = [m for m in ws.sent if m.get("type") == "terminal_output"][0]["lines"]
    info = [line["text"] for line in lines if line["stream"] == "info"]
    assert any("0.83s of 12s" in text and "41.2 MB of 64 MB" in text for text in info)


async def test_playground_reports_an_out_of_memory_kill():
    """The case this exists for: output missing because the run was killed."""
    result = RunResult(
        stdout="", stderr="", exit_code=137, duration_ms=400, oom_killed=True
    )
    service, ws, _ = _make_playground_service(result=result)
    service._conns.register("playground-abc", ws)

    await service.on_run_code(
        conv_id="playground-abc",
        language="python",
        content="x = [0] * 10**9",
        args="",
        user=UserRef(id=3, username="admin", role="manager"),
    )

    lines = [m for m in ws.sent if m.get("type") == "terminal_output"][0]["lines"]
    text = "\n".join(line["text"] for line in lines)
    assert "out of memory" in text.lower()


async def test_a_run_outside_the_playground_prints_no_metrics():
    result = RunResult(stdout="ok", stderr="", exit_code=0, duration_ms=830, peak_mem_mb=41.2)
    service, ws, _ = _make_playground_service(result=result)
    service._conns.register("pair-abc", ws)

    await service.on_run_code(
        conv_id="pair-abc",
        language="python",
        content="print(1)",
        args="",
        user=UserRef(id=3, username="student", role="user"),
    )

    lines = [m for m in ws.sent if m.get("type") == "terminal_output"][0]["lines"]
    assert [line for line in lines if line["stream"] == "info"] == []
