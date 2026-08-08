"""Maps conv_id prefix → Persona (prompt template) and → PersonaHandler (turn flow)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .ai_assisted_dev import build_ai_assisted_dev_persona
from .assessor import build_assessor_persona
from .base import Persona
from .broken_code import build_broken_code_persona
from .predict_run import build_predict_run_persona
from .pair_coder import build_pair_coder_persona
from .student import build_student_persona
from .mentor import build_mentor_persona, build_mentor_standalone_persona

if TYPE_CHECKING:
    from ..orchestration.handlers import PersonaHandler


class PersonaRegistry:
    def __init__(
        self,
        by_kind: dict[str, Persona],
        handlers: "dict[str, PersonaHandler] | None" = None,
    ) -> None:
        self._by_kind = dict(by_kind)
        self._handlers: dict[str, Any] = dict(handlers or {})

    def resolve(self, conv_id: str) -> Persona:
        kind = kind_for_conv_id(conv_id)
        return self._by_kind[kind]

    def resolve_handler(self, conv_id: str) -> "PersonaHandler":
        kind = kind_for_conv_id(conv_id)
        return self._handlers[kind]


def kind_for_conv_id(conv_id: str) -> str:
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
    if conv_id.startswith("predict-run"):
        return "predict_run"
    if conv_id.startswith("aidev"):
        return "ai_assisted_dev"
    if conv_id.startswith("testout"):
        return "testout"
    if conv_id.startswith("playground"):
        # Manager-only scratch runner: no persona/LLM, only code execution.
        return "playground"
    raise ValueError(f"no persona for conv_id {conv_id!r}")


def build_default_registry() -> PersonaRegistry:
    # Imported lazily: handlers live in the orchestration package, which imports
    # this module — keep the dependency one-directional at import time.
    from ..orchestration.handlers import build_persona_handlers

    return PersonaRegistry(
        {
            "student": build_student_persona(),
            "mentor": build_mentor_persona(),
            "mentor_standalone": build_mentor_standalone_persona(),
            "pair_coder": build_pair_coder_persona("driver"),
            "broken_code": build_broken_code_persona(),
            "predict_run": build_predict_run_persona(),
            "ai_assisted_dev": build_ai_assisted_dev_persona(),
            "testout": build_assessor_persona(),
        },
        handlers=build_persona_handlers(),
    )
