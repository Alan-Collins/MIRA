"""GET/POST /manager/stats/summarisation-failures — the parked-failure queue.

A failed summarisation is not retried automatically (see
`test_pipeline_failure_parking.py`), so this is the only way one gets another
attempt — and the only place a manager can see why it failed at all.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    )
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": "regular", "password": "securepass12345"}
    ).json()["token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _park(client: TestClient, conv_id: str, error: str = "context length exceeded"):
    repo = client.app.state.repo

    async def _go():
        await repo.ensure_session(conv_id, kind="student", user_id=1)
        await repo.append_message(conv_id, "user", "hello")
        await repo.record_pipeline_failure(conv_id, error)

    _run(_go())


# ---------------------------------------------------------------------------


def test_failure_queue_requires_manager(client: TestClient):
    resp = client.get(
        "/manager/stats/summarisation-failures", headers=_headers(_user_token(client))
    )
    assert resp.status_code == 403


def test_failure_queue_empty_by_default(client: TestClient):
    resp = client.get(
        "/manager/stats/summarisation-failures", headers=_headers(_manager_token(client))
    )
    assert resp.status_code == 200
    assert resp.json()["failures"] == []


def test_failure_queue_reports_reason_and_attempts(client: TestClient):
    _park(client, "office_hours-broken")

    body = client.get(
        "/manager/stats/summarisation-failures", headers=_headers(_manager_token(client))
    ).json()

    assert len(body["failures"]) == 1
    row = body["failures"][0]
    assert row["conv_id"] == "office_hours-broken"
    assert row["kind"] == "student"
    assert row["attempts"] == 1
    assert "context length exceeded" in row["error"]


def test_retry_releases_the_session_for_one_more_attempt(client: TestClient):
    _park(client, "office_hours-broken")

    resp = client.post(
        "/manager/stats/summarisation-failures/office_hours-broken/retry",
        headers=_headers(_manager_token(client)),
    )
    assert resp.status_code == 200

    repo = client.app.state.repo
    assert _run(repo.get_pipeline_status("office_hours-broken")) is None
    # Out of the queue, but the attempt count survives — it is the evidence for
    # whether retrying this class of failure ever works.
    body = client.get(
        "/manager/stats/summarisation-failures", headers=_headers(_manager_token(client))
    ).json()
    assert body["failures"] == []
    assert _run(repo.get_pipeline_attempts("office_hours-broken")) == 1


def test_retry_requires_manager(client: TestClient):
    _park(client, "office_hours-broken")
    resp = client.post(
        "/manager/stats/summarisation-failures/office_hours-broken/retry",
        headers=_headers(_user_token(client)),
    )
    assert resp.status_code == 403


def test_retry_unknown_session_is_404(client: TestClient):
    resp = client.post(
        "/manager/stats/summarisation-failures/office_hours-nope/retry",
        headers=_headers(_manager_token(client)),
    )
    assert resp.status_code == 404
