"""Data-retention purge: age out conversation-level data past a window.

Deletes raw conversation data (sessions, messages, hidden-test runs,
conversation-tied audit logs) for sessions older than ``retention_days``. The
derived per-objective rollup — ``learning_evidence_events``,
``student_objective_states`` — and operational ``llm_usage`` are kept (decision
recorded in PROGRESS.md / docs/operations/data-retention.md).

Disabled by default: ``retention_days`` empty/None/<=0 is a no-op so nothing is
silently purged until an instructor chooses a window.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import aiosqlite

logger = logging.getLogger(__name__)


def _coerce_days(retention_days: int | str | None) -> int:
    """Return a positive int day count, or 0 when retention is disabled."""
    if retention_days is None:
        return 0
    try:
        days = int(retention_days)
    except (TypeError, ValueError):
        return 0
    return days if days > 0 else 0


async def purge_expired_conversation_data(
    conn: aiosqlite.Connection,
    retention_days: int | str | None,
) -> int:
    """Purge conversation-level data older than the window. Returns sessions purged.

    A no-op (returns 0) when retention is disabled. Runs as one transaction so a
    partial purge can't leave dangling FKs.
    """
    days = _coerce_days(retention_days)
    if days == 0:
        return 0

    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    async with conn.execute(
        "SELECT conv_id FROM sessions WHERE created_at < ?", (cutoff,)
    ) as cur:
        old_convs = [r[0] for r in await cur.fetchall()]
    if not old_convs:
        return 0

    await purge_conversations(conn, old_convs)

    await conn.commit()
    logger.info("retention purge removed %d session(s) older than %d days", len(old_convs), days)
    return len(old_convs)


async def purge_conversations(
    conn: aiosqlite.Connection,
    conv_ids: list[str],
) -> None:
    """Delete the named conversations and everything hanging off them.

    Shared by the retention sweep (purge by age) and course-run deletion (purge by
    membership). The *selection* differs; the settling order does not, and getting
    that order wrong surfaces as ``FOREIGN KEY constraint failed`` rather than as a
    stale row — so there is deliberately one copy of it.

    Does **not** commit: the caller owns the transaction, so a partial purge can't
    leave dangling FKs behind.
    """
    if not conv_ids:
        return

    ph = ",".join("?" * len(conv_ids))

    # Per-session rows that FK to sessions(conv_id) — delete before the session.
    for table in (
        "messages",
        "session_summaries",
    ):
        await conn.execute(
            f"DELETE FROM {table} WHERE conv_id IN ({ph})", conv_ids
        )

    # Issue reports survive (operational), but drop their dangling conv link.
    await conn.execute(
        f"UPDATE issue_reports SET conv_id = NULL WHERE conv_id IN ({ph})",
        conv_ids,
    )

    # Conversation-level data with a free-text conv_id (no session FK).
    await conn.execute(
        f"DELETE FROM hidden_test_runs WHERE conv_id IN ({ph})", conv_ids
    )
    await conn.execute(
        f"DELETE FROM probe_runs WHERE conv_id IN ({ph})", conv_ids
    )

    # Conversation-tied audit logs (course-setup logs have conv_id NULL and are
    # left intact). Null the candidate FK first (it has no ON DELETE clause);
    # objective_material_summaries.audit_log_id is ON DELETE SET NULL already.
    await conn.execute(
        f"""UPDATE objective_extraction_candidates SET audit_log_id = NULL
            WHERE audit_log_id IN (
                SELECT id FROM pipeline_audit_logs WHERE conv_id IN ({ph})
            )""",
        conv_ids,
    )
    await conn.execute(
        f"DELETE FROM pipeline_audit_logs WHERE conv_id IN ({ph})", conv_ids
    )

    # Self-FK: a surviving child session may point at a purged parent. Null it
    # so the parent delete doesn't violate the FK.
    await conn.execute(
        f"""UPDATE sessions SET parent_conv_id = NULL
            WHERE parent_conv_id IN ({ph}) AND conv_id NOT IN ({ph})""",
        conv_ids + conv_ids,
    )

    await conn.execute(
        f"DELETE FROM sessions WHERE conv_id IN ({ph})", conv_ids
    )
