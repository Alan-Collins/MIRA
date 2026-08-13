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
