"""Shared pytest fixtures."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient


TEST_ADMIN_PASSWORD = "StrongAdminPass1"


async def app_uid(client, username: str, role: str = "user") -> int:
    """Resolve (create-if-absent, via the running app) a username to its users.id.

    For client/route tests that seed FK-keyed rows for a user who isn't otherwise
    created through the auth API.
    """
    user_repo = client.app.state.user_repo
    user = await user_repo.get_by_username(username)
    if user is None:
        user = await user_repo.create_user(username, "securepass12345", role)
    return user.id


# The scope a student-reachable exercise needs to save without ceremony. It has
# to belong to a course run, or every criterion resolution early-returns and the
# student banks no evidence from it (see `_publish_guard_error`); and one that
# targets no objective needs `confirm_untargeted` (see
# `_untargeted_confirmation_detail`). Most tests create an `available`
# exercise as scaffolding for testing something else entirely, so this gives them
# the minimum valid scope in one call rather than fifteen lines of course setup
# each.
PUBLISHABLE_OBJECTIVE_SLUG = "publishable-objective"


def publishable_scope(client: TestClient, token: str) -> dict:
    """Create (idempotently) a course run + module + objective an exercise can be
    published against, and return the ids an exercise payload needs.

    Idempotent because the per-test database reset means most callers create it
    fresh, but a module that already built its own course must not get a second
    one: a duplicate slug answers 4xx, and the existing run is then looked up and
    reused.
    """
    headers = {"Authorization": f"Bearer {token}"}
    slug = "publishable-run"
    # Read before writing: POSTing a duplicate slug raises IntegrityError inside
    # the app and leaves the write transaction open, which locks the database for
    # every later test's reset.
    existing = client.get(f"/courses/{slug}", headers=headers)
    if existing.status_code < 400:
        body = existing.json()
        modules = body.get("modules") or [{}]
        objectives = body.get("objectives") or []
        return {
            "course_run_id": body["run"]["id"],
            "module_id": modules[0].get("id"),
            "objective_references": [
                {"objective_slug": PUBLISHABLE_OBJECTIVE_SLUG, "criterion_uids": []}
            ] if objectives else [],
        }
    course = client.post(
        "/courses", json={"slug": slug, "title": "Publishable Run"}, headers=headers
    ).json()

    section = client.post(
        f"/courses/{slug}/sections",
        json={"slug": "publishable-unit", "title": "Publishable Unit"},
        headers=headers,
    )
    section_id = section.json()["id"] if section.status_code < 400 else None
    module_id = None
    if section_id is not None:
        module = client.post(
            f"/courses/{slug}/modules",
            json={
                "section_id": section_id,
                "slug": "publishable-module",
                "title": "Publishable Module",
                "position": 1,
            },
            headers=headers,
        )
        if module.status_code < 400:
            module_id = module.json()["id"]
            client.post(
                f"/courses/{slug}/objectives",
                json={
                    "module_id": module_id,
                    "slug": PUBLISHABLE_OBJECTIVE_SLUG,
                    "label": "Publishable objective",
                    "description": "Scope for an exercise students can reach.",
                    "criteria": [{"label": "Student demonstrates the objective"}],
                },
                headers=headers,
            )
    return {
        "course_run_id": course["id"],
        "module_id": module_id,
        "objective_references": [
            {"objective_slug": PUBLISHABLE_OBJECTIVE_SLUG, "criterion_uids": []}
        ],
    }


async def seed_users(conn, *users: tuple[int, str], role: str = "user") -> None:
    """Insert (id, username) rows so A1's user_id foreign keys are satisfiable.

    Used by repo/route unit tests that key sessions/evidence/state by users.id.
    """
    now = datetime.now(timezone.utc).isoformat()
    for uid, username in users:
        await conn.execute(
            "INSERT OR IGNORE INTO users (id, username, hashed_password, role, created_at)"
            " VALUES (?, ?, 'x', ?, ?)",
            (uid, username, role, now),
        )
    await conn.commit()


@pytest.fixture(autouse=True)
def _default_module_section_parenting(monkeypatch):
    """Test-only convenience for the section → module → objective parenting invariant.

    In production a module must belong to a section and an objective to a module (the
    manager API requires both; the DB columns are NOT NULL). Many repo-level unit tests
    predate that and call ``create_module`` / ``create_objective`` without a parent.
    Rather than thread a section through every such test, this autouse fixture wraps the
    two repository methods so an omitted parent is filled with a per-run default
    (a ``__default__`` section / module, created once per run). Tests that exercise
    sections explicitly pass their own ``section_id`` / ``module_id`` and are untouched;
    production callers always pass them, so this branch never runs outside tests.
    """
    from uuid import uuid4

    from mira.storage.course_repository import CourseRepository

    orig_create_module = CourseRepository.create_module
    orig_create_objective = CourseRepository.create_objective

    async def _default_section_id(self: CourseRepository, course_run_id: int) -> int:
        existing = await self.get_section_by_slug(course_run_id, "__default__")
        if existing is not None:
            return existing.id
        section = await self.create_section(
            section_uid=f"sec_{uuid4().hex}",
            course_run_id=course_run_id,
            slug="__default__",
            title="General",
        )
        return section.id

    async def _default_module_id(self: CourseRepository, course_run_id: int) -> int:
        existing = await self.get_module_by_slug(course_run_id, "__default__")
        if existing is not None:
            return existing.id
        section_id = await _default_section_id(self, course_run_id)
        module = await orig_create_module(
            self,
            module_uid=f"mod_{uuid4().hex}",
            course_run_id=course_run_id,
            section_id=section_id,
            slug="__default__",
            title="General",
        )
        return module.id

    async def create_module(self, *, course_run_id, section_id=None, **kwargs):
        if section_id is None:
            section_id = await _default_section_id(self, course_run_id)
        return await orig_create_module(
            self, course_run_id=course_run_id, section_id=section_id, **kwargs
        )

    async def create_objective(self, *, course_run_id, module_id=None, **kwargs):
        if module_id is None:
            module_id = await _default_module_id(self, course_run_id)
        return await orig_create_objective(
            self, course_run_id=course_run_id, module_id=module_id, **kwargs
        )

    monkeypatch.setattr(CourseRepository, "create_module", create_module)
    monkeypatch.setattr(CourseRepository, "create_objective", create_objective)


def _docker_available() -> bool:
    try:
        import docker
        docker.from_env().ping()
        return True
    except Exception:
        return False


_DOCKER_AVAILABLE = _docker_available()


def _real_runner_methods() -> dict:
    """The unpatched DockerCodeRunner methods, captured at import time.

    Read before ``_stub_docker_runner_when_unavailable`` replaces them, so
    ``_unstub_docker_runner_for_marked_tests`` can hand back the genuine ones.
    """
    from mira.execution.docker_runner import DockerCodeRunner

    return {
        name: getattr(DockerCodeRunner, name) for name in ("__init__", "start", "stop")
    }


_REAL_RUNNER_METHODS = _real_runner_methods()


@pytest.fixture(scope="session", autouse=True)
def _stub_docker_runner_when_unavailable():
    """Patch DockerCodeRunner to a no-op shell when Docker is not present.

    Session-scoped: the module-scoped ``client`` fixture runs the app lifespan
    before function-scoped fixtures are set up, so the patch must already be
    active at session start.

    Tests that create the full app via TestClient call the lifespan, which
    constructs the runner (``docker.from_env()``) and probes the image via
    ``runner._client.images.get(...)`` before calling ``start()``. If Docker is
    absent any of those raise and the test errors before it can test anything.
    This fixture stubs the constructor, image probe, and lifecycle so the rest
    of the app is fully testable without Docker; Docker-specific tests keep
    their own skip guards.
    """
    if _DOCKER_AVAILABLE:
        yield
        return

    import asyncio
    from unittest.mock import MagicMock

    def _fake_init(
        self, image, max_concurrent=8, queue_timeout=5.0, docker_host=None, latency_recorder=None
    ):
        self._image = image
        self._latency = latency_recorder
        self._max_concurrent = max_concurrent
        self._queue_timeout = queue_timeout
        self._client = MagicMock()
        self._slots = asyncio.Semaphore(max_concurrent)
        self._started = False

    with patch(
        "mira.execution.docker_runner.DockerCodeRunner.__init__", new=_fake_init
    ), patch(
        "mira.execution.docker_runner.DockerCodeRunner.start", new=AsyncMock()
    ), patch(
        "mira.execution.docker_runner.DockerCodeRunner.stop", new=AsyncMock()
    ):
        yield


_REAL_RUNNER_MARK = "real_docker_runner"


@pytest.fixture(autouse=True)
def _unstub_docker_runner_for_marked_tests(request, monkeypatch):
    """Give back the real ``DockerCodeRunner`` methods to tests that test *them*.

    ``_stub_docker_runner_when_unavailable`` replaces ``__init__``/``start``/
    ``stop`` for the whole session so app-level tests can run without Docker. A
    test that injects its own fake Docker client and then asserts on what
    ``stop()`` did is testing the stub instead, and fails for a reason that has
    nothing to do with the code under test. Mark such a test (or its module, via
    ``pytestmark``) ``@pytest.mark.real_docker_runner``.

    A no-op when Docker is present, since nothing was patched. ``monkeypatch``
    restores the session stub afterwards, so marking one test cannot leak the
    real constructor into the next one's app lifespan.
    """
    if _DOCKER_AVAILABLE or request.node.get_closest_marker(_REAL_RUNNER_MARK) is None:
        yield
        return
    from mira.execution.docker_runner import DockerCodeRunner

    for name, original in _REAL_RUNNER_METHODS.items():
        monkeypatch.setattr(DockerCodeRunner, name, original)
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limit_state():
    """Reset slowapi in-memory counters before and after every test."""
    from mira.rate_limit import reset_for_testing
    reset_for_testing()
    yield
    reset_for_testing()


@pytest.fixture(autouse=True)
def _reset_backoff_state():
    """Reset per-username backoff counters before and after every test."""
    from mira.auth.backoff import reset_for_testing
    reset_for_testing()
    yield
    reset_for_testing()


@pytest.fixture(autouse=True)
def _reset_ws_rate_limit_state():
    """Reset per-user WebSocket rate limit timestamps before and after every test."""
    from mira.ws.rate_limiter import reset_for_testing
    reset_for_testing()
    yield
    reset_for_testing()


# ---------------------------------------------------------------------------
# Module-scoped TestClient
# ---------------------------------------------------------------------------
#
# Building the FastAPI app, applying the SQLite schema, and bcrypting the admin
# password costs ~1.5 s. Sharing one app per test module and resetting DB +
# in-memory state between tests gets each test back to a clean slate at near
# zero cost. State reset:
#
# - DB: a sync sqlite3 connection truncates every user table on the same DB
#   file. The aiosqlite connection sees the empty tables on its next query.
# - admin user: re-inserted from a cached bcrypt hash (fast-mode = ~5 ms once).
# - system_config defaults: re-seeded from CONFIG_DEFAULTS.
# - ConnectionManager: in-memory websocket map cleared.
# - Rate limit / backoff / WS rate limit state: already reset by the autouse
#   fixtures above.
#
# Tests that need a truly pristine app (e.g., a different admin password or
# fresh env vars) can override the `client` fixture locally.


def _set_test_env(db_path: Path) -> None:
    # Keep the suite isolated from a developer's local backend/.env (provider
    # selection, model pins, extra keys) — get_settings() honors this flag.
    os.environ["MIRA_DISABLE_DOTENV"] = "1"
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    os.environ["MIRA_ADMIN_PASSWORD"] = TEST_ADMIN_PASSWORD
    os.environ["MIRA_DB_PATH"] = str(db_path)
    os.environ["MIRA_DATA_FILES_DIR"] = str(Path(db_path).parent / "exercise_data_files")
    os.environ["MIRA_PLAYGROUND_FILES_DIR"] = str(Path(db_path).parent / "playground_files")
    os.environ.setdefault("MIRA_TEST_FAST_BCRYPT", "1")


@pytest.fixture(scope="module")
def client(tmp_path_factory, request):
    """Module-scoped FastAPI TestClient with per-test DB reset."""
    tmp_path = tmp_path_factory.mktemp(f"mira_{request.module.__name__}")
    db_path = tmp_path / "test.sqlite"
    _set_test_env(db_path)

    from mira.config import get_settings
    get_settings.cache_clear()

    from mira.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        # Cache the seeded admin hash so per-test resets don't pay bcrypt again.
        admin_hash = _read_admin_hash(db_path)
        c._mira_admin_hash = admin_hash  # type: ignore[attr-defined]
        c._mira_db_path = str(db_path)   # type: ignore[attr-defined]
        yield c

    get_settings.cache_clear()
    os.environ.pop("MIRA_DB_PATH", None)
    os.environ.pop("MIRA_DATA_FILES_DIR", None)
    os.environ.pop("MIRA_PLAYGROUND_FILES_DIR", None)


@pytest.fixture(autouse=True)
def _reset_app_db_state(request):
    """Reset DB + in-memory state before each test that uses the shared TestClient.

    Runs pre-test (not post-test) so we don't reach into already-torn-down
    function-scoped ``client`` fixtures defined elsewhere that are not the shared
    TestClient (a module may bind ``client`` to something else entirely) — we
    detect the real one by attribute (``_mira_db_path``) and skip the rest.
    """
    if "client" in request.fixturenames:
        c = request.getfixturevalue("client")
        db_path = getattr(c, "_mira_db_path", None)
        admin_hash = getattr(c, "_mira_admin_hash", None)
        if db_path is not None and admin_hash is not None:
            _reset_db(db_path, admin_hash)
            c.app.state.conn_manager._conns.clear()
    yield


def _read_admin_hash(db_path: Path) -> str:
    con = sqlite3.connect(str(db_path))
    try:
        row = con.execute(
            "SELECT hashed_password FROM users WHERE username = 'admin'"
        ).fetchone()
        return row[0]
    finally:
        con.close()


def _reset_db(db_path: str, admin_hash: str) -> None:
    from mira.storage.config_repository import CONFIG_DEFAULTS
    from mira.storage.runner_image_repository import (
        BUILTIN_IMAGE_DESCRIPTION,
        BUILTIN_IMAGE_SLUG,
        BUILTIN_IMAGE_TAG,
        BUILTIN_IMAGE_TITLE,
        new_image_uid,
    )

    now = datetime.now(timezone.utc).isoformat()
    con = sqlite3.connect(db_path)
    try:
        con.execute("PRAGMA foreign_keys = OFF")
        tables = [
            r[0]
            for r in con.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        for t in tables:
            con.execute(f"DELETE FROM {t}")
        try:
            con.execute("DELETE FROM sqlite_sequence")
        except sqlite3.OperationalError:
            pass  # sqlite_sequence only exists if an AUTOINCREMENT row exists
        con.execute(
            "INSERT INTO users"
            " (username, hashed_password, role, created_at, token_version)"
            " VALUES (?, ?, 'manager', ?, 0)",
            ("admin", admin_hash, now),
        )
        for key, value in CONFIG_DEFAULTS.items():
            con.execute(
                "INSERT OR IGNORE INTO system_config (key, value, updated_at)"
                " VALUES (?, ?, ?)",
                (key, value, now),
            )
        # The built-in runner image is seeded at connect(); the wipe above drops
        # it, and without it every image picker (and the image fallback the
        # runner relies on) has nothing to resolve to.
        con.execute(
            "INSERT OR IGNORE INTO runner_images"
            " (image_uid, slug, title, description, packages_json, dockerfile, tag,"
            "  status, is_builtin, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, '[]', '', ?, 'ready', 1, ?, ?)",
            (
                new_image_uid(),
                BUILTIN_IMAGE_SLUG,
                BUILTIN_IMAGE_TITLE,
                BUILTIN_IMAGE_DESCRIPTION,
                BUILTIN_IMAGE_TAG,
                now,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()
