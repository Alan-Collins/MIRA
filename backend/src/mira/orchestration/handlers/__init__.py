"""Per-kind persona handlers that own each conversation turn's LLM flow.

``build_persona_handlers`` returns the kind→handler map registered on the
``PersonaRegistry``; ChatService resolves the handler per dispatch and delegates
the whole turn to it.
"""

from __future__ import annotations

from .ai_assisted_dev import AiAssistedDevHandler
from .assessor import AssessorHandler
from .base import DispatchContext, PersonaHandler
from .broken_code import BrokenCodeHandler
from .mentor import MentorPopupHandler, MentorStandaloneHandler
from .pair import PairCoderHandler
from .predict_run import PredictRunHandler
from .student import StudentHandler

__all__ = [
    "DispatchContext",
    "PersonaHandler",
    "build_persona_handlers",
]


def build_persona_handlers() -> dict[str, PersonaHandler]:
    return {
        "student": StudentHandler(),
        "pair_coder": PairCoderHandler(),
        "broken_code": BrokenCodeHandler(),
        "predict_run": PredictRunHandler(),
        "ai_assisted_dev": AiAssistedDevHandler(),
        "mentor": MentorPopupHandler(),
        "mentor_standalone": MentorStandaloneHandler(),
        "testout": AssessorHandler(),
    }
