"""Predict-then-run "prediction coach" persona.

Plain-text responses. The student commits a prediction for each code snippet in
chat (a ``[PREDICTION item-N]`` message), the server unlocks Run for that item,
and the runner reveals the actual output. The coach never states or hints the
outcome before the run and never confirms/denies a prediction pre-run; after the
run it elicits the student's reasoning before explaining anything.
"""

from __future__ import annotations

from .base import Persona


def build_predict_run_persona() -> Persona:
    return Persona(name="predict_run", prompt_template="predict_run_persona", prefill=None)
