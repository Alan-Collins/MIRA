"""Student-facing usage route: how much of my spend limit have I used?

Deliberately reads the *same* ``compute_period_spend`` the enforcement path in
``LLMService`` does. If the bar and the block were computed separately they
would eventually disagree, and a student refused a turn while their widget shows
40% has no way to make sense of it.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..auth.middleware import require_auth
from ..auth.models import User
from .spend_limit import compute_period_spend

router = APIRouter(prefix="/me")


class UsageResponse(BaseModel):
    # 0 means unlimited — the widget hides itself rather than showing an
    # unfillable bar.
    limit_usd: float
    spend_usd: float
    # Whole-number percentage, rounded half up. Not clamped: a turn that starts
    # under the limit can finish over it.
    percent_used: int
    period: str  # "day" | "week"
    period_start: str  # local ISO date the current period began
    timezone: str


@router.get("/usage", response_model=UsageResponse)
async def my_usage(
    request: Request,
    current_user: User = Depends(require_auth),
) -> UsageResponse:
    app_state = request.app.state
    result = await compute_period_spend(
        user_id=current_user.id,
        usage_repo=app_state.usage_repo,
        config_repo=app_state.config_repo,
        course_repo=getattr(app_state, "course_repo", None),
    )
    return UsageResponse(
        limit_usd=result.limit_usd,
        spend_usd=result.spend_usd,
        percent_used=result.percent_used,
        period=result.period,
        period_start=result.period_start,
        timezone=result.timezone_name,
    )
