"""The shared verb-evidence-standards fragment: single-source wiring + doc drift.

The fragment (``prompts/shared/verb_evidence_standards.md``) is the single source of
truth for the verb → evidence-floor standards. It is injected via the
``{verb_evidence_standards}`` placeholder into the two pipeline-worker prompts that
grade/design against those floors. The human-facing docs restate the vocabulary by
hand, so a cheap drift test asserts every verb class the fragment names also appears
in all three docs (the two authoring guides and the learning-profile reference).
"""

from __future__ import annotations

import re
from pathlib import Path

from mira.personas.prompt_loader import PromptLoader

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROMPTS_DIR = BACKEND_DIR / "prompts"
DOCS_DIR = BACKEND_DIR.parent / "docs"

FRAGMENT_STEM = "verb_evidence_standards"
LO_DOC = DOCS_DIR / "authoring" / "authoring-learning-objectives.md"
EX_DOC = DOCS_DIR / "authoring" / "authoring-exercises.md"
PROFILE_DOC = DOCS_DIR / "learning-profile" / "learning-profile-technical-details.md"


def _fragment_text() -> str:
    return (PROMPTS_DIR / "shared" / f"{FRAGMENT_STEM}.md").read_text(encoding="utf-8")


def _fragment_verb_labels() -> list[str]:
    """The verb-class labels the fragment defines (bulleted ``- **label** —`` lines)."""
    labels = re.findall(r"^- \*\*(.+?)\*\*", _fragment_text(), flags=re.MULTILINE)
    assert labels, "fragment declared no verb-class bullets"
    return labels


def test_fragment_declares_all_eight_verb_classes() -> None:
    labels = _fragment_verb_labels()
    assert set(labels) == {
        "states / defines",
        "writes / implements",
        "predicts / traces",
        "identifies / locates",
        "interprets",
        "distinguishes / chooses",
        "explains / justifies",
        "debugs / corrects",
    }


def test_fragment_defines_literal_fallback_partial_rung() -> None:
    text = _fragment_text()
    assert "literal" in text.lower()
    # The partial rung for the off-vocabulary fallback must be defined.
    assert "partial" in text.lower()


def test_fragment_verbs_appear_in_all_docs() -> None:
    docs = {doc: doc.read_text(encoding="utf-8") for doc in (LO_DOC, EX_DOC, PROFILE_DOC)}
    for label in _fragment_verb_labels():
        for doc, text in docs.items():
            assert label in text, f"{label!r} missing from {doc.name}"


def test_extract_learning_evidence_renders_fragment_no_unresolved_placeholder() -> None:
    loader = PromptLoader(PROMPTS_DIR)
    rendered = loader.render(
        "extract_learning_evidence",
        sections=set(),
        input_json="{}",
        verb_evidence_standards=loader.load(FRAGMENT_STEM),
    )
    assert "{verb_evidence_standards}" not in rendered
    # A distinctive line from the fragment made it into the rendered prompt.
    assert "identifies / locates" in rendered
    assert "the `literal` fallback" in rendered


def test_draft_exercise_renders_fragment_no_unresolved_placeholder() -> None:
    loader = PromptLoader(PROMPTS_DIR)
    for kind in ("ta_office_hours", "pair_coding", "broken_code"):
        rendered = loader.render(
            "draft_exercise",
            sections={f"kind_{kind}"},
            input_json="{}",
            verb_evidence_standards=loader.load(FRAGMENT_STEM),
        )
        assert "{verb_evidence_standards}" not in rendered, kind
        assert "identifies / locates" in rendered, kind


def test_both_prompts_reference_the_fragment_placeholder() -> None:
    """Guards the wiring: the placeholder must exist in each consuming prompt."""
    for stem in ("extract_learning_evidence", "draft_exercise"):
        body = next(PROMPTS_DIR.glob(f"**/{stem}.md")).read_text(encoding="utf-8")
        assert "{verb_evidence_standards}" in body, stem


# ---------------------------------------------------------------------------
# Verb floors tightened after the UAT calibration (defects 5 and 8)
# ---------------------------------------------------------------------------


def test_writes_implements_requires_composed_code_in_the_excerpt() -> None:
    """Defect 5. A criterion reading "Student writes a `cat` command" was awarded
    `mastered` for the excerpt "cat wll show the whole thing." — a description of
    the command, not the command. The floor has to name the excerpt, not just the
    act, because the excerpt is the only thing the grader actually sees.
    """
    text = _fragment_text()
    writes = text[text.index("- **writes / implements**"):text.index("- **predicts / traces**")]
    assert "evidence_excerpt" in writes
    assert "describ" in writes.lower()


def test_writes_implements_caps_a_description_at_partial() -> None:
    text = _fragment_text()
    writes = text[text.index("- **writes / implements**"):text.index("- **predicts / traces**")]
    lowered = writes.lower()
    assert "partial" in lowered
    # The specific confusion: naming a command is not writing one.
    assert "naming" in lowered or "names" in lowered


def test_literal_fallback_treats_quoted_forms_as_illustrative() -> None:
    """Defect 8. "produces exactly the named behavior as written" was read as
    string matching: a student who wrote `${filename}_hits.txt` for a criterion
    quoting `${sample}_out.txt` was capped at `partial` for "not writing the exact
    sample name", though the criterion's own trailing clause stated the technique.
    """
    text = _fragment_text()
    literal = text[text.index("**Verb outside this vocabulary"):]
    lowered = literal.lower()
    assert "illustrative" in lowered or "example" in lowered
    assert "intent" in lowered


def test_literal_fallback_still_demands_the_named_behaviour() -> None:
    """The loosening is aimed at literal *string* matching, not at the bar itself."""
    literal_start = _fragment_text().index("**Verb outside this vocabulary")
    literal = _fragment_text()[literal_start:]
    assert "mastered" in literal.lower()
    assert "partial" in literal.lower()


def test_extract_testout_evidence_renders_with_no_unresolved_placeholder() -> None:
    """The other consumer of the fragment. Prompt bodies are `.format`-like
    templates — `{word}` in a template is a placeholder, not text — so a shell
    example written into one raises KeyError at render time, in a background
    pipeline, for every session. Cheap to guard, invisible otherwise.
    """
    loader = PromptLoader(PROMPTS_DIR)
    rendered = loader.render(
        "extract_testout_evidence",
        sections=set(),
        input_json="{}",
        verb_evidence_standards=loader.load(FRAGMENT_STEM),
    )
    assert "{verb_evidence_standards}" not in rendered
    assert "identifies / locates" in rendered
