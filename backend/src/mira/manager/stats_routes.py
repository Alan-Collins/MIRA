"""Manager stats endpoints: GET /manager/stats/summary, GET /manager/stats/user/{user_id}."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from ..auth.middleware import require_role
from ..auth.models import User
from ..llm.pricing import Prices, load_prices
from ..personas.registry import kind_for_conv_id
from ..transcript_view import human_turn_sql
from ..usage.periods import resolve_usage_timezone, usage_date
from .identity import resolve_student_key
from .spend_breakdown import (
    BreakdownRow,
    TrendRow,
    aggregate_spend_breakdown,
    aggregate_spend_trend,
    categorize_label,
    parse_label,
)

router = APIRouter(prefix="/manager/stats")


async def _resolve_prices(config_repo) -> Prices:
    """The manager's configured rate card, used for every figure on this page.

    Cache weights come from it too (``Prices.cache_weights``): "effective input
    tokens" restates cached tokens as their equivalent in uncached input, which
    *is* the price ratio — deriving it means the reported spend and the reported
    token equivalence can never disagree.
    """
    return await load_prices(config_repo)


# Every "sessions / messages" figure a manager reads is about what students did,
# so all of them join `messages` on this rather than on `m.conv_id = s.conv_id`
# alone. A plain join counts the persona's replies, the hidden turn that opens a
# session and the tool plumbing replayed into each prompt — roughly three rows
# of noise per turn typed. See `transcript_view.human_turn_sql`.
_HUMAN_TURN_JOIN = (
    f"LEFT JOIN messages m ON m.conv_id = s.conv_id AND {human_turn_sql('m')}"
)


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


class ManagerActivityStat(BaseModel):
    """Aggregated LLM spend attributed to manager accounts (objective extraction,
    instructor assistant, manager-analytics pipeline, impersonated sessions)."""
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0
    effective_input_tokens: int = 0
    estimated_spend_usd: float = 0.0


class SummaryResponse(BaseModel):
    by_kind: list[KindStat]
    by_user: list[UserStat]
    manager_activities: ManagerActivityStat = ManagerActivityStat()


class HourlyStat(BaseModel):
    hour: int
    unique_users: int


class LiveResponse(BaseModel):
    active_conversations: int
    active_sockets: int
    by_kind: dict[str, int]


class TodayResponse(BaseModel):
    active_users: int
    messages: int
    exercises_completed: int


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
    prices = await _resolve_prices(config_repo)
    cache_read_w, cache_creation_w = prices.cache_weights()

    # COUNT(DISTINCT m.conv_id), not COUNT(DISTINCT s.conv_id): a session the
    # student opened and never typed in is not one they engaged with, and it
    # would otherwise show beside a messages figure of zero.
    async with conn.execute(
        f"""
        SELECT s.kind,
               COUNT(DISTINCT m.conv_id) AS session_count,
               COUNT(m.id)               AS message_count
        FROM sessions s
        {_HUMAN_TURN_JOIN}
        GROUP BY s.kind
        ORDER BY s.kind
        """
    ) as cur:
        kind_rows = await cur.fetchall()

    # `last_active` deliberately spans *all* their messages, not just the typed
    # ones: a student whose last act was pressing Run was active then, and the
    # column answers "when did I last see them", not "when did they last type".
    async with conn.execute(
        f"""
        SELECT s.user_id,
               COUNT(DISTINCT m.conv_id) AS total_sessions,
               COUNT(m.id)               AS total_messages,
               MAX((SELECT MAX(a.ts) FROM messages a WHERE a.conv_id = s.conv_id))
                   AS last_active
        FROM sessions s
        {_HUMAN_TURN_JOIN}
        WHERE s.user_id IS NOT NULL
        GROUP BY s.user_id
        ORDER BY last_active DESC NULLS LAST
        """
    ) as cur:
        user_rows = await cur.fetchall()

    # sessions.user_id is now the numeric users.id (A1), matching llm_usage; map
    # it back to the username for display (decision 1 keeps usernames in payloads).
    async with conn.execute("SELECT id, username, role FROM users") as cur:
        user_lookup_rows = await cur.fetchall()
    username_by_id: dict[int, str] = {uid: username for uid, username, _ in user_lookup_rows}
    manager_ids: set[int] = {uid for uid, _, role in user_lookup_rows if role == "manager"}

    # Per-(user, model, label) token sums let us apply model-aware pricing and route
    # manager-driven work to its own bucket. Manager activity is excluded from student
    # rows two ways: (1) any usage on a manager account, and (2) any usage whose label
    # is a manager-activity label (e.g. manager_analytics/manager_profile) even when it
    # was recorded under a student's user_id by the post-session pipeline.
    async with conn.execute(
        """
        SELECT u.user_id, u.model, u.label, u.batch,
               SUM(u.input_tokens), SUM(u.output_tokens),
               SUM(u.cache_read_tokens), SUM(u.cache_creation_tokens)
        FROM llm_usage u
        GROUP BY u.user_id, u.model, u.label, u.batch
        """
    ) as cur:
        usage_rows = await cur.fetchall()

    def _empty_bucket() -> dict:
        return {"input": 0, "output": 0, "cache_read": 0, "cache_creation": 0, "spend": 0.0}

    # numeric user id -> aggregated token / spend record (student-attributable only)
    usage_by_user_id: dict[int, dict] = {}
    # Roll all manager-driven usage (pipelines + impersonated sessions) into one bucket
    # so it is visible but kept out of per-student totals.
    mgr = _empty_bucket()
    for uid_int, model, label, batch, inp, out, cr, cc in usage_rows:
        is_manager_activity = (
            uid_int in manager_ids
            or categorize_label(parse_label(label or "")[0]) == "manager_activities"
        )
        bucket = mgr if is_manager_activity else usage_by_user_id.setdefault(uid_int, _empty_bucket())
        bucket["input"] += inp or 0
        bucket["output"] += out or 0
        bucket["cache_read"] += cr or 0
        bucket["cache_creation"] += cc or 0
        bucket["spend"] += prices.spend_usd(
            input_tokens=inp or 0,
            output_tokens=out or 0,
            cache_creation_tokens=cc or 0,
            cache_read_tokens=cr or 0,
            batch=bool(batch),
        )

    by_user: list[UserStat] = []
    for r in user_rows:
        session_key, total_sessions, total_messages, last_active = r
        # Manager accounts are reported under manager_activities, never as students.
        if session_key in manager_ids:
            continue
        bucket = usage_by_user_id.get(session_key)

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
                user_id=username_by_id.get(session_key) or str(session_key),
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

    manager_effective_input = (
        mgr["input"]
        + int(round(mgr["cache_read"] * cache_read_w))
        + int(round(mgr["cache_creation"] * cache_creation_w))
    )

    return SummaryResponse(
        by_kind=[
            KindStat(kind=r[0], session_count=r[1], message_count=r[2])
            for r in kind_rows
        ],
        by_user=by_user,
        manager_activities=ManagerActivityStat(
            input_tokens=mgr["input"],
            output_tokens=mgr["output"],
            cache_read_tokens=mgr["cache_read"],
            cache_creation_tokens=mgr["cache_creation"],
            effective_input_tokens=manager_effective_input,
            estimated_spend_usd=mgr["spend"],
        ),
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
    user_id: str | None = None,
    _user: User = Depends(require_role("manager")),
) -> list[SpendTrendPoint]:
    """Daily spend series. Returns class-wide totals unless `user_id` is given.

    `user_id` takes a username or a numeric id, like every other student-keyed
    manager endpoint. It was typed `int` and so answered 422 to the only caller
    there is: the Trend tab sends what its table row holds, which is a username.

    Each point includes a `by_top_label` map keyed by the top portion of the
    compound label (e.g. `learning_evidence_extraction:student` rolls into
    `learning_evidence_extraction`). The UI uses this for tooltip drill-down.
    """
    conn = request.app.state.repo._conn
    config_repo = getattr(request.app.state, "config_repo", None)
    prices = await _resolve_prices(config_repo)

    if days < 1:
        days = 1
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=days - 1)).isoformat()

    params: list = [cutoff]
    where = "WHERE date >= ?"
    if user_id is not None:
        where += " AND user_id = ?"
        params.append(await resolve_student_key(conn, user_id))

    sql = (
        f"SELECT date, label, model, batch,"
        f" COALESCE(SUM(input_tokens), 0), COALESCE(SUM(output_tokens), 0),"
        f" COALESCE(SUM(cache_read_tokens), 0), COALESCE(SUM(cache_creation_tokens), 0)"
        f" FROM llm_usage {where}"
        f" GROUP BY date, label, model, batch ORDER BY date"
    )
    async with conn.execute(sql, params) as cur:
        rows = await cur.fetchall()

    trend_rows = [
        TrendRow(
            date=r[0],
            label=r[1] or "",
            model=r[2] or "",
            batch=bool(r[3]),
            input_tokens=r[4] or 0,
            output_tokens=r[5] or 0,
            cache_read_tokens=r[6] or 0,
            cache_creation_tokens=r[7] or 0,
        )
        for r in rows
    ]
    points = aggregate_spend_trend(trend_rows, prices=prices)
    return [
        SpendTrendPoint(
            date=p.date,
            spend_usd=p.spend_usd,
            effective_input_tokens=p.effective_input_tokens,
            by_top_label=p.by_top_label,
        )
        for p in points
    ]


class ActivityTrendPoint(BaseModel):
    date: str
    active_users: int
    sessions_engaged: int
    messages: int


@router.get("/activity-trend", response_model=list[ActivityTrendPoint])
async def get_activity_trend(
    request: Request,
    days: int = 30,
    _user: User = Depends(require_role("manager")),
) -> list[ActivityTrendPoint]:
    """Daily engagement: distinct students, sessions worked in, turns typed.

    The companion to ``/spend-trend`` — that says what a day cost, this says
    what happened in it — so days are filed under the same **local** calendar
    date ``llm_usage.date`` uses (:func:`usage_date`), not a UTC one. Bucketing
    by UTC would slide the two charts' x-axes apart by a few hours, which is
    exactly the sort of disagreement nobody spots and everybody argues about.

    All three counts are over human turns (:func:`human_turn_sql`): a session
    opened and abandoned is not one the student engaged with, and a day whose
    only rows are auto-greetings had nobody active in it.

    The series is zero-filled across the window. For counts a gap and a zero are
    different claims, and only one of them is true of a quiet Sunday.
    """
    conn = request.app.state.repo._conn
    tz = await resolve_usage_timezone(
        getattr(request.app.state, "config_repo", None),
        getattr(request.app.state, "course_repo", None),
    )

    if days < 1:
        days = 1
    today_local = datetime.now(timezone.utc).astimezone(tz).date()
    first_local = today_local - timedelta(days=days - 1)

    # `m.ts` is UTC; the window is local. Widen by a day at each end so no local
    # date is served by a partial set of rows, then settle the exact date below.
    lower = (first_local - timedelta(days=1)).isoformat()

    async with conn.execute("SELECT id FROM users WHERE role = 'manager'") as cur:
        manager_ids = {r[0] for r in await cur.fetchall()}

    # Only the three columns the tallies need — never `content`, which would
    # pull every stored message body across for a count.
    async with conn.execute(
        f"""
        SELECT s.user_id, m.conv_id, m.ts
        FROM messages m
        JOIN sessions s ON s.conv_id = m.conv_id
        WHERE s.user_id IS NOT NULL
          AND COALESCE(s.is_test_run, 0) = 0
          AND m.ts >= ?
          AND {human_turn_sql('m')}
        """,
        (lower,),
    ) as cur:
        rows = await cur.fetchall()

    users_by_date: dict[str, set] = {}
    convs_by_date: dict[str, set] = {}
    messages_by_date: dict[str, int] = {}
    for user_id, conv_id, ts in rows:
        if user_id in manager_ids:
            continue
        try:
            at = datetime.fromisoformat(ts)
        except (TypeError, ValueError):
            continue
        if at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        date = usage_date(at, tz)
        users_by_date.setdefault(date, set()).add(user_id)
        convs_by_date.setdefault(date, set()).add(conv_id)
        messages_by_date[date] = messages_by_date.get(date, 0) + 1

    return [
        ActivityTrendPoint(
            date=date,
            active_users=len(users_by_date.get(date, ())),
            sessions_engaged=len(convs_by_date.get(date, ())),
            messages=messages_by_date.get(date, 0),
        )
        for date in (
            (first_local + timedelta(days=offset)).isoformat() for offset in range(days)
        )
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
    prices = await _resolve_prices(getattr(request.app.state, "config_repo", None))
    async with conn.execute(
        """SELECT label, model, batch,
                  COALESCE(SUM(input_tokens), 0),
                  COALESCE(SUM(output_tokens), 0),
                  COALESCE(SUM(cache_read_tokens), 0),
                  COALESCE(SUM(cache_creation_tokens), 0)
           FROM llm_usage
           GROUP BY label, model, batch"""
    ) as cur:
        rows = await cur.fetchall()
    breakdown_rows = [
        BreakdownRow(
            label=r[0] or "",
            model=r[1] or "",
            batch=bool(r[2]),
            input_tokens=r[3] or 0,
            output_tokens=r[4] or 0,
            cache_read_tokens=r[5] or 0,
            cache_creation_tokens=r[6] or 0,
        )
        for r in rows
    ]
    result = aggregate_spend_breakdown(breakdown_rows, prices=prices)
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


@router.get("/live", response_model=LiveResponse)
async def get_live(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> LiveResponse:
    """Currently-connected WebSocket clients, right now.

    Sourced from the in-memory connection manager, so the count is per-process:
    if MIRA is ever run with multiple uvicorn workers, each has its own manager
    and these numbers reflect only the worker that served the request.
    """
    cm = request.app.state.conn_manager
    by_kind: dict[str, int] = {}
    for conv_id in cm.active_conv_ids():
        try:
            kind = kind_for_conv_id(conv_id)
        except ValueError:
            kind = "unknown"
        by_kind[kind] = by_kind.get(kind, 0) + 1
    return LiveResponse(
        active_conversations=len(cm.active_conv_ids()),
        active_sockets=cm.total_sockets(),
        by_kind=by_kind,
    )


@router.get("/today", response_model=TodayResponse)
async def get_today(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> TodayResponse:
    """Engagement counts for the current UTC day: distinct active students,
    visible messages, and exercises finished today. Timestamps are stored in UTC,
    and SQLite's date('now') is UTC, so the day boundary is UTC."""
    conn = request.app.state.repo._conn

    async with conn.execute(
        f"""
        SELECT COUNT(DISTINCT s.user_id)
        FROM messages m
        JOIN sessions s ON m.conv_id = s.conv_id
        WHERE s.user_id IS NOT NULL AND date(m.ts) = date('now')
          AND {human_turn_sql('m')}
        """
    ) as cur:
        active_users = (await cur.fetchone())[0]

    async with conn.execute(
        f"SELECT COUNT(*) FROM messages m"
        f" WHERE {human_turn_sql('m')} AND date(m.ts) = date('now')"
    ) as cur:
        messages = (await cur.fetchone())[0]

    # DISTINCT (user, exercise) so a multi-topic exercise finishing several topics
    # today still counts once.
    async with conn.execute(
        """
        SELECT COUNT(DISTINCT user_id || ':' || exercise_id)
        FROM user_exercise_state
        WHERE status = 'finished' AND date(updated_at) = date('now')
        """
    ) as cur:
        exercises_completed = (await cur.fetchone())[0]

    return TodayResponse(
        active_users=active_users,
        messages=messages,
        exercises_completed=exercises_completed,
    )


@router.get("/response-delays.csv")
async def get_response_delays_csv(
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> Response:
    """Raw CSV of human reply delays: for each visible user turn, the seconds
    between the preceding AI turn and the user's reply. Used to judge whether
    replies typically land inside the 5-minute prompt-cache window."""
    conn = request.app.state.repo._conn
    async with conn.execute(
        """
        SELECT m.conv_id, s.kind, m.role, m.ts, m.hidden, m.content_json
        FROM messages m
        JOIN sessions s ON s.conv_id = m.conv_id
        WHERE s.user_id IS NOT NULL
        ORDER BY m.conv_id, m.id
        """
    ) as cur:
        rows = await cur.fetchall()

    def _parse(ts: str) -> datetime | None:
        try:
            return datetime.fromisoformat(ts)
        except (ValueError, TypeError):
            return None

    lines = ["conv_id,kind,gap_seconds"]
    last_assistant: dict[str, datetime | None] = {}
    for conv_id, kind, role, ts, hidden, content_json in rows:
        if hidden:
            continue
        if role == "assistant":
            last_assistant[conv_id] = _parse(ts)
        elif role == "user" and content_json is None:
            # Visible human turn (tool-result plumbing carries content_json).
            prev = last_assistant.get(conv_id)
            cur_ts = _parse(ts)
            if prev is not None and cur_ts is not None:
                gap = (cur_ts - prev).total_seconds()
                if gap >= 0:
                    lines.append(f"{conv_id},{kind},{gap:.3f}")
    return Response(
        content="\n".join(lines) + "\n",
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=response_delays.csv"},
    )


@router.get("/user/{user_id}/tokens", response_model=list[ModelTokenStat])
async def get_user_token_detail(
    user_id: str,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[ModelTokenStat]:
    conn = request.app.state.repo._conn
    numeric_id = await resolve_student_key(conn, user_id)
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
    numeric_id = await resolve_student_key(conn, user_id)

    async with conn.execute(
        f"""
        SELECT COUNT(DISTINCT m.conv_id),
               COUNT(m.id),
               MIN(s.created_at),
               MAX((SELECT MAX(a.ts) FROM messages a WHERE a.conv_id = s.conv_id))
        FROM sessions s
        {_HUMAN_TURN_JOIN}
        WHERE s.user_id = ?
        """,
        (numeric_id,),
    ) as cur:
        agg = await cur.fetchone()

    # Every session is listed, engaged with or not — a manager reading one
    # student's history wants to see the one they opened and bounced off — but
    # its message_count is the honest zero.
    async with conn.execute(
        f"""
        SELECT s.conv_id, s.kind, s.created_at, COUNT(m.id) AS message_count
        FROM sessions s
        {_HUMAN_TURN_JOIN}
        WHERE s.user_id = ?
        GROUP BY s.conv_id
        ORDER BY s.created_at DESC
        """,
        (numeric_id,),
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


# ---------------------------------------------------------------------------
# Batch (deferred LLM work)
# ---------------------------------------------------------------------------


class BatchTurnaroundRow(BaseModel):
    kind: str
    count: int
    median_seconds: int
    p90_seconds: int
    max_seconds: int


class BatchPendingRow(BaseModel):
    kind: str
    items: int


class TurnaroundBin(BaseModel):
    label: str
    count: int


class TurnaroundHistogram(BaseModel):
    kind: str
    completed: int
    failed: int
    bins: list[TurnaroundBin]


class SummarisationHealth(BaseModel):
    """Only the states a manager can do something about.

    The panel used to tabulate every session by kind and pipeline status. Four of
    the five statuses it showed (`complete`, `none`) are normal, and `none` —
    dominated by sessions too short to be worth summarising — reads as a backlog
    when it is nothing of the kind. What is left is what someone can act on.
    """

    # Failed and awaiting a manager's decision; see /summarisation-failures.
    parked_failures: int
    # In flight on a provider batch. Nothing to do but wait.
    queued: int
    # Held back by a student's spend limit; clears at the period rollover.
    deferred_cap: int


class BatchStatsResponse(BaseModel):
    """What deferred work is outstanding, and how long it has been taking."""

    turnaround: list[BatchTurnaroundRow]
    pending_items: list[BatchPendingRow]
    histogram: list[TurnaroundHistogram]
    health: SummarisationHealth


@router.get("/batch", response_model=BatchStatsResponse)
async def batch_stats(
    request: Request,
    _: User = Depends(require_role("manager")),
) -> BatchStatsResponse:
    """Batch turnaround plus the summarisation backlog by session type.

    Turnaround is measured provider-side (submit → terminal), which is the
    number worth watching: the batch API's contractual window is 24h, so a
    deployment needs to see what it is actually getting before relying on it.
    """
    batch_repo = getattr(request.app.state, "batch_repo", None)
    turnaround: list[BatchTurnaroundRow] = []
    pending: list[BatchPendingRow] = []
    histogram: list[TurnaroundHistogram] = []
    if batch_repo is not None:
        stats = await batch_repo.turnaround_stats()
        turnaround = [
            BatchTurnaroundRow(kind=kind, **row) for kind, row in sorted(stats.items())
        ]
        counts = await batch_repo.pending_item_counts()
        pending = [
            BatchPendingRow(kind=kind, items=items) for kind, items in sorted(counts.items())
        ]
        histogram = [
            TurnaroundHistogram(
                kind=kind,
                completed=entry["completed"],
                failed=entry["failed"],
                bins=[TurnaroundBin(**b) for b in entry["bins"]],
            )
            for kind, entry in sorted((await batch_repo.turnaround_histogram()).items())
        ]

    repo = request.app.state.repo
    by_status: dict[str, int] = {}
    for _kind, status, count in await repo.count_sessions_by_kind_and_pipeline_status():
        by_status[status] = by_status.get(status, 0) + count
    # Counted off the same query the queue itself lists, so the number in the
    # banner and the number of rows a manager finds behind it cannot disagree.
    parked = len(await repo.list_parked_pipeline_failures())
    return BatchStatsResponse(
        turnaround=turnaround,
        pending_items=pending,
        histogram=histogram,
        health=SummarisationHealth(
            parked_failures=parked,
            queued=by_status.get("queued", 0),
            deferred_cap=by_status.get("deferred_cap", 0),
        ),
    )


# ---------------------------------------------------------------------------
# Parked summarisation failures
# ---------------------------------------------------------------------------


class SummarisationFailureRow(BaseModel):
    conv_id: str
    kind: str
    username: str | None
    exercise_title: str | None
    ended_at: str | None
    attempts: int
    error: str


class SummarisationFailuresResponse(BaseModel):
    failures: list[SummarisationFailureRow]


@router.get("/summarisation-failures", response_model=SummarisationFailuresResponse)
async def summarisation_failures(
    request: Request,
    _: User = Depends(require_role("manager")),
) -> SummarisationFailuresResponse:
    """Sessions whose summarisation failed and is now parked.

    Parked means terminal: the backstop sweep skips these, so nothing happens
    until a manager retries one. That is deliberate — the failures that reach
    this queue have already had the provider SDK's own transport retries, and an
    automatic re-run bills a student for an attempt that has proved it fails.
    """
    repo = request.app.state.repo
    return SummarisationFailuresResponse(
        failures=[
            SummarisationFailureRow(
                conv_id=row.conv_id,
                kind=row.kind,
                username=row.username,
                exercise_title=row.exercise_title,
                ended_at=row.ended_at,
                attempts=row.attempts,
                error=row.error,
            )
            for row in await repo.list_parked_pipeline_failures()
        ]
    )


@router.post("/summarisation-failures/{conv_id}/retry")
async def retry_summarisation(
    conv_id: str,
    request: Request,
    _: User = Depends(require_role("manager")),
) -> dict:
    """Release one parked session for a single further attempt.

    The session is un-parked rather than summarised inline: its watermark still
    trails, so the next backstop sweep picks it up within the sweep interval and
    runs it through the ordinary path. If it fails again it parks again, with the
    attempt count one higher — which is the record of whether retrying this class
    of failure ever actually works.
    """
    repo = request.app.state.repo
    if await repo.get_pipeline_failure(conv_id) is None:
        raise HTTPException(status_code=404, detail="No parked failure for that session.")
    await repo.clear_pipeline_failure(conv_id)
    return {"status": "retrying"}
