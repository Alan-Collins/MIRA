"""Repository for inspectable pipeline audit logs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any

import aiosqlite


JsonValue = dict[str, Any] | list[Any] | str | int | float | bool | None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode(value: JsonValue | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _decode(value: str | None) -> JsonValue | None:
    if value is None:
        return None
    return json.loads(value)


@dataclass(frozen=True)
class PipelineAuditLog:
    id: int
    audit_uid: str
    pipeline_name: str
    entity_type: str | None
    entity_id: str | None
    conv_id: str | None
    user_id: str | None
    model: str | None
    label: str | None
    rendered_prompt: str | None
    input_json: JsonValue | None
    output_config_json: JsonValue | None
    raw_output: str | None
    parsed_output_json: JsonValue | None
    validation_error: str | None
    screener_result_json: JsonValue | None
    unresolved_ids_json: JsonValue | None
    status: str
    duration_ms: int | None
    created_at: str


_COLS = (
    "id, audit_uid, pipeline_name, entity_type, entity_id, conv_id, user_id,"
    " model, label, rendered_prompt, input_json, output_config_json, raw_output,"
    " parsed_output_json, validation_error, screener_result_json,"
    " unresolved_ids_json, status, duration_ms, created_at"
)


def _row_to_log(row: tuple) -> PipelineAuditLog:
    return PipelineAuditLog(
        id=row[0],
        audit_uid=row[1],
        pipeline_name=row[2],
        entity_type=row[3],
        entity_id=row[4],
        conv_id=row[5],
        user_id=row[6],
        model=row[7],
        label=row[8],
        rendered_prompt=row[9],
        input_json=_decode(row[10]),
        output_config_json=_decode(row[11]),
        raw_output=row[12],
        parsed_output_json=_decode(row[13]),
        validation_error=row[14],
        screener_result_json=_decode(row[15]),
        unresolved_ids_json=_decode(row[16]),
        status=row[17],
        duration_ms=row[18],
        created_at=row[19],
    )


class PipelineAuditRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create_log(
        self,
        *,
        audit_uid: str,
        pipeline_name: str,
        status: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        conv_id: str | None = None,
        user_id: str | None = None,
        model: str | None = None,
        label: str | None = None,
        rendered_prompt: str | None = None,
        input_json: JsonValue | None = None,
        output_config_json: JsonValue | None = None,
        raw_output: str | None = None,
        parsed_output_json: JsonValue | None = None,
        validation_error: str | None = None,
        screener_result_json: JsonValue | None = None,
        duration_ms: int | None = None,
    ) -> PipelineAuditLog:
        async with self._conn.execute(
            "INSERT INTO pipeline_audit_logs"
            " (audit_uid, pipeline_name, entity_type, entity_id, conv_id, user_id,"
            " model, label, rendered_prompt, input_json, output_config_json,"
            " raw_output, parsed_output_json, validation_error, screener_result_json,"
            " status, duration_ms, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                audit_uid,
                pipeline_name,
                entity_type,
                entity_id,
                conv_id,
                user_id,
                model,
                label,
                rendered_prompt,
                _encode(input_json),
                _encode(output_config_json),
                raw_output,
                _encode(parsed_output_json),
                validation_error,
                _encode(screener_result_json),
                status,
                duration_ms,
                _now_iso(),
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_log(row_id)
        assert result is not None
        return result

    async def record_unresolved_ids(
        self, log_id: int, payload: JsonValue
    ) -> None:
        """Attach the extraction's unresolved-identifier tally to its audit row.

        An UPDATE rather than a ``create_log`` argument because the row is written
        *before* persistence runs — the tally is only known once every extracted
        identifier has been resolved (or not) against the database.
        """
        await self._conn.execute(
            "UPDATE pipeline_audit_logs SET unresolved_ids_json = ? WHERE id = ?",
            (_encode(payload), log_id),
        )
        await self._conn.commit()

    async def get_log(self, log_id: int) -> PipelineAuditLog | None:
        async with self._conn.execute(
            f"SELECT {_COLS} FROM pipeline_audit_logs WHERE id = ?",
            (log_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_log(row) if row is not None else None

    async def list_logs(
        self,
        *,
        pipeline_name: str | None = None,
        conv_id: str | None = None,
    ) -> list[PipelineAuditLog]:
        clauses = []
        params = []
        if pipeline_name is not None:
            clauses.append("pipeline_name = ?")
            params.append(pipeline_name)
        if conv_id is not None:
            clauses.append("conv_id = ?")
            params.append(conv_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT {_COLS} FROM pipeline_audit_logs{where} ORDER BY created_at, id"
        async with self._conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [_row_to_log(row) for row in rows]
