"""Stable fingerprint for module-review findings (suppression identity).

One pure function, used both when inserting findings and when matching a module's
"accepted / won't fix" suppressions. See ``.scratch/module_review/design.md`` §4.
"""

from __future__ import annotations

import hashlib
from typing import Sequence


def compute_fingerprint(
    check_code: str, entity_uids: Sequence[str], salient: str = ""
) -> str:
    """Return the 24-hex-char suppression fingerprint for a finding.

    ``entity_uids`` are the stable external uids of the affected entities (never DB
    integer ids or renameable slugs); order is irrelevant (they are sorted). ``salient``
    is a deliberately coarse per-check discriminator (e.g. the lint warning code) so
    wording/severity drift doesn't re-fire an accepted finding; default ``""`` means the
    check code + entity uids alone identify the finding. All matching is exact.
    """
    uids = list(entity_uids)
    if any(u is None for u in uids):
        # A None uid (e.g. an exercise with no ``exercise_uid``) can never form a stable
        # suppression identity; fail loudly here instead of cryptically inside ``join``.
        raise ValueError(
            f"compute_fingerprint got a None entity uid for check {check_code!r}: {uids!r} — "
            "every affected entity must have a stable external uid"
        )
    raw = check_code + "\n" + "\n".join(sorted(uids)) + "\n" + salient
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
