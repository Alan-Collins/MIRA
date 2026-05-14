"""Password hashing and verification using bcrypt."""

from __future__ import annotations

import os

import bcrypt


def _rounds() -> int:
    # Test suites can set MIRA_TEST_FAST_BCRYPT=1 to drop bcrypt cost to ~5 ms
    # per hash. Production always uses the bcrypt default (12 rounds).
    if os.environ.get("MIRA_TEST_FAST_BCRYPT") == "1":
        return 4
    return 12


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt(rounds=_rounds())).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())
