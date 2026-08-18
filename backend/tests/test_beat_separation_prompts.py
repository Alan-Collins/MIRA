"""The reveal/wrap-up beats must not bundle a question with a "move on" cue.

Both coaching personas used to close an item by asking a consolidation question
*and*, in the same message, telling the student to advance ("Press Next when
you're ready", "the exercise is complete").  That reads as "answer this / also
you're done": UAT students routinely skipped the question, and the summariser
then had no ``explains / justifies`` evidence to score, capping the criterion at
``partial``.  These tests pin the separation into the prompt text.
"""

from __future__ import annotations

import re
from pathlib import Path

from mira.personas.prompt_loader import PromptLoader

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _flat(text: str) -> str:
    """Lowercased, single-spaced. The prompts are hard-wrapped, so a phrase
    these tests pin can straddle a line break at any time someone rewraps a
    paragraph; matching on flattened text keeps them about the rule, not the
    line width."""
    return re.sub(r"\s+", " ", text).lower()


def _predict_run() -> str:
    return PromptLoader(PROMPTS_DIR).render(
        "predict_run_persona",
        exercise_description="Trace some snippets.",
        prediction_items="1. (python)\n```\nprint('x')\n```",
        manager_prompt="",
    )


def _broken_code(*, hidden_tests: bool = True) -> str:
    return PromptLoader(PROMPTS_DIR).render(
        "broken_code_persona",
        sections={"hidden_tests"} if hidden_tests else set(),
        exercise_description="Fix the loop.",
        starter_code="for i in range(10): pass",
        language="python",
        manager_prompt="",
        hidden_tests="<hidden_tests>...</hidden_tests>" if hidden_tests else "",
        sandbox_files="",
    )


# --- predict_run -----------------------------------------------------------


def test_predict_run_states_the_one_beat_one_message_rule() -> None:
    """The rule is stated once, globally, not left implicit per branch."""
    text = _flat(_predict_run())
    assert "one beat per message" in text


def test_predict_run_forbids_narrating_the_next_button() -> None:
    """The reveal panel already says "Move on when you're done" — the coach
    must not narrate the button on top of it (PredictRunView.tsx)."""
    text = _flat(_predict_run())
    assert "never narrate the next button" in text
    # The panel is named as the thing that owns the mechanics, so the rule
    # reads as a division of labour rather than an arbitrary prohibition.
    assert "panel" in text


def test_predict_run_matched_branch_has_no_advance_cue() -> None:
    """The matched-prediction branch was the source of the bundling."""
    text = _predict_run()
    start = text.index("If their prediction matched the output")
    branch = _flat(text[start : text.index("If their prediction missed")])
    assert "consolidation question" in branch
    for cue in ("press next", "next button", "when they're ready"):
        assert cue not in branch, f"matched branch still cues the advance: {cue!r}"


def test_predict_run_allows_skipping_a_redundant_question() -> None:
    """Narrow, well-defined skip: the prediction already gave the reasoning."""
    text = _flat(_predict_run())
    assert "already" in text and "reasoning the question would ask for" in text


def test_predict_run_final_snippet_still_asks_the_question() -> None:
    """The last item degraded worst: the coach explained and wrapped up in one
    message, asking nothing (UAT predict-run-JXNL..., msg 107 -> `sort` partial)."""
    text = _predict_run()
    start = text.index("### The final snippet")
    branch = _flat(text[start : text.index("## Conduct")])
    assert "same two beats" in branch
    assert "consolidation question" in branch
    # The completion panel renders itself; the coach must not race it.
    assert "finish the exercise" not in branch


# --- broken_code -----------------------------------------------------------


def test_broken_code_states_the_one_beat_one_message_rule() -> None:
    text = _flat(_broken_code())
    assert "one beat per message" in text


def test_broken_code_wrap_up_is_two_beats() -> None:
    """Tests passing earns the consolidation question; completion is announced
    only in the following message, after the student has answered."""
    text = _broken_code()
    start = text.index("### After the diagnosis: fixing and verifying")
    branch = text[start : text.index("## Conduct")]
    lowered = _flat(branch)
    assert "two messages" in lowered
    # The question beat is stripped of completion language...
    assert "do not mention completion or finishing the exercise" in lowered
    # ...but not of the confirmation that their fix worked, which is feedback
    # they earned rather than an exit cue.
    assert "confirm their fix works" in lowered


def test_broken_code_does_not_bundle_question_and_completion() -> None:
    """The literal shape the UAT sessions produced, in both transcripts:
    "<consolidation question>? The exercise is complete." """
    text = _flat(_broken_code())
    assert "and tell them the exercise is complete" not in text
