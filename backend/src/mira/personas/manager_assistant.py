"""Manager assistant persona."""

from __future__ import annotations

from .base import Persona


def build_manager_assistant_persona() -> Persona:
    return Persona(name="manager_assistant", prompt_template="manager_assistant_persona")
