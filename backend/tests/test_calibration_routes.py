"""HTTP tests for the manager calibration endpoints."""

from __future__ import annotations

import asyncio
import csv
import io
import zipfile

from fastapi.testclient import TestClient

from .conftest import app_uid
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.summarization.summarizer import LEARNING_EVIDENCE_PIPELINE_NAME


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]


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


async def _seed(client: TestClient) -> None:
    repo = client.app.state.repo
    uid = await app_uid(client, "stu")
    await repo.ensure_session("pair-cal-1", kind="pair_coder", user_id=uid)
    await repo.append_message("pair-cal-1", "user", "loops are easy")
    await PipelineAuditRepository(repo._conn).create_log(
        audit_uid="aud-cal-1",
        pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME,
        status="succeeded",
        conv_id="pair-cal-1",
        user_id=uid,
        input_json={"transcript": "HUMAN USER: loops are easy", "objectives": []},
    )
    await EvidenceRepository(repo._conn).append_event(
        event_uid="ev-cal-1",
        user_id=uid,
        course_run_id=None,
        objective_id=None,
        exercise_id=None,
        conv_id="pair-cal-1",
        session_id="stu_pair_1",
        status="mastered",
        evidence_kind="student_statement",
        evidence_excerpt="loops are easy",
        interpretation="confident",
        confidence="high",
        source_json={"objective_slug": "loops"},
    )


def test_sample_requires_manager(client: TestClient) -> None:
    resp = client.get(
        "/manager/analytics/calibration/sample",
        headers={"Authorization": f"Bearer {_user_token(client)}"},
    )
    assert resp.status_code == 403


def test_sample_returns_zip(client: TestClient) -> None:
    asyncio.get_event_loop().run_until_complete(_seed(client))
    resp = client.get(
        "/manager/analytics/calibration/sample?n=5",
        headers={"Authorization": f"Bearer {_manager_token(client)}"},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(resp.content))
    assert "labels.csv" in zf.namelist()


def test_import_and_report_round_trip(client: TestClient) -> None:
    asyncio.get_event_loop().run_until_complete(_seed(client))
    headers = {"Authorization": f"Bearer {_manager_token(client)}"}

    # Build a filled label sheet that agrees with the extractor on loops.
    out = io.StringIO()
    writer = csv.DictWriter(
        out, fieldnames=["conv_id", "objective_id", "objective_slug", "kind", "human_status"]
    )
    writer.writeheader()
    writer.writerow(
        {
            "conv_id": "pair-cal-1",
            "objective_id": "",
            "objective_slug": "loops",
            "kind": "pair_coder",
            "human_status": "mastered",
        }
    )

    imp = client.post(
        "/manager/analytics/calibration/labels?labeller=alan",
        content=out.getvalue(),
        headers={**headers, "Content-Type": "text/csv"},
    )
    assert imp.status_code == 200
    assert imp.json()["imported"] == 1

    report = client.get(
        "/manager/analytics/calibration/report?labeller=alan",
        headers=headers,
    )
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("text/markdown")
    assert "Evidence Calibration Report — alan" in report.text
    assert "100.0%" in report.text  # the one labelled unit agrees


def test_report_requires_manager(client: TestClient) -> None:
    resp = client.get(
        "/manager/analytics/calibration/report?labeller=alan",
        headers={"Authorization": f"Bearer {_user_token(client)}"},
    )
    assert resp.status_code == 403
