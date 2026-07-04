"""Tests asserting the extract_learning_evidence.md prompt has the tiered-scope framing."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _read_prompt() -> str:
    return next(PROMPTS_DIR.glob("**/extract_learning_evidence.md")).read_text(encoding="utf-8")


def test_prompt_includes_primary_objectives_label() -> None:
    prompt = _read_prompt()
    assert "primary_objectives" in prompt


def test_prompt_includes_secondary_objectives_label() -> None:
    prompt = _read_prompt()
    assert "secondary_objectives" in prompt


def test_prompt_tells_extractor_not_to_speculate_on_secondary() -> None:
    prompt = _read_prompt()
    assert "do not speculate" in prompt.lower() or "do not infer" in prompt.lower()


def test_prompt_says_omit_insufficient_evidence_for_secondary() -> None:
    """Secondary objectives must NOT produce insufficient_evidence rows; omit instead."""
    prompt = _read_prompt()
    assert "omit" in prompt.lower() or "do not produce" in prompt.lower()


def _read_testout_prompt() -> str:
    return next(PROMPTS_DIR.glob("**/extract_testout_evidence.md")).read_text(encoding="utf-8")


def test_anchor_definition_requires_durable_reusable_lever() -> None:
    """Note 33: an anchor must be a durable, reusable teaching lever."""
    prompt = _read_prompt()
    assert "durable, reusable teaching lever" in prompt


def test_anchor_definition_excludes_objective_evidence_and_trivia() -> None:
    prompt = _read_prompt().lower()
    assert "restatement of" in prompt
    assert "trivia" in prompt


def test_anchor_definition_has_contrastive_worked_example() -> None:
    """A BAD -> why -> GOOD worked example, consistent with the prompt's style."""
    prompt = _read_prompt()
    assert "BAD:" in prompt and "GOOD:" in prompt
    # The exact UAT bad case (objective evidence masquerading as an anchor).
    assert "0 is False" in prompt


def test_testout_prompt_mirrors_anchor_tightening() -> None:
    prompt = _read_testout_prompt()
    assert "durable, reusable teaching lever" in prompt
    assert "BAD:" in prompt and "GOOD:" in prompt
