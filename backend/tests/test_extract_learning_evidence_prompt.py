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
