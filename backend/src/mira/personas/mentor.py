"""Mentor personas: popup (with transcript) and standalone (profile only)."""

from __future__ import annotations

from .base import Persona


def build_mentor_persona() -> Persona:
    return Persona(name="mentor", prompt_template="mentor_persona")


def build_mentor_standalone_persona() -> Persona:
    return Persona(name="mentor_standalone", prompt_template="mentor_standalone_persona")
