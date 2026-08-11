"""GET /me/usage — the student's own spend against their limit.

The widget on the home page and the check that blocks a turn read the same
computation, so a student who is being refused always sees a full bar.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def _run(coro):
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError("closed")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]


def _user(client: TestClient, username: str = "regular") -> tuple[str, int]:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    user_id = _run(client.app.state.user_repo.get_by_username(username)).id
    token = client.post(
        "/auth/login",
        json={"username": username, "password": "securepass12345"},
    ).json()["token"]
    return token, user_id


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _set_config(client: TestClient, **values: str) -> None:
    _run(_apply(client, values))


async def _apply(client: TestClient, values: dict) -> None:
    for key, value in values.items():
        await client.app.state.config_repo.set(key, value)


def _seed_usage(client: TestClient, user_id: int, date: str, **tokens) -> None:
    async def _go():
        await client.app.state.usage_repo.increment_usage(
            user_id=user_id, date=date, model="m",
            input_tokens=tokens.get("input_tokens", 0),
            output_tokens=tokens.get("output_tokens", 0),
            cache_read_tokens=tokens.get("cache_read_tokens", 0),
            cache_creation_tokens=tokens.get("cache_creation_tokens", 0),
            label="student",
            batch=tokens.get("batch", False),
        )

    _run(_go())


def _today(client: TestClient) -> str:
    from mira.usage.periods import now_utc, resolve_usage_timezone, usage_date

    async def _go():
        tz = await resolve_usage_timezone(
            client.app.state.config_repo, client.app.state.course_repo
        )
        return usage_date(now_utc(), tz)

    return _run(_go())


def test_my_usage_requires_auth(client: TestClient):
    assert client.get("/me/usage").status_code == 401


def test_my_usage_with_no_usage_reports_zero(client: TestClient):
    token, _ = _user(client)
    data = client.get("/me/usage", headers=_auth(token)).json()
    assert data["spend_usd"] == 0.0
    assert data["percent_used"] == 0
    assert data["period"] == "day"
    assert data["limit_usd"] > 0


def test_my_usage_reports_the_percentage_of_the_limit_used(client: TestClient):
    token, user_id = _user(client)
    _set_config(client, student_spend_limit_usd="3.00", llm_price_input="3.00")
    _seed_usage(client, user_id, _today(client), input_tokens=750_000)

    data = client.get("/me/usage", headers=_auth(token)).json()
    assert data["spend_usd"] == 0.75 * 3.0
    assert data["percent_used"] == 75


def test_my_usage_rounds_the_percentage_half_up(client: TestClient):
    token, user_id = _user(client)
    _set_config(client, student_spend_limit_usd="1.00", llm_price_input="1.00")
    # 0.125 of the limit → 12.5% → 13%.
    _seed_usage(client, user_id, _today(client), input_tokens=125_000)

    assert client.get("/me/usage", headers=_auth(token)).json()["percent_used"] == 13


def test_my_usage_reports_the_weekly_period(client: TestClient):
    token, _ = _user(client)
    _set_config(client, student_spend_limit_period="week")
    data = client.get("/me/usage", headers=_auth(token)).json()
    assert data["period"] == "week"
    # Monday of the current local week.
    from datetime import date

    start = date.fromisoformat(data["period_start"])
    assert start.weekday() == 0


def test_my_usage_excludes_another_students_spend(client: TestClient):
    token, _ = _user(client, "alice")
    _, other_id = _user(client, "bob")
    _set_config(client, student_spend_limit_usd="3.00", llm_price_input="3.00")
    _seed_usage(client, other_id, _today(client), input_tokens=1_000_000)

    assert client.get("/me/usage", headers=_auth(token)).json()["spend_usd"] == 0.0


def test_my_usage_reports_an_unlimited_limit_as_zero(client: TestClient):
    token, user_id = _user(client)
    _set_config(client, student_spend_limit_usd="0")
    _seed_usage(client, user_id, _today(client), input_tokens=9_000_000)

    data = client.get("/me/usage", headers=_auth(token)).json()
    assert data["limit_usd"] == 0.0
    assert data["percent_used"] == 0
    assert data["spend_usd"] > 0


def test_my_usage_can_exceed_one_hundred_percent(client: TestClient):
    """A turn that starts under the limit can finish over it — say so plainly."""
    token, user_id = _user(client)
    _set_config(client, student_spend_limit_usd="1.00", llm_price_input="3.00")
    _seed_usage(client, user_id, _today(client), input_tokens=1_000_000)

    assert client.get("/me/usage", headers=_auth(token)).json()["percent_used"] == 300
