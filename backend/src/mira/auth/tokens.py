"""JWT token creation and decoding using python-jose.

Sessions are *sliding*: each token carries a short idle-window expiry (``exp``,
``IDLE_TIMEOUT_MINUTES``) that the frontend renews on activity via
``POST /auth/refresh``, plus an absolute ceiling (``cap``, ``ABSOLUTE_CAP_HOURS``
from first login) that refreshing can never push forward. So an actively-used
session stays alive indefinitely up to the absolute cap, while an idle/abandoned
session dies once its idle window elapses.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from .models import User

ALGORITHM = "HS256"
# Idle window: a token is good for this long without activity. Frontend refreshes
# before it lapses; letting it lapse is the inactivity logout.
IDLE_TIMEOUT_MINUTES = 60
# Absolute cap: the hard maximum session lifetime from first login, regardless of
# activity. Refreshing preserves the original cap, so it always eventually expires.
ABSOLUTE_CAP_HOURS = 12


def _secret() -> str:
    from mira.config import get_settings
    return get_settings().jwt_secret


def create_access_token(user: User, cap: datetime | None = None) -> str:
    """Mint a token. ``cap`` is the absolute expiry ceiling; when omitted (fresh
    login) it defaults to now + ``ABSOLUTE_CAP_HOURS``. Refreshing passes the
    existing cap through so it never advances."""
    now = datetime.now(timezone.utc)
    if cap is None:
        cap = now + timedelta(hours=ABSOLUTE_CAP_HOURS)
    # The idle window never extends past the absolute cap.
    exp = min(now + timedelta(minutes=IDLE_TIMEOUT_MINUTES), cap)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "tv": user.token_version,
        "cap": int(cap.timestamp()),
        "exp": exp,
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


async def _decode_valid(token: str, user_repo) -> tuple[User, dict] | None:
    """Decode + validate a token (signature, idle expiry, token_version). Returns
    the user and raw claims, or None if the token is unusable."""
    try:
        payload = jwt.decode(token, _secret(), algorithms=[ALGORITHM])
    except JWTError:
        return None
    try:
        user_id = int(payload["sub"])
        claimed_tv = int(payload.get("tv", 0))
    except (KeyError, ValueError):
        return None
    user = await user_repo.get_by_id(user_id)
    if user is None:
        return None
    if user.token_version != claimed_tv:
        return None
    return user, payload


async def decode_access_token(token: str, user_repo) -> User | None:
    result = await _decode_valid(token, user_repo)
    return result[0] if result else None


async def refresh_access_token(token: str, user_repo) -> tuple[str, User] | None:
    """Re-issue a fresh token that resets the idle window while preserving the
    absolute cap. Returns None (→ caller should 401) when the presented token is
    invalid, its idle window has already lapsed, or the absolute cap is reached."""
    result = await _decode_valid(token, user_repo)
    if result is None:
        return None
    user, payload = result
    now = datetime.now(timezone.utc)
    cap_ts = payload.get("cap")
    if cap_ts is None:
        # Legacy token minted before caps existed: cap from now.
        cap = now + timedelta(hours=ABSOLUTE_CAP_HOURS)
    else:
        cap = datetime.fromtimestamp(int(cap_ts), tz=timezone.utc)
    if now >= cap:
        return None
    return create_access_token(user, cap=cap), user
