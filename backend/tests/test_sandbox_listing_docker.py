"""The sandbox listing probe against the real container.

The probe is only worth anything if it reports the working directory a student
actually gets, so this exercises it end to end: uploaded data files mounted in,
plus whatever ``before_script`` creates. Skipped when Docker is unavailable.
"""

from __future__ import annotations

import pytest

from mira.execution.sandbox_listing import compute_sandbox_listing
from mira.storage.exercise_repository import Exercise


def _docker_available() -> bool:
    try:
        import docker
        docker.from_env().images.get("mira-runner:1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _docker_available(),
    reason="Docker not available or mira-runner:1 image not built",
)


def _runner():
    from mira.execution.docker_runner import DockerCodeRunner
    return DockerCodeRunner(image="mira-runner:1")


def _exercise(before_script: str | None) -> Exercise:
    return Exercise(
        id=1,
        kind="pair_coding",
        title="T",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        before_script=before_script,
    )


class _Store:
    def __init__(self, pairs) -> None:
        self._pairs = pairs

    async def files_for_run(self, exercise_id):
        return list(self._pairs)


async def test_probe_reports_empty_working_directory() -> None:
    files = await compute_sandbox_listing(
        runner=_runner(), exercise=_exercise(None), file_store=None
    )
    assert files == []


async def test_probe_reports_files_created_by_before_script() -> None:
    files = await compute_sandbox_listing(
        runner=_runner(),
        exercise=_exercise("printf 'a,b\\n1,2\\n' > readings.csv\nmkdir -p logs\n"),
        file_store=None,
    )
    names = [f.name for f in files]
    assert "readings.csv" in names
    assert "logs" in names
    # Directories sort ahead of files, and sizes come from the real filesystem.
    assert names.index("logs") < names.index("readings.csv")
    assert next(f for f in files if f.name == "readings.csv").size_bytes == 8
    assert next(f for f in files if f.name == "logs").is_dir


async def test_probe_reports_mounted_data_files(tmp_path) -> None:
    data = tmp_path / "orders.csv"
    data.write_text("id,total\n1,9\n", encoding="utf-8")
    files = await compute_sandbox_listing(
        runner=_runner(),
        exercise=_exercise(None),
        file_store=_Store([("orders.csv", str(data))]),
    )
    assert [f.name for f in files] == ["orders.csv"]
    assert files[0].size_bytes == len("id,total\n1,9\n")


async def test_probe_excludes_the_student_script_itself() -> None:
    """The probe runs from /sandbox, so its own source must not show up."""
    files = await compute_sandbox_listing(
        runner=_runner(), exercise=_exercise("touch present.txt"), file_store=None
    )
    names = [f.name for f in files]
    assert names == ["present.txt"]


async def test_probe_returns_none_when_setup_script_fails() -> None:
    files = await compute_sandbox_listing(
        runner=_runner(),
        exercise=_exercise("echo nope >&2\nexit 3\n"),
        file_store=None,
    )
    assert files is None


async def test_probe_descends_into_nested_directories() -> None:
    """A directory listed with nothing under it reads as empty — so recurse deep
    enough to cover any tree an exercise would realistically seed."""
    files = await compute_sandbox_listing(
        runner=_runner(),
        exercise=_exercise(
            "mkdir -p data/2025/jan\n"
            "echo x > data/2025/jan/sales.csv\n"
            "echo y > data/readme.txt\n"
            "echo z > top.txt\n"
        ),
        file_store=None,
    )
    names = [f.name for f in files]
    assert "data/2025/jan/sales.csv" in names
    assert "data/2025/jan" in names
    assert names == [
        "data",
        "data/2025",
        "data/2025/jan",
        "data/2025/jan/sales.csv",
        "data/readme.txt",
        "top.txt",
    ]
