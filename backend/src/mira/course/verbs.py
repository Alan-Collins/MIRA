"""Canonical mastery-criterion verb vocabulary and label→verb inference.

MIRA scores each mastery criterion by its **verb**, which fixes the evidence floor for
`mastered` (the standards live in ``prompts/shared/verb_evidence_standards.md``). The verb
is a **structured field chosen at authoring time**, not inferred from label prose at grade
time — the label stays the human-readable sentence.

This module is the single source of truth for the enum values and the deterministic
label→verb inference used to *suggest* a verb (candidate linter, package import of old
exports, extraction-pipeline fallback). Inference is a convenience only; the authoritative
verb is whatever was chosen and stored.
"""

from __future__ import annotations

import re

# The eight vocabulary classes plus the ``literal`` fallback. Order is display order.
VERB_CLASSES: tuple[str, ...] = (
    "states_defines",
    "writes_implements",
    "predicts_traces",
    "identifies_locates",
    "interprets",
    "distinguishes_chooses",
    "explains_justifies",
    "debugs_corrects",
    "literal",
)

# The label-carries-the-bar fallback: graded by the label's ordinary meaning.
LITERAL_VERB = "literal"
DEFAULT_VERB = LITERAL_VERB

# The eight real vocabulary verbs (everything except the ``literal`` fallback).
VOCABULARY_VERBS: tuple[str, ...] = tuple(v for v in VERB_CLASSES if v != LITERAL_VERB)

_VALID: frozenset[str] = frozenset(VERB_CLASSES)


def is_valid_verb(verb: str | None) -> bool:
    """True when ``verb`` is one of the canonical enum values."""
    return verb in _VALID


def normalize_verb(verb: str | None) -> str:
    """Coerce a stored/received verb to a canonical value, defaulting to ``literal``.

    Lowercases and strips surrounding whitespace; anything not in the vocabulary (empty,
    None, a stale slug) becomes ``literal`` so a bad value never breaks grading.
    """
    if not verb:
        return DEFAULT_VERB
    candidate = verb.strip().lower()
    return candidate if candidate in _VALID else DEFAULT_VERB


# Leading tokens (auxiliaries / fillers) skipped when locating the criterion's verb, so
# "Student can predict …" and "The student is able to explain …" resolve to the verb.
_FILLER: frozenset[str] = frozenset(
    {
        "student", "is", "are", "can", "could", "should", "must", "will",
        "would", "be", "able", "to", "then", "also", "correctly",
        "independently", "unaided", "the", "a", "an",
    }
)

# Leading verb (and common inflections) → canonical class. Deterministic and intentionally
# conservative: a token that is ambiguous across classes or absent maps to ``literal``.
_LEADING_VERB_TO_CLASS: dict[str, str] = {}


def _register(cls: str, *tokens: str) -> None:
    for tok in tokens:
        _LEADING_VERB_TO_CLASS[tok] = cls


_register(
    "states_defines",
    "states", "state", "defines", "define", "describes", "describe",
    "names", "name", "recalls", "recall", "lists", "list", "summarizes", "summarize",
)
_register(
    "writes_implements",
    "writes", "write", "implements", "implement", "codes", "code",
    "modifies", "modify", "extends", "extend", "refactors", "refactor",
    "adds", "add", "creates", "create", "builds", "build", "constructs", "construct",
)
_register(
    "predicts_traces",
    "predicts", "predict", "traces", "trace",
)
_register(
    "identifies_locates",
    "identifies", "identify", "locates", "locate", "finds", "find",
    "points", "point", "selects", "select", "recognizes", "recognize", "spots", "spot",
)
_register(
    "interprets",
    "interprets", "interpret", "reads", "read",
)
_register(
    "distinguishes_chooses",
    "distinguishes", "distinguish", "chooses", "choose", "compares", "compare",
    "contrasts", "contrast", "differentiates", "differentiate",
)
_register(
    "explains_justifies",
    "explains", "explain", "justifies", "justify", "argues", "argue",
)
_register(
    "debugs_corrects",
    "debugs", "debug", "corrects", "correct", "fixes", "fix", "diagnoses", "diagnose",
)


# Every recognised leading-verb token (canonical + inflections), for callers that need to
# spot a vocabulary verb anywhere in a label (e.g. compound-criterion detection).
LEADING_VERB_TOKENS: frozenset[str] = frozenset(_LEADING_VERB_TO_CLASS)


def _leading_token(text: str) -> str:
    for tok in re.findall(r"[a-z0-9']+", (text or "").lower()):
        if tok in _FILLER:
            continue
        return tok
    return ""


def infer_verb(label: str) -> str:
    """Suggest a canonical verb from a criterion label by its leading verb.

    Deterministic best-effort only: unrecognised or non-leading verbs fall to ``literal``.
    """
    return _LEADING_VERB_TO_CLASS.get(_leading_token(label), LITERAL_VERB)
