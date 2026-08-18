"""Manager analytics: is the machinery keeping up, and do replies land in cache.

Two things a manager currently has no way to see. Pipeline *failures* are the
half worth reporting — durations are recorded, but the batch path stamps the
submission rather than the execution, so most rows read 0 and the batch
turnaround histogram already owns that question properly.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _get(client: TestClient, token: str, path: str) -> dict:
    resp = client.get(
        f"/manager/analytics/{path}", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# ── Pipeline health ──────────────────────────────────────────────────────────


def _seed_pipeline(client: TestClient) -> None:
    from mira.storage.pipeline_audit_repository import PipelineAuditRepository

    repo = client.app.state.repo

    async def _setup() -> None:
        audit = PipelineAuditRepository(repo._conn)
        # Two live extractions with real durations.
        for uid, ms in (("aud-ok-1", 2650), ("aud-ok-2", 7960)):
            await audit.create_log(
                audit_uid=uid,
                pipeline_name="learning_evidence_extraction",
                status="succeeded",
                entity_type="session",
                entity_id=uid,
                duration_ms=ms,
            )
        # A batched one: the call happened in another process hours later, so the
        # stamp is 0 and must not drag the median toward zero.
        await audit.create_log(
            audit_uid="aud-batch",
            pipeline_name="learning_evidence_extraction",
            status="succeeded",
            entity_type="session",
            entity_id="aud-batch",
            duration_ms=0,
        )
        await audit.create_log(
            audit_uid="aud-fail",
            pipeline_name="learning_evidence_extraction",
            status="failed",
            entity_type="session",
            entity_id="aud-fail",
            duration_ms=0,
            validation_error="validation failed: 4 validation errors for ExtractedLearningEvidence",
        )

    asyncio.run(_setup())


def test_pipeline_failure_rate_is_reported_per_pipeline(client: TestClient) -> None:
    token = _manager_token(client)
    _seed_pipeline(client)

    row = next(
        r
        for r in _get(client, token, "system-health")["pipelines"]
        if r["pipeline_name"] == "learning_evidence_extraction"
    )

    assert row["total"] == 4
    assert row["failed"] == 1
    assert row["failure_rate"] == 0.25


def test_duration_stats_ignore_the_untimed_batch_rows(client: TestClient) -> None:
    token = _manager_token(client)
    _seed_pipeline(client)

    row = next(
        r
        for r in _get(client, token, "system-health")["pipelines"]
        if r["pipeline_name"] == "learning_evidence_extraction"
    )

    # Only the two live runs carry a real duration. Counting the zeros would
    # report a median of ~1.3s for work that actually takes seconds.
    assert row["timed_count"] == 2
    assert row["median_ms"] == 5305
    assert row["max_ms"] == 7960


def test_failures_are_grouped_by_their_error_so_one_systematic_cause_stands_out(
    client: TestClient,
) -> None:
    token = _manager_token(client)
    _seed_pipeline(client)

    failures = _get(client, token, "system-health")["failures"]

    assert len(failures) == 1
    assert failures[0]["count"] == 1
    assert "ExtractedLearningEvidence" in failures[0]["error"]


def test_system_health_is_empty_not_broken_on_a_fresh_deployment(client: TestClient) -> None:
    token = _manager_token(client)
    data = _get(client, token, "system-health")
    assert data["pipelines"] == []
    assert data["failures"] == []
    assert data["retry_burden"] == []


# ── Reply delays ─────────────────────────────────────────────────────────────


def _seed_replies(client: TestClient) -> None:
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo

    async def _setup() -> None:
        student = await user_repo.create_user("delay_sam", "securepass12345", "user")
        await repo.ensure_session("pair-delay-1", kind="pair_coder", user_id=str(student.id))
        conn = repo._conn

        async def _msg(role: str, ts: str, content: str = "x") -> None:
            await conn.execute(
                "INSERT INTO messages (conv_id, role, content, ts, hidden)"
                " VALUES ('pair-delay-1', ?, ?, ?, 0)",
                (role, content, ts),
            )

        # 20s reply, then 4m, then 30m — one either side of the cache boundary.
        await _msg("assistant", "2026-08-18T10:00:00+00:00")
        await _msg("user", "2026-08-18T10:00:20+00:00")
        await _msg("assistant", "2026-08-18T10:01:00+00:00")
        await _msg("user", "2026-08-18T10:05:00+00:00")
        await _msg("assistant", "2026-08-18T10:06:00+00:00")
        await _msg("user", "2026-08-18T10:36:00+00:00")
        await conn.commit()

    asyncio.run(_setup())


def test_reply_delays_are_binned_and_totalled(client: TestClient) -> None:
    token = _manager_token(client)
    _seed_replies(client)

    data = _get(client, token, "reply-delays")

    assert data["total"] == 3
    assert sum(b["count"] for b in data["bins"]) == 3
    # Every bin is returned, empty ones included: the gaps are part of the shape.
    assert len(data["bins"]) > 3
    assert all("label" in b for b in data["bins"])


def test_reports_the_share_inside_the_prompt_cache_window(client: TestClient) -> None:
    token = _manager_token(client)
    _seed_replies(client)

    data = _get(client, token, "reply-delays")

    # Two of three replies landed under five minutes. This percentage is the
    # whole reason the measurement exists, so it is computed here rather than
    # left for the reader to total off the bars.
    assert data["within_cache_window"] == 2
    assert data["within_cache_window_pct"] == 66.7
    assert data["cache_window_seconds"] == 300


def test_reply_delays_break_down_by_session_kind(client: TestClient) -> None:
    token = _manager_token(client)
    _seed_replies(client)

    data = _get(client, token, "reply-delays")
    kinds = {row["kind"]: row for row in data["by_kind"]}

    # A kind whose replies routinely fall outside the window is a different
    # problem from a cohort-wide drift, so the split has to survive.
    assert kinds["pair_coder"]["total"] == 3


def test_reply_delays_are_empty_not_broken_on_a_fresh_deployment(client: TestClient) -> None:
    token = _manager_token(client)
    data = _get(client, token, "reply-delays")
    assert data["total"] == 0
    assert data["within_cache_window_pct"] is None


def test_both_endpoints_require_a_manager(client: TestClient) -> None:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "healthstudent", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    student = client.post(
        "/auth/login", json={"username": "healthstudent", "password": "securepass12345"}
    ).json()["token"]

    for path in ("system-health", "reply-delays"):
        resp = client.get(
            f"/manager/analytics/{path}", headers={"Authorization": f"Bearer {student}"}
        )
        assert resp.status_code == 403, path
