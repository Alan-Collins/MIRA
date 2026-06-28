"""Resolve LLM-emitted boundary quotes to precise character spans in source text.

The material-indexing pipeline asks the model to emit short verbatim quotes that mark
where an objective's evidence begins and ends in a course material. Models do not
reproduce text byte-for-byte — they collapse whitespace, casefold, swap unicode
punctuation for ASCII, and occasionally drop or transpose a character. Exact
``str.find`` therefore misses a meaningful fraction of real quotes.

This module resolves a quote to its true ``[start, end)`` offsets in the original body
through three escalating strategies:

1. **exact** — the quote appears verbatim.
2. **normalized** — match after NFKC + casefold + whitespace-collapse, mapping the hit
   back to original offsets so the returned span preserves the body's real text.
3. **fuzzy** — a windowed ``difflib`` ratio over word tokens, for quotes with minor
   typos, tolerating a configurable minimum similarity.

``resolve_span`` composes two quote resolutions into one span running from the start of
the start-quote through the end of the end-quote.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher

# Minimum word-level similarity for a fuzzy match to be accepted. Below this the
# quote is treated as unresolvable rather than risk anchoring to the wrong place.
_DEFAULT_MIN_SCORE = 0.78


@dataclass(frozen=True)
class ResolvedSpan:
    """A resolved location in the source body: ``body[start:end]`` is the matched text."""

    start: int
    end: int
    method: str  # "exact" | "normalized" | "fuzzy"
    score: float


@dataclass(frozen=True)
class _NormChar:
    """One normalized character and the original ``[start, end)`` slice it came from."""

    ch: str
    orig_start: int
    orig_end: int


def _normalize_char(ch: str) -> str:
    """NFKC-normalize and casefold a single character to its comparison form."""
    return unicodedata.normalize("NFKC", ch).casefold()


def _normalize_with_map(text: str) -> tuple[str, list[_NormChar]]:
    """Return (normalized string, per-char provenance) for ``text``.

    Whitespace runs collapse to a single space whose provenance spans the whole run, so
    a normalized hit maps back to a span that preserves the body's original whitespace.
    Punctuation/case differences are absorbed by ``_normalize_char``.
    """
    out: list[_NormChar] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i].isspace():
            j = i
            while j < n and text[j].isspace():
                j += 1
            if out and out[-1].ch != " ":
                out.append(_NormChar(" ", i, j))
            i = j
            continue
        nc = _normalize_char(text[i])
        for piece in nc:
            out.append(_NormChar(piece, i, i + 1))
        i += 1
    # Drop a trailing collapsed space so quotes don't anchor onto padding.
    while out and out[-1].ch == " ":
        out.pop()
    norm = "".join(c.ch for c in out)
    return norm, out


def _normalize_query(text: str) -> str:
    """Normalized comparison form of a query quote (no provenance needed)."""
    collapsed = re.sub(r"\s+", " ", text).strip()
    return "".join(_normalize_char(c) for c in collapsed)


def _span_from_norm_range(
    nmap: list[_NormChar], lo: int, hi: int
) -> tuple[int, int]:
    """Original ``[start, end)`` covering normalized chars ``[lo, hi)``."""
    return nmap[lo].orig_start, nmap[hi - 1].orig_end


def _exact(body: str, quote: str) -> ResolvedSpan | None:
    idx = body.find(quote)
    if idx == -1:
        return None
    return ResolvedSpan(idx, idx + len(quote), "exact", 1.0)


def _normalized(
    body: str, quote: str, norm: str, nmap: list[_NormChar]
) -> ResolvedSpan | None:
    nq = _normalize_query(quote)
    if not nq:
        return None
    idx = norm.find(nq)
    if idx == -1:
        return None
    start, end = _span_from_norm_range(nmap, idx, idx + len(nq))
    return ResolvedSpan(start, end, "normalized", 1.0)


def _word_tokens(norm: str, nmap: list[_NormChar]) -> list[tuple[str, int, int]]:
    """Word tokens of the normalized body as (word, orig_start, orig_end)."""
    tokens: list[tuple[str, int, int]] = []
    for match in re.finditer(r"\S+", norm):
        lo, hi = match.start(), match.end()
        start, end = _span_from_norm_range(nmap, lo, hi)
        tokens.append((match.group(0), start, end))
    return tokens


def _fuzzy(
    body: str,
    quote: str,
    norm: str,
    nmap: list[_NormChar],
    min_score: float,
) -> ResolvedSpan | None:
    nq = _normalize_query(quote)
    if not nq:
        return None
    target_words = nq.split()
    tokens = _word_tokens(norm, nmap)
    if not tokens or not target_words:
        return None
    window = len(target_words)
    best: ResolvedSpan | None = None
    best_score = min_score
    # Slide a window the size of the quote (±1 token to absorb a split/merge) across
    # the body and keep the highest-similarity window above threshold.
    for size in {max(1, window - 1), window, window + 1}:
        for start_idx in range(0, max(1, len(tokens) - size + 1)):
            chunk = tokens[start_idx : start_idx + size]
            if not chunk:
                continue
            candidate = " ".join(w for w, _, _ in chunk)
            score = SequenceMatcher(None, candidate, nq).ratio()
            if score > best_score:
                best_score = score
                best = ResolvedSpan(chunk[0][1], chunk[-1][2], "fuzzy", score)
    return best


def resolve_quote(
    body: str, quote: str, *, min_score: float = _DEFAULT_MIN_SCORE
) -> ResolvedSpan | None:
    """Best location of ``quote`` within ``body``, or ``None`` if no confident match.

    Tries exact, then whitespace/case/punctuation-normalized, then a fuzzy word-window
    match gated by ``min_score``.
    """
    quote = (quote or "").strip()
    if not quote or not body:
        return None
    exact = _exact(body, quote)
    if exact is not None:
        return exact
    norm, nmap = _normalize_with_map(body)
    if not norm:
        return None
    normalized = _normalized(body, quote, norm, nmap)
    if normalized is not None:
        return normalized
    return _fuzzy(body, quote, norm, nmap, min_score)


def resolve_span(
    body: str,
    start_quote: str,
    end_quote: str,
    *,
    min_score: float = _DEFAULT_MIN_SCORE,
) -> ResolvedSpan | None:
    """Resolve a span running from ``start_quote`` through the end of ``end_quote``.

    Returns ``None`` if either boundary is unresolvable or if the end resolves before
    the start (a degenerate ordering that would yield an empty or inverted slice).
    """
    start_hit = resolve_quote(body, start_quote, min_score=min_score)
    end_hit = resolve_quote(body, end_quote, min_score=min_score)
    if start_hit is None or end_hit is None:
        return None
    start = start_hit.start
    end = end_hit.end
    if end < start:
        return None
    method = "exact" if start_hit.method == end_hit.method == "exact" else (
        "fuzzy" if "fuzzy" in (start_hit.method, end_hit.method) else "normalized"
    )
    score = min(start_hit.score, end_hit.score)
    return ResolvedSpan(start, end, method, score)
