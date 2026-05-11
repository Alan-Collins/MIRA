"""Manager-facing student identity helpers."""

from __future__ import annotations

from fastapi import HTTPException


async def resolve_student_key(conn, key: str) -> str:
    """Resolve a manager-provided student key to the canonical username.

    Sessions and profile tables store usernames as user_id. Managers may also
    search by numeric database ID when copying it from user-management screens.
    """
    value = str(key).strip()
    if not value:
        raise HTTPException(status_code=404, detail="Student not found")
    if value.isdigit():
        async with conn.execute(
            "SELECT username FROM users WHERE id = ? AND role = 'user'",
            (int(value),),
        ) as cur:
            row = await cur.fetchone()
        if row:
            return row[0]
    async with conn.execute(
        "SELECT username FROM users WHERE username = ? AND role = 'user'",
        (value,),
    ) as cur:
        row = await cur.fetchone()
    if row:
        return row[0]
    raise HTTPException(status_code=404, detail="Student not found")
