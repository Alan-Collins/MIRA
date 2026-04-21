"""SubprocessRunner: tempfile cleanup, stdout/stderr split."""

from __future__ import annotations

import os

import pytest

from aibil.execution.subprocess_runner import SubprocessRunner


async def test_python_stdout() -> None:
    r = SubprocessRunner()
    result = await r.run("print('hello')", "python")
    assert result.stdout.strip() == "hello"
    assert result.stderr == ""
    assert result.exit_code == 0


async def test_stderr_separated_from_stdout() -> None:
    r = SubprocessRunner()
    result = await r.run(
        "import sys\nprint('out'); print('err', file=sys.stderr)",
        "python",
    )
    assert result.stdout.strip() == "out"
    assert result.stderr.strip() == "err"


async def test_bash_with_args() -> None:
    r = SubprocessRunner()
    result = await r.run('echo "$1 $2"', "bash", args="foo bar")
    assert result.stdout.strip() == "foo bar"


async def test_tempdir_cleaned_up() -> None:
    r = SubprocessRunner()
    # Have the script print its cwd so we know where the tempdir was.
    result = await r.run("import os; print(os.getcwd())", "python")
    tmp_path = result.stdout.strip()
    assert tmp_path.startswith("/") and "aibil-" in tmp_path
    assert not os.path.exists(tmp_path), f"tempdir leaked: {tmp_path}"


async def test_timeout() -> None:
    r = SubprocessRunner(timeout_s=0.1)
    result = await r.run("import time; time.sleep(5)", "python")
    assert result.exit_code != 0
    assert "timed out" in result.stderr


async def test_unsupported_language_raises() -> None:
    r = SubprocessRunner()
    with pytest.raises(ValueError):
        await r.run("irrelevant", "ruby")


async def test_python_traceback_uses_solution_filename() -> None:
    """Tracebacks must name the file 'solution.py' to match the UI label."""
    r = SubprocessRunner()
    result = await r.run("raise ValueError('oops')", "python")
    assert "solution.py" in result.stderr
    assert "question.py" not in result.stderr
