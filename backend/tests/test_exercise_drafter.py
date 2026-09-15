from __future__ import annotations

import json
from pathlib import Path

import pytest

from mira.exercise.drafter import (
    DRAFT_PROMPT,
    DRAFT_SECTION_KEYS,
    DraftError,
    ExerciseDrafter,
)
from mira.personas.prompt_loader import PromptLoader
from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository


PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def loader() -> PromptLoader:
    return PromptLoader(PROMPTS_DIR)


class FakeLLM:
    def __init__(self, response: str | BaseException) -> None:
        self.response = response
        self.calls: list[dict] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        if isinstance(self.response, BaseException):
            raise self.response
        return self.response


def _ta_response() -> str:
    return json.dumps(
        {
            "title": "Teach tuple immutability",
            "ta_topics": [
                {
                    "question": "Why can't I change a tuple?",
                    "objective_slugs": ["tuple-mutability"],
                    "expected_answers": ["Item assignment raises TypeError."],
                }
            ],
            "manager_prompt": None,
            "completion_criteria": "Student explains immutability clearly.",
        }
    )


def _pair_response() -> str:
    return json.dumps(
        {
            "title": "Build a frequency counter",
            "description": "Count occurrences of each item.",
            "mode": "driver",
            "focus": "medium",
            "starter_code": "def count(items):\n    pass\n",
            "starter_code_language": "python",
            "manager_prompt": "Watch for dict.get misuse.",
            "completion_criteria": "Counts are correct.",
            "hidden_tests": "assert count(['a','a']) == {'a': 2}",
        }
    )


def _broken_response() -> str:
    return json.dumps(
        {
            "title": "Fix the off-by-one",
            "description": "A range sum routine.",
            "starter_code": "def total(n):\n    return sum(range(n))\n",
            "hidden_tests": "assert total(3) == 6",
            "intended_behavior": "Sum 1..n inclusive.",
            "the_bug": "range(n) excludes n.",
            "the_fix": "Use range(n + 1).",
            "completion_criteria": "Tests pass.",
        }
    )


async def _seed_objective(repo: CourseRepository) -> int:
    run = await repo.create_run(
        run_uid="run-cs1", template_id=None, slug="cs1-spring", title="CS1 Spring"
    )
    objective = await repo.create_objective(
        objective_uid="obj-tuple",
        course_run_id=run.id,
        module_id=None,
        slug="tuple-mutability",
        label="Tuple mutability",
        description="Tuples cannot be modified by item assignment.",
    )
    await repo.create_criterion(
        objective.id, position=1, label="Predicts TypeError"
    )
    await repo.create_criterion(
        objective.id, position=2, label="Contrasts with lists"
    )
    return run.id


def test_section_keys_match_declared_sections(loader: PromptLoader) -> None:
    assert DRAFT_SECTION_KEYS == loader.declared_sections(DRAFT_PROMPT)


async def test_draft_ta_office_hours_parses_and_passes_no_cache(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    llm = FakeLLM(_ta_response())
    drafter = ExerciseDrafter(llm=llm, loader=loader, course_repo=course_repo, model="claude-test")

    result = await drafter.draft(
        kind="ta_office_hours",
        course_run_id=run_id,
        objective_slugs=["tuple-mutability"],
        criterion_uids={},
        subject="bioinformatics",
    )

    assert result["title"] == "Teach tuple immutability"
    assert result["ta_topics"][0]["objective_slugs"] == ["tuple-mutability"]
    assert result["ta_topics"][0]["expected_answers"] == ["Item assignment raises TypeError."]
    # Pipeline worker: must not cache, must use the kind's output_config + section.
    assert llm.calls[0]["kwargs"].get("cache", False) is False
    assert llm.calls[0]["kwargs"]["output_config"]["format"]["type"] == "json_schema"
    assert "bioinformatics" in llm.calls[0]["system"]
    assert "Predicts TypeError" in llm.calls[0]["system"]


async def test_untargeted_ta_draft_uses_the_subject_and_targets_nothing(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    llm = FakeLLM(_ta_response())  # claims an objective slug anyway
    drafter = ExerciseDrafter(llm=llm, loader=loader, course_repo=course_repo, model="claude-test")

    result = await drafter.draft(
        kind="ta_office_hours",
        course_run_id=run_id,
        objective_slugs=[],
        subject="why pipes drop stderr",
    )

    system = llm.calls[0]["system"]
    assert "No objectives are given" in system
    assert "why pipes drop stderr" in system
    # The schema must not demand a slug the draft has no business naming...
    topic_schema = llm.calls[0]["kwargs"]["output_config"]["format"]["schema"][
        "properties"
    ]["ta_topics"]["items"]["properties"]["objective_slugs"]
    assert "minItems" not in topic_schema
    # ...and anything the model names anyway is dropped: it was given none.
    assert result["ta_topics"][0]["objective_slugs"] == []
    assert result["completion_criterion_uids"] == []


async def test_targeted_draft_keeps_the_objective_slug_requirement(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    llm = FakeLLM(_ta_response())
    drafter = ExerciseDrafter(llm=llm, loader=loader, course_repo=course_repo, model="claude-test")

    await drafter.draft(
        kind="ta_office_hours", course_run_id=run_id, objective_slugs=["tuple-mutability"],
    )

    topic_schema = llm.calls[0]["kwargs"]["output_config"]["format"]["schema"][
        "properties"
    ]["ta_topics"]["items"]["properties"]["objective_slugs"]
    assert topic_schema["minItems"] == 1
    assert "No objectives are given" not in llm.calls[0]["system"]


async def test_draft_with_neither_objectives_nor_subject_raises(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    drafter = ExerciseDrafter(
        llm=FakeLLM(_ta_response()), loader=loader, course_repo=course_repo, model="claude-test"
    )

    with pytest.raises(DraftError):
        await drafter.draft(kind="pair_coding", course_run_id=run_id, objective_slugs=[])


async def test_draft_pair_coding_parses(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    drafter = ExerciseDrafter(
        llm=FakeLLM(_pair_response()), loader=loader, course_repo=course_repo, model="m"
    )
    result = await drafter.draft(
        kind="pair_coding", course_run_id=run_id, objective_slugs=["tuple-mutability"]
    )
    assert result["mode"] == "driver"
    assert result["focus"] == "medium"
    assert result["starter_code_language"] == "python"


async def test_draft_broken_code_parses_answer_key_parts(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    drafter = ExerciseDrafter(
        llm=FakeLLM(_broken_response()), loader=loader, course_repo=course_repo, model="m"
    )
    result = await drafter.draft(
        kind="broken_code", course_run_id=run_id, objective_slugs=["tuple-mutability"]
    )
    assert result["the_bug"] == "range(n) excludes n."
    assert result["intended_behavior"]
    assert result["the_fix"]
    # No runner wired ⇒ no integrity warning.
    assert "warning" not in result


async def test_criterion_subset_filters_injected_criteria(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    objective = await course_repo.get_objective_by_slug(run_id, "tuple-mutability")
    criteria = await course_repo.list_criteria_for_objective(objective.id)
    only_first = criteria[0].criterion_uid
    llm = FakeLLM(_ta_response())
    drafter = ExerciseDrafter(llm=llm, loader=loader, course_repo=course_repo, model="m")

    await drafter.draft(
        kind="ta_office_hours",
        course_run_id=run_id,
        objective_slugs=["tuple-mutability"],
        criterion_uids={"tuple-mutability": [only_first]},
    )
    system = llm.calls[0]["system"]
    assert "Predicts TypeError" in system
    assert "Contrasts with lists" not in system


async def test_draft_proposes_completion_criterion_uids(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    objective = await course_repo.get_objective_by_slug(run_id, "tuple-mutability")
    crit = (await course_repo.list_criteria_for_objective(objective.id))[0]
    response = json.dumps(
        {
            "title": "Build a frequency counter",
            "description": "Count occurrences.",
            "mode": "driver",
            "focus": "medium",
            "starter_code": "def count(items):\n    pass\n",
            "starter_code_language": "python",
            "manager_prompt": "Watch for dict.get misuse.",
            "completion_criteria": "Student authors the counter.",
            "completion_criterion_uids": [crit.criterion_uid],
            "hidden_tests": None,
        }
    )
    llm = FakeLLM(response)
    drafter = ExerciseDrafter(llm=llm, loader=loader, course_repo=course_repo, model="m")

    result = await drafter.draft(
        kind="pair_coding", course_run_id=run_id, objective_slugs=["tuple-mutability"]
    )

    assert result["completion_criterion_uids"] == [crit.criterion_uid]
    # The criterion_uid is fed to the drafter so it can reference it.
    assert crit.criterion_uid in llm.calls[0]["system"]


async def test_unknown_objective_raises(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    drafter = ExerciseDrafter(
        llm=FakeLLM(_ta_response()), loader=loader, course_repo=course_repo, model="m"
    )
    with pytest.raises(DraftError):
        await drafter.draft(
            kind="ta_office_hours", course_run_id=run_id, objective_slugs=["nope"]
        )


async def test_invalid_llm_output_raises_draft_error(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    drafter = ExerciseDrafter(
        llm=FakeLLM("not json"), loader=loader, course_repo=course_repo, model="m"
    )
    with pytest.raises(DraftError):
        await drafter.draft(
            kind="ta_office_hours", course_run_id=run_id, objective_slugs=["tuple-mutability"]
        )


async def test_draft_from_context_works_without_course_repo(loader: PromptLoader) -> None:
    """The manual-script entry point drafts from hand-built objectives, no DB."""
    drafter = ExerciseDrafter(llm=FakeLLM(_pair_response()), loader=loader, model="m")
    result = await drafter.draft_from_context(
        kind="pair_coding",
        objectives=[
            {
                "slug": "x",
                "label": "X",
                "description": "d",
                "criteria": [{"label": "c1"}],
            }
        ],
        subject=None,
    )
    assert result["title"] == "Build a frequency counter"


class _PassRunner:
    async def run(self, script, language, args="", **kwargs):
        import re

        from mira.execution.types import RunResult

        # The script prints the success sentinel; echo it so hidden_test_status
        # reports "passed" — i.e. the (drafted) tests pass on the buggy starter.
        m = re.search(r"__MIRA_HIDDEN_OK_\w+", script)
        sentinel = m.group(0) if m else ""
        return RunResult(stdout=f"{sentinel}\n", stderr="", exit_code=0)


async def test_broken_code_integrity_warning_when_tests_pass_on_buggy_code(
    course_repo: CourseRepository, loader: PromptLoader
) -> None:
    run_id = await _seed_objective(course_repo)
    drafter = ExerciseDrafter(
        llm=FakeLLM(_broken_response()),
        loader=loader,
        course_repo=course_repo,
        model="m",
        runner=_PassRunner(),
    )
    result = await drafter.draft(
        kind="broken_code", course_run_id=run_id, objective_slugs=["tuple-mutability"]
    )
    assert "warning" in result
