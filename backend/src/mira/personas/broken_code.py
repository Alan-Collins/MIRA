"""Broken-code debugging-coach persona.

Plain-text responses (like driver-mode pair coding): the student edits the
code themselves; the coach guides the diagnose-then-fix protocol and uses the
private run_hidden_tests tool as its correctness signal.
"""

from __future__ import annotations

from .base import Persona


def build_broken_code_persona() -> Persona:
    return Persona(name="broken_code", prompt_template="broken_code_persona", prefill=None)
