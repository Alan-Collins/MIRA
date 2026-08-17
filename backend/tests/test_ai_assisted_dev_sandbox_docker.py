"""The ``ai_assisted_dev`` tool install, against a real sandbox container.

Every other test of this path asserts on the *text* of the composed setup
script, which is exactly how the install shipped writing to `/work` and
`/usr/local/bin` — two paths that read perfectly in a string assertion and are
both unwritable by the `nobody` the runner actually runs as. The setup script
failed, so no tool existed, so every check failed for a reason that had nothing
to do with the check.

So these tests run the composed script in a container and ask the only questions
that matter: is the tool invokable, and is its source gone.

Requires Docker and the mira-runner:1 image (see test_docker_runner.py).
"""

from __future__ import annotations

import pytest

from mira.execution.aidev_checks import (
    build_check_script,
    generate_marker,
    parse_check_output,
)
from mira.execution.aidev_sandbox import compose_before_script
from mira.execution.types import is_setup_failure


def _docker_available() -> bool:
    try:
        import docker

        client = docker.from_env()
        client.images.get("mira-runner:1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _docker_available(),
    reason="Docker not available or mira-runner:1 image not built",
)

CONTRACT = "seqstat <file>"
# Prints its argument count, so a probe can tell "the tool ran" from "something
# else printed". The marker string is what the source-concealment tests grep for.
SOLUTION = (
    "import sys\n"
    "SECRET_IMPLEMENTATION = 'do not leak'\n"
    "print(len(sys.argv) - 1)\n"
)


def _runner():
    from mira.execution.docker_runner import DockerCodeRunner

    return DockerCodeRunner(image="mira-runner:1")


async def _probe(script: str, before: str | None = None):
    """Run a bash probe under the composed setup, as a student's probe does."""
    return await _runner().run(
        script,
        "bash",
        "",
        before_script=(
            before if before is not None
            else compose_before_script(None, SOLUTION, CONTRACT)
        ),
    )


async def test_setup_script_succeeds_in_the_sandbox() -> None:
    """The failure everything else was downstream of."""
    result = await _probe("echo probed")
    assert not is_setup_failure(result), result.stderr
    assert result.stdout.strip() == "probed"


async def test_the_tool_is_invokable_by_its_contract_name() -> None:
    result = await _probe("seqstat a b c")
    assert not is_setup_failure(result), result.stderr
    assert result.stdout.strip() == "3"


async def test_the_tool_source_is_not_readable() -> None:
    """Bytecode only: the identifier survives in the .pyc, the source file does not."""
    result = await _probe(
        "for f in $(command -v seqstat) /sandbox/bin/solution.py; do\n"
        "  test -f \"$f\" && grep -l 'SECRET_IMPLEMENTATION = ' \"$f\"\n"
        "done\n"
        "echo done"
    )
    assert not is_setup_failure(result), result.stderr
    assert "SECRET_IMPLEMENTATION = " not in result.stdout
    assert result.stdout.strip().endswith("done")


async def test_the_tool_is_importable_as_a_library() -> None:
    """Library mode gets the same concealment for free, via a sourceless import."""
    result = await _probe("python3 -c 'import solution' && echo imported")
    assert not is_setup_failure(result), result.stderr
    assert "imported" in result.stdout


async def test_the_exercise_setup_script_still_runs_and_wins_the_cwd() -> None:
    """A setup script that seeds data files must not be disturbed by the install."""
    before = compose_before_script("echo seeded > input.txt", SOLUTION, CONTRACT)
    result = await _probe("cat input.txt; seqstat input.txt", before)
    assert not is_setup_failure(result), result.stderr
    assert result.stdout.split() == ["seeded", "1"]


async def test_help_output_names_the_tool_not_the_bytecode() -> None:
    """The failure users hit: argparse takes `prog` from argv[0], which used to
    be the bytecode path, so an obedient persona still documented a command
    called `solution.pyc` — and the code surface reported it faithfully."""
    solution = (
        "import argparse\n"
        "p = argparse.ArgumentParser(description='Summarise a file.')\n"
        "p.add_argument('path')\n"
        "p.parse_args()\n"
    )
    result = await _probe(
        "seqstat --help", compose_before_script(None, solution, CONTRACT)
    )
    assert not is_setup_failure(result), result.stderr
    assert "usage: seqstat" in result.stdout
    assert "solution.pyc" not in result.stdout


async def test_a_usage_error_names_the_tool_too() -> None:
    """argparse writes its own usage line on a bad invocation, and the student
    meets that one long before they think to run --help."""
    solution = (
        "import argparse\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('path')\n"
        "p.parse_args()\n"
    )
    result = await _probe(
        "seqstat; true", compose_before_script(None, solution, CONTRACT)
    )
    assert not is_setup_failure(result), result.stderr
    assert "usage: seqstat" in result.stderr
    assert "solution.pyc" not in result.stderr


async def test_a_traceback_shows_the_tool_and_not_the_launcher() -> None:
    """Running the tool from inside Python puts the launcher and two runpy
    frames above the tool's own. A probe's whole job is reading this output, so
    the launcher trims its own plumbing back out."""
    solution = "raise ValueError('kaboom')\n"
    result = await _probe(
        "seqstat; true", compose_before_script(None, solution, CONTRACT)
    )
    assert not is_setup_failure(result), result.stderr
    assert "ValueError: kaboom" in result.stderr
    assert "runpy" not in result.stderr
    assert "_mira_launch" not in result.stderr


async def test_the_tools_own_exit_code_survives_the_launcher() -> None:
    """A probe that branches on the exit status must see the tool's, not the
    launcher's."""
    solution = "import sys\nsys.exit(3)\n"
    result = await _probe(
        "seqstat; echo \"exit=$?\"", compose_before_script(None, solution, CONTRACT)
    )
    assert not is_setup_failure(result), result.stderr
    assert "exit=3" in result.stdout


async def test_checks_run_against_the_installed_tool() -> None:
    """The submission path end to end: check script, markers, parsed verdicts."""
    checks = [
        {"check_uid": "c1", "label": "counts args", "code": 'test "$(seqstat a b)" = "2"'},
        {"check_uid": "c2", "label": "wrong on purpose", "code": 'test "$(seqstat a)" = "9"'},
    ]
    marker = generate_marker()
    result = await _probe(build_check_script(checks, marker))
    assert not is_setup_failure(result), result.stderr
    outcomes = {o.check_uid: o.passed for o in parse_check_output(result.stdout, checks, marker)}
    assert outcomes == {"c1": True, "c2": False}
