"""UserRepository: CRUD over the users table."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from .models import User
from .password import hash_password, verify_password

_DUMMY_HASH: str = hash_password("dummy-timing-constant-value-not-a-real-password")

# Hard cap on externally-supplied display names. Canvas display names are
# student-controlled at many institutions and preferred_name is interpolated into
# mentor system prompts (see orchestration/tools/mentor.py), so the defense is a
# hard format limit, not content filtering.
#
# Public because the write routes reject over-long input at the edge (422) rather
# than letting it reach here to be silently truncated — one number, one meaning.
MAX_PREFERRED_NAME = 60


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_preferred_name(name: str | None) -> str | None:
    """Clamp an untrusted display name to a safe, single-line form.

    Strips control characters (newlines, tabs, NULs, format chars), collapses
    runs of whitespace to a single space, caps length, and maps an empty result
    to None. Applied on every write to preferred_name — the create paths call it
    directly, and ``update_preferred_name`` applies it to whatever it is given —
    so no name reaches storage or an LLM prompt unclamped.
    """
    if name is None:
        return None
    # Drop Unicode control/format characters (category starts with "C"), which
    # covers \n, \r, \t, \x00 and friends.
    stripped = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    collapsed = re.sub(r"\s+", " ", stripped).strip()
    if not collapsed:
        return None
    return collapsed[:MAX_PREFERRED_NAME].strip() or None


def _synthetic_lti_username(issuer: str, subject: str) -> str:
    """Collision-free synthetic username for an LTI user.

    Uses a short hash of the issuer so distinct issuers can't collide on a shared
    subject, without leaking the (possibly URL) issuer verbatim into the username.
    The human name is carried in preferred_name, never here.
    """
    issuer_hash = hashlib.sha256(issuer.encode("utf-8")).hexdigest()[:12]
    return f"lti:{issuer_hash}:{subject}"


@dataclass
class UserRecord:
    username: str
    role: str
    created_at: str


class UserRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def initialize(self, admin_password: str | None = None) -> None:
        """Seed the default admin account if no admin row exists yet.

        The users table itself is created by ``storage/schema.sql``.
        admin_password is required only on first run; ignored thereafter.
        """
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
        """Store a display name, clamped to the safe single-line form.

        Sanitizing *here* rather than in each caller is deliberate: this is the
        only write path for preferred_name, and the field is interpolated into
        the mentor system prompt, so a caller that forgot to clean its input was
        handing a student a way to write prompt structure. Idempotent, so the
        provisioning callers that already sanitize stay correct.
        """
        await self._conn.execute(
            "UPDATE users SET preferred_name = ? WHERE id = ?",
            (sanitize_preferred_name(name), user_id),
        )
        await self._conn.commit()

    async def get_mentor_personality(self, user_id: int) -> str | None:
        async with self._conn.execute(
            "SELECT mentor_personality FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def update_mentor_personality(self, user_id: int, value: str | None) -> None:
        await self._conn.execute(
            "UPDATE users SET mentor_personality = ? WHERE id = ?", (value, user_id)
        )
        await self._conn.commit()

    async def create_user(self, username: str, password: str, role: str) -> User:
        if len(password) < 12:
            raise ValueError("Password must be at least 12 characters")
        return await self.create_user_prehashed(username, hash_password(password), role)

    async def create_user_prehashed(
        self,
        username: str,
        hashed_password: str,
        role: str,
        preferred_name: str | None = None,
    ) -> User:
        """Insert a password account whose hash the caller has already computed.

        bcrypt at 12 rounds costs ~300 ms of blocking CPU per hash, so a batch
        caller hashes off the event loop (``anyio.to_thread``) and hands the
        result here — otherwise creating a 30-student roster stalls every live
        student's WebSocket turn for ten seconds.
        """
        clean_name = sanitize_preferred_name(preferred_name)
        created_at = _now_iso()
        async with self._conn.execute(
            "INSERT INTO users (username, hashed_password, role, preferred_name, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (username, hashed_password, role, clean_name, created_at),
        ) as cur:
            user_id = cur.lastrowid
        await self._conn.commit()
        return User(id=user_id, username=username, role=role, preferred_name=clean_name)

    async def create_external_user(
        self, username: str, role: str, preferred_name: str | None = None
    ) -> User:
        """Insert a password-less user (e.g. a Canvas LTI account).

        Distinct from ``create_user`` so the ≥12-char password rule stays intact
        for password accounts. The stored hash is NULL, so ``authenticate`` will
        always reject a password login for this row.
        """
        clean_name = sanitize_preferred_name(preferred_name)
        created_at = _now_iso()
        async with self._conn.execute(
            "INSERT INTO users (username, hashed_password, role, preferred_name, created_at)"
            " VALUES (?, NULL, ?, ?, ?)",
            (username, role, clean_name, created_at),
        ) as cur:
            user_id = cur.lastrowid
        await self._conn.commit()
        return User(id=user_id, username=username, role=role, preferred_name=clean_name)

    async def get_or_create_lti_user(
        self, issuer: str, subject: str, *, preferred_name: str | None = None
    ) -> User:
        """JIT-provision (or return) the MIRA user bound to an LTI identity.

        Looked up by ``(issuer, subject)`` in ``user_identities``. An existing
        binding returns that user (refreshing ``preferred_name`` if a new one is
        supplied) and **never** touches ``role`` — a manual elevation to manager
        must survive every subsequent launch. A new binding creates a passwordless
        user with role ``user`` (LTI role claims never grant privilege) plus its
        identity row atomically.
        """
        clean_name = sanitize_preferred_name(preferred_name)
        async with self._conn.execute(
            "SELECT user_id FROM user_identities WHERE issuer = ? AND subject = ?",
            (issuer, subject),
        ) as cur:
            row = await cur.fetchone()
        if row is not None:
            user = await self.get_by_id(row[0])
            if clean_name is not None and clean_name != user.preferred_name:
                await self.update_preferred_name(user.id, clean_name)
                user = await self.get_by_id(user.id)
            return user

        username = _synthetic_lti_username(issuer, subject)
        created_at = _now_iso()
        async with self._conn.execute(
            "INSERT INTO users (username, hashed_password, role, preferred_name, created_at)"
            " VALUES (?, NULL, 'user', ?, ?)",
            (username, clean_name, created_at),
        ) as cur:
            user_id = cur.lastrowid
        await self._conn.execute(
            "INSERT INTO user_identities (user_id, issuer, subject, created_at)"
            " VALUES (?, ?, ?, ?)",
            (user_id, issuer, subject, created_at),
        )
        await self._conn.commit()
        return User(id=user_id, username=username, role="user", preferred_name=clean_name)

    async def authenticate(self, username: str, password: str) -> User | None:
        result = await self.get_by_username_with_hash(username)
        if result is None:
            verify_password(password, _DUMMY_HASH)  # constant-time dummy; result discarded
            return None
        user, hashed = result
        if not hashed:
            # Passwordless (LTI) account: cannot password-login. Exercise the dummy
            # hash so timing matches the "user exists" branch, then reject.
            verify_password(password, _DUMMY_HASH)
            return None
        if not verify_password(password, hashed):
            return None
        return user

    async def get_sole_manager_id(self) -> int | None:
        """Return the lowest-id manager's numeric users.id, or None if none exist.

        Single-manager assumption (see TODO(multi-manager) in manager/stats_routes.py):
        background pipelines without a triggering manager attribute their LLM spend
        to this account so it counts as manager cost, not student cost.
        """
        async with self._conn.execute(
            "SELECT id FROM users WHERE role = 'manager' ORDER BY id LIMIT 1"
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def list_users(self) -> list[User]:
        async with self._conn.execute(
            "SELECT id, username, role, preferred_name FROM users ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        return [
            User(id=r[0], username=r[1], role=r[2], preferred_name=r[3]) for r in rows
        ]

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
            "SELECT id FROM users WHERE username = ?", (username,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return False
        uid: int = row[0]

        # Collect conv_ids owned by this user so we can delete child rows
        # that FK to sessions(conv_id) rather than directly to users(id).
        async with self._conn.execute(
            "SELECT conv_id FROM sessions WHERE user_id = ?", (uid,)
        ) as cur:
            conv_rows = await cur.fetchall()
        conv_ids = tuple(r[0] for r in conv_rows)

        # Null any objective_extraction_candidates that point at this user's
        # audit logs (objective_material_summaries has ON DELETE SET NULL so it
        # auto-nulls; objective_extraction_candidates does not).
        await self._conn.execute(
            """UPDATE objective_extraction_candidates
               SET audit_log_id = NULL
               WHERE audit_log_id IN (
                   SELECT id FROM pipeline_audit_logs WHERE user_id = ?
               )""",
            (uid,),
        )

        # Delete rows that FK to sessions(conv_id)
        if conv_ids:
            ph = ",".join("?" * len(conv_ids))
            for table in (
                "messages",
                "session_summaries",
            ):
                await self._conn.execute(
                    f"DELETE FROM {table} WHERE conv_id IN ({ph})",
                    conv_ids,
                )

        # Direct user_id FK tables
        for table in (
            "hidden_test_runs",
            "probe_runs",
            "student_objective_states",
            "learning_evidence_events",
            "pipeline_audit_logs",
            "llm_usage",
            "user_exercise_state",
            "issue_reports",
            "user_shared_exercises",
            "user_identities",
        ):
            await self._conn.execute(
                f"DELETE FROM {table} WHERE user_id = ?", (uid,)
            )

        # User-scoped exercises created by or targeting this user
        await self._conn.execute(
            "DELETE FROM exercises WHERE created_by_user_id = ? OR target_user_id = ?",
            (uid, uid),
        )

        # Sessions (safe now — all child rows removed)
        await self._conn.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))

        # Finally the user row itself
        async with self._conn.execute(
            "DELETE FROM users WHERE id = ?", (uid,)
        ) as cur:
            deleted = cur.rowcount > 0

        await self._conn.commit()
        return deleted

    async def list_conv_ids_for_user(self, user_id: int) -> list[str]:
        """Return all conv_ids owned by user_id (for session-state cleanup)."""
        async with self._conn.execute(
            "SELECT conv_id FROM sessions WHERE user_id = ?", (user_id,)
        ) as cur:
            rows = await cur.fetchall()
        return [r[0] for r in rows]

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
