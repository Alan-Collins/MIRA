"""GET /manager/stats/batch — batch turnaround and the summarisation backlog.

The manager needs two things when session summaries run deferred: how long the
provider is actually taking (so the 24h contractual window can be judged against
reality), and how much work is still outstanding, broken down by session type.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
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


def _seed_completed_job(client, batch_id, kind, seconds):
    repo = client.app.state.batch_repo

    async def _go():
        await repo.create(batch_id=batch_id, provider="openai_responses",
                          kind=kind, payload={}, item_count=1)
        await repo._conn.execute(
            "UPDATE llm_batch_jobs SET submitted_at = ?, completed_at = ?, "
            "status = 'applied', applied_at = ? WHERE batch_id = ?",
            ("2026-08-01T00:00:00+00:00",
             f"2026-08-01T00:{seconds // 60:02d}:{seconds % 60:02d}+00:00",
             "2026-08-01T01:00:00+00:00", batch_id),
        )
        await repo._conn.commit()

    _run(_go())


# ---------------------------------------------------------------------------


def test_batch_stats_requires_manager(client: TestClient):
    resp = client.get("/manager/stats/batch", headers=_headers(_user_token(client)))
    assert resp.status_code == 403


def test_batch_stats_empty_deployment(client: TestClient):
    resp = client.get("/manager/stats/batch", headers=_headers(_manager_token(client)))
    assert resp.status_code == 200
    body = resp.json()
    assert body["turnaround"] == []
    assert body["pending_items"] == []


def test_turnaround_rows_report_median_p90_max(client: TestClient):
    for i, secs in enumerate([60, 120, 180, 600]):
        _seed_completed_job(client, f"b-{i}", "session_summary", secs)

    body = client.get("/manager/stats/batch", headers=_headers(_manager_token(client))).json()
    row = next(r for r in body["turnaround"] if r["kind"] == "session_summary")
    assert row["count"] == 4
    # Nearest-rank on [60,120,180,600]: median = 2nd, p90 = 4th.
    assert row["median_seconds"] == 120
    assert row["p90_seconds"] == 600
    assert row["max_seconds"] == 600


def test_pending_items_counted_per_kind(client: TestClient):
    repo = client.app.state.batch_repo
    _run(repo.create(batch_id="p-1", provider="p", kind="session_summary",
                     payload={}, item_count=3))
    body = client.get("/manager/stats/batch", headers=_headers(_manager_token(client))).json()
    assert body["pending_items"] == [{"kind": "session_summary", "items": 3}]


def test_summarisation_backlog_grouped_by_session_kind(client: TestClient):
    """'Sessions by type' — what the manager panel renders."""
    repo = client.app.state.repo

    async def _seed():
        await repo.ensure_session("office_hours-a", kind="student", user_id="1")
        await repo.set_pipeline_status("office_hours-a", "queued")
        await repo.ensure_session("office_hours-b", kind="student", user_id="1")
        await repo.set_pipeline_status("office_hours-b", "complete")
        await repo.ensure_session("pair-a", kind="pair_coder", user_id="1")
        await repo.set_pipeline_status("pair-a", "queued")

    _run(_seed())
    body = client.get("/manager/stats/batch", headers=_headers(_manager_token(client))).json()
    rows = {(r["session_kind"], r["status"]): r["sessions"] for r in body["summarisation"]}
    assert rows[("student", "queued")] == 1
    assert rows[("student", "complete")] == 1
    assert rows[("pair_coder", "queued")] == 1
