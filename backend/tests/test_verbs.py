"""Tests for the mastery-criterion verb enum + inference helper."""

from mira.course.verbs import (
    DEFAULT_VERB,
    LITERAL_VERB,
    VERB_CLASSES,
    VOCABULARY_VERBS,
    infer_verb,
    is_valid_verb,
    normalize_verb,
)


def test_enum_contents():
    assert DEFAULT_VERB == "literal"
    assert LITERAL_VERB == "literal"
    assert set(VERB_CLASSES) == {
        "states_defines",
        "writes_implements",
        "predicts_traces",
        "identifies_locates",
        "interprets",
        "distinguishes_chooses",
        "explains_justifies",
        "debugs_corrects",
        "literal",
    }
    # The 8 vocabulary classes exclude the literal fallback.
    assert "literal" not in VOCABULARY_VERBS
    assert len(VOCABULARY_VERBS) == 8


def test_is_valid_verb():
    assert is_valid_verb("writes_implements")
    assert is_valid_verb("literal")
    assert not is_valid_verb("designs_decomposes")
    assert not is_valid_verb("")
    assert not is_valid_verb(None)


def test_normalize_verb_passthrough_and_fallback():
    assert normalize_verb("predicts_traces") == "predicts_traces"
    # Unknown / empty / None normalize to the literal fallback.
    assert normalize_verb("nonsense") == "literal"
    assert normalize_verb("") == "literal"
    assert normalize_verb(None) == "literal"
    # Case / whitespace tolerance.
    assert normalize_verb("  Writes_Implements ") == "writes_implements"


def test_infer_leading_verbs():
    assert infer_verb("Student states the definition of a tuple") == "states_defines"
    assert infer_verb("Defines what immutability means") == "states_defines"
    assert infer_verb("Student writes a function that reverses a list") == "writes_implements"
    assert infer_verb("Implements binary search") == "writes_implements"
    # writes_implements covers modify/extend/refactor.
    assert infer_verb("Modifies the loop to stop at the first match") == "writes_implements"
    assert infer_verb("Extends the class with a new method") == "writes_implements"
    assert infer_verb("Refactors the nested conditionals") == "writes_implements"
    assert infer_verb("Predicts the output of the slice expression") == "predicts_traces"
    assert infer_verb("Traces the recursion to its base case") == "predicts_traces"
    assert infer_verb("Identifies the base case in this function") == "identifies_locates"
    assert infer_verb("Locates the off-by-one error") == "identifies_locates"
    assert infer_verb("Interprets the traceback, naming the failing call") == "interprets"
    assert infer_verb("Distinguishes a list from a tuple") == "distinguishes_chooses"
    assert infer_verb("Chooses the right data structure and justifies it") == "distinguishes_chooses"
    assert infer_verb("Explains why tuples are immutable") == "explains_justifies"
    assert infer_verb("Justifies the choice of a set over a list") == "explains_justifies"
    assert infer_verb("Debugs the failing test") == "debugs_corrects"
    assert infer_verb("Corrects the mutation bug and names its cause") == "debugs_corrects"


def test_infer_skips_fillers():
    assert infer_verb("Student can predict the result") == "predicts_traces"
    assert infer_verb("The student is able to explain the mechanism") == "explains_justifies"


def test_infer_non_leading_verb_still_matches_leading():
    # Inference is leading-verb only; a non-leading verb resolves by its actual lead.
    assert infer_verb("Given a tuple, predicts the error") == "literal"


def test_infer_unknown_verb_falls_to_literal():
    assert infer_verb("Understands recursion deeply") == "literal"
    assert infer_verb("") == "literal"
    assert infer_verb("Frobnicates the widget") == "literal"
