"""The shared message-formatting fragment: one rule, every conversation persona.

MIRA renders a persona's reply as GitHub-flavoured Markdown (`frontend/src/lib/
markdown.ts`: marked + DOMPurify + highlight.js). There is no math renderer, and
`marked` treats `\\[` as an escaped bracket, so a model that reaches for LaTeX
sends the student a line like `[ \\text{left} = \\min(sstart, send) ]` — which is
what a live mentor session did, prompting the student to ask the mentor what the
notation meant.

The rule therefore belongs to every persona a student talks to, not to the one
that happened to break, so it lives in `prompts/shared/message_formatting.md` and
is injected through the `{message_formatting}` placeholder. Unlike
`verb_evidence_standards`, the loader supplies it itself (`_AUTO_FRAGMENTS`): no
call site has an opinion about whether MIRA has a math renderer, and a forgotten
kwarg would raise KeyError mid-turn in front of a student. Pipeline workers are
deliberately excluded: nothing they emit is rendered to anybody.
"""

from __future__ import annotations

import re
from pathlib import Path

from mira.personas.prompt_loader import PromptLoader

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROMPTS_DIR = BACKEND_DIR / "prompts"

FRAGMENT_STEM = "message_formatting"
PLACEHOLDER = "{message_formatting}"

# Every persona a human talks to in a live session. Keep in step with the
# conversation personas listed in the root CLAUDE.md ("LLM Roles").
CONVERSATION_PERSONAS = (
    "student_persona",
    "pair_coder_driver_persona",
    "pair_coder_nav_persona",
    "broken_code_persona",
    "predict_run_persona",
    "ai_assisted_dev_persona",
    "assessor_persona",
    "mentor_persona",
    "mentor_standalone_persona",
)

# The pipeline workers, which must NOT carry the fragment: their output is
# parsed, never rendered.
PIPELINE_WORKERS = (
    "extract_learning_evidence",
    "extract_testout_evidence",
    "draft_exercise",
    "index_course_materials",
    "extract_course_objectives",
)

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _fragment_text() -> str:
    return (PROMPTS_DIR / "shared" / f"{FRAGMENT_STEM}.md").read_text(encoding="utf-8")


def _template_text(stem: str) -> str:
    return next(PROMPTS_DIR.glob(f"**/{stem}.md")).read_text(encoding="utf-8")


def test_fragment_exists_and_names_markdown_as_the_rendering() -> None:
    text = _fragment_text().lower()
    assert "markdown" in text


def test_fragment_forbids_latex_by_its_delimiters() -> None:
    """Naming the delimiters matters more than naming "LaTeX": the failure the
    student saw was a display-math block, and a model asked only to "avoid LaTeX"
    still reaches for `\\(…\\)` when it wants an inline formula."""
    text = _fragment_text()
    for delimiter in ("\\(", "\\[", "$$"):
        assert delimiter in text, f"fragment never mentions {delimiter!r}"


def test_fragment_prescribes_the_replacement() -> None:
    """A prohibition alone leaves the model to invent something; the fragment has
    to say what a formula should look like instead."""
    text = _fragment_text().lower()
    assert "backtick" in text or "inline code" in text or "code span" in text


def test_every_conversation_persona_declares_the_placeholder() -> None:
    for stem in CONVERSATION_PERSONAS:
        assert PLACEHOLDER in _template_text(stem), stem


def test_no_pipeline_worker_declares_the_placeholder() -> None:
    for stem in PIPELINE_WORKERS:
        assert PLACEHOLDER not in _template_text(stem), stem


def test_each_persona_renders_the_fragment_without_a_call_site_kwarg() -> None:
    """The guarantee the whole design rests on: no render site passes the
    fragment, and every persona still carries it. Each template's *own*
    placeholders are stubbed out, so this covers templates no other test
    renders."""
    loader = PromptLoader(PROMPTS_DIR)
    for stem in CONVERSATION_PERSONAS:
        keys = set(_PLACEHOLDER_RE.findall(loader.load(stem))) - {FRAGMENT_STEM}
        rendered = loader.render(stem, sections=set(), **{key: "" for key in keys})
        assert PLACEHOLDER not in rendered, stem
        assert "$$" in rendered, stem


def test_an_unknown_placeholder_still_raises() -> None:
    """The auto-supply is one named fragment, not a blanket default: a typo in a
    template must still fail loudly rather than render as an empty string."""
    loader = PromptLoader(PROMPTS_DIR)
    try:
        loader.render("mentor_standalone_persona", sections=set())
    except KeyError as exc:
        assert FRAGMENT_STEM not in str(exc)
    else:
        raise AssertionError("a template with unfilled placeholders rendered")


def test_fragment_survives_substitution_with_its_braces_intact() -> None:
    """`\\text{left}` contains what the loader would read as a `{left}`
    placeholder. Injected as a *value* it is safe (a function `repl` is used
    verbatim), but written into a template directly it would raise KeyError on
    every turn — which is the reason this rule is a fragment rather than nine
    copies of a paragraph."""
    loader = PromptLoader(PROMPTS_DIR)
    fragment = loader.load(FRAGMENT_STEM)
    assert "{" in fragment, "fragment carries no braces; this guard is moot"
    keys = set(_PLACEHOLDER_RE.findall(loader.load("mentor_standalone_persona")))
    keys -= {FRAGMENT_STEM}
    rendered = loader.render(
        "mentor_standalone_persona", sections=set(), **{key: "" for key in keys}
    )
    brace_sample = next(line for line in fragment.splitlines() if "{" in line)
    assert brace_sample in rendered
