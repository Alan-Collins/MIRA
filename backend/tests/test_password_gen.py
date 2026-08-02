"""Generated-passphrase helper used by batch account creation and manager resets.

The passphrases are read aloud / pasted into an email and then typed by a
student, so the format is deliberately word-based rather than a random
character soup.
"""

from __future__ import annotations

import re

from mira.auth.password_gen import WORDS, generate_passphrase


def test_generated_passphrase_meets_minimum_length():
    # MIRA's own rule is >= 12 characters; every generated value must clear it
    # without the caller having to check.
    for _ in range(50):
        assert len(generate_passphrase()) >= 12


def test_generated_passphrase_has_expected_shape():
    # four lowercase words joined by hyphens, then a two-digit suffix
    pattern = re.compile(r"^[a-z]+(-[a-z]+){3}-\d{2}$")
    for _ in range(50):
        assert pattern.fullmatch(generate_passphrase())


def test_generated_passphrases_are_distinct():
    # Not a strict guarantee, but 200 collisions-free draws from a wordlist this
    # size would be astronomically unlikely unless the generator is broken.
    values = {generate_passphrase() for _ in range(200)}
    assert len(values) > 190


def test_wordlist_is_large_and_unambiguous():
    assert len(WORDS) >= 200
    assert len(set(WORDS)) == len(WORDS)
    for word in WORDS:
        assert re.fullmatch(r"[a-z]{4,6}", word), word


def test_word_count_is_configurable():
    value = generate_passphrase(words=6)
    assert len(value.split("-")) == 7  # 6 words + digit group
