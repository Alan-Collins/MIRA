"""Shared system-prompt helper tests (prompt_context)."""

from __future__ import annotations

from mira.execution.sandbox_listing import SandboxFile
from mira.orchestration.prompt_context import hidden_tests_block, sandbox_files_block
from mira.storage.exercise_sandbox_repository import SandboxListing
from mira.storage.exercise_repository import Exercise


def _exercise(hidden_tests: str | None) -> Exercise:
    return Exercise(
        id=1,
        kind="pair_coding",
        title="T",
        description="d",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        hidden_tests=hidden_tests,
    )


def test_hidden_tests_block_empty_for_none_exercise():
    assert hidden_tests_block(None) == ""


def test_hidden_tests_block_empty_when_no_hidden_tests():
    assert hidden_tests_block(_exercise(None)) == ""
    assert hidden_tests_block(_exercise("")) == ""
    assert hidden_tests_block(_exercise("   ")) == ""


def test_hidden_tests_block_wraps_source_in_delimiter():
    src = "assert add(1, 2) == 3, 'addition is wrong'"
    block = hidden_tests_block(_exercise(src))
    assert "<hidden_tests>" in block
    assert "</hidden_tests>" in block
    assert src in block


# ---- sandbox_files_block --------------------------------------------------


def _files(*entries) -> list[SandboxFile]:
    return list(entries)


def test_sandbox_files_block_empty_without_a_listing():
    assert sandbox_files_block(None) == ""


def test_sandbox_files_block_empty_when_the_listing_is_unknown():
    """An unresolved listing must not become a claim that the directory is empty."""
    listing = SandboxListing(exercise_id=1, files=[], status="unknown")
    assert sandbox_files_block(listing) == ""


def test_sandbox_files_block_empty_when_the_directory_is_empty():
    listing = SandboxListing(exercise_id=1, files=[], status="ok")
    assert sandbox_files_block(listing) == ""


def test_sandbox_files_block_lists_names_and_sizes():
    listing = SandboxListing(
        exercise_id=1,
        files=_files(
            SandboxFile(name="orders.csv", size_bytes=2048),
            SandboxFile(name="logs", size_bytes=0, is_dir=True),
        ),
        status="ok",
    )
    block = sandbox_files_block(listing)
    assert "<sandbox_files>" in block and "</sandbox_files>" in block
    assert "orders.csv" in block
    assert "2.0 KB" in block
    assert "logs/" in block


def test_sandbox_files_block_includes_authored_notes():
    listing = SandboxListing(
        exercise_id=1,
        files=_files(SandboxFile(name="orders.csv", size_bytes=10)),
        notes={"orders.csv": "One row per order"},
        status="ok",
    )
    assert "One row per order" in sandbox_files_block(listing)


def test_sandbox_files_block_says_the_student_can_see_the_list():
    """The persona must not treat the listing as private, or it will talk around it."""
    listing = SandboxListing(
        exercise_id=1,
        files=_files(SandboxFile(name="orders.csv", size_bytes=10)),
        status="ok",
    )
    block = sandbox_files_block(listing)
    assert "student" in block.lower()
