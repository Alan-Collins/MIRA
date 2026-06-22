"""Assessor persona: a strict, non-teaching examiner for test-out sessions.

Kept deliberately separate from the mentor (which teaches through leading
questions) so the strict, hint-withholding assessment behaviour can't be
averaged away by the mentor's helpful personality. The persona ``name`` is
``"testout"`` so it matches the session kind end-to-end (registry → handler →
summariser)."""

from __future__ import annotations

from .base import Persona


def build_assessor_persona() -> Persona:
    return Persona(name="testout", prompt_template="assessor_persona")
