"""UserRepository: CRUD over the users table."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from .models import User
from .password import hash_password, verify_password

_DUMMY_HASH: str = hash_password("dummy-timing-constant-value-not-a-real-password")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class UserRecord:
    username: str
    role: str
    created_at: str


class UserRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def initialize(self, admin_password: str | None = None) -> None:
        """Create the users table and seed the default admin account.

        admin_password is required only when no admin row exists yet (first run).
        On subsequent startups the argument is ignored.
        """
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                username        TEXT UNIQUE NOT NULL,
                hashed_password TEXT NOT NULL,
                role            TEXT NOT NULL CHECK (role IN ('user', 'manager')),
                preferred_name  TEXT,
                created_at      TEXT NOT NULL
            )
            """
        )
        await self._conn.commit()
        try:
            await self._conn.execute("ALTER TABLE users ADD COLUMN preferred_name TEXT")
            await self._conn.commit()
        except Exception:
            pass  # column already exists
        try:
            await self._conn.execute("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0")
            await self._conn.commit()
        except Exception:
            pass  # column already exists
        existing = await self.get_by_username("admin")
        if existing is None:
            if not admin_password or len(admin_password) < 12:
                raise RuntimeError(
                    "MIRA_ADMIN_PASSWORD must be set on first run to create the admin account "
                    "(minimum 12 characters). Set it in your .env file. "
                    "On subsequent startups this variable is not required."
                )
            await self.create_user("admin", admin_password, "manager")

    async def get_by_username(self, username: str) -> User | None:
        async with self._conn.execute(
            "SELECT id, username, role, preferred_name, token_version FROM users WHERE username = ?",
            (username,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return User(id=row[0], username=row[1], role=row[2], preferred_name=row[3], token_version=row[4])

    async def get_by_id(self, user_id: int) -> User | None:
        async with self._conn.execute(
            "SELECT id, username, role, preferred_name, token_version FROM users WHERE id = ?",
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return User(id=row[0], username=row[1], role=row[2], preferred_name=row[3], token_version=row[4])

    async def get_by_username_with_hash(self, username: str) -> tuple[User, str] | None:
        async with self._conn.execute(
            "SELECT id, username, role, hashed_password, preferred_name, token_version FROM users WHERE username = ?",
            (username,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return User(id=row[0], username=row[1], role=row[2], preferred_name=row[4], token_version=row[5]), row[3]

    async def get_preferred_name(self, user_id: int) -> str | None:
        async with self._conn.execute(
            "SELECT preferred_name FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def update_preferred_name(self, user_id: int, name: str | None) -> None:
        await self._conn.execute(
            "UPDATE users SET preferred_name = ? WHERE id = ?", (name, user_id)
        )
        await self._conn.commit()

    async def create_user(self, username: str, password: str, role: str) -> User:
        if len(password) < 12:
            raise ValueError("Password must be at least 12 characters")
        hashed = hash_password(password)
        created_at = _now_iso()
        async with self._conn.execute(
            "INSERT INTO users (username, hashed_password, role, created_at) VALUES (?, ?, ?, ?)",
            (username, hashed, role, created_at),
        ) as cur:
            user_id = cur.lastrowid
        await self._conn.commit()
        return User(id=user_id, username=username, role=role)

    async def authenticate(self, username: str, password: str) -> User | None:
        result = await self.get_by_username_with_hash(username)
        if result is None:
            verify_password(password, _DUMMY_HASH)  # constant-time dummy; result discarded
            return None
        user, hashed = result
        if not verify_password(password, hashed):
            return None
        return user

    async def list_users(self) -> list[User]:
        async with self._conn.execute(
            "SELECT id, username, role FROM users ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        return [User(id=r[0], username=r[1], role=r[2]) for r in rows]

    async def list_all_users(self) -> list[UserRecord]:
        async with self._conn.execute(
            "SELECT username, role, created_at FROM users ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        return [UserRecord(username=r[0], role=r[1], created_at=r[2]) for r in rows]

    async def get_user_record(self, username: str) -> UserRecord | None:
        async with self._conn.execute(
            "SELECT username, role, created_at FROM users WHERE username = ?",
            (username,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return UserRecord(username=row[0], role=row[1], created_at=row[2])

    async def delete_user(self, username: str) -> bool:
        async with self._conn.execute(
            "DELETE FROM users WHERE username = ?",
            (username,),
        ) as cur:
            deleted = cur.rowcount > 0
        await self._conn.commit()
        return deleted

    async def update_role(self, user_id: int, role: str) -> None:
        await self._conn.execute(
            "UPDATE users SET role = ? WHERE id = ?",
            (role, user_id),
        )
        await self._conn.commit()

    async def update_password(self, user_id: int, new_hashed_password: str) -> None:
        await self._conn.execute(
            "UPDATE users SET hashed_password = ? WHERE id = ?",
            (new_hashed_password, user_id),
        )
        await self._conn.commit()

    async def bump_token_version(self, user_id: int) -> None:
        await self._conn.execute(
            "UPDATE users SET token_version = token_version + 1 WHERE id = ?",
            (user_id,),
        )
        await self._conn.commit()
