"""aiosqlite-backed ConfigRepository for system-wide settings."""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Valid AI-mentor personality keys; each maps to a prompt file under
# docs/prompts/personalities/<key>.md. Used both as the course-wide default
# (mentor_personality config key) and the per-student override.
MENTOR_PERSONALITIES: frozenset[str] = frozenset(
    {"warm", "formal", "socratic", "mentor"}
)
DEFAULT_MENTOR_PERSONALITY = "socratic"


CONFIG_DEFAULTS: dict[str, str] = {
    "mentor_model": "claude-sonnet-4-6",
    "student_model": "claude-sonnet-4-6",
    "pair_coder_model": "claude-sonnet-4-6",
    "broken_code_model": "claude-sonnet-4-6",
    "summarizer_model": "claude-sonnet-4-6",
    "objective_extraction_model": "claude-sonnet-4-6",
    "material_indexing_model": "claude-sonnet-4-6",
    "max_tokens": "8096",
    "mentor_personality": DEFAULT_MENTOR_PERSONALITY,
    "ws_min_message_interval": "3.0",
    "daily_input_token_cap": "200000",
    "daily_output_token_cap": "50000",
    "cap_cache_read_weight": "0.10",
    "cap_cache_creation_weight": "1.25",
    "tool_use_loop_cap": "20",
    # Gate for the manager-focused post-session analytics pipeline (manager
    # session insights, concern flags/events, per-student manager profile
    # rebuild). Default off — these run only when a manager turns this on, and
    # only for sessions whose pipeline fires after the toggle (not retroactive).
    # Student-facing extraction (learning evidence, mastery, session summaries)
    # is unaffected. See summarization/summarizer.py `_manager_pipelines_enabled`.
    "manager_pipelines_enabled": "false",
    # Free-form warning banner shown on student home pages. Empty = no banner.
    # `student_banner_updated_at` is bumped whenever the text changes and acts as
    # the dismissal version: students dismiss a specific version client-side, and a
    # new version re-shows the banner for everyone. See banner_routes.py.
    "student_banner_text": "",
    "student_banner_updated_at": "",
    # Data retention window in days for conversation-level data (sessions,
    # messages, audit logs, hidden-test runs). Empty = retention disabled: no
    # data is ever auto-purged until a real value is set. Derived per-objective
    # state (mastery, evidence events, profiles) is kept regardless. See
    # docs/data-retention.md.
    "retention_days": "",
}


class ConfigRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get(self, key: str) -> str | None:
        async with self._conn.execute(
            "SELECT value FROM system_config WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def set(self, key: str, value: str) -> None:
        await self._conn.execute(
            "INSERT INTO system_config (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, _now_iso()),
        )
        await self._conn.commit()

    async def list_all(self) -> dict[str, str]:
        async with self._conn.execute(
            "SELECT key, value FROM system_config ORDER BY key"
        ) as cur:
            rows = await cur.fetchall()
        return {r[0]: r[1] for r in rows}
