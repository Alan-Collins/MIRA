"""Manager stats endpoints: GET /manager/stats/summary, GET /manager/stats/user/{user_id}."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from .identity import resolve_student_key

router = APIRouter(prefix="/manager/stats")


class KindStat(BaseModel):
    kind: str
    session_count: int
    message_count: int


class UserStat(BaseModel):
    user_id: str
    total_sessions: int
    total_messages: int
    last_active: str | None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


class ModelTokenStat(BaseModel):
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int


class SummaryResponse(BaseModel):
    by_kind: list[KindStat]
    by_user: list[UserStat]


class HourlyStat(BaseModel):
    hour: int
    unique_users: int


class SessionDetail(BaseModel):
    conv_id: str
    kind: str
    created_at: str
    message_count: int


class UserDetailResponse(BaseModel):
    user_id: str
    total_sessions: int
    total_messages: int
    first_active: str | None
    last_active: str | None
    sessions: list[SessionDetail]


@router.get("/summary", response_model=SummaryResponse)
async def get_summary(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> SummaryResponse:
    conn = request.app.state.repo._conn

    async with conn.execute(
        """
        SELECT s.kind,
               COUNT(DISTINCT s.conv_id) AS session_count,
               COUNT(m.id)               AS message_count
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        GROUP BY s.kind
        ORDER BY s.kind
        """
    ) as cur:
        kind_rows = await cur.fetchall()

    async with conn.execute(
        """
        SELECT s.user_id,
               COUNT(DISTINCT s.conv_id)             AS total_sessions,
               COUNT(m.id)                           AS total_messages,
               MAX(m.ts)                             AS last_active,
               COALESCE(usage.input_tokens, 0)           AS input_tokens,
               COALESCE(usage.output_tokens, 0)          AS output_tokens,
               COALESCE(usage.cache_read_tokens, 0)      AS cache_read_tokens,
               COALESCE(usage.cache_creation_tokens, 0)  AS cache_creation_tokens
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        LEFT JOIN users user_row ON user_row.username = s.user_id OR CAST(user_row.id AS TEXT) = s.user_id
        LEFT JOIN (
            SELECT user_id,
                   SUM(input_tokens)           AS input_tokens,
                   SUM(output_tokens)          AS output_tokens,
                   SUM(cache_read_tokens)      AS cache_read_tokens,
                   SUM(cache_creation_tokens)  AS cache_creation_tokens
            FROM llm_usage GROUP BY user_id
        ) usage ON usage.user_id = user_row.id
        WHERE s.user_id IS NOT NULL
        GROUP BY s.user_id
        ORDER BY last_active DESC NULLS LAST
        """
    ) as cur:
        user_rows = await cur.fetchall()

    return SummaryResponse(
        by_kind=[
            KindStat(kind=r[0], session_count=r[1], message_count=r[2])
            for r in kind_rows
        ],
        by_user=[
            UserStat(
                user_id=r[0], total_sessions=r[1], total_messages=r[2], last_active=r[3],
                input_tokens=r[4], output_tokens=r[5],
                cache_read_tokens=r[6], cache_creation_tokens=r[7],
            )
            for r in user_rows
        ],
    )


@router.get("/hourly-active", response_model=list[HourlyStat])
async def get_hourly_active(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[HourlyStat]:
    conn = request.app.state.repo._conn
    async with conn.execute(
        """
        SELECT CAST(strftime('%H', m.ts) AS INTEGER) AS hour,
               COUNT(DISTINCT s.user_id)              AS unique_users
        FROM messages m
        JOIN sessions s ON m.conv_id = s.conv_id
        WHERE s.user_id IS NOT NULL
        GROUP BY hour
        ORDER BY hour
        """
    ) as cur:
        rows = await cur.fetchall()
    by_hour = {r[0]: r[1] for r in rows}
    return [HourlyStat(hour=h, unique_users=by_hour.get(h, 0)) for h in range(24)]


async def _numeric_id_for_username(conn, username: str) -> int | None:
    async with conn.execute("SELECT id FROM users WHERE username = ?", (username,)) as cur:
        row = await cur.fetchone()
    return row[0] if row else None


@router.get("/user/{user_id}/tokens", response_model=list[ModelTokenStat])
async def get_user_token_detail(
    user_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[ModelTokenStat]:
    conn = request.app.state.repo._conn
    username = await resolve_student_key(conn, user_id)
    numeric_id = await _numeric_id_for_username(conn, username)
    if numeric_id is None:
        raise HTTPException(status_code=404, detail="User not found")
    async with conn.execute(
        """SELECT model,
                  SUM(input_tokens), SUM(output_tokens),
                  SUM(cache_read_tokens), SUM(cache_creation_tokens)
           FROM llm_usage WHERE user_id = ?
           GROUP BY model ORDER BY SUM(input_tokens) DESC""",
        (numeric_id,),
    ) as cur:
        rows = await cur.fetchall()
    return [
        ModelTokenStat(
            model=r[0], input_tokens=r[1], output_tokens=r[2],
            cache_read_tokens=r[3], cache_creation_tokens=r[4],
        )
        for r in rows
    ]


@router.get("/user/{user_id}", response_model=UserDetailResponse)
async def get_user_detail(
    user_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> UserDetailResponse:
    conn = request.app.state.repo._conn
    response_user_id = str(user_id).strip()
    username = await resolve_student_key(conn, user_id)
    numeric_id = await _numeric_id_for_username(conn, username)
    session_ids = [username]
    if numeric_id is not None:
        session_ids.append(str(numeric_id))
    placeholders = ",".join("?" for _ in session_ids)

    # Validate user exists
    async with conn.execute("SELECT id FROM users WHERE username = ?", (username,)) as cur:
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="User not found")

    async with conn.execute(
        f"""
        SELECT COUNT(DISTINCT s.conv_id),
               COUNT(m.id),
               MIN(s.created_at),
               MAX(m.ts)
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        WHERE s.user_id IN ({placeholders})
        """,
        tuple(session_ids),
    ) as cur:
        agg = await cur.fetchone()

    async with conn.execute(
        f"""
        SELECT s.conv_id, s.kind, s.created_at, COUNT(m.id) AS message_count
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        WHERE s.user_id IN ({placeholders})
        GROUP BY s.conv_id
        ORDER BY s.created_at DESC
        """,
        tuple(session_ids),
    ) as cur:
        session_rows = await cur.fetchall()

    return UserDetailResponse(
        user_id=response_user_id,
        total_sessions=agg[0] or 0,
        total_messages=agg[1] or 0,
        first_active=agg[2],
        last_active=agg[3],
        sessions=[
            SessionDetail(conv_id=r[0], kind=r[1], created_at=r[2], message_count=r[3])
            for r in session_rows
        ],
    )
