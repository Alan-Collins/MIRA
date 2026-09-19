"""GET /manager/stats/activity-trend — how much MIRA was used, per day.

The spend trend says what a day cost; these three series say what happened in
it. They are filed under the same local calendar date `llm_usage.date` uses, so
the four charts on the Spend & usage page share one x-axis.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from mira.predict_run import advance_marker


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _student_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "pupil", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": "pupil", "password": "securepass12345"}
    ).json()["token"]


def _get(client: TestClient, token: str, query: str = "") -> list[dict]:
    resp = client.get(
        f"/manager/stats/activity-trend{query}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _iso(days_ago: int, hour: int = 12) -> str:
    at = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return at.replace(hour=hour, minute=0, second=0, microsecond=0).isoformat()


def _set_ts(client: TestClient, conv_id: str, timestamps: list[str]) -> None:
    """Rewrite the ts of a conversation's rows, oldest id first."""
    repo = client.app.state.repo

    async def _apply():
        async with repo._conn.execute(
            "SELECT id FROM messages WHERE conv_id = ? ORDER BY id", (conv_id,)
        ) as cur:
            ids = [r[0] for r in await cur.fetchall()]
        for row_id, ts in zip(ids, timestamps):
            await repo._conn.execute(
                "UPDATE messages SET ts = ? WHERE id = ?", (ts, row_id)
            )
        await repo._conn.commit()

    asyncio.get_event_loop_policy().new_event_loop().run_until_complete(_apply())


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------


def test_activity_trend_requires_auth(client: TestClient):
    assert client.get("/manager/stats/activity-trend").status_code == 401


def test_activity_trend_requires_manager(client: TestClient):
    token = _student_token(client)
    resp = client.get(
        "/manager/stats/activity-trend", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Shape
# ---------------------------------------------------------------------------


def test_activity_trend_zero_fills_the_whole_window(client: TestClient):
    """A quiet day is a fact worth drawing, so counts are zero-filled."""
    token = _manager_token(client)
    points = _get(client, token, "?days=7")
    assert len(points) == 7
    assert all(
        p["active_users"] == 0 and p["sessions_engaged"] == 0 and p["messages"] == 0
        for p in points
    )
    dates = [p["date"] for p in points]
    assert dates == sorted(dates)


def test_activity_trend_clamps_a_nonsense_window(client: TestClient):
    token = _manager_token(client)
    assert len(_get(client, token, "?days=0")) == 1
    assert len(_get(client, token, "?days=-5")) == 1


# ---------------------------------------------------------------------------
# Counting
# ---------------------------------------------------------------------------


def _seed(client: TestClient) -> dict:
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo

    async def _setup():
        ana = await user_repo.create_user("act_ana", "securepass12345", "user")
        bo = await user_repo.create_user("act_bo", "securepass12345", "user")

        # Ana: two sessions today, three typed turns between them, plus noise.
        await repo.ensure_session("pair-act-1", kind="pair_coder", user_id=str(ana.id))
        await repo.append_message("pair-act-1", "user", "Hi.", hidden=True)
        await repo.append_message("pair-act-1", "user", "first question")
        await repo.append_message("pair-act-1", "assistant", "an answer")
        await repo.append_message("pair-act-1", "user", "second question")

        await repo.ensure_session(
            "predict-run-act-1", kind="predict_run", user_id=str(ana.id)
        )
        await repo.append_message("predict-run-act-1", "user", "[PREDICTION item-1] 3")
        await repo.append_message("predict-run-act-1", "user", "[RUN OUTPUT item-1]\n4\n")
        await repo.append_message("predict-run-act-1", "user", advance_marker("item-1"))

        # Bo: one session, one turn, yesterday.
        await repo.ensure_session(
            "broken-code-act-1", kind="broken_code", user_id=str(bo.id)
        )
        await repo.append_message("broken-code-act-1", "user", "is it the loop?")

        # A session Ana opened today and never typed in.
        await repo.ensure_session("aidev-act-1", kind="ai_assisted_dev", user_id=str(ana.id))
        await repo.append_message("aidev-act-1", "user", "Hi.", hidden=True)
        await repo._conn.commit()
        return {"ana": ana.id, "bo": bo.id}

    loop = asyncio.new_event_loop()
    ids = loop.run_until_complete(_setup())
    loop.close()

    _set_ts(client, "pair-act-1", [_iso(0)] * 4)
    _set_ts(client, "predict-run-act-1", [_iso(0)] * 3)
    _set_ts(client, "broken-code-act-1", [_iso(1)])
    _set_ts(client, "aidev-act-1", [_iso(0)])
    return ids


def test_activity_trend_counts_users_sessions_and_human_turns(client: TestClient):
    token = _manager_token(client)
    _seed(client)

    by_date = {p["date"]: p for p in _get(client, token, "?days=7")}
    today = max(by_date)
    yesterday = sorted(by_date)[-2]

    # Ana only. Two sessions she typed in (the third she opened and left).
    # Three typed turns: the hidden greeting, the AI reply, the run-output
    # reveal and the Next breadcrumb are all not things she sent.
    assert by_date[today]["active_users"] == 1
    assert by_date[today]["sessions_engaged"] == 2
    assert by_date[today]["messages"] == 3

    assert by_date[yesterday]["active_users"] == 1
    assert by_date[yesterday]["sessions_engaged"] == 1
    assert by_date[yesterday]["messages"] == 1


def test_activity_trend_excludes_managers_and_test_drives(client: TestClient):
    """A manager test-driving a draft is not a student using the course."""
    token = _manager_token(client)
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo

    async def _setup():
        admin = await user_repo.get_by_username("admin")
        student = await user_repo.create_user("act_cy", "securepass12345", "user")
        # Manager's own session.
        await repo.ensure_session("pair-mgr", kind="pair_coder", user_id=str(admin.id))
        await repo.append_message("pair-mgr", "user", "checking this works")
        # Manager's test drive of a draft.
        await repo.ensure_session("pair-test", kind="pair_coder", user_id=str(admin.id))
        await repo.append_message("pair-test", "user", "test drive")
        await repo._conn.execute(
            "UPDATE sessions SET is_test_run = 1 WHERE conv_id = ?", ("pair-test",)
        )
        # One real student, so the series is not trivially empty.
        await repo.ensure_session("pair-cy", kind="pair_coder", user_id=str(student.id))
        await repo.append_message("pair-cy", "user", "a real question")
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    for conv in ("pair-mgr", "pair-test", "pair-cy"):
        _set_ts(client, conv, [_iso(0)])

    by_date = {p["date"]: p for p in _get(client, token, "?days=7")}
    today = max(by_date)
    assert by_date[today]["active_users"] == 1
    assert by_date[today]["sessions_engaged"] == 1
    assert by_date[today]["messages"] == 1


def test_activity_trend_files_a_day_by_the_usage_timezone(client: TestClient):
    """22:00 UTC is already the next day in Auckland, and `llm_usage` agrees."""
    token = _manager_token(client)
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    config_repo = client.app.state.config_repo

    async def _setup():
        await config_repo.set("usage_timezone", "Pacific/Auckland")
        user = await user_repo.create_user("act_tz", "securepass12345", "user")
        await repo.ensure_session("pair-tz", kind="pair_coder", user_id=str(user.id))
        await repo.append_message("pair-tz", "user", "late night question")
        await repo._conn.commit()

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    # Two days back at 22:00 UTC: safely inside the window whatever the hour is
    # now, and +12 carries it over the date line.
    at = (datetime.now(timezone.utc) - timedelta(days=2)).replace(
        hour=22, minute=0, second=0, microsecond=0
    )
    _set_ts(client, "pair-tz", [at.isoformat()])

    from zoneinfo import ZoneInfo

    expected = at.astimezone(ZoneInfo("Pacific/Auckland")).date().isoformat()
    by_date = {p["date"]: p for p in _get(client, token, "?days=7") if p["messages"] > 0}
    assert list(by_date) == [expected]
    assert expected != at.date().isoformat()  # the point of the test
