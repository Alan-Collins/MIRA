"""Tests asserting that mentor persona prompts describe the active-assignment policy."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


def _read_prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text(encoding="utf-8")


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


def test_mentor_standalone_persona_describes_pre_due_behavior() -> None:
    """mentor_standalone_persona.md mirrors the before-due-date no-solution policy."""
    prompt = _read_prompt("mentor_standalone_persona")
    assert "before the due date" in prompt.lower() or "pre_due_policy" in prompt
    assert "never produce" in prompt.lower() or "do not" in prompt.lower() or "never write" in prompt.lower()


def test_mentor_standalone_persona_describes_post_due_behavior() -> None:
    """mentor_standalone_persona.md mirrors the post-due free-discussion policy."""
    prompt = _read_prompt("mentor_standalone_persona")
    assert "after the due date" in prompt.lower() or "post_due_policy" in prompt


def test_mentor_standalone_persona_describes_manager_addendum_priority() -> None:
    """mentor_standalone_persona.md mentions the addendum overrides defaults."""
    prompt = _read_prompt("mentor_standalone_persona")
    assert "manager_addendum" in prompt or "addendum" in prompt.lower()
