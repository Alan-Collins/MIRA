from __future__ import annotations

from mira.course.span_resolver import ResolvedSpan, resolve_quote, resolve_span


BODY = (
    "## Variable expansion\n\n"
    "Variable expansion is the process by which Bash substitutes the value of a "
    "variable into a command. Use $NAME inside any command.\n\n"
    "## Disambiguating expansion\n\n"
    "Use curly-brace syntax to expand only the part of a name you mean, so that the "
    "underscore is not treated as part of the variable name."
)


# -- resolve_quote -----------------------------------------------------------


def test_exact_quote_resolves_to_precise_indices():
    quote = "Bash substitutes the value of a variable"
    hit = resolve_quote(BODY, quote)
    assert hit is not None
    assert BODY[hit.start : hit.end] == quote
    assert hit.method == "exact"
    assert hit.score == 1.0


def test_quote_with_collapsed_whitespace_still_resolves():
    # LLM emits single spaces; body has a newline / double space.
    body = "the process   by which\nBash substitutes the value"
    hit = resolve_quote(body, "by which Bash substitutes")
    assert hit is not None
    # The matched original span preserves the body's real whitespace.
    assert hit.start == body.index("by which")
    assert body[hit.start : hit.end].split() == ["by", "which", "Bash", "substitutes"]
    assert hit.method == "normalized"


def test_case_insensitive_quote_resolves():
    hit = resolve_quote(BODY, "VARIABLE EXPANSION IS THE PROCESS")
    assert hit is not None
    assert BODY[hit.start : hit.end].lower() == "variable expansion is the process"


def test_smart_punctuation_quote_resolves_against_ascii_body():
    body = "Use curly-brace syntax to expand only the part"
    # LLM "helpfully" emits a unicode hyphen and curly apostrophes.
    hit = resolve_quote(body, "curly‐brace syntax to expand")
    assert hit is not None
    assert body[hit.start : hit.end] == "curly-brace syntax to expand"


def test_quote_with_minor_typo_resolves_fuzzily():
    # "substitutes" -> "substitues" (LLM dropped a letter).
    hit = resolve_quote(BODY, "Bash substitues the value of a variable")
    assert hit is not None
    assert hit.method == "fuzzy"
    assert "substitutes the value of a variable" in BODY[hit.start : hit.end]


def test_unrelated_quote_returns_none():
    assert resolve_quote(BODY, "quantum chromodynamics and gauge symmetry") is None


# -- resolve_span ------------------------------------------------------------


def test_span_covers_from_start_quote_through_end_quote():
    span = resolve_span(
        BODY,
        start_quote="Variable expansion is the process",
        end_quote="inside any command",
    )
    assert isinstance(span, ResolvedSpan)
    excerpt = BODY[span.start : span.end]
    assert excerpt.startswith("Variable expansion is the process")
    assert excerpt.endswith("inside any command.") or excerpt.endswith("inside any command")
    # It should not bleed into the next heading.
    assert "Disambiguating" not in excerpt


def test_span_returns_none_when_end_precedes_start():
    span = resolve_span(
        BODY,
        start_quote="inside any command",
        end_quote="Variable expansion is the process",
    )
    assert span is None


def test_span_returns_none_when_a_boundary_is_unresolvable():
    span = resolve_span(
        BODY,
        start_quote="Variable expansion is the process",
        end_quote="this phrase does not appear anywhere at all",
    )
    assert span is None


def test_span_with_equal_quotes_resolves_to_that_single_quote():
    span = resolve_span(
        BODY,
        start_quote="curly-brace syntax",
        end_quote="curly-brace syntax",
    )
    assert span is not None
    assert BODY[span.start : span.end] == "curly-brace syntax"
