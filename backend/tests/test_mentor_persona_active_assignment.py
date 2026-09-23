"""The assignment help policy: the instructor's text is the policy; the default is student-led.

The mentor used to carry a fixed "never produce a runnable solution before the due
date" rule that no instructor setting could lift, so an instructor who wanted
unrestricted, student-led help was contradicted by the prompt. Students refused that
way can simply ask another AI for the answer; a mentor that helps while making them
lead the work at least keeps them learning.
"""

from pathlib import Path
from types import SimpleNamespace

from mira.course.active_assignment_policies import (
    DEFAULT_POST_DUE_POLICY,
    DEFAULT_PRE_DUE_POLICY,
    render_help_policy,
)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _read_prompt(name: str) -> str:
    return next(PROMPTS_DIR.glob(f"**/{name}.md")).read_text(encoding="utf-8")


def _assignment(pre: str = "", post: str = "") -> SimpleNamespace:
    return SimpleNamespace(slug="hw4", pre_due_help_policy=pre, post_due_help_policy=post)


def test_default_pre_due_policy_is_student_led_not_a_refusal() -> None:
    text = DEFAULT_PRE_DUE_POLICY.lower()
    assert "student lead" in text
    assert "after the due date" not in text  # no "come back later" deferral
    assert "do not write the solution" not in text


def test_instructor_policy_replaces_the_default() -> None:
    block = render_help_policy(_assignment(pre="Hints only on question 2."), is_pre_due=True)

    assert "Hints only on question 2." in block
    assert DEFAULT_PRE_DUE_POLICY not in block
    assert 'phase="before_due"' in block


def test_default_applies_when_instructor_left_it_blank() -> None:
    before = render_help_policy(_assignment(pre="   "), is_pre_due=True)
    after = render_help_policy(_assignment(), is_pre_due=False)

    assert DEFAULT_PRE_DUE_POLICY in before
    assert DEFAULT_POST_DUE_POLICY in after
    assert 'phase="after_due"' in after


def test_standalone_persona_has_no_fixed_solution_rule() -> None:
    prompt = _read_prompt("mentor_standalone_persona").lower()
    assert "never produce a runnable solution" not in prompt
    assert "<help_policy>" in prompt
    assert "get_assignment_context" in prompt


def test_popup_persona_defers_to_the_help_policy() -> None:
    prompt = _read_prompt("mentor_persona")
    assert "never produce a runnable solution" not in prompt.lower()
    assert "<help_policy>" in prompt


def test_assignment_tool_guidance_names_the_instructor_policy_as_authoritative() -> None:
    from mira.orchestration.tools.mentor import _ASSIGNMENT_POLICY_GUIDANCE

    text = _ASSIGNMENT_POLICY_GUIDANCE.lower()
    assert "never produce a runnable solution" not in text
    assert "pre_due_help_policy" in text and "post_due_help_policy" in text
    assert DEFAULT_PRE_DUE_POLICY.lower() in text
