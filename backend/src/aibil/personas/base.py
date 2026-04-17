"""Persona abstraction: prompt template + optional prefill."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Persona:
    name: str
    prompt_template: str
    prefill: str | None = None
