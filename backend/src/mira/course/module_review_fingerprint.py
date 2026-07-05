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
    raw = check_code + "\n" + "\n".join(sorted(entity_uids)) + "\n" + salient
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
