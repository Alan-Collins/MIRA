"""JWT token creation and decoding using python-jose."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt

from .models import User

ALGORITHM = "HS256"
EXPIRY_HOURS = 8


def _secret() -> str:
    from aibil.config import get_settings
    return get_settings().jwt_secret


def create_access_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "exp": datetime.now(timezone.utc) + timedelta(hours=EXPIRY_HOURS),
    }
    return jwt.encode(payload, _secret(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> User | None:
    try:
        payload = jwt.decode(token, _secret(), algorithms=[ALGORITHM])
        return User(
            id=int(payload["sub"]),
            username=payload["username"],
            role=payload["role"],
        )
    except (JWTError, KeyError, ValueError):
        return None
