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


@dataclass(frozen=True)
class UserRef:
    """The one user reference threaded through the ws layer, ChatService, and
    the pipeline. ``id`` is the canonical key for every user-keyed table
    (sessions, evidence, analytics, ...); ``username``/``role`` are for display,
    log lines, and boundary checks only — never for storage lookups.
    """

    id: int
    username: str
    role: str | None = None

    @classmethod
    def from_user(cls, user: "User") -> "UserRef":
        return cls(id=user.id, username=user.username, role=getattr(user, "role", None))
