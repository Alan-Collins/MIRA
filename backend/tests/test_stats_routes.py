"""Stats endpoints: GET /manager/stats/summary, GET /manager/stats/user/{user_id}."""

from __future__ import annotations


import pytest
from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": "regular", "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": "regular", "password": "securepass12345"}).json()["token"]


def _seed_data(client: TestClient, token: str) -> dict:
    """Create a user, seed sessions and messages directly via DB."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo

    import asyncio

    async def _setup():
        user = await user_repo.create_user("alice", "securepass12345", "user")
        await repo.ensure_session("student-conv-1", kind="student", user_id=str(user.id))
        await repo.append_message("student-conv-1", "user", "hello")
        await repo.append_message("student-conv-1", "assistant", "hi there")
        await repo.ensure_session("student-conv-2", kind="student", user_id=str(user.id))
        await repo.append_message("student-conv-2", "user", "another message")
        await repo.ensure_session("pair-conv-1", kind="pair_coder", user_id=str(user.id))
        await repo.append_message("pair-conv-1", "user", "let us code")
        return user

    loop = asyncio.new_event_loop()
    user = loop.run_until_complete(_setup())
    loop.close()
    return {"user_id": user.id, "username": user.username}


# ---------------------------------------------------------------------------
# GET /manager/stats/summary
# ---------------------------------------------------------------------------

def test_summary_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/summary")
    assert resp.status_code == 401


def test_summary_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_summary_empty_database(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert "by_kind" in data
    assert "by_user" in data


def test_summary_returns_correct_aggregates(client: TestClient):
    token = _manager_token(client)
    ids = _seed_data(client, token)

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    # by_kind: student sessions and pair_coder sessions
    # Counts are of human turns only, so the assistant reply in student-conv-1
    # is not one of them; every seeded session holds at least one typed turn.
    by_kind = {row["kind"]: row for row in data["by_kind"]}
    assert "student" in by_kind
    assert by_kind["student"]["session_count"] == 2
    assert by_kind["student"]["message_count"] == 2  # 1 + 1
    assert "pair_coder" in by_kind
    assert by_kind["pair_coder"]["session_count"] == 1
    assert by_kind["pair_coder"]["message_count"] == 1

    # by_user: alice should appear
    by_user = {row["user_id"]: row for row in data["by_user"]}
    assert ids["username"] in by_user
    alice = by_user[ids["username"]]
    assert alice["total_sessions"] == 3
    assert alice["total_messages"] == 3  # 1 + 1 + 1, the assistant reply excluded
    assert alice["input_tokens"] == 0
    assert alice["output_tokens"] == 0
    assert alice["cache_read_tokens"] == 0
    assert alice["cache_creation_tokens"] == 0


# ---------------------------------------------------------------------------
# GET /manager/stats/user/{user_id}
# ---------------------------------------------------------------------------

def test_user_detail_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/user/1")
    assert resp.status_code == 401


def test_user_detail_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/user/1", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_user_detail_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/user/9999", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 404


def test_user_detail_returns_correct_data(client: TestClient):
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    resp = client.get(f"/manager/stats/user/{user_id}", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["user_id"] == str(user_id)
    assert data["total_sessions"] == 3
    assert data["total_messages"] == 3  # the assistant reply is not a human turn
    assert "first_active" in data
    assert "last_active" in data
    assert "sessions" in data
    assert len(data["sessions"]) == 3

    # Each session entry has conv_id, kind, message_count
    session_map = {s["conv_id"]: s for s in data["sessions"]}
    assert "student-conv-1" in session_map
    assert session_map["student-conv-1"]["message_count"] == 1  # the reply excluded
    assert session_map["student-conv-1"]["kind"] == "student"
    assert "pair-conv-1" in session_map
    assert session_map["pair-conv-1"]["message_count"] == 1


def test_summary_includes_token_counts(client: TestClient):
    """by_user rows include non-zero token counts when llm_usage is seeded."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    # Seed llm_usage directly
    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-test", 1000, 400, 200, 50),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-02", "claude-test", 500, 100, 0, 0),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    by_user = {row["user_id"]: row for row in data["by_user"]}
    alice = by_user[ids["username"]]
    assert alice["input_tokens"] == 1500
    assert alice["output_tokens"] == 500
    assert alice["cache_read_tokens"] == 200
    assert alice["cache_creation_tokens"] == 50


def test_summary_separates_manager_activity_from_students(client: TestClient):
    """Manager-role usage is bucketed into manager_activities, not the student list."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    student_id = ids["user_id"]

    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    import asyncio

    async def _seed_usage():
        manager_id = await user_repo.get_sole_manager_id()
        # Student usage.
        await repo._conn.execute(
            "INSERT INTO llm_usage (user_id, date, model, label, input_tokens, output_tokens,"
            " cache_read_tokens, cache_creation_tokens) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (student_id, "2025-01-01", "claude-test", "student", 1000, 400, 0, 0),
        )
        # Manager pipeline usage attributed to the manager account.
        await repo._conn.execute(
            "INSERT INTO llm_usage (user_id, date, model, label, input_tokens, output_tokens,"
            " cache_read_tokens, cache_creation_tokens) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (manager_id, "2025-01-01", "claude-test", "course_objective_extraction", 800, 200, 0, 0),
        )
        await repo._conn.commit()
        return manager_id

    loop = asyncio.new_event_loop()
    manager_id = loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    # Student list excludes managers.
    by_user_ids = {row["user_id"] for row in data["by_user"]}
    assert ids["username"] in by_user_ids
    assert str(manager_id) not in by_user_ids
    assert "admin" not in by_user_ids

    # Manager activity is reported separately.
    assert "manager_activities" in data
    assert data["manager_activities"]["input_tokens"] == 800
    assert data["manager_activities"]["output_tokens"] == 200
    assert data["manager_activities"]["estimated_spend_usd"] >= 0.0


def test_summary_excludes_manager_labels_recorded_under_student_account(client: TestClient):
    """Manager-activity costs (course objective extraction) can be recorded under a
    student's user_id, but must be bucketed into manager_activities rather than the
    student's row. learning_evidence_extraction stays as a per-student cost."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    student_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        rows = [
            # The student's own conversation cost — stays in the student row.
            ("student", 1_000_000, 0),
            # Per-student learning evidence — stays in the student row.
            ("learning_evidence_extraction:student", 1_000_000, 0),
            # Manager-activity costs recorded under the student account — must move out.
            ("course_objective_extraction:student", 2_000_000, 0),
        ]
        for label, inp, out in rows:
            await repo._conn.execute(
                "INSERT INTO llm_usage (user_id, date, model, label, input_tokens,"
                " output_tokens, cache_read_tokens, cache_creation_tokens)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (student_id, "2026-04-01", "claude-sonnet-4-6", label, inp, out, 0, 0),
            )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    by_user = {row["user_id"]: row for row in data["by_user"]}
    alice = by_user[ids["username"]]
    # student (1M) + learning_evidence_extraction (1M) = 2M input kept in the student row.
    assert alice["input_tokens"] == 2_000_000
    # course_objective_extraction (2M) input moved to manager_activities.
    assert data["manager_activities"]["input_tokens"] == 2_000_000


# ---------------------------------------------------------------------------
# GET /manager/stats/hourly-active
# ---------------------------------------------------------------------------

def test_hourly_active_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/hourly-active", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_hourly_active_returns_24_bins(client: TestClient):
    token = _manager_token(client)
    repo = client.app.state.repo

    import asyncio

    async def _setup():
        await repo._conn.execute(
            "INSERT INTO users (id, username, hashed_password, role, created_at) VALUES (99, 'tester', 'x', 'user', '2025-01-01T00:00:00')"
        )
        await repo._conn.execute(
            "INSERT INTO sessions (conv_id, user_id, kind, created_at) VALUES ('test-conv', '99', 'student', '2025-01-01T00:00:00')"
        )
        await repo._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES ('test-conv', 'user', 'hi', '2025-01-15T10:00:00')"
        )
        await repo._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES ('test-conv', 'user', 'hey', '2025-01-15T10:30:00')"
        )
        await repo._conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES ('test-conv', 'user', 'yo', '2025-01-16T14:30:00')"
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    resp = client.get("/manager/stats/hourly-active", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    assert len(data) == 24
    hours = {d["hour"]: d["unique_users"] for d in data}
    assert hours[10] == 1
    assert hours[14] == 1
    for h in range(24):
        if h not in (10, 14):
            assert hours[h] == 0


def test_hourly_active_empty_database(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/hourly-active", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 24
    assert all(d["unique_users"] == 0 for d in data)


def test_summary_includes_effective_input_and_spend(client: TestClient):
    """by_user rows expose effective_input_tokens, estimated_spend_usd, cache_hit_rate."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-sonnet-4-6", 1000, 400, 2000, 400),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    by_user = {row["user_id"]: row for row in data["by_user"]}
    alice = by_user[ids["username"]]

    # Effective input: 1000 + 2000*0.10 + 400*1.25 = 1000 + 200 + 500 = 1700
    assert alice["effective_input_tokens"] == 1700

    # Spend (Sonnet): 1000*$3 + 400*$15 + 2000*$0.30 + 400*$3.75, all per MTok
    expected_spend = (
        1000 * 3.00 + 400 * 15.00 + 2000 * 0.30 + 400 * 3.75
    ) / 1_000_000
    assert alice["estimated_spend_usd"] == pytest.approx(expected_spend)

    # Cache hit rate: cache_read / (input + cache_read + cache_creation) = 2000 / 3400
    assert alice["cache_hit_rate"] == pytest.approx(2000 / 3400)


def test_summary_zero_tokens_has_zero_spend_and_zero_rate(client: TestClient):
    """User with no LLM usage gets 0 spend and 0.0 cache hit rate (no division by zero)."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    by_user = {row["user_id"]: row for row in resp.json()["by_user"]}
    alice = by_user[ids["username"]]
    assert alice["effective_input_tokens"] == 0
    assert alice["estimated_spend_usd"] == 0.0
    assert alice["cache_hit_rate"] == 0.0


def test_summary_spend_uses_one_rate_card_for_every_model(client: TestClient):
    """Spend across two models is priced from the manager's single rate card —
    there is no per-model table to disagree with it."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        # 1M input at the configured $3.00/MTok
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-sonnet-4-6", 1_000_000, 0, 0, 0),
        )
        # 1M output at the configured $15.00/MTok, whatever the model
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-haiku-4-5-20251001", 0, 1_000_000, 0, 0),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get("/manager/stats/summary", headers={"Authorization": f"Bearer {token}"})
    by_user = {row["user_id"]: row for row in resp.json()["by_user"]}
    alice = by_user[ids["username"]]
    assert alice["estimated_spend_usd"] == pytest.approx(3.00 + 15.00)


# ---------------------------------------------------------------------------
# GET /manager/stats/spend-trend
# ---------------------------------------------------------------------------


def test_spend_trend_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/spend-trend")
    assert resp.status_code == 401


def test_spend_trend_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/spend-trend", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_spend_trend_empty_database(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/spend-trend", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_spend_trend_returns_per_day_class_total(client: TestClient):
    """Without user_id, returns one row per date with class-wide spend."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        # 100k input on Sonnet on day 1 => 100k * $3 / 1M = $0.30
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-04-01", "claude-sonnet-4-6", 100_000, 0, 0, 0),
        )
        # 200k output on Sonnet on day 2 => 200k * $15 / 1M = $3.00
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-04-02", "claude-sonnet-4-6", 0, 200_000, 0, 0),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get(
        "/manager/stats/spend-trend?days=10000",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    by_date = {row["date"]: row for row in resp.json()}
    assert by_date["2025-04-01"]["spend_usd"] == pytest.approx(0.30)
    assert by_date["2025-04-02"]["spend_usd"] == pytest.approx(3.00)


def test_spend_trend_filters_by_user(client: TestClient):
    """With user_id param, only rows for that user appear."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    import asyncio

    async def _seed_usage():
        bob = await user_repo.create_user("bob", "securepass12345", "user")
        # Alice spends $0.30 on day 1
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-04-01", "claude-sonnet-4-6", 100_000, 0, 0, 0),
        )
        # Bob spends $1.50 on day 1
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (bob.id, "2025-04-01", "claude-sonnet-4-6", 500_000, 0, 0, 0),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    # Class-wide: $0.30 + $1.50 = $1.80
    resp = client.get(
        "/manager/stats/spend-trend?days=10000",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    by_date = {row["date"]: row for row in resp.json()}
    assert by_date["2025-04-01"]["spend_usd"] == pytest.approx(1.80)

    # Filtered to Alice only: $0.30
    resp = client.get(
        f"/manager/stats/spend-trend?days=10000&user_id={user_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    by_date = {row["date"]: row for row in resp.json()}
    assert by_date["2025-04-01"]["spend_usd"] == pytest.approx(0.30)


def test_spend_trend_includes_by_top_label_per_day(client: TestClient):
    """Each daily point exposes a by_top_label dict for the chart tooltip."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        # On 2026-05-01: $0.30 student + $0.15 learning_evidence:student.
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2026-05-01", "claude-sonnet-4-6", "student", 100_000, 0, 0, 0),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id, "2026-05-01", "claude-sonnet-4-6",
                "learning_evidence_extraction:student", 50_000, 0, 0, 0,
            ),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get(
        "/manager/stats/spend-trend?days=10000",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    by_date = {row["date"]: row for row in resp.json()}
    point = by_date["2026-05-01"]
    # Total stays correct
    assert point["spend_usd"] == pytest.approx(0.30 + 0.15)
    # by_top_label is keyed by the *top* label only (compound suffix stripped),
    # so the tooltip stays compact.
    assert point["by_top_label"]["student"] == pytest.approx(0.30)
    assert point["by_top_label"]["learning_evidence_extraction"] == pytest.approx(0.15)


def test_spend_breakdown_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/spend-breakdown")
    assert resp.status_code == 401


def test_spend_breakdown_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/spend-breakdown", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_spend_breakdown_empty_database(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/spend-breakdown", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_spend_usd"] == 0.0
    assert data["by_model"] == {}
    assert data["categories"] == []


def test_spend_breakdown_returns_categorized_rows(client: TestClient):
    """A mix of live-chat, post-pipeline, and setup rows roll up into three categories."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        # 1M Sonnet input on the student persona => live_conversation/student $3.00
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2026-04-01", "claude-sonnet-4-6", "student", 1_000_000, 0, 0, 0),
        )
        # 1M Sonnet input on learning_evidence_extraction:pair_coder
        # => post_session_pipeline/learning_evidence_extraction/pair_coder $3.00
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id, "2026-04-01", "claude-sonnet-4-6",
                "learning_evidence_extraction:pair_coder", 1_000_000, 0, 0, 0,
            ),
        )
        # 1M Sonnet input on course_objective_extraction
        # => manager_activities/course_objective_extraction $3.00
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, label, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id, "2026-04-01", "claude-sonnet-4-6",
                "course_objective_extraction", 1_000_000, 0, 0, 0,
            ),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get(
        "/manager/stats/spend-breakdown",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_spend_usd"] == pytest.approx(9.00)
    assert data["by_model"]["claude-sonnet-4-6"] == pytest.approx(9.00)

    cats = {c["category"]: c for c in data["categories"]}
    assert set(cats.keys()) == {"live_conversation", "post_session_pipeline", "manager_activities"}
    # Verify the sub_label drill-down for the post-session pipeline row
    pipe = cats["post_session_pipeline"]
    assert pipe["labels"][0]["label"] == "learning_evidence_extraction"
    assert pipe["labels"][0]["sub_labels"][0]["sub_label"] == "pair_coder"
    assert pipe["labels"][0]["sub_labels"][0]["spend_usd"] == pytest.approx(3.00)


def test_user_token_detail_returns_per_model(client: TestClient):
    """GET /manager/stats/user/{user_id}/tokens returns per-model token breakdown."""
    token = _manager_token(client)
    ids = _seed_data(client, token)
    user_id = ids["user_id"]

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-sonnet-4", 800, 300, 100, 25),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-01", "claude-haiku-4", 200, 50, 0, 0),
        )
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (user_id, "2025-01-02", "claude-sonnet-4", 400, 100, 50, 10),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get(
        f"/manager/stats/user/{user_id}/tokens",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    by_model = {row["model"]: row for row in data}
    assert "claude-sonnet-4" in by_model
    assert "claude-haiku-4" in by_model

    sonnet = by_model["claude-sonnet-4"]
    assert sonnet["input_tokens"] == 1200  # 800 + 400
    assert sonnet["output_tokens"] == 400   # 300 + 100
    assert sonnet["cache_read_tokens"] == 150   # 100 + 50
    assert sonnet["cache_creation_tokens"] == 35  # 25 + 10

    haiku = by_model["claude-haiku-4"]
    assert haiku["input_tokens"] == 200
    assert haiku["output_tokens"] == 50
    assert haiku["cache_read_tokens"] == 0
    assert haiku["cache_creation_tokens"] == 0


# ---------------------------------------------------------------------------
# GET /manager/stats/response-delays.csv (Issue 10)
# ---------------------------------------------------------------------------


def _seed_delay_data(client: TestClient) -> None:
    """Seed one conv with a known assistant->user reply gap, plus a hidden
    tool-result user row that must be excluded."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    import asyncio

    async def _setup():
        user = await user_repo.create_user("delayuser", "securepass12345", "user")
        conv = "student-delay"
        await repo.ensure_session(conv, kind="student", user_id=str(user.id))
        a = await repo.append_message(conv, "assistant", "what do you think?")
        u = await repo.append_message(conv, "user", "I think it's a loop")
        # Hidden tool-result plumbing row: must not produce a gap.
        await repo.append_message(conv, "user", "", hidden=True, content_json="[]")
        # Set controlled timestamps: 90s gap between assistant and user.
        await repo._conn.execute(
            "UPDATE messages SET ts = ? WHERE id = ?", ("2026-06-15T10:00:00+00:00", a.id))
        await repo._conn.execute(
            "UPDATE messages SET ts = ? WHERE id = ?", ("2026-06-15T10:01:30+00:00", u.id))
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()


def test_response_delays_csv_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/response-delays.csv",
                      headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_response_delays_csv_computes_gap_and_excludes_tool_rows(client: TestClient):
    _seed_delay_data(client)
    token = _manager_token(client)
    resp = client.get("/manager/stats/response-delays.csv",
                      headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    lines = resp.text.strip().splitlines()
    assert lines[0] == "conv_id,kind,gap_seconds"
    delay_rows = [ln for ln in lines[1:] if ln.startswith("student-delay,")]
    # Exactly one gap (the hidden tool-result user row is excluded).
    assert len(delay_rows) == 1
    conv_id, kind, gap = delay_rows[0].split(",")
    assert kind == "student"
    assert abs(float(gap) - 90.0) < 0.001


# ---------------------------------------------------------------------------
# GET /manager/stats/live
# ---------------------------------------------------------------------------

class _FakeWS:
    async def send_json(self, data):  # pragma: no cover - never called here
        pass


def test_live_requires_auth(client: TestClient):
    resp = client.get("/manager/stats/live")
    assert resp.status_code == 401


def test_live_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/stats/live", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_live_empty_when_no_connections(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/stats/live", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["active_conversations"] == 0
    assert body["active_sockets"] == 0
    assert body["by_kind"] == {}


def test_live_counts_connections_and_breaks_down_by_kind(client: TestClient):
    token = _manager_token(client)
    cm = client.app.state.conn_manager
    cm.register("office_hours-1", _FakeWS())
    cm.register("office_hours-1", _FakeWS())  # second tab, same conversation
    cm.register("office_hours-2", _FakeWS())
    cm.register("pair-1", _FakeWS())

    resp = client.get("/manager/stats/live", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["active_conversations"] == 3
    assert body["active_sockets"] == 4
    assert body["by_kind"] == {"student": 2, "pair_coder": 1}


# ---------------------------------------------------------------------------
# Message and session counts: only what a human actually sent
# ---------------------------------------------------------------------------


def _seed_noisy_session(client: TestClient) -> dict:
    """One session holding every row shape, of which exactly one is a human turn.

    This is what a real transcript looks like: the hidden turn that opens the
    session, the persona's replies, the tool_use/tool_result pair replayed into
    each prompt, and the server's own phase breadcrumbs. A bare COUNT(*) over
    `messages` reports 7 here; the student sent 1.
    """
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    import asyncio

    from mira.ai_assisted_dev import checks_marker
    from mira.predict_run import advance_marker

    async def _setup():
        user = await user_repo.create_user("noisy", "securepass12345", "user")
        await repo.ensure_session("predict-run-noisy", kind="predict_run", user_id=str(user.id))
        c = "predict-run-noisy"
        await repo.append_message(c, "user", "Hi, how can I help?", hidden=True)
        await repo.append_message(c, "assistant", "Hello!")
        await repo.append_message(c, "user", "[PREDICTION item-1] it prints 3")
        await repo.append_message(c, "user", "[RUN OUTPUT item-1]\n4\n")
        await repo.append_message(c, "assistant", "Close — look again.")
        await repo.append_message(c, "user", advance_marker("item-1"))
        await repo.append_message(c, "user", checks_marker(1, 3), hidden=True)
        await repo.append_message(
            c, "assistant", "", hidden=True, content_json='[{"type": "tool_use"}]'
        )
        await repo.append_message(
            c, "user", "", hidden=True, content_json='[{"type": "tool_result"}]'
        )
        # A second session the student opened and never typed in.
        await repo.ensure_session("pair-untouched", kind="pair_coder", user_id=str(user.id))
        await repo.append_message("pair-untouched", "user", "Hi.", hidden=True)
        return user

    loop = asyncio.new_event_loop()
    user = loop.run_until_complete(_setup())
    loop.close()
    return {"user_id": user.id, "username": user.username}


def test_summary_messages_count_only_human_turns(client: TestClient):
    token = _manager_token(client)
    ids = _seed_noisy_session(client)

    data = client.get(
        "/manager/stats/summary", headers={"Authorization": f"Bearer {token}"}
    ).json()
    by_user = {row["user_id"]: row for row in data["by_user"]}
    assert by_user[ids["username"]]["total_messages"] == 1


def test_summary_sessions_count_only_sessions_with_a_human_turn(client: TestClient):
    """A session opened and abandoned is not a session the student engaged with."""
    token = _manager_token(client)
    ids = _seed_noisy_session(client)

    data = client.get(
        "/manager/stats/summary", headers={"Authorization": f"Bearer {token}"}
    ).json()
    by_user = {row["user_id"]: row for row in data["by_user"]}
    assert by_user[ids["username"]]["total_sessions"] == 1


def test_summary_by_kind_messages_count_only_human_turns(client: TestClient):
    token = _manager_token(client)
    _seed_noisy_session(client)

    data = client.get(
        "/manager/stats/summary", headers={"Authorization": f"Bearer {token}"}
    ).json()
    by_kind = {row["kind"]: row for row in data["by_kind"]}
    assert by_kind["predict_run"]["message_count"] == 1
    assert by_kind["predict_run"]["session_count"] == 1
    # The untouched pair session contributes no messages and no engaged session.
    assert by_kind["pair_coder"]["message_count"] == 0
    assert by_kind["pair_coder"]["session_count"] == 0


def test_user_detail_message_counts_are_human_turns(client: TestClient):
    token = _manager_token(client)
    ids = _seed_noisy_session(client)

    data = client.get(
        f"/manager/stats/user/{ids['user_id']}", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert data["total_messages"] == 1
    assert data["total_sessions"] == 1
    by_conv = {s["conv_id"]: s for s in data["sessions"]}
    assert by_conv["predict-run-noisy"]["message_count"] == 1
    # Listed, so a manager can see it was opened — but with an honest zero.
    assert by_conv["pair-untouched"]["message_count"] == 0


def test_today_messages_count_only_human_turns(client: TestClient):
    """`/today` filtered `hidden = 0` only, so it counted the persona's replies."""
    token = _manager_token(client)
    _seed_noisy_session(client)

    data = client.get(
        "/manager/stats/today", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert data["messages"] == 1
    assert data["active_users"] == 1


# ---------------------------------------------------------------------------
# The student Trend tab: the table sends a username, not a numeric id
# ---------------------------------------------------------------------------


def test_spend_trend_accepts_a_username(client: TestClient):
    """`by_user` rows carry usernames, so the Trend tab sends one."""
    token = _manager_token(client)
    ids = _seed_data(client, token)

    repo = client.app.state.repo
    import asyncio

    async def _seed_usage():
        await repo._conn.execute(
            """INSERT INTO llm_usage
               (user_id, date, model, input_tokens, output_tokens,
                cache_read_tokens, cache_creation_tokens)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (ids["user_id"], "2025-04-01", "claude-sonnet-4-6", 100_000, 0, 0, 0),
        )
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_seed_usage())
    loop.close()

    resp = client.get(
        f"/manager/stats/spend-trend?days=10000&user_id={ids['username']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    by_date = {row["date"]: row for row in resp.json()}
    assert by_date["2025-04-01"]["spend_usd"] == pytest.approx(0.30)


def test_spend_trend_rejects_an_unknown_student(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/manager/stats/spend-trend?days=30&user_id=nobody",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404
