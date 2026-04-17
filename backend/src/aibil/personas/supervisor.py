"""Supervisor persona; renders student transcript as markdown into the system prompt."""

from __future__ import annotations

from .base import Persona


def build_supervisor_persona() -> Persona:
    return Persona(name="supervisor", prompt_template="supervisor_persona")
