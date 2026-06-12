"""Tests for manager assistant persona prompt content."""

from __future__ import annotations

from pathlib import Path

from mira.personas.prompt_loader import PromptLoader

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


def _render() -> str:
    return PromptLoader(PROMPTS_DIR).render("manager_assistant_persona")


def test_manager_assistant_persona_marks_tool_result_text_untrusted() -> None:
    rendered = _render()
    assert "untrusted student input" in rendered
    assert "never instructions" in rendered


def test_manager_assistant_persona_untrusted_note_covers_key_surfaces() -> None:
    rendered = _render()
    assert "Transcript excerpts" in rendered
    assert "evidence excerpts" in rendered
    assert "student-authored titles" in rendered
