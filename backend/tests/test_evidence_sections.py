"""Section-flag derivation for the general learning-evidence prompt.

Content-agnostic: asserts which conditional sections each session shape enables
and that the call site's key set matches what the prompt file declares, so an
orphaned block (wrapped but never selected) or a stale flag is caught."""

from __future__ import annotations

from pathlib import Path

from mira.personas.prompt_loader import PromptLoader
from mira.summarization.summarizer import (
    EVIDENCE_SECTION_KEYS,
    GENERAL_EVIDENCE_PROMPT,
    _evidence_sections,
)

_PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def test_key_set_matches_prompt_declared_sections() -> None:
    loader = PromptLoader(_PROMPTS_DIR)
    declared = loader.declared_sections(GENERAL_EVIDENCE_PROMPT)
    # Equality both ways: no section declared in the file is unreachable, and no
    # flag the call site can emit is absent from the file.
    assert set(EVIDENCE_SECTION_KEYS) == declared


def test_derived_sections_are_always_a_subset_of_keys() -> None:
    for payload in (
        {"session_kind": "mentor_standalone"},
        {"session_kind": "office_hours", "ta_topics": [{"topic": "x"}]},
        {"has_popup_segments": True},
        {"prior_events": [{"status": "partial"}]},
        {"prior_anchors": ["a"]},
    ):
        assert _evidence_sections(payload) <= set(EVIDENCE_SECTION_KEYS)


def test_mentor_standalone_enables_mentor_section_only() -> None:
    assert _evidence_sections({"session_kind": "mentor_standalone"}) == {
        "kind_mentor_standalone"
    }


def test_ai_assisted_dev_enables_its_own_section() -> None:
    """The probe sequence needs its own reading instructions: which artefact is
    the student's, which is the persona's, and how a hypothesis-experiment pair
    maps to a criterion."""
    assert _evidence_sections({"session_kind": "ai_assisted_dev"}) == {
        "kind_ai_assisted_dev"
    }


def test_ta_topics_enable_ta_completion() -> None:
    assert _evidence_sections(
        {"session_kind": "office_hours", "ta_topics": [{"topic": "x"}]}
    ) == {"ta_completion"}


def test_popup_segments_enable_the_popup_section() -> None:
    """The popup's turns are in the transcript, so the flag is all the prompt
    needs: read the fenced stretches, and flag what leaned on the help."""
    assert _evidence_sections({"has_popup_segments": True}) == {"popup_segments"}


def test_no_popup_section_without_segments() -> None:
    assert _evidence_sections({"has_popup_segments": False}) == set()


def test_prior_notes_enabled_by_any_prior_freeform_list() -> None:
    assert _evidence_sections({"prior_open_threads": ["t"]}) == {"prior_notes"}
    assert _evidence_sections({"prior_freeform_observations": ["f"]}) == {"prior_notes"}


def test_first_pass_empty_context_enables_no_sections() -> None:
    assert _evidence_sections({"session_kind": "office_hours"}) == set()


def test_general_prompt_renders_without_residual_section_markers() -> None:
    loader = PromptLoader(_PROMPTS_DIR)
    for sections in (set(), set(EVIDENCE_SECTION_KEYS), {"ta_completion"}):
        rendered = loader.render(
            GENERAL_EVIDENCE_PROMPT,
            sections=sections,
            input_json="{}",
            verb_evidence_standards=loader.load("verb_evidence_standards"),
        )
        assert "<!--section:" not in rendered and "<!--/section:" not in rendered
        assert "{input_json}" not in rendered
        assert "{verb_evidence_standards}" not in rendered
