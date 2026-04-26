"""Maps conv_id prefix → Persona."""

from __future__ import annotations

from .base import Persona
from .pair_coder import build_pair_coder_persona
from .student import build_student_persona
from .supervisor import build_supervisor_persona, build_supervisor_standalone_persona


class PersonaRegistry:
    def __init__(self, by_kind: dict[str, Persona]) -> None:
        self._by_kind = dict(by_kind)

    def resolve(self, conv_id: str) -> Persona:
        kind = kind_for_conv_id(conv_id)
        return self._by_kind[kind]


def kind_for_conv_id(conv_id: str) -> str:
    if conv_id.startswith("office_hours"):
        return "student"
    if conv_id.startswith("supervisor-standalone"):
        return "supervisor_standalone"
    if conv_id.startswith("supervisor"):
        return "supervisor"
    if conv_id.startswith("pair"):
        return "pair_coder"
    raise ValueError(f"no persona for conv_id {conv_id!r}")


def build_default_registry() -> PersonaRegistry:
    return PersonaRegistry(
        {
            "student": build_student_persona(),
            "supervisor": build_supervisor_persona(),
            "supervisor_standalone": build_supervisor_standalone_persona(),
            "pair_coder": build_pair_coder_persona("driver"),
        }
    )
