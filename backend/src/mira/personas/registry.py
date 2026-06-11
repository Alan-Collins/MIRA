"""Maps conv_id prefix → Persona."""

from __future__ import annotations

from .base import Persona
from .broken_code import build_broken_code_persona
from .manager_assistant import build_manager_assistant_persona
from .pair_coder import build_pair_coder_persona
from .student import build_student_persona
from .mentor import build_mentor_persona, build_mentor_standalone_persona


class PersonaRegistry:
    def __init__(self, by_kind: dict[str, Persona]) -> None:
        self._by_kind = dict(by_kind)

    def resolve(self, conv_id: str) -> Persona:
        kind = kind_for_conv_id(conv_id)
        return self._by_kind[kind]


def kind_for_conv_id(conv_id: str) -> str:
    if conv_id.startswith("manager-assistant"):
        return "manager_assistant"
    if conv_id.startswith("office_hours"):
        return "student"
    if conv_id.startswith("mentor-standalone"):
        return "mentor_standalone"
    if conv_id.startswith("mentor"):
        return "mentor"
    if conv_id.startswith("pair"):
        return "pair_coder"
    if conv_id.startswith("broken-code"):
        return "broken_code"
    raise ValueError(f"no persona for conv_id {conv_id!r}")


def build_default_registry() -> PersonaRegistry:
    return PersonaRegistry(
        {
            "student": build_student_persona(),
            "mentor": build_mentor_persona(),
            "mentor_standalone": build_mentor_standalone_persona(),
            "manager_assistant": build_manager_assistant_persona(),
            "pair_coder": build_pair_coder_persona("driver"),
            "broken_code": build_broken_code_persona(),
        }
    )
