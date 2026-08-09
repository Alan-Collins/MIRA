"""Authoring diagnostic: run the checks against a candidate tool.

Until this existed, the only way to find out whether a check worked was to play
the exercise through to a submission — write a brief, get the persona to build
something, submit, and read a pass/fail count that says nothing about which
check was wrong. And a check is not ordinary code: it runs against a tool that
is compiled to bytecode and installed under a name taken from the invocation
contract, so "it works in my shell" proves very little.

The endpoint composes the sandbox exactly as a live submission does, which is
the property worth protecting here — a diagnostic that assembles it *nearly* the
same way would certify checks that then fail in a student's session.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from mira.execution.types import RunResult


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class _MarkerRunner:
    """Answers a check script with each check's verdict, as the real run would.

    Reads the per-run marker out of the script it is handed, so it exercises the
    same marker/parse contract `aidev_checks` uses rather than a fixture of it.
    """

    def __init__(self, verdicts: dict[str, str]):
        self.verdicts = verdicts
        self.scripts: list[str] = []
        self.languages: list[str] = []
        self.kwargs: list[dict] = []

    async def run(self, script: str, language: str, args: str = "", **kwargs):
        self.scripts.append(script)
        self.languages.append(language)
        self.kwargs.append(kwargs)
        # The marker is emitted inside a quoted echo, so strip the quoting before
        # matching — otherwise every check parses as "did not run" and the stub
        # quietly agrees with a broken endpoint.
        marker = next(
            (w for line in script.splitlines() for w in line.replace('"', " ").split()
             if w.startswith("__MIRA_AIDEV_")),
            "",
        )
        assert marker, "no run marker found in the check script"
        body = "".join(
            f"{marker} BEGIN {uid} {status}\nsaid something about {uid}\n{marker} END {uid}\n"
            for uid, status in self.verdicts.items()
        )
        return RunResult(stdout=body, stderr="", exit_code=0)


def _install(client: TestClient, runner):
    original = client.app.state.runner
    client.app.state.runner = runner
    return original


_CANDIDATE = "import sys\nprint(len(sys.argv))\n"


def _body(**overrides) -> dict:
    body = {
        "invocation_contract": "seqstat <file>",
        "candidate_solution": _CANDIDATE,
        "hidden_checks": [
            {"check_uid": "hc_1", "label": "empty file", "code": "seqstat empty.fa"},
            {"check_uid": "hc_2", "label": "blank lines", "code": "seqstat blanks.fa"},
        ],
    }
    body.update(overrides)
    return body


def test_reports_each_check_separately(client: TestClient):
    """The whole point: "3 of 7 failed" is what a student sees, and it is useless
    to the person who has to fix the checks."""
    token = _manager_token(client)
    runner = _MarkerRunner({"hc_1": "PASS", "hc_2": "FAIL"})
    original = _install(client, runner)
    try:
        resp = client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    finally:
        client.app.state.runner = original

    assert resp.status_code == 200, resp.text
    results = resp.json()["results"]
    assert [(r["label"], r["passed"]) for r in results] == [
        ("empty file", True), ("blank lines", False),
    ]
    assert "said something about hc_2" in results[1]["message"]
    assert resp.json()["passed_count"] == 1
    assert resp.json()["total_count"] == 2


def test_installs_the_tool_as_bytecode_under_the_contracted_name(client: TestClient):
    """A check invokes the tool by the contract's command name, and the tool is
    only reachable because the setup script compiles and shims it. Assembling
    that differently here would certify checks that fail in a real session."""
    token = _manager_token(client)
    runner = _MarkerRunner({"hc_1": "PASS", "hc_2": "PASS"})
    original = _install(client, runner)
    try:
        client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    finally:
        client.app.state.runner = original

    before = runner.kwargs[0]["before_script"]
    assert "compileall" in before
    assert "/sandbox/bin/seqstat" in before
    # The source is removed, so a check cannot accidentally read what it is
    # meant to be probing from the outside.
    assert "rm -f" in before
    assert runner.languages[0] == "bash"


def test_runs_the_exercises_own_setup_before_the_tool(client: TestClient):
    token = _manager_token(client)
    runner = _MarkerRunner({"hc_1": "PASS", "hc_2": "PASS"})
    original = _install(client, runner)
    try:
        client.post(
            "/exercises/debug/aidev-checks",
            json=_body(before_script="printf '' > empty.fa"),
            headers=_auth(token),
        )
    finally:
        client.app.state.runner = original

    before = runner.kwargs[0]["before_script"]
    assert before.index("empty.fa") < before.index("compileall")


def test_mounts_a_saved_exercises_data_files(client: TestClient):
    """A check that reads an uploaded file has to be testable; that includes a
    draft, which is where files live before the exercise has been saved."""
    token = _manager_token(client)
    draft = client.post(
        "/exercises/test-draft",
        json={"kind": "ai_assisted_dev", "title": "Draft"},
        headers=_auth(token),
    ).json()["draft_exercise_id"]
    client.post(
        f"/exercises/{draft}/files",
        files={"file": ("input.fa", b">a\nACGT\n", "text/plain")},
        headers=_auth(token),
    )
    runner = _MarkerRunner({"hc_1": "PASS", "hc_2": "PASS"})
    original = _install(client, runner)
    try:
        client.post(
            "/exercises/debug/aidev-checks",
            json=_body(exercise_id=draft),
            headers=_auth(token),
        )
    finally:
        client.app.state.runner = original

    mounted = [name for name, _path in runner.kwargs[0].get("data_files", [])]
    assert mounted == ["input.fa"]


def test_reports_resource_use_like_the_other_diagnostics(client: TestClient):
    token = _manager_token(client)
    runner = _MarkerRunner({"hc_1": "PASS", "hc_2": "PASS"})
    original = _install(client, runner)
    try:
        resp = client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    finally:
        client.app.state.runner = original

    assert resp.json()["resources"] is not None
    assert runner.kwargs[0].get("collect_metrics") is True


class _FixedRunner:
    """Answers with one canned result, whatever it is handed."""

    def __init__(self, result: RunResult):
        self.result = result

    async def run(self, script: str, language: str, args: str = "", **kwargs):
        return self.result


def test_reports_the_setup_scripts_own_output(client: TestClient):
    """`setup_failed` names the culprit but not the cause, and the cause is
    already in hand — the runner captures the setup script's stderr. Withholding
    it left a manager with a warning and no way to act on it."""
    token = _manager_token(client)
    runner = _FixedRunner(RunResult(
        stdout="",
        stderr="mv: cannot stat '*.fna': No such file or directory\n__MIRA_SETUP_FAILED__\n",
        exit_code=1,
    ))
    original = _install(client, runner)
    try:
        resp = client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    finally:
        client.app.state.runner = original

    body = resp.json()
    assert body["setup_failed"] is True
    assert body["exit_code"] == 1
    assert "cannot stat" in body["stderr"]
    # The marker is MIRA's own bookkeeping; showing it would only puzzle.
    assert "__MIRA_SETUP_FAILED__" not in body["stderr"]


def test_reports_output_the_checks_left_unclaimed(client: TestClient):
    """Output printed before the first marker belongs to no check, so the
    per-check messages drop it — which is exactly where a mistake in the check
    script itself (a syntax error, say) announces itself."""
    token = _manager_token(client)
    runner = _FixedRunner(RunResult(
        stdout="/sandbox/script.sh: line 3: unexpected EOF\n", stderr="", exit_code=0
    ))
    original = _install(client, runner)
    try:
        resp = client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    finally:
        client.app.state.runner = original

    assert "unexpected EOF" in resp.json()["stdout"]


def test_reported_output_is_free_of_result_markers(client: TestClient):
    """The markers delimit the output; a manager reading it should see the
    output, not the delimiters."""
    token = _manager_token(client)
    runner = _MarkerRunner({"hc_1": "PASS", "hc_2": "FAIL"})
    original = _install(client, runner)
    try:
        resp = client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    finally:
        client.app.state.runner = original

    stdout = resp.json()["stdout"]
    assert "__MIRA_AIDEV_" not in stdout
    assert "said something about hc_1" in stdout


def test_a_check_that_never_invokes_the_tool_is_refused(client: TestClient):
    """Same floor the save enforces, so the diagnostic cannot bless a check the
    exercise could never be saved with."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/aidev-checks",
        json=_body(hidden_checks=[{"check_uid": "hc_1", "label": "x", "code": "wordcount f"}]),
        headers=_auth(token),
    )
    assert resp.status_code == 422
    assert "seqstat" in resp.json()["detail"]


def test_a_blank_candidate_is_refused(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/aidev-checks",
        json=_body(candidate_solution="   "),
        headers=_auth(token),
    )
    assert resp.status_code == 422


def test_requires_a_manager(client: TestClient):
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers=_auth(mgr),
    )
    token = client.post(
        "/auth/login", json={"username": "regular", "password": "securepass12345"}
    ).json()["token"]
    resp = client.post("/exercises/debug/aidev-checks", json=_body(), headers=_auth(token))
    assert resp.status_code == 403
