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
    # before.sh and the student script share /sandbox/data as cwd, so the
    # student reads the file the setup script wrote there.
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


async def test_before_script_exported_env_visible_to_student() -> None:
    # A variable exported by the setup script must be visible in the student
    # process's environment (env-dump/re-import across the setup child).
    result = await _runner().run(
        "import os\nprint(os.environ.get('SEED_TOKEN', 'MISSING'))\n",
        "python",
        before_script="export SEED_TOKEN=hello-123\n",
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "hello-123"


async def test_sandbox_bin_is_writable_and_executable() -> None:
    # The one place a setup script can install a command. Both halves matter and
    # neither is obvious: every root-owned dir is read-only to `nobody`, and the
    # tmpfs mounts that ARE writable are mounted noexec, so a shim written there
    # is refused at invocation with a bare "Permission denied".
    result = await _runner().run(
        "greet\n",
        "bash",
        before_script=(
            "printf '#!/bin/sh\\necho installed\\n' > /sandbox/bin/greet\n"
            "chmod 0755 /sandbox/bin/greet\n"
            'export PATH="/sandbox/bin:$PATH"\n'
        ),
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "installed"


async def test_sandbox_bin_is_outside_the_working_directory() -> None:
    # Anything installed there must not turn up in the student's file listing.
    result = await _runner().run(
        "ls -a\n", "bash", before_script="touch /sandbox/bin/tool\n"
    )
    assert result.exit_code == 0, result.stderr
    assert "tool" not in result.stdout.split()


async def test_before_script_exit_zero_does_not_skip_student() -> None:
    # A setup script that ends in `exit 0` must NOT silently swallow the student
    # run: because setup is sourced in a child sh, the exit kills only the child.
    result = await _runner().run(
        "print('STUDENT-RAN')\n",
        "python",
        before_script="touch marker\nexit 0\n",
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "STUDENT-RAN"


async def test_before_script_runs_with_bash_for_bash_exercise() -> None:
    result = await _runner().run(
        "cat data/seed.txt\n",
        "bash",
        before_script="mkdir -p data && echo ok > data/seed.txt\n",
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == "ok"


async def test_before_script_supports_bash_brace_expansion() -> None:
    # The setup script runs under bash (not POSIX sh/dash), so bashisms like
    # brace expansion are available for contriving dummy data. dash would treat
    # the brace as a literal filename and this would fail.
    result = await _runner().run(
        "import os\nprint(','.join(sorted(os.listdir('.'))))\n",
        "python",
        before_script="touch file_{a,b,c}.txt\n",
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "file_a.txt,file_b.txt,file_c.txt"


async def test_before_script_bash_array_env_propagates_to_student() -> None:
    # A bash-only construct in setup that exports a var must still reach the
    # student process, proving the env-dump/re-import round-trip works when both
    # the setup child and run.sh run under bash.
    result = await _runner().run(
        "import os\nprint(os.environ.get('JOINED', 'MISSING'))\n",
        "python",
        before_script="arr=(x y z); export JOINED=\"${arr[*]}\"\n",
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "x y z"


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


# ---------------------------------------------------------------------------
# Per-exercise data files
# ---------------------------------------------------------------------------

async def test_data_file_readable_from_student_cwd(tmp_path) -> None:
    f = tmp_path / "data.csv"
    f.write_text("a,b,c\n1,2,3\n")
    result = await _runner().run(
        "print(open('data.csv').read().strip())\n",
        "python",
        data_files=[("data.csv", str(f))],
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "a,b,c\n1,2,3".strip()


async def test_data_file_writes_do_not_persist_across_runs(tmp_path) -> None:
    f = tmp_path / "seed.txt"
    f.write_text("original\n")
    runner = _runner()
    # First run overwrites the mounted file and creates a sibling file.
    first = await runner.run(
        "open('seed.txt','w').write('mutated'); open('scratch.txt','w').write('x'); print('ok')\n",
        "python",
        data_files=[("seed.txt", str(f))],
    )
    assert first.exit_code == 0, first.stderr
    # A fresh run gets a clean copy: the host file is untouched and the scratch
    # file from the previous run is gone (the container was destroyed).
    second = await runner.run(
        "import os; print(open('seed.txt').read().strip(), os.path.exists('scratch.txt'))\n",
        "python",
        data_files=[("seed.txt", str(f))],
    )
    assert second.exit_code == 0, second.stderr
    assert second.stdout.strip() == "original False"
    assert f.read_text() == "original\n"  # host copy never mutated


async def test_before_script_can_use_data_file(tmp_path) -> None:
    f = tmp_path / "in.txt"
    f.write_text("payload\n")
    result = await _runner().run(
        "print(open('out.txt').read().strip())\n",
        "python",
        before_script="tr a-z A-Z < in.txt > out.txt\n",
        data_files=[("in.txt", str(f))],
    )
    assert result.exit_code == 0, result.stderr
    assert result.stdout.strip() == "PAYLOAD"


async def test_mem_limit_override_allows_larger_allocation() -> None:
    # ~120 MB allocation would OOM the default 64 MB cap but fits under 256 MB.
    code = "x = bytearray(120 * 1024 * 1024); print(len(x))\n"
    default = await _runner().run(code, "python")
    assert default.exit_code != 0  # killed under the default cap
    raised = await _runner().run(code, "python", mem_limit_mb=256)
    assert raised.exit_code == 0, raised.stderr
    assert raised.stdout.strip() == str(120 * 1024 * 1024)


# ---------------------------------------------------------------------------
# Resource metrics against a real daemon
# ---------------------------------------------------------------------------

async def test_collect_metrics_reports_a_real_peak_and_duration() -> None:
    result = await _runner().run(
        'print("hi")', "python", mem_limit_mb=256, collect_metrics=True
    )
    assert result.exit_code == 0
    assert result.stdout.strip() == "hi"
    assert result.stderr == "", "the metrics marker leaked into the caller's stderr"
    assert result.peak_mem_mb is not None
    assert 0 < result.peak_mem_mb < 256
    assert result.duration_ms is not None and result.duration_ms > 0


async def test_peak_memory_tracks_what_the_script_actually_allocates() -> None:
    """A run that allocates must report a visibly larger peak than one that doesn't."""
    idle = await _runner().run("x = 1", "python", mem_limit_mb=512, collect_metrics=True)
    hungry = await _runner().run(
        "buf = bytearray(200 * 1024 * 1024)\nprint(len(buf))\n",
        "python",
        mem_limit_mb=512,
        collect_metrics=True,
    )
    assert hungry.exit_code == 0
    assert hungry.peak_mem_mb > idle.peak_mem_mb + 100


async def test_a_run_that_exceeds_its_memory_limit_is_reported_as_oom() -> None:
    """Neither signal is dependable alone, so assert what the report concludes.

    Depending on how far the daemon has torn the container down by the time we
    look, an OOM shows up as exit 137 with the state already gone, or as the
    OOMKilled flag on a container that exited 0 because only a child was killed.
    ``build_resource_report`` takes either.
    """
    from mira.execution.resource_report import build_resource_report

    result = await _runner().run(
        "buf = bytearray(300 * 1024 * 1024)\n",
        "python",
        mem_limit_mb=128,
        collect_metrics=True,
    )
    report = build_resource_report(result, mem_limit_mb=128, timeout_s=None)
    assert report["oom_killed"] is True
    assert any("memory" in w.lower() for w in report["warnings"])


async def test_a_healthy_run_is_not_reported_as_oom() -> None:
    from mira.execution.resource_report import build_resource_report

    result = await _runner().run(
        'print("hi")', "python", mem_limit_mb=256, collect_metrics=True
    )
    report = build_resource_report(result, mem_limit_mb=256, timeout_s=None)
    assert report["oom_killed"] is False
    assert report["warnings"] == []
