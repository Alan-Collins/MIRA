"""Tests asserting that mentor persona prompts describe the active-assignment policy."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _read_prompt(name: str) -> str:
    return next(PROMPTS_DIR.glob(f"**/{name}.md")).read_text(encoding="utf-8")


def test_mentor_persona_describes_pre_due_behavior() -> None:
    """mentor_persona.md mentions the before-due-date no-solution policy."""
    prompt = _read_prompt("mentor_persona")
    assert "before the due date" in prompt.lower() or "pre_due_policy" in prompt
    assert "never produce" in prompt.lower() or "do not" in prompt.lower() or "never write" in prompt.lower()


def test_mentor_persona_describes_post_due_behavior() -> None:
    """mentor_persona.md mentions that discussion is permitted after the due date."""
    prompt = _read_prompt("mentor_persona")
    assert "after the due date" in prompt.lower() or "post_due_policy" in prompt


def test_mentor_persona_describes_manager_addendum_priority() -> None:
    """mentor_persona.md tells the model to treat the addendum as authoritative."""
    prompt = _read_prompt("mentor_persona")
    assert "manager_addendum" in prompt or "addendum" in prompt.lower()
    assert "override" in prompt.lower() or "authoritative" in prompt.lower() or "instructor" in prompt.lower()


def test_mentor_standalone_persona_keeps_no_solution_guardrail() -> None:
    """The always-on never-leak-a-solution guardrail stays in the prompt; the
    detailed pre/post-due policy moved to the get_assignment_context tool result
    (Issue 4)."""
    prompt = _read_prompt("mentor_standalone_persona")
    assert "never produce a runnable solution" in prompt.lower()
    assert "get_assignment_context" in prompt


def test_assignment_policy_guidance_describes_pre_and_post_due() -> None:
    """The full pre-/post-due policy is delivered via the assignment tool result."""
    from mira.orchestration.tools.mentor import _ASSIGNMENT_POLICY_GUIDANCE

    text = _ASSIGNMENT_POLICY_GUIDANCE.lower()
    assert "before the due date" in text
    assert "never produce a runnable solution" in text
    assert "after the due date" in text


def test_assignment_policy_guidance_describes_manager_addendum_priority() -> None:
    from mira.orchestration.tools.mentor import _ASSIGNMENT_POLICY_GUIDANCE

    text = _ASSIGNMENT_POLICY_GUIDANCE.lower()
    assert "addendum" in text
    assert "authoritative" in text or "override" in text
