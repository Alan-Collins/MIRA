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


def test_render_keeps_only_matching_focus_block(tmp_path: Path) -> None:
    (tmp_path / "f.md").write_text(
        "focus={focus}\n"
        "<!--focus:low-->\nLOW guidance\n<!--/focus:low-->\n"
        "<!--focus:medium-->\nMEDIUM guidance\n<!--/focus:medium-->\n"
        "<!--focus:high-->\nHIGH guidance\n<!--/focus:high-->\n"
        "tail",
        encoding="utf-8",
    )
    loader = PromptLoader(tmp_path)
    rendered = loader.render("f", focus="medium")
    assert "MEDIUM guidance" in rendered
    assert "LOW guidance" not in rendered
    assert "HIGH guidance" not in rendered
    # The selected block is unwrapped — no marker comments leak through.
    assert "<!--focus:" not in rendered
    assert "focus=medium" in rendered
    assert "tail" in rendered


def test_render_filters_multiple_focus_regions(tmp_path: Path) -> None:
    # A template can have several independent focus-marked regions; all of them
    # collapse to the same selected level.
    (tmp_path / "f.md").write_text(
        "<!--focus:low-->A_LOW<!--/focus:low--><!--focus:high-->A_HIGH<!--/focus:high-->\n"
        "<!--focus:low-->B_LOW<!--/focus:low--><!--focus:high-->B_HIGH<!--/focus:high-->",
        encoding="utf-8",
    )
    loader = PromptLoader(tmp_path)
    rendered = loader.render("f", focus="low")
    assert "A_LOW" in rendered and "B_LOW" in rendered
    assert "A_HIGH" not in rendered and "B_HIGH" not in rendered


def test_render_without_focus_leaves_markers_untouched(tmp_path: Path) -> None:
    # No `focus` in context → filtering does not run, content passes through.
    (tmp_path / "f.md").write_text(
        "<!--focus:low-->LOW<!--/focus:low-->{name}", encoding="utf-8"
    )
    loader = PromptLoader(tmp_path)
    rendered = loader.render("f", name="n")
    assert "<!--focus:low-->LOW<!--/focus:low-->n" == rendered


def test_pair_persona_prompts_inject_only_configured_focus() -> None:
    loader = PromptLoader(Path(__file__).resolve().parents[2] / "docs" / "prompts")
    for template in ("pair_coder_driver_persona", "pair_coder_nav_persona"):
        rendered = loader.render(
            template,
            focus="low",
            exercise_description="desc",
            manager_prompt="",
            starter_code="",
            hidden_tests="",
        )
        assert "<!--focus:" not in rendered
        assert "### medium" not in rendered and "### high" not in rendered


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
