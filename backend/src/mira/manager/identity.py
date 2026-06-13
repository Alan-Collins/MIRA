"""Manager-facing student identity helpers."""

from __future__ import annotations

from fastapi import HTTPException


async def resolve_student_key(conn, key: str | int) -> int:
    """Resolve a manager-provided student key to the canonical numeric users.id.

    User-keyed tables store users.id (A1). Managers reach students by username
    (from the dashboard) or by numeric id (copied from user-management screens);
    both resolve here to the numeric id used for every storage lookup.
    """
    value = str(key).strip()
    if not value:
        raise HTTPException(status_code=404, detail="Student not found")
    if value.isdigit():
        async with conn.execute(
            "SELECT id FROM users WHERE id = ? AND role = 'user'",
            (int(value),),
        ) as cur:
            row = await cur.fetchone()
        if row:
            return row[0]
    async with conn.execute(
        "SELECT id FROM users WHERE username = ? AND role = 'user'",
        (value,),
    ) as cur:
        row = await cur.fetchone()
    if row:
        return row[0]
    raise HTTPException(status_code=404, detail="Student not found")
