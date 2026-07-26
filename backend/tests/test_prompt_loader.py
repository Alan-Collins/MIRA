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
    loader = PromptLoader(Path(__file__).resolve().parents[1] / "prompts")
    for template in ("pair_coder_driver_persona", "pair_coder_nav_persona"):
        rendered = loader.render(
            template,
            focus="low",
            exercise_description="desc",
            manager_prompt="",
            starter_code="",
            hidden_tests="",
            sandbox_files="",
        )
        assert "<!--focus:" not in rendered
        assert "### medium" not in rendered and "### high" not in rendered


def test_render_keeps_only_selected_section_blocks(tmp_path: Path) -> None:
    (tmp_path / "s.md").write_text(
        "head\n"
        "<!--section:alpha-->\nALPHA body\n<!--/section:alpha-->\n"
        "<!--section:beta-->\nBETA body\n<!--/section:beta-->\n"
        "tail",
        encoding="utf-8",
    )
    loader = PromptLoader(tmp_path)
    rendered = loader.render("s", sections={"alpha"})
    assert "ALPHA body" in rendered
    assert "BETA body" not in rendered
    # Both the kept and the dropped block leave no marker comments behind.
    assert "<!--section:" not in rendered and "<!--/section:" not in rendered
    assert "head" in rendered and "tail" in rendered


def test_render_drops_all_section_blocks_when_none_selected(tmp_path: Path) -> None:
    (tmp_path / "s.md").write_text(
        "<!--section:alpha-->ALPHA<!--/section:alpha-->X", encoding="utf-8"
    )
    loader = PromptLoader(tmp_path)
    # sections defaults to an empty selection → every section block is stripped.
    assert loader.render("s", sections=set()) == "X"


def test_render_unknown_section_name_is_noop(tmp_path: Path) -> None:
    (tmp_path / "s.md").write_text(
        "<!--section:alpha-->ALPHA<!--/section:alpha-->X", encoding="utf-8"
    )
    loader = PromptLoader(tmp_path)
    # Selecting a section the file does not declare must not crash and must not
    # resurrect any other block.
    assert loader.render("s", sections={"nope"}) == "X"


def test_render_sections_compose_with_placeholders(tmp_path: Path) -> None:
    (tmp_path / "s.md").write_text(
        "<!--section:alpha-->A {name}<!--/section:alpha-->|{name}", encoding="utf-8"
    )
    loader = PromptLoader(tmp_path)
    assert loader.render("s", sections={"alpha"}, name="n") == "A n|n"


def test_render_without_sections_leaves_section_markers_untouched(tmp_path: Path) -> None:
    # No `sections` kwarg → section filtering does not run (back-compat).
    (tmp_path / "s.md").write_text(
        "<!--section:alpha-->ALPHA<!--/section:alpha-->Y", encoding="utf-8"
    )
    loader = PromptLoader(tmp_path)
    assert loader.render("s") == "<!--section:alpha-->ALPHA<!--/section:alpha-->Y"


def test_declared_sections_lists_section_keys(tmp_path: Path) -> None:
    (tmp_path / "s.md").write_text(
        "<!--section:alpha-->A<!--/section:alpha-->\n"
        "<!--section:beta-->B<!--/section:beta-->\n"
        "<!--focus:low-->L<!--/focus:low-->",
        encoding="utf-8",
    )
    loader = PromptLoader(tmp_path)
    assert loader.declared_sections("s") == {"alpha", "beta"}


_PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def test_pair_and_broken_prompts_declare_only_hidden_tests_section() -> None:
    loader = PromptLoader(_PROMPTS_DIR)
    for template in (
        "pair_coder_driver_persona",
        "pair_coder_nav_persona",
        "broken_code_persona",
    ):
        assert loader.declared_sections(template) == {"hidden_tests"}


def test_hidden_tests_section_stripped_when_not_selected() -> None:
    loader = PromptLoader(_PROMPTS_DIR)
    rendered = loader.render(
        "broken_code_persona",
        sections=set(),
        exercise_description="d",
        starter_code="s",
        language="python",
        manager_prompt="",
        hidden_tests="",
        sandbox_files="",
    )
    # Nothing left wrapped, and the hidden-test prose is gone.
    assert "<!--section:" not in rendered and "<!--/section:" not in rendered
    assert "run_hidden_tests" not in rendered


def test_hidden_tests_section_kept_when_selected() -> None:
    loader = PromptLoader(_PROMPTS_DIR)
    rendered = loader.render(
        "broken_code_persona",
        sections={"hidden_tests"},
        exercise_description="d",
        starter_code="s",
        language="python",
        manager_prompt="",
        hidden_tests="<hidden_tests>...</hidden_tests>",
        sandbox_files="",
    )
    assert "<!--section:" not in rendered
    assert "run_hidden_tests" in rendered


def test_existing_student_and_mentor_prompts_load() -> None:
    # Smoke-test against the real files shipped with the repo.
    loader = PromptLoader(Path(__file__).resolve().parents[1] / "prompts")
    rendered = loader.render("student_persona", topics="* a\n* b")
    assert "* a" in rendered and "{topics}" not in rendered
    rendered = loader.render(
        "mentor_persona",
        student_transcript="_none_",
        exercise_context="<exercise_context/>",
        current_code="<current_code/>",
    )
    assert "_none_" in rendered and "{student_transcript}" not in rendered
