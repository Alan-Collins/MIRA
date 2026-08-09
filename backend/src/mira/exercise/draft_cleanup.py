"""Purging test-draft rows nobody came back for.

A test draft is a real ``exercises`` row flagged ``is_test_draft``: the config
form writes one so a session can run against an unsaved configuration, and now
so data files have an id to attach to before the exercise exists. Both paths are
abandoned routinely — the manager closes the tab, or cancels somewhere the
client's delete never lands.

That was harmless while a draft was an invisible row. It stops being harmless
once a draft can hold real bytes: the files are mounted into no session anyone
will ever run, and nothing else in MIRA would ever remove them.

Deliberately conservative. This is the only code in MIRA that deletes an
exercise nobody asked it to delete, so it moves only on evidence: the row says
it is scratch, and its own timestamp says nobody has touched it in a week. A
timestamp it cannot parse is treated as "leave it alone" — mistakenly keeping a
draft costs a row, mistakenly deleting one costs the manager their work.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

DEFAULT_MAX_AGE_DAYS = 7


def _parse(timestamp: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat((timestamp or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    # Rows written before timezone-aware timestamps read as naive; treat them as
    # UTC rather than refusing to compare, which would strand them forever.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


async def purge_abandoned_test_drafts(
    *,
    repo,
    file_store=None,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
) -> int:
    """Delete stale test drafts and their on-disk files. Returns how many went.

    ``updated_at`` is the right clock: a draft in active use is rewritten in
    place on every test launch and every file upload, so it stays young for as
    long as anyone is authoring against it.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    purged = 0
    for draft in await repo.list_test_drafts():
        updated = _parse(draft.updated_at)
        if updated is None or updated > cutoff:
            continue
        try:
            if file_store is not None:
                # Rows in exercise_files cascade with the exercise; bytes do not.
                file_store.remove_exercise_dir(draft.id)
            await repo.delete(draft.id)
        except Exception:
            # This runs inside the application lifespan, so an exception here is
            # not a stale row — it is a backend that will not start. Whatever one
            # draft turns out to be entangled with, log it and carry on; the next
            # startup will try again, and the worst case is a row that outstays
            # its welcome. (The entanglement that prompted this: a draft with
            # hidden-test runs against it, whose foreign key does not cascade.)
            logger.warning(
                "could not purge abandoned test draft %s", draft.id, exc_info=True
            )
            continue
        purged += 1
    if purged:
        logger.info("purged %d abandoned test draft(s)", purged)
    return purged
