"""Supervisor personas: popup (with transcript) and standalone (profile only)."""

from __future__ import annotations

from .base import Persona


def build_supervisor_persona() -> Persona:
    return Persona(name="supervisor", prompt_template="supervisor_persona")


def build_supervisor_standalone_persona() -> Persona:
    return Persona(name="supervisor_standalone", prompt_template="supervisor_standalone_persona")
