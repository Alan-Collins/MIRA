"""Manager stats endpoints: GET /manager/stats/summary, GET /manager/stats/user/{user_id}."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from ..llm import pricing
from .identity import resolve_student_key
from .spend_breakdown import (
    BreakdownRow,
    TrendRow,
    aggregate_spend_breakdown,
    aggregate_spend_trend,
)

router = APIRouter(prefix="/manager/stats")


_DEFAULT_CACHE_READ_WEIGHT = 0.10
_DEFAULT_CACHE_CREATION_WEIGHT = 1.25


async def _resolve_cache_weights(config_repo) -> tuple[float, float]:
    """Read the cache-weight config keys with safe fallbacks."""
    if config_repo is None:
        return _DEFAULT_CACHE_READ_WEIGHT, _DEFAULT_CACHE_CREATION_WEIGHT
    read_val = await config_repo.get("cap_cache_read_weight")
    write_val = await config_repo.get("cap_cache_creation_weight")
    try:
        read_w = float(read_val) if read_val is not None else _DEFAULT_CACHE_READ_WEIGHT
    except ValueError:
        read_w = _DEFAULT_CACHE_READ_WEIGHT
    try:
        write_w = float(write_val) if write_val is not None else _DEFAULT_CACHE_CREATION_WEIGHT
    except ValueError:
        write_w = _DEFAULT_CACHE_CREATION_WEIGHT
    return read_w, write_w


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
    effective_input_tokens: int = 0
    estimated_spend_usd: float = 0.0
    cache_hit_rate: float = 0.0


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


# TODO(multi-manager): every aggregation in this module spans the full users /
# sessions / llm_usage tables. When supporting multiple managers, every query
# below needs a WHERE clause scoping rows to the requesting manager's cohort
# (a students-per-manager mapping table will be required first).
@router.get("/summary", response_model=SummaryResponse)
async def get_summary(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> SummaryResponse:
    conn = request.app.state.repo._conn
    config_repo = getattr(request.app.state, "config_repo", None)
    cache_read_w, cache_creation_w = await _resolve_cache_weights(config_repo)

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

    # Per-(user, model) token sums let us apply model-aware pricing while still
    # rolling totals up to one row per user.
    async with conn.execute(
        """
        SELECT u.user_id, u.model,
               SUM(u.input_tokens), SUM(u.output_tokens),
               SUM(u.cache_read_tokens), SUM(u.cache_creation_tokens)
        FROM llm_usage u
        GROUP BY u.user_id, u.model
        """
    ) as cur:
        usage_rows = await cur.fetchall()

    # numeric user id -> aggregated token / spend record
    usage_by_user_id: dict[int, dict] = {}
    for uid_int, model, inp, out, cr, cc in usage_rows:
        bucket = usage_by_user_id.setdefault(
            uid_int,
            {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0, "spend": 0.0},
        )
        bucket["input"] += inp or 0
        bucket["output"] += out or 0
        bucket["cache_read"] += cr or 0
        bucket["cache_creation"] += cc or 0
        bucket["spend"] += pricing.estimated_spend_usd(
            model=model or "",
            input_tokens=inp or 0,
            output_tokens=out or 0,
            cache_creation_tokens=cc or 0,
            cache_read_tokens=cr or 0,
        )

    # Map session.user_id (stored as the string username or numeric-id-as-text)
    # to the numeric users.id, so the usage rows above can be looked up.
    async with conn.execute("SELECT id, username FROM users") as cur:
        user_lookup_rows = await cur.fetchall()
    numeric_id_for_session_key: dict[str, int] = {}
    for uid, username in user_lookup_rows:
        numeric_id_for_session_key[str(uid)] = uid
        if username:
            numeric_id_for_session_key[username] = uid

    by_user: list[UserStat] = []
    for r in user_rows:
        session_key, total_sessions, total_messages, last_active = r
        numeric_id = numeric_id_for_session_key.get(session_key)
        bucket = usage_by_user_id.get(numeric_id) if numeric_id is not None else None

        input_tokens = bucket["input"] if bucket else 0
        output_tokens = bucket["output"] if bucket else 0
        cache_read_tokens = bucket["cache_read"] if bucket else 0
        cache_creation_tokens = bucket["cache_creation"] if bucket else 0
        spend = bucket["spend"] if bucket else 0.0

        effective_input = (
            input_tokens
            + int(round(cache_read_tokens * cache_read_w))
            + int(round(cache_creation_tokens * cache_creation_w))
        )
        input_total = input_tokens + cache_read_tokens + cache_creation_tokens
        cache_hit_rate = (cache_read_tokens / input_total) if input_total > 0 else 0.0

        by_user.append(
            UserStat(
                user_id=session_key,
                total_sessions=total_sessions,
                total_messages=total_messages,
                last_active=last_active,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_read_tokens=cache_read_tokens,
                cache_creation_tokens=cache_creation_tokens,
                effective_input_tokens=effective_input,
                estimated_spend_usd=spend,
                cache_hit_rate=cache_hit_rate,
            )
        )

    return SummaryResponse(
        by_kind=[
            KindStat(kind=r[0], session_count=r[1], message_count=r[2])
            for r in kind_rows
        ],
        by_user=by_user,
    )


class SpendTrendPoint(BaseModel):
    date: str
    spend_usd: float
    effective_input_tokens: int
    by_top_label: dict[str, float]


@router.get("/spend-trend", response_model=list[SpendTrendPoint])
async def get_spend_trend(
    request: Request,
    days: int = 30,
    user_id: int | None = None,
    _user: User = Depends(require_role("manager")),
) -> list[SpendTrendPoint]:
    """Daily spend series. Returns class-wide totals unless `user_id` is given.

    Each point includes a `by_top_label` map keyed by the top portion of the
    compound label (e.g. `learning_evidence_extraction:student` rolls into
    `learning_evidence_extraction`). The UI uses this for tooltip drill-down.
    """
    conn = request.app.state.repo._conn
    config_repo = getattr(request.app.state, "config_repo", None)
    cache_read_w, cache_creation_w = await _resolve_cache_weights(config_repo)

    if days < 1:
        days = 1
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days - 1)).isoformat()

    params: list = [cutoff]
    where = "WHERE date >= ?"
    if user_id is not None:
        where += " AND user_id = ?"
        params.append(user_id)

    sql = (
        f"SELECT date, label, model,"
        f" COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0),"
        f" COALESCE(SUM(cache_read_tokens), 0), COALESCE(SUM(cache_creation_tokens), 0)"
        f" FROM llm_usage {where}"
        f" GROUP BY date, label, model ORDER BY date"
    )
    async with conn.execute(sql, params) as cur:
        rows = await cur.fetchall()

    trend_rows = [
        TrendRow(
            date=r[0],
            label=r[1] or "",
            model=r[2] or "",
            input_tokens=r[3] or 0,
            output_tokens=r[4] or 0,
            cache_read_tokens=r[5] or 0,
            cache_creation_tokens=r[6] or 0,
        )
        for r in rows
    ]
    points = aggregate_spend_trend(
        trend_rows,
        cache_read_weight=cache_read_w,
        cache_creation_weight=cache_creation_w,
    )
    return [
        SpendTrendPoint(
            date=p.date,
            spend_usd=p.spend_usd,
            effective_input_tokens=p.effective_input_tokens,
            by_top_label=p.by_top_label,
        )
        for p in points
    ]


class SubLabelSpend(BaseModel):
    sub_label: str
    spend_usd: float
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int


class LabelSpend(BaseModel):
    label: str
    spend_usd: float
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    sub_labels: list[SubLabelSpend]


class CategorySpend(BaseModel):
    category: str
    spend_usd: float
    labels: list[LabelSpend]


class SpendBreakdownResponse(BaseModel):
    total_spend_usd: float
    by_model: dict[str, float]
    categories: list[CategorySpend]


@router.get("/spend-breakdown", response_model=SpendBreakdownResponse)
async def get_spend_breakdown(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> SpendBreakdownResponse:
    """Hierarchical semester-to-date spend split by category / label / sub_label."""
    conn = request.app.state.repo._conn
    async with conn.execute(
        """SELECT label, model,
                  COALESCE(SUM(input_tokens), 0),
                  COALESCE(SUM(output_tokens), 0),
                  COALESCE(SUM(cache_read_tokens), 0),
                  COALESCE(SUM(cache_creation_tokens), 0)
           FROM llm_usage
           GROUP BY label, model"""
    ) as cur:
        rows = await cur.fetchall()
    breakdown_rows = [
        BreakdownRow(
            label=r[0] or "",
            model=r[1] or "",
            input_tokens=r[2] or 0,
            output_tokens=r[3] or 0,
            cache_read_tokens=r[4] or 0,
            cache_creation_tokens=r[5] or 0,
        )
        for r in rows
    ]
    result = aggregate_spend_breakdown(breakdown_rows)
    return SpendBreakdownResponse(
        total_spend_usd=result.total_spend_usd,
        by_model=result.by_model,
        categories=[
            CategorySpend(
                category=c.category,
                spend_usd=c.spend_usd,
                labels=[
                    LabelSpend(
                        label=lb.label,
                        spend_usd=lb.spend_usd,
                        input_tokens=lb.input_tokens,
                        output_tokens=lb.output_tokens,
                        cache_read_tokens=lb.cache_read_tokens,
                        cache_creation_tokens=lb.cache_creation_tokens,
                        sub_labels=[
                            SubLabelSpend(
                                sub_label=sl.sub_label,
                                spend_usd=sl.spend_usd,
                                input_tokens=sl.input_tokens,
                                output_tokens=sl.output_tokens,
                                cache_read_tokens=sl.cache_read_tokens,
                                cache_creation_tokens=sl.cache_creation_tokens,
                            )
                            for sl in lb.sub_labels
                        ],
                    )
                    for lb in c.labels
                ],
            )
            for c in result.categories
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
