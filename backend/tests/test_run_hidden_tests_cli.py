"""CLI tests for private pair-coding hidden tests."""

from __future__ import annotations

from pathlib import Path
import importlib.util

from .conftest import seed_users
from mira.execution.types import RunResult
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        self.calls.append((script, language, args))
        stdout = "ok\n"
        for line in script.splitlines():
            if "__MIRA_HIDDEN_OK_" in line:
                tail = line.split("__MIRA_HIDDEN_OK_")[-1]
                token = tail.split("'")[0].split('"')[0]
                stdout = f"ok\n__MIRA_HIDDEN_OK_{token}\n"
        return RunResult(stdout=stdout, stderr="", exit_code=0)

    async def stop(self) -> None:
        pass


def _load_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "run_hidden_tests.py"
    spec = importlib.util.spec_from_file_location("run_hidden_tests", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


async def test_run_hidden_tests_cli_uses_conversation_snapshot_and_persists(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    db_path = tmp_path / "test.sqlite"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("MIRA_JWT_SECRET", "test-secret-for-testing-purposes-only")
    monkeypatch.setenv("MIRA_DB_PATH", str(db_path))

    from mira.config import get_settings

    get_settings.cache_clear()
    repo = SqliteRepository(db_path)
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        exercise = await ExerciseRepository(repo._conn).create(
            kind="pair_coding",
            title="Add",
            hidden_tests="assert add(1, 2) == 3",
        )
        await repo.ensure_session(
            "pair-cli-1",
            kind="pair_coder",
            parent_conv_id=None,
            user_id=1,
        )
        await repo.set_session_exercise("pair-cli-1", exercise.id)
        await repo.save_code_snapshot(
            "pair-cli-1",
            "python",
            "def add(a, b):\n    return a + b",
        )
    finally:
        await repo.close()

    runner = FakeRunner()
    script = _load_script()
    exit_code = await script.run(["--conv-id", "pair-cli-1"], runner=runner)

    assert exit_code == 0
    assert runner.calls[0][1] == "python"
    assert "def add" in runner.calls[0][0]
    assert "assert add" in runner.calls[0][0]
    out = capsys.readouterr().out
    assert "Hidden tests passed" in out

    repo = SqliteRepository(db_path)
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        runs = await EvidenceRepository(repo._conn).list_hidden_test_runs(conv_id="pair-cli-1")
    finally:
        await repo.close()
        get_settings.cache_clear()
    assert len(runs) == 1
    assert runs[0].status == "passed"
