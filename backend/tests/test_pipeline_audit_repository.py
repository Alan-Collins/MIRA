from __future__ import annotations

from pathlib import Path

import pytest

from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def repo(sqlite_repo: SqliteRepository) -> PipelineAuditRepository:
    return PipelineAuditRepository(sqlite_repo._conn)


async def test_pipeline_audit_logs_persist_debug_fields(repo: PipelineAuditRepository) -> None:
    created = await repo.create_log(
        audit_uid="aud-1",
        pipeline_name="summarizer",
        entity_type="session",
        entity_id="conv-1",
        conv_id="conv-1",
        user_id=1,
        model="claude-sonnet",
        label="session summary",
        rendered_prompt="Summarize this.",
        input_json={"messages": ["hello"]},
        output_config_json={"type": "object"},
        raw_output='{"ok":true}',
        parsed_output_json={"ok": True},
        validation_error="missing field",
        screener_result_json={"allowed": False},
        status="failed",
        duration_ms=42,
    )

    fetched = await repo.get_log(created.id)

    assert fetched is not None
    assert fetched.audit_uid == "aud-1"
    assert fetched.rendered_prompt == "Summarize this."
    assert fetched.input_json == {"messages": ["hello"]}
    assert fetched.output_config_json == {"type": "object"}
    assert fetched.raw_output == '{"ok":true}'
    assert fetched.parsed_output_json == {"ok": True}
    assert fetched.validation_error == "missing field"
    assert fetched.screener_result_json == {"allowed": False}
    assert fetched.status == "failed"
    assert fetched.duration_ms == 42


async def test_list_logs_filters_by_pipeline_name(repo: PipelineAuditRepository) -> None:
    await repo.create_log(audit_uid="aud-a", pipeline_name="summarizer", status="succeeded")
    await repo.create_log(audit_uid="aud-b", pipeline_name="other_pipeline", status="succeeded")

    logs = await repo.list_logs(pipeline_name="summarizer")

    assert [log.audit_uid for log in logs] == ["aud-a"]
