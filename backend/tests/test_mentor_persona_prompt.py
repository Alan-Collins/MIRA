"""Tests for mentor and mentor_standalone persona prompt content."""

from __future__ import annotations

from pathlib import Path

from mira.personas.prompt_loader import PromptLoader

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

# A trivial substitution context covering all placeholders in both templates.
_PERSONALITY = "Be patient and clear."
_NAME_BLOCK = "You are speaking with Jordan."
_LEARNING_PROFILE = "<student_profile>\nempty\n</student_profile>"
_STUDENT_TRANSCRIPT = "Student: I am confused."
_EXERCISE_CONTEXT = "<exercise_context/>"
_CURRENT_CODE = "<current_code/>"


_SANDBOX_ENV = "Sandbox: Python 3.12 with pandas."


def _loader() -> PromptLoader:
    return PromptLoader(PROMPTS_DIR)


def _render_standalone() -> str:
    return _loader().render(
        "mentor_standalone_persona",
        personality_description=_PERSONALITY,
        student_name_block=_NAME_BLOCK,
        learning_profile=_LEARNING_PROFILE,
        sandbox_env_block=_SANDBOX_ENV,
        assignment_catalogue="<assignment_catalogue>\n</assignment_catalogue>",
    )


def _render_mentor() -> str:
    return _loader().render(
        "mentor_persona",
        student_transcript=_STUDENT_TRANSCRIPT,
        exercise_context=_EXERCISE_CONTEXT,
        current_code=_CURRENT_CODE,
    )


def test_mentor_standalone_persona_describes_tool_chain() -> None:
    rendered = _render_standalone()
    assert "get_objective_summary" in rendered
    assert "get_objective_material" in rendered
    assert "get_material_section" in rendered
    assert "get_current_course_context" in rendered


def test_mentor_standalone_persona_prefers_own_knowledge() -> None:
    rendered = _render_standalone()
    assert "your own knowledge" in rendered
    assert "course-specificity is load-bearing" in rendered


def test_mentor_standalone_persona_includes_mastery_criteria_guidance() -> None:
    """The rule is about framing, not disclosure.

    It used to say "Never quote them verbatim", which every model satisfied by
    paraphrasing the criteria and then enumerating them anyway. Criteria are not
    confidential — the student reads them in My Skills — so the prompt now
    forbids the list, and forbids attaching one to a recommended exercise.
    """
    rendered = _render_standalone()
    assert "not secret" in rendered
    assert "criteria list with the numbering taken off" in rendered
    assert "Never attach a criteria list to an exercise" in rendered


def test_mentor_standalone_persona_handles_reference_topics() -> None:
    """Declining a reference topic must come with a redirect, and it must be here.

    This guidance lived only in the authoring guide, which is fetched on demand
    once the mentor has decided to author — so a mentor correctly declining to
    author never read it.
    """
    rendered = _render_standalone()
    assert "reference_topics" in rendered
    assert "practise it here" in rendered or "does not\npractise it here" in rendered


def test_mentor_standalone_persona_includes_repeat_fetches_guidance() -> None:
    rendered = _render_standalone()
    assert "Do not refetch" in rendered


def test_mentor_standalone_persona_describes_broken_code_kind() -> None:
    # The prompt keeps a short summary of the kind; the detailed single-bug
    # authoring contract moved to the on-demand authoring guide (Issue 4).
    rendered = _render_standalone()
    assert "broken_code" in rendered
    guide = next(PROMPTS_DIR.glob("**/mentor_exercise_authoring_guide.md")).read_text(encoding="utf-8")
    assert "exactly one" in guide
    assert "answer key" in guide
    assert "diagnosis" in guide


def test_mentor_standalone_persona_describes_inject_a_bug_variant() -> None:
    # Summary mentions the inject-a-bug variant; the step-by-step flow is in the guide.
    rendered = _render_standalone()
    assert "inject" in rendered.lower()
    guide = next(PROMPTS_DIR.glob("**/mentor_exercise_authoring_guide.md")).read_text(encoding="utf-8")
    assert "get_exercise_code" in guide
    assert "inject" in guide.lower()


def test_mentor_standalone_persona_drops_exercise_library() -> None:
    # The "Exercise Library" page never existed (UAT note 15); the prompt must
    # not send students there.
    rendered = _render_standalone().lower()
    assert "exercise library" not in rendered


def test_mentor_standalone_persona_links_newly_created_exercises() -> None:
    rendered = _render_standalone()
    # Guides the model to paste the ready-made launch link for a new exercise
    # and to name existing ones instead of citing IDs.
    assert "#/exercise/" in rendered
    assert "by its" in rendered and "name" in rendered.lower()


def test_authoring_guide_drops_exercise_library_and_links() -> None:
    guide = next(
        PROMPTS_DIR.glob("**/mentor_exercise_authoring_guide.md")
    ).read_text(encoding="utf-8")
    assert "Exercise Library" not in guide
    assert "#/exercise/" in guide


def test_mentor_standalone_persona_describes_session_lookup() -> None:
    rendered = _render_standalone()
    assert "list_mentor_sessions" in rendered
    assert "get_session_summary" in rendered
    assert "get_session_transcript" in rendered
    assert "Session ID" in rendered


def test_mentor_persona_describes_tool_chain() -> None:
    rendered = _render_mentor()
    assert "get_material_section" in rendered


def test_mentor_persona_includes_mastery_criteria_guidance() -> None:
    rendered = _render_mentor()
    assert "Never quote them verbatim" in rendered


def test_mentor_persona_includes_scoped_help_policy() -> None:
    rendered = _render_mentor()
    assert "Socratic only" in rendered
    assert "Adjacent / prerequisite" in rendered


def test_mentor_persona_no_longer_uses_confused_ta_framing() -> None:
    rendered = _render_mentor()
    assert "confused TA" not in rendered
    assert "having trouble answering" not in rendered


def test_mentor_standalone_persona_routes_practice_requests_to_a_workflow() -> None:
    """A request no objective fits is a reason to build an extension, not to refuse."""
    rendered = _render_standalone()
    assert '`purpose: "gap"`' in rendered
    assert '`purpose: "extension"`' in rendered
    assert "no objective fits" in rendered
