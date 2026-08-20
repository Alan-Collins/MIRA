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


# ---------------------------------------------------------------------------
# The prompt and the output schema must agree about what the model may emit.
# `additionalProperties: False` means a field the prompt asks for but the schema
# omits can never arrive — the instruction is unreachable and the feature it
# drives is silently dead.
# ---------------------------------------------------------------------------


def test_every_field_the_prompt_asks_for_is_emittable() -> None:
    from mira.summarization.summarizer import LEARNING_EVIDENCE_OUTPUT_CONFIG

    item = LEARNING_EVIDENCE_OUTPUT_CONFIG["format"]["schema"]["properties"][
        "objective_evidence"
    ]["items"]
    assert item.get("additionalProperties") is False
    assert "guided" in item["properties"], (
        "the prompt instructs the model to set `guided`, and assistance capping "
        "reads it, but the schema forbids any property it does not list"
    )
    assert item["properties"]["guided"]["type"] == "boolean"
    assert "guided" in item["required"]


# ---------------------------------------------------------------------------
# Same-pass misconception resolution (defect 3)
# ---------------------------------------------------------------------------


def test_prompt_offers_same_pass_misconception_resolution() -> None:
    prompt = _read_prompt()
    assert "resolved_in_session" in prompt
    assert "resolution_excerpt" in prompt
    assert "resolution_interpretation" in prompt


def test_prompt_forbids_inventing_an_id_for_a_same_pass_misconception() -> None:
    """The failure being fixed: the model invented an id and the resolution was
    dropped on the floor."""
    assert "Do not invent one." in _read_prompt()


def test_prompt_frees_the_criterion_score_after_a_same_pass_resolution() -> None:
    """Clearing the ledger while leaving the criterion capped would trade one
    stuck state for another."""
    prompt = _read_prompt()
    assert "Score the criterion on where they ended up" in prompt


def test_testout_prompt_also_offers_same_pass_resolution() -> None:
    """Both prompts share one output schema, so a required field must be
    documented in both or the model guesses at it."""
    assert "resolved_in_session" in _read_testout_prompt()
