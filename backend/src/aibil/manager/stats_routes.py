"""Manager stats endpoints: GET /manager/stats/summary, GET /manager/stats/user/{user_id}."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User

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


class SummaryResponse(BaseModel):
    by_kind: list[KindStat]
    by_user: list[UserStat]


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
               COUNT(DISTINCT s.conv_id) AS total_sessions,
               COUNT(m.id)               AS total_messages,
               MAX(m.ts)                 AS last_active
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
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
            UserStat(user_id=r[0], total_sessions=r[1], total_messages=r[2], last_active=r[3])
            for r in user_rows
        ],
    )


@router.get("/user/{user_id}", response_model=UserDetailResponse)
async def get_user_detail(
    user_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> UserDetailResponse:
    conn = request.app.state.repo._conn

    # Validate user exists
    async with conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)) as cur:
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="User not found")

    async with conn.execute(
        """
        SELECT COUNT(DISTINCT s.conv_id),
               COUNT(m.id),
               MIN(s.created_at),
               MAX(m.ts)
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        WHERE s.user_id = ?
        """,
        (str(user_id),),
    ) as cur:
        agg = await cur.fetchone()

    async with conn.execute(
        """
        SELECT s.conv_id, s.kind, s.created_at, COUNT(m.id) AS message_count
        FROM sessions s
        LEFT JOIN messages m ON m.conv_id = s.conv_id
        WHERE s.user_id = ?
        GROUP BY s.conv_id
        ORDER BY s.created_at DESC
        """,
        (str(user_id),),
    ) as cur:
        session_rows = await cur.fetchall()

    return UserDetailResponse(
        user_id=str(user_id),
        total_sessions=agg[0] or 0,
        total_messages=agg[1] or 0,
        first_active=agg[2],
        last_active=agg[3],
        sessions=[
            SessionDetail(conv_id=r[0], kind=r[1], created_at=r[2], message_count=r[3])
            for r in session_rows
        ],
    )
