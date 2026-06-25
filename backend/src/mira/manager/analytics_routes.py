"""Manager analytics endpoints."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..auth.middleware import require_role
from ..auth.models import User
from ..summarization.summarizer import LEARNING_EVIDENCE_PIPELINE_NAME
from .analytics_service import ManagerAnalyticsService

router = APIRouter(prefix="/manager/analytics")


class EvidenceRunCodeRequest(BaseModel):
    snapshot_index: int = Field(ge=0)


def _service(request: Request) -> ManagerAnalyticsService:
    return request.app.state.manager_analytics_service


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    if " " in normalized:
        normalized = normalized.replace(" ", "+", 1)
    return datetime.fromisoformat(normalized)


def _event_payload(event) -> dict:
    source_json = event.source_json if isinstance(event.source_json, dict) else {}
    return {
        "id": event.id,
        "event_uid": event.event_uid,
        "user_id": event.user_id,
        "course_run_id": event.course_run_id,
        "objective_id": event.objective_id,
        "exercise_id": event.exercise_id,
        "conv_id": event.conv_id,
        "session_id": event.session_id,
        "status": event.status,
        "evidence_kind": event.evidence_kind,
        "evidence_excerpt": event.evidence_excerpt,
        "interpretation": event.interpretation,
        "confidence": event.confidence,
        "assistance_context": source_json.get("assistance_context"),
        "source_json": event.source_json,
        "created_at": event.created_at,
    }


def _audit_payload(log) -> dict:
    return {
        "id": log.id,
        "audit_uid": log.audit_uid,
        "pipeline_name": log.pipeline_name,
        "entity_type": log.entity_type,
        "entity_id": log.entity_id,
        "conv_id": log.conv_id,
        "user_id": log.user_id,
        "model": log.model,
        "label": log.label,
        "rendered_prompt": log.rendered_prompt,
        "input_json": log.input_json,
        "output_config_json": log.output_config_json,
        "raw_output": log.raw_output,
        "parsed_output_json": log.parsed_output_json,
        "validation_error": log.validation_error,
        "screener_result_json": log.screener_result_json,
        "status": log.status,
        "duration_ms": log.duration_ms,
        "created_at": log.created_at,
    }


@router.get("/overview")
async def get_overview(
    request: Request,
    at: str | None = None,
    module_id: int | None = None,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_overview(at=_parse_datetime(at), module_id=module_id)


@router.get("/mastery-grid")
async def get_mastery_grid(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_mastery_grid()


@router.get("/concerns")
async def get_concerns(
    request: Request,
    status: str = "active",
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_concerns(status)


@router.patch("/concerns/{concern_id}/review")
async def review_concern(
    concern_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    """Clear a concern from the manager UI. It stays queryable by the manager assistant."""
    await _service(request).mark_concern_reviewed(concern_id)
    return {"ok": True}


@router.get("/exercises/{exercise_id}")
async def get_exercise_detail(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_exercise_detail(exercise_id)


@router.get("/students/{user_id}")
async def get_student_detail(
    user_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_student_detail(user_id)


@router.get("/students")
async def search_students(
    request: Request,
    query: str | None = None,
    topic: str | None = None,
    topic_state: str | None = None,
    trend: str | None = None,
    concern_status: str | None = None,
    limit: int = 20,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).search_students(
        query=query,
        topic=topic,
        topic_state=topic_state,
        trend=trend,
        concern_status=concern_status,
        limit=limit,
    )


@router.get("/topics/{topic}")
async def get_topic_detail(
    topic: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_topic_detail(topic)


@router.get("/debug/objectives/{objective_id}")
async def get_objective_debug(
    objective_id: int,
    request: Request,
    user_id: str | None = None,
    exercise_id: int | None = None,
    at: str | None = None,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_objective_debug(
        objective_id,
        user_id=user_id,
        exercise_id=exercise_id,
        at=_parse_datetime(at),
    )


@router.get("/evidence/{conv_id}")
async def get_evidence(
    conv_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_evidence(conv_id)


@router.post("/evidence/{conv_id}/run-code")
async def run_evidence_code(
    conv_id: str,
    body: EvidenceRunCodeRequest,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).run_evidence_code(conv_id, body.snapshot_index)


@router.get("/evidence/{conv_id}/hidden-test-runs")
async def get_hidden_test_runs(
    conv_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    return await _service(request).get_hidden_test_runs(conv_id)


@router.get("/evidence/{conv_id}/extraction-debug")
async def get_extraction_debug(
    conv_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> dict:
    audit_repo = request.app.state.pipeline_audit_repo
    evidence_repo = request.app.state.evidence_repo
    profile_repo = request.app.state.profile_repo
    logs = await audit_repo.list_logs(
        pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME,
        conv_id=conv_id,
    )
    events = await evidence_repo.list_events(conv_id=conv_id)
    async with profile_repo._conn.execute(
        "SELECT summary_text FROM session_summaries WHERE conv_id = ? ORDER BY id DESC LIMIT 1",
        (conv_id,),
    ) as cur:
        row = await cur.fetchone()
    latest = logs[-1] if logs else None
    return {
        "conv_id": conv_id,
        "transcript": latest.input_json.get("transcript") if latest and latest.input_json else None,
        "extraction_context": latest.input_json if latest else None,
        "rendered_prompt": latest.rendered_prompt if latest else None,
        "raw_output": latest.raw_output if latest else None,
        "parsed_output": latest.parsed_output_json if latest else None,
        "validation_errors": latest.validation_error if latest else None,
        "audit_logs": [_audit_payload(log) for log in logs],
        "evidence_events": [_event_payload(event) for event in events],
        "rendered_markdown_debug_summary": row[0] if row is not None else None,
    }
