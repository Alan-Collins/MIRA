from __future__ import annotations

import hashlib

import pytest

from mira.course.module_review_fingerprint import compute_fingerprint


def _expected(check_code: str, uids: list[str], salient: str = "") -> str:
    raw = check_code + "\n" + "\n".join(sorted(uids)) + "\n" + salient
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def test_fingerprint_is_24_hex_chars() -> None:
    fp = compute_fingerprint("orphan_criterion", ["criterion_ab12"])
    assert len(fp) == 24
    assert all(c in "0123456789abcdef" for c in fp)


def test_fingerprint_matches_documented_scheme() -> None:
    assert compute_fingerprint(
        "criterion_lint", ["objective_x"], "compound"
    ) == _expected("criterion_lint", ["objective_x"], "compound")


def test_fingerprint_stable_for_same_inputs() -> None:
    a = compute_fingerprint("exercise_evidence", ["exercise_1", "criterion_2"])
    b = compute_fingerprint("exercise_evidence", ["exercise_1", "criterion_2"])
    assert a == b


def test_fingerprint_ignores_uid_order() -> None:
    a = compute_fingerprint("material_support", ["objective_a", "material_b"])
    b = compute_fingerprint("material_support", ["material_b", "objective_a"])
    assert a == b


def test_fingerprint_differs_by_check_code() -> None:
    a = compute_fingerprint("orphan_criterion", ["criterion_1"])
    b = compute_fingerprint("verb_kind_fit", ["criterion_1"])
    assert a != b


def test_fingerprint_differs_by_salient() -> None:
    a = compute_fingerprint("criterion_lint", ["objective_1"], "compound")
    b = compute_fingerprint("criterion_lint", ["objective_1"], "catalog")
    assert a != b


def test_fingerprint_empty_salient_is_default() -> None:
    assert compute_fingerprint("orphan_criterion", ["criterion_1"]) == compute_fingerprint(
        "orphan_criterion", ["criterion_1"], ""
    )


def test_fingerprint_rejects_none_uid_with_clear_error() -> None:
    # A None entity uid (e.g. an exercise with no exercise_uid) must fail loudly
    # here rather than blowing up cryptically inside the sorted/join.
    with pytest.raises(ValueError, match="entity uid"):
        compute_fingerprint("exercise_evidence", [None])  # type: ignore[list-item]
