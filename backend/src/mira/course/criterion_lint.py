"""Advisory lint for mastery-criterion text quality.

Heuristic, **non-blocking** checks that flag criteria likely to grade unreliably when
the learning-evidence extractor reads them back: internal-state verbs, compound
(two-behavior) criteria, catalog criteria (one verb gated against many artifacts), a
leading verb outside the controlled vocabulary, paraphrases of the parent objective, and
empty labels. ``lint_objective`` adds a set-size check (an objective carrying more than
the documented 2-5 criteria is an over-gating / umbrella smell).

Cross-objective overlap (the same fact gated under two objectives) is deliberately *not*
checked here: the offending criteria in real extractions overlap conceptually but not
lexically, so a text heuristic both misses them and over-fires on shared error names.
That judgement belongs to the LLM reconciliation pass, not this deterministic net.

The controlled verb vocabulary and the rationale for each rule are documented for
managers in ``docs/authoring-learning-objectives.md`` and enforced at draft/score time
by ``prompts/pipeline_workers/extract_course_objectives.md`` and ``extract_learning_evidence.md``.
This module is the deterministic counterpart surfaced in the objective-candidate API so
managers see the same nudges while reviewing.
"""

from __future__ import annotations

import re
from typing import Any

# The six controlled verbs (and their common inflections). Keep in sync with the
# vocabulary table in docs/authoring-learning-objectives.md.
CONTROLLED_VERBS: frozenset[str] = frozenset(
    {
        "states", "state", "defines", "define",
        "writes", "write", "implements", "implement",
        "predicts", "predict", "traces", "trace",
        "distinguishes", "distinguish", "chooses", "choose",
        "explains", "explain", "justifies", "justify",
        "debugs", "debug", "corrects", "correct",
    }
)

# Internal-state verbs a transcript cannot directly demonstrate.
INTERNAL_STATE_VERBS: frozenset[str] = frozenset(
    {
        "understands", "understand", "knows", "know",
        "appreciates", "appreciate", "grasps", "grasp",
        "learns", "learn", "realizes", "realize",
        "aware", "comfortable", "familiar",
    }
)

_ALL_VERBS = CONTROLLED_VERBS | INTERNAL_STATE_VERBS

# Auxiliaries / fillers skipped when locating the leading verb, so "Student can
# predict …" and "Student is aware of …" resolve to "predict" / "aware".
_FILLER: frozenset[str] = frozenset(
    {
        "student", "is", "are", "can", "could", "should", "must", "will",
        "would", "be", "able", "to", "then", "also", "correctly",
        "independently", "the", "a", "an",
    }
)

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "a", "an", "of", "to", "in", "on", "and", "or", "with", "for",
        "that", "this", "its", "their", "by", "as", "is", "are", "be", "it",
        "into", "student", "using", "use",
    }
)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _leading_verb(text: str) -> str:
    for tok in _tokens(text):
        if tok in _FILLER:
            continue
        return tok
    return ""


def _is_compound(text: str) -> bool:
    """True when a clause *after* an "and"/"or" carries its own verb.

    This distinguishes two joined behaviors ("writes X and explains Y") from a single
    verb taking compound objects ("distinguishes a list and a tuple").
    """
    segments = re.split(r"\b(?:and|or)\b", text.lower())
    if len(segments) < 2:
        return False
    for seg in segments[1:]:
        if set(re.findall(r"[a-z']+", seg)) & _ALL_VERBS:
            return True
    return False


# An objective should carry 2-5 mastery criteria (docs/authoring-learning-objectives.md);
# more than this is an over-gating / umbrella smell.
MAX_CRITERIA = 5


# Words that introduce a subordinate clause after a comma — these commas are punctuation,
# not list separators ("executes only once, *after* all iterations, *because* it is …").
_CLAUSE_CONNECTIVES: frozenset[str] = frozenset(
    {
        "because", "so", "causing", "which", "after", "before", "since", "when",
        "while", "unless", "though", "although", "given", "including", "rather",
        "even", "as", "that", "where", "whereas", "until", "once",
    }
)


def _is_list_item(segment: str) -> bool:
    """True when a comma-delimited segment looks like an enumerated item, not a clause."""
    seg = re.sub(r"^(?:and|or)\s+", "", segment.strip())  # keep Oxford-comma "and X" items
    head_word = re.match(r"[a-z]+", seg)
    if head_word is None:
        return bool(seg)  # bare symbols (e.g. an operator like "/") count as items
    return head_word.group(0) not in _CLAUSE_CONNECTIVES


def _is_catalog(text: str) -> bool:
    """True when one verb is gated against a *list* of artifacts.

    Catches the umbrella criterion ("writes a string, int, float, list, and dict literal")
    and the "two properties of each class" enumeration that the compound check misses, since
    those carry only a single verb. Excluded so they do not false-positive: example clauses
    (``e.g.`` / ``such as``), parenthetical lists, subordinate clauses joined by commas
    ("..., because ..."), and "each" used for iteration/tracing ("after each step") rather
    than enumeration over a set ("of each class").
    """
    low = text.lower()
    if re.search(r"\bof (?:each|every)\b", low):
        return True
    # Drop example clauses (they legitimately contain comma-separated lists).
    head = re.split(r"e\.g\.|i\.e\.|such as|for example", low, maxsplit=1)[0]
    # Drop parenthetical / bracketed spans (also illustrative, e.g. "str(value)").
    head = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", head)
    items = [seg for seg in head.split(",") if seg.strip() and _is_list_item(seg)]
    return len(items) >= 3


def _content_words(text: str) -> set[str]:
    return {t for t in _tokens(text) if t not in _STOPWORDS and len(t) > 2}


def _has_concrete(text: str) -> bool:
    if re.search(r"[`=()\[\]0-9]", text):
        return True
    low = text.lower()
    return "e.g." in low or "such as" in low


def _is_paraphrase(text: str, objective_label: str, verb: str) -> bool:
    if _has_concrete(text):
        return False
    crit = _content_words(text) - {verb}
    obj = _content_words(objective_label)
    if not crit or not obj:
        return False
    # The criterion introduces no content word the objective doesn't already have.
    return crit <= obj


def lint_criterion(label: str, objective_label: str | None = None) -> list[dict[str, str]]:
    """Return advisory warnings for a single criterion label (empty list = clean)."""
    text = (label or "").strip()
    if not text:
        return [{"code": "empty", "message": "Criterion label is empty."}]

    warnings: list[dict[str, str]] = []
    verb = _leading_verb(text)

    if verb in INTERNAL_STATE_VERBS:
        warnings.append(
            {
                "code": "internal_state_verb",
                "message": (
                    f'Leads with the internal-state verb "{verb}", which a transcript '
                    "cannot directly show. Use an observable verb (predicts, writes, "
                    "explains, distinguishes, debugs, states)."
                ),
            }
        )
    elif verb not in CONTROLLED_VERBS:
        warnings.append(
            {
                "code": "unrecognized_verb",
                "message": (
                    f'Does not lead with a controlled vocabulary verb (found "{verb}"). '
                    "Consider states/defines, writes/implements, predicts/traces, "
                    "distinguishes/chooses, explains/justifies, or debugs/corrects."
                ),
            }
        )

    if _is_compound(text):
        warnings.append(
            {
                "code": "compound",
                "message": (
                    'Joins two behaviors with "and"/"or"; split into separate criteria '
                    "so each is graded on its own."
                ),
            }
        )

    if _is_catalog(text):
        warnings.append(
            {
                "code": "catalog",
                "message": (
                    "Applies one verb to several artifacts (a list, or a 'for each' "
                    "construction); split into one criterion per artifact or keep the "
                    "single most representative one, so the criterion is masterable."
                ),
            }
        )

    if objective_label and _is_paraphrase(text, objective_label, verb):
        warnings.append(
            {
                "code": "paraphrase",
                "message": (
                    "Largely restates the objective; make it a concrete, checkable "
                    "behavior instead."
                ),
            }
        )

    return warnings


def lint_objective(
    objective_label: str | None, criteria: list[Any] | None
) -> list[dict[str, str]]:
    """Return advisory objective-level warnings (empty list = clean).

    Per-criterion text quality is handled by ``lint_criterion``; this covers properties of
    the criterion *set* — currently just an over-gating / umbrella smell when an objective
    carries more than the documented 2-5 criteria.
    """
    warnings: list[dict[str, str]] = []
    count = len(criteria or [])
    if count > MAX_CRITERIA:
        warnings.append(
            {
                "code": "too_many_criteria",
                "message": (
                    f"Has {count} mastery criteria; aim for 2-{MAX_CRITERIA}. Every "
                    "criterion is an independent gate, so an over-long set is harder to "
                    "fully master and is often a sign the objective should be split."
                ),
            }
        )
    return warnings


def lint_criteria(
    criteria: list[Any] | None, objective_label: str | None = None
) -> list[list[dict[str, str]]]:
    """Lint a list of criteria (dicts or objects with a ``label``), parallel to input."""
    out: list[list[dict[str, str]]] = []
    for crit in criteria or []:
        if isinstance(crit, dict):
            label = crit.get("label")
        else:
            label = getattr(crit, "label", None)
        out.append(lint_criterion(label or "", objective_label))
    return out
