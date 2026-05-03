"""User dataclass."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    preferred_name: str | None = None
    token_version: int = 0
