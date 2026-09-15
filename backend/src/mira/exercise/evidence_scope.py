"""An exercise's observed-only evidence scope.

Two different questions used to share one answer. *Targets*
(``objective_ids_json``) say what an exercise is for: the summarizer scores every
targeted objective each session, ``not_observed`` included. The *secondary* set
says what else a session may happen to show, and is scored only when the
transcript shows it directly. That secondary set was derived solely from the
sections of the targets — so an exercise targeting nothing had no rubric at all,
and one whose useful evidence lived in another section (an AI-assisted
development exercise filed under Python, whose probe scripts are Bash) could not
reach it without targeting something it does not really assess.

The scope is the second question asked explicitly: a list of section and module
**slugs** (slugs, not ids, so it travels in a course or exercise package the way
objective references do). The summarizer resolves it; this module only owns its
storage shape.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class EvidenceScope:
    sections: list[str] = field(default_factory=list)
    modules: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.sections and not self.modules


def _clean_slugs(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    slugs: list[str] = []
    for item in value:
        if not isinstance(item, str):
            continue
        slug = item.strip()
        if slug and slug not in slugs:
            slugs.append(slug)
    return slugs


def parse_evidence_scope(raw: str | None) -> EvidenceScope:
    """The stored scope, tolerating anything malformed as empty."""
    try:
        value = json.loads(raw or "{}")
    except (TypeError, json.JSONDecodeError):
        return EvidenceScope()
    if not isinstance(value, dict):
        return EvidenceScope()
    return EvidenceScope(
        sections=_clean_slugs(value.get("sections")),
        modules=_clean_slugs(value.get("modules")),
    )


def evidence_scope_to_storage(sections: object, modules: object) -> str:
    """Canonical storage JSON: deduplicated, blank-free, and ``{}`` when empty.

    Empty is stored as ``{}`` rather than two empty lists so that resubmitting an
    unchanged, empty scope compares equal to a row that never had one — the edit
    impact classifier compares storage fields.
    """
    scope = EvidenceScope(sections=_clean_slugs(sections), modules=_clean_slugs(modules))
    if scope.is_empty:
        return "{}"
    return json.dumps(
        {"sections": scope.sections, "modules": scope.modules}, separators=(",", ":")
    )
