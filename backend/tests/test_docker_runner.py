"""DockerCodeRunner: sandboxed execution tests.

Requires Docker to be available. Tests are skipped automatically if the Docker
daemon is unreachable or the mira-runner:1 image is not built.

Build the image first:
    docker build -t mira-runner:1 backend/docker/mira-runner/
"""

from __future__ import annotations

import pytest

# ---------------------------------------------------------------------------
# Skip guard — skip entire module if Docker or the image is absent
# ---------------------------------------------------------------------------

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _runner():
    from mira.execution.docker_runner import DockerCodeRunner
    return DockerCodeRunner(image="mira-runner:1")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

async def test_docker_runner_executes_python() -> None:
    result = await _runner().run('print("hello")', "python")
    assert result.stdout.strip() == "hello"
    assert result.stderr == ""
    assert result.exit_code == 0


async def test_docker_runner_executes_bash() -> None:
    result = await _runner().run('echo "hi"', "bash")
    assert result.stdout.strip() == "hi"
    assert result.exit_code == 0


async def test_docker_runner_stderr_separated() -> None:
    result = await _runner().run(
        "import sys\nprint('out')\nprint('err', file=sys.stderr)",
        "python",
    )
    assert result.stdout.strip() == "out"
    assert result.stderr.strip() == "err"


async def test_docker_runner_unsupported_language() -> None:
    result = await _runner().run("irrelevant", "ruby")
    assert result.exit_code == 1
    assert "Unsupported language" in result.stderr


async def test_docker_runner_timeout() -> None:
    result = await _runner().run("import time; time.sleep(999)", "python")
    assert result.exit_code != 0
    assert "timed out" in result.stderr.lower() or "timed out" in result.stdout.lower()


async def test_docker_runner_no_network() -> None:
    # wget and curl both absent from the slim image; if present, DNS fails.
    # Either way, the script must not succeed — confirm by checking exit code or
    # that no external content was fetched.
    result = await _runner().run(
        "import urllib.request\n"
        "try:\n"
        "    urllib.request.urlopen('http://example.com', timeout=3)\n"
        "    print('connected')\n"
        "except Exception as e:\n"
        "    print('blocked:', e)\n",
        "python",
    )
    assert "connected" not in result.stdout
    assert "blocked" in result.stdout


async def test_docker_runner_memory_limit() -> None:
    # Allocate well over 64 MB — container should be OOM-killed (non-zero exit).
    result = await _runner().run(
        "data = bytearray(128 * 1024 * 1024)  # 128 MB\nprint('done')\n",
        "python",
    )
    assert result.exit_code != 0 or "done" not in result.stdout


async def test_docker_runner_disk_writes_bounded_by_tmpfs() -> None:
    # /tmp is a 16 MB tmpfs; writing 32 MB must fail (ENOSPC) rather than
    # filling the container's writable layer.
    result = await _runner().run(
        "with open('/tmp/fill', 'wb') as f:\n"
        "    f.write(b'x' * (32 * 1024 * 1024))\n"
        "print('wrote')\n",
        "python",
    )
    assert result.exit_code != 0
    assert "wrote" not in result.stdout


async def test_docker_runner_args_quoted_spaces_single_arg() -> None:
    result = await _runner().run(
        "import sys\nprint(sys.argv[1:])\n",
        "python",
        args='--name "Alan C"',
    )
    assert result.stdout.strip() == "['--name', 'Alan C']"


async def test_docker_runner_container_removed_after_run() -> None:
    import docker
    client = docker.from_env()
    runner = _runner()
    await runner.run('print("ok")', "python")
    containers = client.containers.list(
        all=True, filters={"label": "mira-runner=1"}
    )
    assert containers == [], f"Leaked containers: {containers}"


# ---------------------------------------------------------------------------
# before_script (sandbox setup)
# ---------------------------------------------------------------------------

async def test_before_script_seeds_file_visible_to_student_script() -> None:
    # before.sh runs in the workdir (/tmp); the student script reads what it wrote.
    result = await _runner().run(
        "print(open('in.txt').read().strip())\n",
        "python",
        before_script="echo seeded > in.txt\n",
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == "seeded"


async def test_before_script_stdout_discarded_on_success() -> None:
    result = await _runner().run(
        "print('student-output')\n",
        "python",
        before_script="echo SETUP-CHATTER\n",
    )
    assert result.exit_code == 0
    assert "SETUP-CHATTER" not in result.stdout
    assert result.stdout.strip() == "student-output"


async def test_before_script_failure_marks_setup_and_skips_student_script() -> None:
    from mira.execution.types import SETUP_FAILED_MARKER, is_setup_failure

    result = await _runner().run(
        "print('STUDENT-RAN')\n",
        "python",
        before_script="echo 'permission denied' 1>&2\nexit 7\n",
    )
    assert result.exit_code == 7
    assert is_setup_failure(result)
    assert SETUP_FAILED_MARKER in result.stderr
    # The student script must not run when setup fails.
    assert "STUDENT-RAN" not in result.stdout
    # Setup stderr is surfaced (for server-side logging), only on failure.
    assert "permission denied" in result.stderr


async def test_before_script_runs_with_sh_for_bash_exercise() -> None:
    result = await _runner().run(
        "cat data/seed.txt\n",
        "bash",
        before_script="mkdir -p data && echo ok > data/seed.txt\n",
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == "ok"


async def test_before_script_container_removed_after_setup_failure() -> None:
    import docker
    client = docker.from_env()
    await _runner().run("print('x')\n", "python", before_script="exit 1\n")
    containers = client.containers.list(
        all=True, filters={"label": "mira-runner=1"}
    )
    assert containers == [], f"Leaked containers after setup failure: {containers}"


async def test_docker_runner_container_removed_after_timeout() -> None:
    import docker
    client = docker.from_env()
    runner = _runner()
    await runner.run("import time; time.sleep(999)", "python")
    containers = client.containers.list(
        all=True, filters={"label": "mira-runner=1"}
    )
    assert containers == [], f"Leaked containers after timeout: {containers}"
