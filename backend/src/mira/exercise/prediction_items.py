"""Storage shape for ``predict_run`` prediction items — one source of truth.

Two authoring routes produce these snippets: the manager form (Pydantic-validated
``PredictionItem`` models in ``exercise/routes.py``) and the standalone mentor's
``create_exercise`` tool (raw dicts from a model, with no Pydantic layer). Both
must write the *same* JSON shape, because the student view and the grader read it
back by ``item_uid``; keeping the uid assignment here stops the two paths drifting.

Validation stays with each caller — the manager route gets it from Pydantic, the
mentor route needs its own because a model can send anything — but the serialized
result is produced once, here.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Iterable

# Sandbox scope is python + bash end to end (``Language`` is a Literal of the two),
# so a snippet in anything else could never run.
SUPPORTED_SNIPPET_LANGUAGES = ("python", "bash")


def normalize_snippet_code(code: str) -> str:
    """A snippet's code reduced to what actually differs between two items.

    Trailing whitespace and surrounding blank lines are invisible to a student
    and to the interpreter, so two snippets separated only by them are the same
    snippet.
    """
    return "\n".join(line.rstrip() for line in (code or "").strip().splitlines())


def first_duplicate_code(codes: Iterable[str]) -> tuple[int, int] | None:
    """1-based positions of the first pair of items running identical code.

    A predict_run item exists to isolate one idea, so two items with the same
    code are never intentional: the student predicts the same snippet twice and
    the second reveal teaches nothing. In practice it is the fingerprint of an
    author who described the variation they wanted predicted in the item's
    ``question`` — text the sandbox never runs — instead of writing it as code
    (the UAT failure that motivated this check). Exact-match only, because a
    one-token variation between consecutive snippets is the whole point of an
    escalating list.
    """
    seen: dict[str, int] = {}
    for position, code in enumerate(codes, 1):
        key = normalize_snippet_code(code)
        if not key:
            continue
        if key in seen:
            return seen[key], position
        seen[key] = position
    return None


def serialize_prediction_items(entries: list[dict]) -> str:
    """JSON for ``exercises.prediction_items_json`` from already-validated entries.

    Assigns a stable ``item_uid`` to any entry lacking one and de-duplicates
    collisions, so transcript and grader references stay valid across an edit.
    ``before_script`` is omitted rather than stored empty, keeping the common
    no-setup snippet's row identical to what the manager form writes.
    """
    if not entries:
        return "[]"
    out: list[dict] = []
    seen: set[str] = set()
    for entry in entries:
        uid = str(entry.get("item_uid") or "").strip()
        while not uid or uid in seen:
            uid = secrets.token_hex(4)
        seen.add(uid)
        item: dict = {
            "item_uid": uid,
            "language": entry.get("language") or "python",
            "code": entry.get("code") or "",
            "question": entry.get("question") or "",
        }
        before = str(entry.get("before_script") or "").strip()
        if before:
            item["before_script"] = entry["before_script"]
        out.append(item)
    return json.dumps(out, separators=(",", ":"))
