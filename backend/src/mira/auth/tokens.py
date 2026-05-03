"""JWT token creation and decoding using python-jose."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from .models import User

ALGORITHM = "HS256"
EXPIRY_HOURS = 2


def _secret() -> str:
    from mira.config import get_settings
    return get_settings().jwt_secret


def create_access_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "tv": user.token_version,
        "exp": datetime.now(timezone.utc) + timedelta(hours=EXPIRY_HOURS),
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


async def decode_access_token(token: str, user_repo) -> User | None:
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
    return user
