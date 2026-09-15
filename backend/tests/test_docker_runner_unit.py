"""DockerCodeRunner unit tests with a fake docker client (no Docker daemon needed).

Covers the container-creation kwargs (sandbox hardening), the timeout/kill
error path, and run.sh argument quoting. Behavior tests that need a real
daemon live in test_docker_runner.py / test_docker_pool.py (Docker-gated).
"""

from __future__ import annotations

import io
import tarfile

import pytest

from mira.execution.docker_runner import DockerCodeRunner

# These tests inject their own fake docker client and assert on what the runner's
# real __init__/start/stop did with it. The Docker-absent stub in conftest would
# replace exactly those methods, so the assertions would be about the stub.
pytestmark = pytest.mark.real_docker_runner


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeContainer:
    def __init__(self, exit_code: int = 0, wait_raises: bool = False,
                 kill_raises: bool = False, stdout: bytes = b"",
                 stderr: bytes = b"") -> None:
        self.exit_code = exit_code
        self.wait_raises = wait_raises
        self.kill_raises = kill_raises
        self.stdout = stdout
        self.stderr = stderr
        self.put_archive_calls: list[tuple[str, bytes]] = []
        self.started = False
        self.killed = False
        self.removed = False
        self.wait_timeout = None

    def put_archive(self, path: str, data) -> None:
        raw = data.read() if hasattr(data, "read") else bytes(data)
        self.put_archive_calls.append((path, raw))

    def start(self) -> None:
        self.started = True

    def wait(self, timeout=None):
        self.wait_timeout = timeout
        if self.wait_raises:
            raise Exception("read timed out")
        return {"StatusCode": self.exit_code}

    def kill(self) -> None:
        self.killed = True
        if self.kill_raises:
            raise Exception("container already exited")

    def logs(self, stdout=False, stderr=False) -> bytes:
        return self.stdout if stdout else self.stderr

    def remove(self, force=False) -> None:
        self.removed = True


class FakeContainers:
    def __init__(self, container: FakeContainer) -> None:
        self._container = container
        self.create_kwargs: dict | None = None

    def create(self, image, **kwargs):
        self.create_kwargs = {"image": image, **kwargs}
        return self._container

    def list(self, all=False, filters=None):
        return []


class FakeClient:
    def __init__(self, container: FakeContainer) -> None:
        self.containers = FakeContainers(container)


@pytest.fixture
def fake_container():
    return FakeContainer()


@pytest.fixture
def runner(monkeypatch, fake_container):
    client = FakeClient(fake_container)
    monkeypatch.setattr(
        "mira.execution.docker_runner.docker.from_env", lambda: client
    )
    r = DockerCodeRunner(image="mira-runner:1")
    # conftest's session-scoped stub replaces DockerCodeRunner.__init__ with a
    # MagicMock client when the Docker daemon is unreachable; force the fake
    # client either way so these tests are independent of daemon availability.
    r._client = client
    return r


def _extract_tar(data: bytes) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for member in tar.getmembers():
            if member.isfile():
                out[member.name] = tar.extractfile(member).read()
            else:
                out[member.name] = b""
    return out


# ---------------------------------------------------------------------------
# Container creation kwargs (W9 hardening)
# ---------------------------------------------------------------------------

async def test_create_container_drops_all_capabilities(runner) -> None:
    await runner._create_idle_container()
    kwargs = runner._client.containers.create_kwargs
    assert kwargs["cap_drop"] == ["ALL"]


async def test_create_container_sets_no_new_privileges(runner) -> None:
    await runner._create_idle_container()
    kwargs = runner._client.containers.create_kwargs
    assert kwargs["security_opt"] == ["no-new-privileges"]


async def test_create_container_bounds_writable_dirs_with_tmpfs(runner) -> None:
    await runner._create_idle_container()
    kwargs = runner._client.containers.create_kwargs
    tmpfs = kwargs["tmpfs"]
    assert "size=16m" in tmpfs["/tmp"]
    assert "size=16m" in tmpfs["/var/tmp"]


async def test_create_container_command_runs_from_sandbox(runner) -> None:
    """tmpfs at /tmp obscures injected files, so run.sh must live elsewhere."""
    await runner._create_idle_container()
    kwargs = runner._client.containers.create_kwargs
    assert kwargs["command"] == ["bash", "/sandbox/run.sh"]


async def test_create_container_keeps_existing_limits(runner) -> None:
    await runner._create_idle_container()
    kwargs = runner._client.containers.create_kwargs
    assert kwargs["network_disabled"] is True
    assert kwargs["mem_limit"] == "64m"
    assert kwargs["pids_limit"] == 32
    assert kwargs["user"] == "nobody"


# ---------------------------------------------------------------------------
# Script injection and argument quoting
# ---------------------------------------------------------------------------

async def test_scripts_injected_into_sandbox_dir(runner, fake_container) -> None:
    result = await runner.run('print("hi")', "python")
    assert result.exit_code == 0
    path, data = fake_container.put_archive_calls[0]
    assert path == "/"
    files = _extract_tar(data)
    assert "sandbox/script.py" in files
    assert "sandbox/run.sh" in files
    assert b"python3 /sandbox/script.py" in files["sandbox/run.sh"]


async def test_args_with_quoted_spaces_become_single_arg(runner, fake_container) -> None:
    await runner.run('print("hi")', "python", args='--name "Alan C"')
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert "--name 'Alan C'" in run_sh


async def test_args_shell_metacharacters_are_quoted(runner, fake_container) -> None:
    await runner.run('print("hi")', "python", args="$(reboot); echo")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert "'$(reboot);'" in run_sh
    assert "$(reboot); echo\n" not in run_sh


async def test_args_unbalanced_quotes_return_friendly_error(runner, fake_container) -> None:
    result = await runner.run('print("hi")', "python", args='"unbalanced')
    assert result.exit_code == 1
    assert "argument" in result.stderr.lower()
    assert fake_container.put_archive_calls == []


# ---------------------------------------------------------------------------
# before_script (sandbox setup) assembly
# ---------------------------------------------------------------------------

async def test_before_script_injected_as_before_sh(runner, fake_container) -> None:
    await runner.run('print("hi")', "python", before_script="mkdir data\n")
    _, data = fake_container.put_archive_calls[0]
    files = _extract_tar(data)
    assert files["sandbox/before.sh"] == b"mkdir data\n"


async def test_run_sh_chains_before_script_before_student_script(runner, fake_container) -> None:
    await runner.run('print("hi")', "python", before_script="mkdir data\n")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    # before.sh runs first, sourced in a child bash regardless of the exercise language
    before_pos = run_sh.find("/sandbox/before.sh")
    script_pos = run_sh.find("python3 /sandbox/script.py")
    assert before_pos != -1 and script_pos != -1
    assert before_pos < script_pos
    assert "bash -c" in run_sh
    assert ". /sandbox/before.sh" in run_sh


async def test_before_script_runs_in_child_shell_so_stray_exit_cannot_skip_student(
    runner, fake_container
) -> None:
    """Setup is sourced inside `bash -c`, not into run.sh, so an `exit` in the
    setup script kills only the child and can never silently skip the student
    script (which would otherwise report a bogus empty success)."""
    await runner.run('print("hi")', "python", before_script="exit 0\n")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert "bash -c" in run_sh
    # The student command is still reachable after the setup child returns.
    assert run_sh.index("python3 /sandbox/script.py") > run_sh.index("bash -c")


async def test_before_script_exported_env_propagates_to_student(runner, fake_container) -> None:
    """Vars exported by setup must reach the student process: run.sh dumps the
    setup child's exported env and re-imports it before exec'ing the student."""
    await runner.run('print("hi")', "python", before_script="export FOO=bar\n")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert "export -p" in run_sh
    source_pos = run_sh.rfind(". /tmp/.mira_env")
    student_pos = run_sh.find("python3 /sandbox/script.py")
    assert source_pos != -1
    # The env dump is sourced before the student script runs.
    assert source_pos < student_pos


async def test_run_sh_emits_setup_marker_and_stops_on_before_failure(runner, fake_container) -> None:
    from mira.execution.docker_runner import SETUP_FAILED_MARKER

    await runner.run('print("hi")', "python", before_script="exit 3\n")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert SETUP_FAILED_MARKER in run_sh
    # On nonzero setup exit the student script must not run (guarded, not exec'd first)
    assert run_sh.index(SETUP_FAILED_MARKER) < run_sh.index("python3 /sandbox/script.py")


async def test_no_before_script_omits_before_sh(runner, fake_container) -> None:
    await runner.run('print("hi")', "python")
    _, data = fake_container.put_archive_calls[0]
    files = _extract_tar(data)
    assert "sandbox/before.sh" not in files
    assert "/sandbox/before.sh" not in files["sandbox/run.sh"].decode()


def test_is_setup_failure_detects_marker() -> None:
    from mira.execution.docker_runner import SETUP_FAILED_MARKER, is_setup_failure
    from mira.execution.types import RunResult

    failed = RunResult(stdout="", stderr=f"boom\n{SETUP_FAILED_MARKER}\n", exit_code=3)
    assert is_setup_failure(failed) is True
    assert is_setup_failure(RunResult(stdout="", stderr="oops", exit_code=1)) is False


def test_strip_setup_marker_removes_marker_line() -> None:
    from mira.execution.docker_runner import SETUP_FAILED_MARKER, strip_setup_marker

    text = f"setup stderr line\n{SETUP_FAILED_MARKER}\n"
    assert strip_setup_marker(text) == "setup stderr line\n"


# ---------------------------------------------------------------------------
# Per-exercise data files
# ---------------------------------------------------------------------------

async def test_data_files_injected_into_sandbox_data(runner, fake_container, tmp_path) -> None:
    f = tmp_path / "data.csv"
    f.write_bytes(b"a,b\n1,2\n")
    await runner.run('print("hi")', "python", data_files=[("data.csv", str(f))])
    _, data = fake_container.put_archive_calls[0]
    files = _extract_tar(data)
    assert files["sandbox/data/data.csv"] == b"a,b\n1,2\n"


async def test_data_dir_present_even_without_files(runner, fake_container) -> None:
    await runner.run('print("hi")', "python")
    _, data = fake_container.put_archive_calls[0]
    assert "sandbox/data" in _extract_tar(data)


async def test_student_code_runs_from_data_dir(runner, fake_container) -> None:
    await runner.run('print("hi")', "python")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert "cd /sandbox/data\n" in run_sh
    # The cd happens before the student script is exec'd.
    assert run_sh.index("cd /sandbox/data") < run_sh.index("python3 /sandbox/script.py")


async def test_before_script_shares_data_dir_cwd_with_student(runner, fake_container) -> None:
    """before.sh must run in /sandbox/data so files it seeds are visible to the student."""
    await runner.run('print("hi")', "python", before_script="echo seed > in.txt\n")
    _, data = fake_container.put_archive_calls[0]
    run_sh = _extract_tar(data)["sandbox/run.sh"].decode()
    assert run_sh.index("cd /sandbox/data") < run_sh.index("/sandbox/before.sh")


async def test_data_files_are_world_read_write(runner, fake_container, tmp_path) -> None:
    f = tmp_path / "data.csv"
    f.write_bytes(b"x")
    await runner.run('print("hi")', "python", data_files=[("data.csv", str(f))])
    _, data = fake_container.put_archive_calls[0]
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        member = tar.getmember("sandbox/data/data.csv")
    # Readable and writable by 'other' (the nobody user gets a writable copy).
    assert member.mode & 0o004
    assert member.mode & 0o002


async def test_data_files_coexist_with_before_script(runner, fake_container, tmp_path) -> None:
    f = tmp_path / "data.csv"
    f.write_bytes(b"x")
    await runner.run(
        'print("hi")', "python",
        before_script="echo setup\n", data_files=[("data.csv", str(f))],
    )
    _, data = fake_container.put_archive_calls[0]
    files = _extract_tar(data)
    assert "sandbox/data/data.csv" in files
    assert "sandbox/before.sh" in files


# ---------------------------------------------------------------------------
# Per-exercise resource overrides
# ---------------------------------------------------------------------------

async def test_mem_limit_override_creates_dedicated_container(runner) -> None:
    await runner.run('print("hi")', "python", mem_limit_mb=512)
    kwargs = runner._client.containers.create_kwargs
    assert kwargs["mem_limit"] == "512m"
    assert kwargs["memswap_limit"] == "512m"


async def test_timeout_override_passed_to_wait(runner, fake_container) -> None:
    await runner.run('print("hi")', "python", timeout_s=45)
    assert fake_container.wait_timeout == 45


async def test_default_timeout_when_no_override(runner, fake_container) -> None:
    from mira.execution.docker_runner import _TIMEOUT_S
    await runner.run('print("hi")', "python")
    assert fake_container.wait_timeout == _TIMEOUT_S


# ---------------------------------------------------------------------------
# Timeout path
# ---------------------------------------------------------------------------

async def test_timeout_reports_timed_out_when_kill_succeeds(runner) -> None:
    container = FakeContainer(wait_raises=True)
    result = runner._run_in_container(container, "code", "script.py", "python3", [])
    assert result.stderr == "Execution timed out."
    assert container.killed
    assert container.removed


async def test_timeout_reports_timed_out_even_when_kill_raises(runner) -> None:
    """A container that exits between wait-timeout and kill must not surface a runner error."""
    container = FakeContainer(wait_raises=True, kill_raises=True)
    result = runner._run_in_container(container, "code", "script.py", "python3", [])
    assert result.stderr == "Execution timed out."
    assert result.exit_code == 1
    assert container.removed


# ---------------------------------------------------------------------------
# Pool ownership: sibling pools in one process must not reap each other
# ---------------------------------------------------------------------------

class _LabelledContainer(FakeContainer):
    """A container that remembers its labels and can 404 on remove (already gone)."""

    def __init__(self, labels: dict, remove_raises: bool = False) -> None:
        super().__init__()
        self.labels = labels
        self._remove_raises = remove_raises
        self.short_id = "deadbeef"

    def remove(self, force=False) -> None:
        if self._remove_raises:
            import docker.errors
            raise docker.errors.NotFound("No such container")
        self.removed = True


class _ReapClient:
    """Fake client whose container list is controllable, for reap tests."""

    def __init__(self, existing: list) -> None:
        self.containers = self
        self._existing = existing
        self.created: list = []

    def list(self, all=False, filters=None):
        return list(self._existing)

    def create(self, image, **kwargs):
        c = _LabelledContainer(kwargs.get("labels", {}))
        self.created.append(c)
        return c


def _make_runner(monkeypatch, client):
    monkeypatch.setattr(
        "mira.execution.docker_runner.docker.from_env", lambda: client
    )
    r = DockerCodeRunner(image="mira-runner:1", max_concurrent=1)
    r._client = client
    return r


async def test_reap_skips_containers_owned_by_this_process(monkeypatch) -> None:
    """A second pool starting must not destroy a live sibling pool's containers.

    Two apps in one process (the test suite does exactly this) both label their
    containers ``mira-runner=1``; reaping on that label alone kills the sibling's
    pool and its later stop() then 404s.
    """
    from mira.execution.docker_runner import _OWNER_LABEL, _PROCESS_ID

    mine = _LabelledContainer({"mira-runner": "1", _OWNER_LABEL: _PROCESS_ID})
    stale = _LabelledContainer({"mira-runner": "1", _OWNER_LABEL: "some-dead-process"})
    client = _ReapClient([mine, stale])
    runner = _make_runner(monkeypatch, client)

    runner._reap_orphans()

    assert not mine.removed, "reaped a container belonging to a live pool in this process"
    assert stale.removed, "failed to reap a container left by a previous process"


async def test_created_containers_carry_the_owner_label(monkeypatch) -> None:
    from mira.execution.docker_runner import _OWNER_LABEL, _PROCESS_ID

    client = _ReapClient([])
    runner = _make_runner(monkeypatch, client)
    container = await runner._create_idle_container()
    assert container.labels[_OWNER_LABEL] == _PROCESS_ID


async def test_stop_removes_this_processes_in_flight_containers(monkeypatch) -> None:
    """Shutdown mid-run must clean up the container that run was using."""
    from mira.execution.docker_runner import _OWNER_LABEL, _PROCESS_ID

    in_flight = _LabelledContainer({_OWNER_LABEL: _PROCESS_ID})
    client = _ReapClient([in_flight])
    runner = _make_runner(monkeypatch, client)

    await runner.stop()

    assert in_flight.removed


async def test_stop_tolerates_an_already_removed_container(monkeypatch) -> None:
    """Shutdown must not error when the container is already gone."""
    from mira.execution.docker_runner import _OWNER_LABEL, _PROCESS_ID

    gone = _LabelledContainer({_OWNER_LABEL: _PROCESS_ID}, remove_raises=True)
    client = _ReapClient([gone])
    runner = _make_runner(monkeypatch, client)

    await runner.stop()  # must not raise


# ---------------------------------------------------------------------------
# Resource metrics (collect_metrics)
# ---------------------------------------------------------------------------

async def test_metrics_are_off_by_default_so_student_runs_are_unchanged(
    runner, fake_container
) -> None:
    result = await runner.run('print("hi")', "python")
    files = _extract_tar(fake_container.put_archive_calls[0][1])
    run_sh = files["sandbox/run.sh"].decode()
    assert "cgroup" not in run_sh
    assert result.peak_mem_mb is None


async def test_collect_metrics_reads_the_cgroup_peak_after_the_student_script(
    runner, fake_container
) -> None:
    from mira.execution.types import METRICS_MARKER

    await runner.run('print("hi")', "python", collect_metrics=True)
    files = _extract_tar(fake_container.put_archive_calls[0][1])
    run_sh = files["sandbox/run.sh"].decode()
    # The peak is only final once the script has finished, so the command must
    # not be exec'd away — run.sh has to survive it to read the cgroup.
    assert "exec python3 /sandbox/script.py" not in run_sh
    assert "python3 /sandbox/script.py" in run_sh
    assert "/sys/fs/cgroup/memory.peak" in run_sh
    assert METRICS_MARKER in run_sh


async def test_collect_metrics_preserves_the_scripts_exit_code(
    monkeypatch, fake_container
) -> None:
    """Instrumenting the run must not swallow a failing exit status."""
    fake_container.exit_code = 3
    client = FakeClient(fake_container)
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1")
    runner._client = client

    result = await runner.run("import sys; sys.exit(3)", "python", collect_metrics=True)

    files = _extract_tar(fake_container.put_archive_calls[0][1])
    run_sh = files["sandbox/run.sh"].decode()
    assert 'exit "$__mira_status"' in run_sh
    assert result.exit_code == 3


async def test_collect_metrics_works_alongside_a_before_script(
    runner, fake_container
) -> None:
    await runner.run("x = 1", "python", before_script="echo setup",
                     collect_metrics=True)
    files = _extract_tar(fake_container.put_archive_calls[0][1])
    run_sh = files["sandbox/run.sh"].decode()
    assert "sandbox/before.sh" in files
    assert "/sys/fs/cgroup/memory.peak" in run_sh


async def test_the_peak_reading_is_parsed_off_stderr_and_stripped(monkeypatch) -> None:
    from mira.execution.types import METRICS_MARKER

    peak_bytes = 268_435_456  # 256 MB
    container = FakeContainer(
        stderr=f"boom\n{METRICS_MARKER}{peak_bytes}\n".encode()
    )
    client = FakeClient(container)
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1")
    runner._client = client

    result = await runner.run("x = 1", "python", collect_metrics=True)

    assert result.peak_mem_mb == 256.0
    assert METRICS_MARKER not in result.stderr
    assert result.stderr.strip() == "boom"


async def test_an_unreadable_cgroup_leaves_the_peak_unknown(monkeypatch) -> None:
    """A kernel without memory.peak must degrade, not fail the run."""
    container = FakeContainer(stdout=b"hi\n", stderr=b"")
    client = FakeClient(container)
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1")
    runner._client = client

    result = await runner.run("x = 1", "python", collect_metrics=True)

    assert result.peak_mem_mb is None
    assert result.exit_code == 0
    assert result.stdout.strip() == "hi"


async def test_run_duration_is_measured_whenever_metrics_are_collected(
    runner
) -> None:
    result = await runner.run("x = 1", "python", collect_metrics=True)
    assert result.duration_ms is not None
    assert result.duration_ms >= 0


async def test_a_timed_out_run_still_reports_how_long_it_ran(monkeypatch) -> None:
    """The run that most needs a runtime figure is the one that hit the limit."""
    container = FakeContainer(wait_raises=True)
    client = FakeClient(container)
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1")
    runner._client = client

    result = await runner.run("while True: pass", "python", timeout_s=5,
                              collect_metrics=True)

    assert "timed out" in result.stderr.lower()
    assert result.duration_ms == 5000
