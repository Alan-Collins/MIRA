"""Prompt template loading + named placeholder substitution."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.personas.prompt_loader import PromptLoader


def test_load_returns_file_contents(tmp_path: Path) -> None:
    (tmp_path / "hello.md").write_text("hi {name}", encoding="utf-8")
    loader = PromptLoader(tmp_path)
    assert loader.load("hello") == "hi {name}"


def test_render_substitutes_named_placeholder(tmp_path: Path) -> None:
    (tmp_path / "greet.md").write_text("hello {who}, welcome", encoding="utf-8")
    loader = PromptLoader(tmp_path)
    assert loader.render("greet", who="world") == "hello world, welcome"


def test_render_missing_placeholder_raises(tmp_path: Path) -> None:
    (tmp_path / "greet.md").write_text("hello {who}", encoding="utf-8")
    loader = PromptLoader(tmp_path)
    with pytest.raises(KeyError):
        loader.render("greet")


def test_render_ignores_non_identifier_braces(tmp_path: Path) -> None:
    # Code snippets with dict literals should not be treated as placeholders.
    (tmp_path / "snip.md").write_text("d = { 'k': 1 }; name={name}", encoding="utf-8")
    loader = PromptLoader(tmp_path)
    assert loader.render("snip", name="n") == "d = { 'k': 1 }; name=n"


def test_load_is_cached(tmp_path: Path) -> None:
    f = tmp_path / "x.md"
    f.write_text("first", encoding="utf-8")
    loader = PromptLoader(tmp_path)
    assert loader.load("x") == "first"
    f.write_text("changed", encoding="utf-8")
    assert loader.load("x") == "first"


def test_existing_student_and_mentor_prompts_load() -> None:
    # Smoke-test against the real files shipped with the repo.
    loader = PromptLoader(Path(__file__).resolve().parents[2] / "docs" / "prompts")
    rendered = loader.render("student_persona", topics="* a\n* b")
    assert "* a" in rendered and "{topics}" not in rendered
    rendered = loader.render(
        "mentor_persona",
        student_transcript="_none_",
        exercise_context="<exercise_context/>",
    )
    assert "_none_" in rendered and "{student_transcript}" not in rendered
