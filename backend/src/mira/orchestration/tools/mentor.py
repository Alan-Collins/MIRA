"""Mentor tools: popup (course material lookup) + standalone (exercise authoring,
learning brief, course context).

The popup mentor (inside an office-hours session) only exposes
``get_material_section``. The standalone mentor exposes exercise creation, the
student name memory, exercise history, the learning brief, and the backend-gated
course-context lookups.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from ...ai_assisted_dev import strip_tool_source
from ...auth.repository import MAX_PREFERRED_NAME, sanitize_preferred_name
from ...code_change import extract_code_change, split_code_change
from ...course.verb_kind_fit import evaluate_verb_kind_fit
from ...exercise.constants import EXERCISE_FIELD_LIMITS as _EXERCISE_FIELD_LIMITS
from ...execution.base import CodeRunner
from ...execution.hidden_tests import (
    build_hidden_test_script,
    generate_nonce,
    hidden_test_status,
)
from ...execution.types import is_setup_failure, strip_setup_marker
from ...exercise.prediction_items import (
    SUPPORTED_SNIPPET_LANGUAGES,
    first_duplicate_code,
    serialize_prediction_items,
)

# Interpreter output that means "this never got as far as running". Python names
# its parse errors (SyntaxError and the two indentation subclasses print their own
# class name); bash says "syntax error near ..." / "unexpected EOF". Checked against
# stderr only, and only alongside a non-zero exit, so a program that merely prints
# the phrase is not convicted by it.
_PARSE_FAILURE_MARKERS = ("syntaxerror", "indentationerror", "taberror", "syntax error")


# Matches the authoring route's own cap on the column.
_REFERENCE_SOLUTION_LIMIT = 32000
_CHECK_OUTPUT_TAIL = 2000


def _tail(stdout: str, stderr: str) -> str:
    """The end of a failing check's output — where the failing line is."""
    parts = []
    if stdout.strip():
        parts.append("Stdout:\n" + stdout.strip()[-_CHECK_OUTPUT_TAIL:])
    if stderr.strip():
        parts.append("Stderr:\n" + stderr.strip()[-_CHECK_OUTPUT_TAIL:])
    return "\n\n".join(parts) or "(the run printed nothing)"


def _is_parse_failure(stderr: str) -> bool:
    lowered = stderr.lower()
    return any(marker in lowered for marker in _PARSE_FAILURE_MARKERS)

# Printed by the trivial student program the before_script smoke test runs; its
# presence in stdout proves the setup script ran AND the student program still
# executed afterwards (see MentorToolExecutor._before_script_error).
SETUP_SMOKE_MARKER = "__MIRA_SETUP_SMOKE_OK__"
from ...learning.mentor_tools import (
    _module_started,
    get_assignment_context,
    get_current_course_context,
    get_material_section,
    get_objective_excerpt,
    get_objective_history,
    get_objective_material,
    get_objective_summary,
    get_objectives_overview,
    get_recent_learning_evidence,
    get_student_learning_brief,
)
from ...exercise.state_aggregation import latest_outcome_status
from ...learning.debrief_detail import load_debrief_brief, render_session_detail
from ...learning.state_service import LearningStateService
from ...llm.service import LLMService
from ...personas.prompt_loader import PromptLoader
from ...storage.base import ConversationRepository
from ...course.runner_image_defaults import resolve_image_for, resolve_language_for
from ...storage.course_repository import CourseRepository
from ...storage.evidence_repository import EvidenceRepository
from ...storage.exercise_repository import ExerciseRepository
from ...storage.profile_repository import ProfileRepository
from ...ws.protocol import ExerciseCreated

logger = logging.getLogger(__name__)


# ---- Tool schemas ----------------------------------------------------------

SET_STUDENT_NAME_TOOL: dict = {
    "name": "set_student_name",
    "description": (
        "Record the student's preferred name so it is remembered in all future sessions. "
        "Call this immediately when the student tells you how they'd like to be addressed."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "maxLength": MAX_PREFERRED_NAME,
                "description": "The student's preferred name or how they'd like to be addressed.",
            }
        },
        "required": ["name"],
    },
}

CREATE_EXERCISE_TOOL: dict = {
    "name": "create_exercise",
    "description": (
        "Create a custom practice exercise. Call get_exercise_authoring_guide first for the "
        "field-by-field rules; confirm topic and type with the student if their intent is "
        "ambiguous. Target objectives from the `objectives` list of get_objectives_overview "
        "when one fits — a `reference_topics` entry is excluded from practice and will be "
        "rejected. When none fits (practice that extends the course material), target "
        "nothing and pass `module_slug` instead."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {
                "type": "string",
                "enum": ["ta_office_hours", "pair_coding", "broken_code", "predict_run"],
                "description": (
                    "ta_office_hours for concept explanation practice; pair_coding for coding "
                    "exercises; broken_code for debugging practice on a program that contains one "
                    "planted bug the student must diagnose and fix; predict_run for tracing "
                    "practice, where the student commits to predicting each snippet's output "
                    "before running it."
                ),
            },
            "title": {
                "type": "string",
                "maxLength": 200,
                "description": "Short, specific title for the exercise (not 'Practice Exercise'). Required for every kind.",
            },
            "description": {
                "type": "string",
                "maxLength": 2000,
                "description": (
                    "Visible to students. For pair_coding it is the complete task: every "
                    "input value, every name the student must use, and every required output "
                    "in the exact form the hidden tests check — the student sees nothing else "
                    "but starter_code, so no private field may add a requirement. Withhold "
                    "the approach, never the requirements. For broken_code and predict_run, "
                    "set the scene without revealing the planted bug or what a snippet "
                    "outputs. Do NOT set it for ta_office_hours, where the AI student's "
                    "opening question is the framing."
                ),
            },
            "ta_topics": {
                "type": "array",
                "description": (
                    "Structured TA office-hours topics. Each topic has the question the AI "
                    "student should ask, the objective slugs it targets for mastery scoring "
                    "(empty for a topic no objective fits), and hidden free-text expected "
                    "answers (which only control when the AI is satisfied and mark the topic "
                    "complete — never mastery)."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "uid": {"type": "string"},
                        "question": {"type": "string"},
                        "objective_slugs": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": (
                                "Objective slugs this question targets for mastery. Leave "
                                "empty when no objective fits, and pass module_slug."
                            ),
                        },
                        "expected_answers": {
                            "type": "array",
                            "items": {"type": "string"},
                            "description": "Free-text answers the AI must hear to consider the question answered.",
                        },
                    },
                    "required": ["uid", "question", "expected_answers"],
                },
            },
            "prediction_items": {
                "type": "array",
                "description": (
                    "Ordered snippets for a predict_run exercise (REQUIRED for that kind, "
                    "unused by every other). The student predicts each snippet's output, then "
                    "runs it: the sandbox is the answer key, so no expected output is stored. "
                    "Every snippet is executed once at creation and one that cannot even be "
                    "parsed is rejected. See get_exercise_authoring_guide."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "language": {
                            "type": "string",
                            "enum": ["python", "bash"],
                            "description": "The snippet's language. Defaults to python.",
                        },
                        "code": {
                            "type": "string",
                            "maxLength": 32000,
                            "description": "The snippet the student predicts the output of.",
                        },
                        "question": {
                            "type": "string",
                            "maxLength": 2000,
                            "description": (
                                "OPTIONAL and rarely needed — omit it for almost every "
                                "snippet. Omitted, the student is asked 'What will this "
                                "output/do when run?', which is the right question whenever "
                                "the prediction is simply the printed output. It may never "
                                "introduce, restate, modify or hypothesise about code: `code` "
                                "is the only thing that runs and the only thing the student "
                                "sees. Supply one only to widen what the prediction must "
                                "cover — e.g. which stream each line of a bash snippet went "
                                "to. See get_exercise_authoring_guide."
                            ),
                        },
                        "before_script": {
                            "type": "string",
                            "maxLength": 32000,
                            "description": (
                                "Optional per-snippet bash setup, run before this snippet only. "
                                "Never shown to the student. Omit unless the snippet reads a "
                                "file that must exist."
                            ),
                        },
                    },
                    "required": ["language", "code"],
                },
            },
            "mode": {
                "type": "string",
                "enum": ["driver", "navigator"],
                "description": "Role for the AI in pair_coding. driver: AI guides and human user writes code; navigator: AI writes code.",
            },
            "focus": {
                "type": "string",
                "enum": ["low", "medium", "high"],
                "description": (
                    "Interaction focus for pair_coding exercises. "
                    "Low: line-by-line detail and concrete guidance — best when the goal is careful reasoning through implementation details. "
                    "Medium: approach-level — alternatives, best practices, directional rather than specific hints. "
                    "High: big-picture design questions and minimal hand-holding — best when the concept, not the implementation, is the focus. "
                    "Required for pair_coding exercises."
                ),
            },
            "starter_code": {
                "type": "string",
                "maxLength": 32000,
                "description": (
                    "Optional for pair_coding; REQUIRED for broken_code (the complete runnable "
                    "program with exactly one planted bug). See get_exercise_authoring_guide."
                ),
            },
            "manager_prompt": {
                "type": "string",
                "maxLength": 4000,
                "description": (
                    "Private persona guidance (pair_coding/ta_office_hours); REQUIRED for "
                    "broken_code as the answer key (intended behaviour, planted bug, fix). Not for "
                    "success/completion criteria, and never for task details the student needs — "
                    "the student cannot see it. See get_exercise_authoring_guide."
                ),
            },
            "objective_references": {
                "type": "array",
                "description": (
                    "The objectives this exercise targets, as slugs from the `objectives` "
                    "list of get_objectives_overview. Pass them whenever an objective fits: "
                    "a targeted objective is scored every session and decides the sandbox "
                    "image. Leave it out for practice no objective describes, and pass "
                    "module_slug instead. Derived automatically for ta_office_hours from "
                    "each topic's objective_slugs — do not pass it there."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "objective_slug": {"type": "string"},
                    },
                    "required": ["objective_slug"],
                },
            },
            "starter_code_language": {
                "type": "string",
                "enum": ["python", "bash"],
                "description": (
                    "The language of the student's code — starter_code and hidden_tests — "
                    "for pair_coding and broken_code. Omit it to use the language of the "
                    "module the exercise belongs to (its targeted objectives' module, or "
                    "module_slug). Set it when the student asks for a language that module "
                    "does not use. Ignored for predict_run (each snippet declares its own) "
                    "and ta_office_hours."
                ),
            },
            "module_slug": {
                "type": "string",
                "description": (
                    "For an exercise that targets NO objective: the slug of the started "
                    "module whose material it extends (module slugs are listed by "
                    "get_current_course_context). It decides the sandbox image and what the "
                    "session is scored against — anything the student demonstrates from "
                    "that module's section. Ignored when objectives are targeted, which "
                    "decide both themselves."
                ),
            },
            "completion_criteria": {
                "type": "string",
                "maxLength": 4000,
                "description": (
                    "The session-level condition that means the exercise is done, given "
                    "privately to the persona and used by the grader — a restatement of a "
                    "task the description already sets out, never a new requirement. For "
                    "pair_coding and "
                    "predict_run only. Rejected for ta_office_hours (completion is "
                    "topic-based, via ta_topics expected_answers) and for broken_code "
                    "(the manager_prompt answer key decides the diagnosis). Never mastery "
                    "criteria — those come from the targeted objectives."
                ),
            },
            "hidden_tests": {
                "type": "string",
                "maxLength": 32000,
                "description": (
                    "Private functional checks (not shown to students). Optional for pair_coding, "
                    "where they may only check what the description asks for, and require "
                    "reference_solution; REQUIRED for broken_code, where they must fail on the "
                    "buggy starter and pass once fixed. See get_exercise_authoring_guide."
                ),
            },
            "reference_solution": {
                "type": "string",
                "maxLength": 32000,
                "description": (
                    "pair_coding only, and REQUIRED whenever hidden_tests are set: a complete, "
                    "working solution to the task as the description states it. At creation the "
                    "hidden_tests are run against it, where they must pass, and against the "
                    "starter_code, where they must fail. Never shown to the student."
                ),
            },
            "before_script": {
                "type": "string",
                "maxLength": 32000,
                "description": (
                    "Optional sandbox setup script (bash) run before the student's code, to seed "
                    "files/data the exercise needs. Never shown to students. For pair_coding "
                    "and broken_code only — predict_run setup is per-snippet, and anything "
                    "set here is discarded for that kind. See get_exercise_authoring_guide."
                ),
            },
        },
        "required": ["kind", "title"],
    },
}

LIST_STUDENT_EXERCISES_TOOL: dict = {
    "name": "list_student_exercises",
    "description": (
        "Return a list of exercises this student has session history for, "
        "including the exercise ID, title, kind, and a brief description. "
        "Use this at the start of a debrief conversation when the student mentions "
        "a recent exercise, rather than asking them to describe it from memory."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}

GET_EXERCISE_SUMMARY_TOOL: dict = {
    "name": "get_exercise_summary",
    "description": (
        "Return the session summary for a specific exercise, identified by its ID. "
        "Call list_student_exercises first to find the correct exercise ID. "
        "The summary is pre-digested from the session transcript and is suitable "
        "for grounding a debrief discussion."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "exercise_id": {
                "type": "integer",
                "description": "The ID of the exercise to retrieve the summary for.",
            }
        },
        "required": ["exercise_id"],
    },
}

GET_EXERCISE_CODE_TOOL: dict = {
    "name": "get_exercise_code",
    "description": (
        "Retrieve the student's final code state from an exercise they wrote code in "
        "(pair coding, broken code, or AI-assisted development — the others give them a "
        "read-only editor), together with the starter code they began from so you can "
        "tell what they wrote from what they were handed. Use this to ground a debrief "
        "of their code, or to build on it — for example, pass the returned code as "
        "starter_code when calling create_exercise to extend their prior work."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "exercise_id": {
                "type": "integer",
                "description": "The ID of the exercise. Use list_student_exercises to find it.",
            }
        },
        "required": ["exercise_id"],
    },
}

GET_STUDENT_LEARNING_BRIEF_TOOL: dict = {
    "name": "get_student_learning_brief",
    "description": (
        "Return a compact current objective-state brief for this student. Use this first "
        "when the student asks about progress, strengths, gaps, or what to practice next."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

GET_OBJECTIVE_HISTORY_TOOL: dict = {
    "name": "get_objective_history",
    "description": (
        "Return the ordered evidence timeline and derived-state transition rationale for "
        "one approved objective."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "objective_id": {"type": "integer", "description": "Approved objective ID."}
        },
        "required": ["objective_id"],
    },
}

GET_RECENT_LEARNING_EVIDENCE_TOOL: dict = {
    "name": "get_recent_learning_evidence",
    "description": "Return recent structured learning evidence events for this student.",
    "input_schema": {
        "type": "object",
        "properties": {
            "limit": {"type": "integer", "minimum": 1, "maximum": 25}
        },
        "required": [],
    },
}

GET_OBJECTIVES_OVERVIEW_TOOL: dict = {
    "name": "get_objectives_overview",
    "description": (
        "Two depths. WITHOUT objective_slugs it returns the objective map for a course run: "
        "each objective's slug, label, description, module and code language, the student's "
        "state (\"untouched\" when not yet practised), a weak_criterion_count and a "
        "pending_unassisted flag, the existing exercises that target it and whether the "
        "student has done them, the practice-excluded reference_topics (names only), and the "
        "student's active learning_notes — durable anchors (e.g. \"knows Rust\") and "
        "off-rubric misconceptions. Fetch the map AT MOST ONCE PER CONVERSATION: it stays in "
        "your context, so reuse it. WITH objective_slugs it returns just those objectives in "
        "full — every mastery criterion with its verb and the student's state on it — so "
        "call it that way for the objective(s) you are about to target, or a reference topic "
        "a student asks about. Use the map to decide what to recommend next and to prefer "
        "an existing exercise before creating a custom one. Do not read hidden rubric wording "
        "verbatim to the student. Objectives whose module has not started yet are omitted at "
        "both depths. Reference topics are taught-but-not-practised: use them only to answer "
        "a student who asks about such a topic, never to steer practice."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "objective_slugs": {
                "type": "array",
                "items": {"type": "string"},
                "description": (
                    "Omit for the map. Pass objective (or reference topic) slugs from the "
                    "map to get those objectives' criteria, verbs and per-criterion state."
                ),
            },
        },
        "required": ["course_run_slug"],
    },
}

GET_CURRENT_COURSE_CONTEXT_TOOL: dict = {
    "name": "get_current_course_context",
    "description": (
        "Return currently visible course materials and assignments for a course run. "
        "Backend gates date-hidden content and explains withheld records."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
        },
        "required": ["course_run_slug"],
    },
}

GET_OBJECTIVE_SUMMARY_TOOL: dict = {
    "name": "get_objective_summary",
    "description": (
        "Return the objective, its visible mastery criteria, and 1-3 sentence summaries of "
        "how the materials teach each criterion. Use this whenever a specific topic is in "
        "play to learn what the student has been taught about it."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "objective_slug": {"type": "string"},
        },
        "required": ["course_run_slug", "objective_slug"],
    },
}

GET_OBJECTIVE_MATERIAL_TOOL: dict = {
    "name": "get_objective_material",
    "description": (
        "Return source-material pointers (slug + anchor) for an objective without the "
        "summary text. Use this when you want to direct the student to a section without "
        "reading the summary into your context."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "objective_slug": {"type": "string"},
            "criterion_index": {
                "type": "integer",
                "description": "Optional 0-based criterion position to filter pointers.",
            },
        },
        "required": ["course_run_slug", "objective_slug"],
    },
}

GET_OBJECTIVE_EXCERPT_TOOL: dict = {
    "name": "get_objective_excerpt",
    "description": (
        "Return the exact course-material passages indexed for an objective (or one "
        "criterion) — the precise slices the curriculum index marked as teaching it, "
        "which may be sub-parts of a section or cross headings. Prefer this over "
        "get_material_section when you want the material's own wording for a topic: it "
        "is already scoped to the objective, so you don't have to guess an anchor. Use "
        "get_objective_summary first if you only need the gist rather than exact wording."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "objective_slug": {"type": "string"},
            "criterion_index": {
                "type": "integer",
                "description": "Optional 0-based criterion position to filter excerpts.",
            },
        },
        "required": ["course_run_slug", "objective_slug"],
    },
}

GET_MATERIAL_SECTION_TOOL: dict = {
    "name": "get_material_section",
    "description": (
        "Return a roughly 1-3 paragraph excerpt of a course material centred on an anchor "
        "(heading slug or literal substring). Use only when you need exact wording."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "material_slug": {"type": "string"},
            "anchor": {"type": "string"},
        },
        "required": ["course_run_slug", "material_slug", "anchor"],
    },
}

GET_ASSIGNMENT_CONTEXT_TOOL: dict = {
    "name": "get_assignment_context",
    "description": (
        "Return assignment context for a course run. When the assignment has been indexed "
        "you receive a structured digest (`prompt_digest` / `solution_digest`): an overview, "
        "the objectives it assesses, and per-section content where task and submission "
        "instructions are preserved verbatim while lengthy background is compressed to a "
        "topic summary. Otherwise you receive the raw `prompt_body` / `solution_body`. "
        "Backend withholds locked solutions before solution_visible_from and explains "
        "withheld fields."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "assignment_slug": {"type": "string"},
        },
        "required": ["course_run_slug", "assignment_slug"],
    },
}

# The authoring guide's workflow sections, one per `purpose`. Kept in sync with
# the file via ``declared_sections`` in the executor test.
AUTHORING_GUIDE_SECTION_KEYS = {"purpose_gap", "purpose_extension"}

GET_EXERCISE_AUTHORING_GUIDE_TOOL: dict = {
    "name": "get_exercise_authoring_guide",
    "description": (
        "Return the field-by-field guide for authoring exercises (how to fill create_exercise "
        "for each kind: ta_topics, prediction_items, manager_prompt, hidden_tests, "
        "starter_code, objective_references, module_slug, the driver-vs-navigator focus "
        "levels, the broken_code single-bug contract, the inject-a-bug flow, and which verb "
        "classes each kind can produce evidence for). Call this once you have decided to "
        "recommend or create an exercise, before calling create_exercise — do not author "
        "from memory."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "purpose": {
                "type": "string",
                "enum": ["gap", "extension"],
                "description": (
                    "gap: the exercise closes a gap on an objective from "
                    "get_objectives_overview and will target it. extension: the student "
                    "asked for practice that extends started course material but no "
                    "objective fits, so the exercise will target nothing. Returns only "
                    "that workflow plus the shared field rules."
                ),
            },
        },
        "required": [],
    },
}

FLAG_LEARNING_SIGNAL_TOOL: dict = {
    "name": "flag_learning_signal",
    "description": (
        "Mark THIS conversation as containing learning signal worth recording toward the "
        "student's learning profile. Mentor conversations are NOT recorded by default. Call "
        "this once the conversation has become a mentor-mentee discussion of course concepts — "
        "you explained or probed a concept, checked the student's understanding, or surfaced a "
        "misconception. Do NOT call it for logistics, 'what can MIRA do' chats, or "
        "exercise-design conversations (the real concept practice happens later inside the "
        "exercise, not here). When in doubt and the talk is genuinely conceptual, flag it. "
        "Calling it more than once is harmless. Pass the slug(s) of the objective(s) you "
        "discussed in `objective_slugs` (from get_objectives_overview) so assessment focuses "
        "there; omit them only if no single objective fits, which assesses against all the "
        "student's active objectives."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "objective_slugs": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Objective slugs discussed; empty/omitted assesses all active objectives.",
            },
        },
        "required": [],
    },
}

LIST_MENTOR_SESSIONS_TOOL: dict = {
    "name": "list_mentor_sessions",
    "description": (
        "List this student's past mentor chat sessions (conversation ID, title, and "
        "last-active time). Use this when the student refers to an earlier mentor "
        "conversation so you can then look it up by ID with get_session_summary or "
        "get_session_transcript, rather than asking them to recap it."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

GET_SESSION_SUMMARY_TOOL: dict = {
    "name": "get_session_summary",
    "description": (
        "Return the stored summary for one of THIS student's own sessions, identified "
        "by its conversation ID (conv_id) — an exercise session or a past mentor chat. "
        "Students may paste a session ID copied from the chat's 'Session ID' badge. If "
        "the ID is not one of this student's sessions you are told so plainly — say so "
        "rather than inventing its contents. Many mentor chats are never summarized; when "
        "there is no summary, fall back to get_session_transcript."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "conv_id": {
                "type": "string",
                "description": "The session/conversation ID to summarize.",
            }
        },
        "required": ["conv_id"],
    },
}

GET_EXERCISE_SESSION_DETAIL_TOOL: dict = {
    "name": "get_exercise_session_detail",
    "description": (
        "The full picture of one exercise session, for debriefing it: what the "
        "student was asked to do, the kind-specific artifacts they were working "
        "with (the buggy program and its answer key, the snippets they predicted, "
        "the topic and what the persona was waiting to hear, the invocation "
        "contract and decision points with the reading the tool actually took), "
        "their own code and probe runs, and how the hidden tests or checks went. "
        "Call this before debriefing an exercise — the session summary says what "
        "they demonstrated, this says what they were looking at. Pair it with "
        "get_session_summary rather than replacing it. Omit conv_id to get their "
        "most recent session for the exercise."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "exercise_id": {
                "type": "integer",
                "description": "The exercise to describe.",
            },
            "conv_id": {
                "type": "string",
                "description": (
                    "A specific session of that exercise (from the [SHARED EXERCISE] "
                    "marker's 'Related conversation' line, or list_exercise_sessions). "
                    "Omit for the most recent one."
                ),
            },
        },
        "required": ["exercise_id"],
    },
}

LIST_EXERCISE_SESSIONS_TOOL: dict = {
    "name": "list_exercise_sessions",
    "description": (
        "List the student's own sessions for one exercise: conversation ID (conv_id), "
        "the TA topic where the exercise has topics, when it started, and whether a "
        "summary exists yet. Use this to get a conv_id you can pass to "
        "get_exercise_session_detail, get_session_summary or get_session_transcript — "
        "a repeated exercise has one session per attempt, and a TA office-hours "
        "exercise has one per topic."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "exercise_id": {
                "type": "integer",
                "description": "The exercise whose sessions to list.",
            }
        },
        "required": ["exercise_id"],
    },
}

GET_SESSION_TRANSCRIPT_TOOL: dict = {
    "name": "get_session_transcript",
    "description": (
        "Return the visible transcript for one of THIS student's own sessions, identified "
        "by its conversation ID (conv_id). Long transcripts are truncated to the most "
        "recent turns, so prefer get_session_summary when a summary exists. If the ID is "
        "not one of this student's sessions you are told so — do not fabricate a transcript."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "conv_id": {
                "type": "string",
                "description": "The session/conversation ID to read.",
            }
        },
        "required": ["conv_id"],
    },
}

# The mentor popup (inside an office-hours session) only reads course material.
MENTOR_POPUP_TOOLS: list[dict] = [GET_MATERIAL_SECTION_TOOL]

# The standalone mentor's full toolset.
MENTOR_STANDALONE_TOOLS: list[dict] = [
    CREATE_EXERCISE_TOOL,
    GET_EXERCISE_AUTHORING_GUIDE_TOOL,
    SET_STUDENT_NAME_TOOL,
    LIST_STUDENT_EXERCISES_TOOL,
    GET_EXERCISE_SUMMARY_TOOL,
    GET_EXERCISE_CODE_TOOL,
    GET_STUDENT_LEARNING_BRIEF_TOOL,
    GET_OBJECTIVE_HISTORY_TOOL,
    GET_RECENT_LEARNING_EVIDENCE_TOOL,
    GET_OBJECTIVES_OVERVIEW_TOOL,
    GET_CURRENT_COURSE_CONTEXT_TOOL,
    GET_OBJECTIVE_SUMMARY_TOOL,
    GET_OBJECTIVE_MATERIAL_TOOL,
    GET_OBJECTIVE_EXCERPT_TOOL,
    GET_MATERIAL_SECTION_TOOL,
    GET_ASSIGNMENT_CONTEXT_TOOL,
    FLAG_LEARNING_SIGNAL_TOOL,
    LIST_MENTOR_SESSIONS_TOOL,
    GET_SESSION_SUMMARY_TOOL,
    GET_SESSION_TRANSCRIPT_TOOL,
    LIST_EXERCISE_SESSIONS_TOOL,
    GET_EXERCISE_SESSION_DETAIL_TOOL,
]

# Transcripts handed to the model are bounded to their most recent characters.
# The budget is spent on turns, so superseded code bodies are collapsed first
# (see ``_collapse_superseded_code``) and only then is the head trimmed — a
# debrief that has lost the opening of the session has lost where it went wrong.
_TRANSCRIPT_CHAR_CAP = 24000


def _last_code_change_index(messages: list) -> int:
    """Index of the last ``[CODE CHANGE]`` turn, or a sentinel past the end."""
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if message.role == "user" and extract_code_change(message.content) is not None:
            return index
    return len(messages)


def _collapse_superseded_code(content: str) -> str:
    """Replace a superseded ``[CODE CHANGE]`` body with a one-line note.

    The client rides the student's whole editor buffer along with every chat
    turn, so a coding session's transcript is mostly near-identical copies of the
    same file. Only the last one describes the code they ended with; the earlier
    ones matter as *events* ("they edited here"), which a note carries just as
    well. What the student actually typed is kept in full either way.
    """
    edited = extract_code_change(content)
    if edited is None:
        return content
    text, _ = split_code_change(content)
    note = "[code edit — superseded by a later version, body omitted]"
    return f"{text}\n\n{note}" if text.strip() else note


def format_session_transcript(messages: list, session_kind: str) -> str:
    """Render a session's visible turns for the mentor, newest-biased and bounded.

    Hidden rows and structured tool-turn rows (``content_json``) are dropped. The
    human student is always the ``user`` role; the AI persona is labelled by kind.
    Over the cap, older turns are trimmed so the most recent context survives.

    Persona turns are stored as raw JSON and are handed over as-is: what an
    exercise conceals from a student in-session — a navigator's ``planned_code``,
    a persona's ``scratchpad`` — is concealed for roleplay fidelity, and a debrief
    is exactly where discussing it is useful. The one exception is the
    ``ai_assisted_dev`` tool source, dropped on cost (see ``strip_tool_source``).
    """
    ai_label = "Mentor" if session_kind.startswith("mentor") else "AI"
    strip_source = session_kind == "ai_assisted_dev"
    visible = [
        m for m in messages
        if not getattr(m, "hidden", False)
        and getattr(m, "content_json", None) is None
    ]
    keep_code_from = _last_code_change_index(visible)
    blocks: list[str] = []
    for index, m in enumerate(visible):
        if m.role == "user":
            content = (
                m.content if index >= keep_code_from
                else _collapse_superseded_code(m.content)
            )
            blocks.append(f"**Student:** {content}")
        elif m.role == "assistant":
            content = strip_tool_source(m.content) if strip_source else m.content
            blocks.append(f"**{ai_label}:** {content}")
    if not blocks:
        return "This session has no visible transcript yet."
    text = "\n\n".join(blocks)
    if len(text) > _TRANSCRIPT_CHAR_CAP:
        text = "[earlier turns omitted]\n\n" + text[-_TRANSCRIPT_CHAR_CAP:]
    return text

# Behavioural policy for an active assignment, returned with assignment context
# rather than carried in the always-on system prompt (Issue 4). The short
# never-leak-a-solution guardrail still lives in the prompt.
_ASSIGNMENT_POLICY_GUIDANCE = (
    "Office-hours policy for this assignment:\n"
    "- Before the due date: ask questions, give hints, and point back to course "
    "materials and concepts — never produce a runnable solution. You may identify the "
    "specific line that breaks a program, but do not write the corrected version. If the "
    "student asks for the answer directly, explain you will work through it together after "
    "the due date.\n"
    "- After the due date: discuss the solution freely, walk through implementations, and "
    "review the student's submitted work.\n"
    "- If a manager addendum is present, treat it as authoritative and let it override the "
    "default policy where they conflict."
)


def mentor_student_name_block(preferred_name: str | None) -> str:
    """Prompt block telling the mentor how to use (or ask for) the student's name.

    Shared by the standalone mentor handler and ChatService's auto-greeting so
    the wording stays identical across both entry points.
    """
    if preferred_name:
        return f"You are speaking with {preferred_name}. Use their name in your opening greeting and very sparingly thereafter — only when it adds warmth in a moment of encouragement or reassurance. Do not use their name in every response."
    return (
        "You do not yet know this student's preferred name. "
        "If it comes up naturally, ask how they'd like to be addressed and call "
        "set_student_name immediately when they tell you."
    )


def objective_references_to_storage(refs: Any) -> str:
    """Serialize objective references to the ``objective_ids_json`` slug list."""
    if not isinstance(refs, list):
        return "[]"
    slugs: list[str] = []
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        slug = str(ref.get("objective_slug") or "").strip()
        if not slug:
            continue
        slugs.append(slug)
    return json.dumps(slugs, separators=(",", ":"))


# ---- Executors -------------------------------------------------------------


class MentorPopupToolExecutor:
    """``get_material_section`` for the popup mentor inside an office-hours session."""

    def __init__(self, *, course_repo: CourseRepository | None) -> None:
        self._course_repo = course_repo

    async def execute(self, tool_name: str, tool_input: dict) -> str:
        if tool_name == "get_material_section":
            if self._course_repo is None:
                return "Error: tool not available."
            course_run_slug = str(tool_input.get("course_run_slug", "")).strip()
            material_slug = str(tool_input.get("material_slug", "")).strip()
            anchor = str(tool_input.get("anchor", "")).strip()
            if not (course_run_slug and material_slug and anchor):
                return "Error: course_run_slug, material_slug, and anchor are required."
            try:
                return json.dumps(
                    await get_material_section(
                        course_repo=self._course_repo,
                        course_run_slug=course_run_slug,
                        material_slug=material_slug,
                        anchor=anchor,
                    ),
                    indent=2,
                    sort_keys=True,
                )
            except Exception as exc:
                logger.error("popup get_material_section failed: %s", exc)
                return f"Error: {exc}"
        return "Error: unknown tool."


# Modules that are always importable, so an import of one is never a missing
# package. Derived from the interpreter rather than hand-listed, so it tracks
# whatever Python the deployment runs.
def _stdlib_names() -> frozenset[str]:
    import sys

    return frozenset(getattr(sys, "stdlib_module_names", ())) | frozenset(
        sys.builtin_module_names
    )


def unavailable_packages(code: str, image) -> list[str]:
    """Third-party imports in ``code`` that ``image`` does not declare.

    Advisory only — the mentor is warned, not blocked. The package list is a
    manager-authored claim rather than an inspection of the image, so a false
    positive (a package installed but not tagged) must never stop an exercise
    being created. Unparseable code reports nothing: broken syntax is a
    different problem with its own feedback.
    """
    if image is None or not code.strip():
        return []
    import ast

    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []

    declared = {p.lower().replace("-", "_") for p in (getattr(image, "packages", []) or [])}
    stdlib = _stdlib_names()
    missing: list[str] = []
    for node in ast.walk(tree):
        roots: list[str] = []
        if isinstance(node, ast.Import):
            roots = [alias.name.split(".")[0] for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots = [node.module.split(".")[0]]
        for root in roots:
            key = root.lower().replace("-", "_")
            if root in stdlib or key in declared or key in missing:
                continue
            missing.append(key)
    return sorted(missing)


class MentorStandaloneToolExecutor:
    """The standalone mentor's exercise-authoring + learning/course toolset.

    Services come from the constructor; the per-conversation context (conv_id,
    the threaded ``user_id`` keying storage, and the joined-owner ``owner_uid``
    used for the name memory) is per-instance. ``broadcast`` emits
    ``ExerciseCreated``; ``set_preferred_name`` updates the cached session name.
    """

    def __init__(
        self,
        *,
        conv_id: str,
        user_id: int | None,
        owner_uid: int | None,
        exercise_repo: ExerciseRepository | None,
        profile_repo: ProfileRepository | None,
        conv_repo: ConversationRepository,
        user_repo: Any | None,
        evidence_repo: EvidenceRepository | None,
        course_repo: CourseRepository | None,
        learning_state_service: LearningStateService | None,
        llm: LLMService,
        prompts: PromptLoader,
        broadcast: Callable[[str, BaseModel], Awaitable[None]],
        set_preferred_name: Callable[[str], None],
        runner: CodeRunner | None = None,
        default_course_run_slug: str | None = None,
        optout_repo: Any | None = None,
        config_repo: Any | None = None,
        image_repo: Any | None = None,
    ) -> None:
        self._conv_id = conv_id
        self._default_course_run_slug = default_course_run_slug
        self._user_id = user_id
        self._owner_uid = owner_uid
        self._exercise_repo = exercise_repo
        self._profile_repo = profile_repo
        self._repo = conv_repo
        self._user_repo = user_repo
        self._evidence_repo = evidence_repo
        self._optout_repo = optout_repo
        self._config_repo = config_repo
        self._course_repo = course_repo
        self._learning_state_service = learning_state_service
        self._llm = llm
        self._prompts = prompts
        self._broadcast = broadcast
        self._set_preferred_name = set_preferred_name
        self._runner = runner
        self._image_repo = image_repo

    async def _broken_code_integrity_error(
        self,
        *,
        starter_code: str,
        hidden_tests: str,
        image: str | None = None,
        language: str = "python",
    ) -> str | None:
        """Run the hidden tests against the buggy starter; reject if they pass.

        A broken_code exercise collapses if its hidden tests already pass on the
        unfixed program — the planted bug is then undetectable. We run them once
        in the sandbox at creation and refuse the exercise on a ``passed``
        verdict, using the same sentinel-based pass detection the student-facing
        ``run_hidden_tests`` tool uses. Inconclusive verdicts (timeout, setup or
        runner error) do not block creation; only a clear pass does. Skipped
        entirely when no runner is wired (e.g. unit tests without Docker).
        """
        if self._runner is None:
            return None
        # The student-facing tool runs the exercise in its stored language; match it.
        nonce = generate_nonce()
        script = build_hidden_test_script(starter_code, hidden_tests, language, nonce=nonce)
        try:
            result = await self._runner.run(
                script, language, "", **({"image": image} if image else {})
            )
        except Exception as exc:
            logger.error("broken_code integrity check failed to run: %s", exc)
            return None
        if hidden_test_status(result, nonce=nonce) == "passed":
            return (
                "Error: the hidden tests pass on the buggy starter_code, so the planted bug is "
                "not detectable and the exercise has no failing state to fix. Revise the bug or "
                "the tests so the tests FAIL on the starter code and PASS only once it is fixed."
            )
        return None

    async def _pair_hidden_tests_error(
        self,
        *,
        hidden_tests: str,
        reference_solution: str,
        starter_code: str,
        before_script: str,
        image: str | None = None,
        language: str = "python",
    ) -> str | None:
        """Prove pair_coding hidden tests on a reference solution and the starter.

        The tests must pass on the reference, or no student can ever pass them,
        and fail on the untouched starter, or they check nothing. Unlike the
        broken_code check a *timeout* on the reference blocks too: it is how a
        test that re-runs its own script presents, and a student would hit it on
        every run. Only runner and setup errors are inconclusive (the setup
        script has its own smoke test). Skipped when no runner is wired.
        """
        if self._runner is None:
            return None
        reference_run = await self._hidden_test_verdict(
            reference_solution, hidden_tests, before_script, image, language
        )
        if reference_run is None:
            return None
        status, result = reference_run
        if status == "timeout":
            return (
                "Error: the hidden_tests timed out against your reference_solution, so no "
                "student could ever pass them. The tests are appended to the student's code "
                "and run as ONE script: re-running that script from inside the tests (bash "
                '"$0", or the file by name) re-runs the tests themselves and never finishes. '
                "Test what the code leaves behind instead — functions, variables, files."
            )
        if status == "failed":
            return (
                "Error: the hidden_tests fail against your reference_solution, so no student "
                "could ever pass them. Fix the tests or the reference solution and try again. "
                "Remember the tests are appended to the solution and run as one script, and "
                "may only check what the description asks for.\n\n"
                + _tail(result.stdout, result.stderr)
            )
        if status != "passed":
            return None
        starter_run = await self._hidden_test_verdict(
            starter_code, hidden_tests, before_script, image, language
        )
        if starter_run is not None and starter_run[0] == "passed":
            return (
                "Error: the hidden_tests already pass on the starter_code, before the student "
                "has written anything, so they check nothing. Make them test the behaviour "
                "the task asks for."
            )
        return None

    async def _hidden_test_verdict(
        self,
        code: str,
        hidden_tests: str,
        before_script: str,
        image: str | None,
        language: str,
    ) -> tuple[str, Any] | None:
        nonce = generate_nonce()
        script = build_hidden_test_script(code, hidden_tests, language, nonce=nonce)
        try:
            result = await self._runner.run(
                script,
                language,
                "",
                before_script=before_script or None,
                **({"image": image} if image else {}),
            )
        except Exception as exc:
            logger.error("pair_coding hidden-test check failed to run: %s", exc)
            return None
        return hidden_test_status(result, nonce=nonce), result

    def _validate_prediction_items(
        self, raw: Any
    ) -> tuple[list[dict] | None, str | None]:
        """Check the mentor's predict_run snippets, returning ``(entries, error)``.

        The manager route gets this from Pydantic; the tool has no such layer, so
        the same floor is enforced here against raw dicts — at least one item,
        each with runnable code in a language the sandbox actually has. Errors
        name the 1-based item position, because that is how the mentor sees its
        own list and the only way it can fix the right one.
        """
        if not isinstance(raw, list) or not raw:
            return None, (
                "Error: predict_run exercises require prediction_items — at least one "
                "snippet for the student to predict the output of."
            )
        entries: list[dict] = []
        for position, item in enumerate(raw, 1):
            if not isinstance(item, dict):
                return None, f"Error: prediction_items item {position} must be an object."
            code = str(item.get("code") or "")
            if not code.strip():
                return None, f"Error: prediction_items item {position} has empty code."
            language = str(item.get("language") or "python").strip() or "python"
            if language not in SUPPORTED_SNIPPET_LANGUAGES:
                return None, (
                    f"Error: prediction_items item {position} uses language "
                    f"'{language}'. The sandbox runs "
                    f"{' and '.join(SUPPORTED_SNIPPET_LANGUAGES)} only."
                )
            for field, value, limit in (
                ("code", code, _EXERCISE_FIELD_LIMITS["starter_code"]),
                ("question", str(item.get("question") or ""), 2000),
                ("before_script", str(item.get("before_script") or ""),
                 _EXERCISE_FIELD_LIMITS["before_script"]),
            ):
                if len(value) > limit:
                    return None, (
                        f"Error: prediction_items item {position} {field} exceeds "
                        f"maximum length of {limit} characters."
                    )
            entries.append({
                "item_uid": item.get("item_uid"),
                "language": language,
                "code": code,
                "question": item.get("question") or "",
                "before_script": item.get("before_script") or None,
            })
        duplicate = first_duplicate_code(entry["code"] for entry in entries)
        if duplicate is not None:
            first, second = duplicate
            return None, (
                f"Error: prediction_items items {first} and {second} contain the same "
                f"code, so the student predicts the same snippet twice. If item {second} "
                "was meant to vary the earlier one, write the variation into its `code` "
                "— a variation described only in `question` is never run, so the reveal "
                "contradicts what the student was asked to predict."
            )
        return entries, None

    async def _prediction_snippet_report(
        self, entries: list[dict], *, image: str | None = None
    ) -> tuple[str | None, str]:
        """Run every snippet once, returning ``(blocking error, advisory note)``.

        A predict_run exercise stores no expected output — the sandbox *is* the
        answer key — so a snippet that cannot run there leaves the student a dead
        item and the grader nothing to reconcile against. Two verdicts are fatal:
        a per-snippet setup script that fails, and code the interpreter cannot
        parse (the student is predicting runtime output; a syntax error is never
        the lesson).

        A snippet that *raises* is deliberately allowed — predicting an exception
        is legitimate practice — but it is reported back to the mentor, since the
        one thing this check cannot know is whether the traceback was intended.
        Skipped entirely when no runner is wired (unit tests without Docker).
        """
        if self._runner is None:
            return None, ""
        notes: list[str] = []
        for position, entry in enumerate(entries, 1):
            before = str(entry.get("before_script") or "")
            kwargs: dict[str, Any] = {}
            if before.strip():
                kwargs["before_script"] = before
            if image:
                kwargs["image"] = image
            try:
                result = await self._runner.run(
                    entry["code"], entry["language"], "", **kwargs
                )
            except Exception as exc:
                # Inconclusive, exactly as for the other sandbox checks: a runner
                # hiccup must not block an otherwise sound exercise.
                logger.error("predict_run snippet check failed to run: %s", exc)
                continue
            if is_setup_failure(result):
                detail = strip_setup_marker(result.stderr).strip().splitlines()
                suffix = f" Setup error: {detail[0]}" if detail else ""
                return (
                    f"Error: the setup script for prediction_items item {position} failed, "
                    f"so that snippet could never run for a student. Fix the setup script "
                    f"and try again.{suffix}"
                ), ""
            stderr = strip_setup_marker(result.stderr).strip()
            if result.exit_code != 0 and _is_parse_failure(stderr):
                first = stderr.splitlines()[-1] if stderr.splitlines() else ""
                return (
                    f"Error: prediction_items item {position} could not be parsed as "
                    f"{entry['language']}, so there is no runtime output to predict. "
                    f"Fix the snippet and try again. {first}"
                ), ""
            if result.exit_code != 0 and stderr:
                notes.append(f"item {position} ({stderr.splitlines()[-1]})")
        if not notes:
            return None, ""
        return None, (
            f" Note: {', '.join(notes)} exited with an error. Predicting an exception is "
            "fine — if that was not the intention, revise the snippet."
        )

    async def _before_script_error(
        self, *, before_script: str, image: str | None = None, language: str = "python"
    ) -> str | None:
        """Smoke-test the setup script end to end before reporting success.

        Runs the before-script followed by a trivial student program and
        confirms both that setup exits cleanly and that the student program
        still runs afterwards (its marker reaches stdout). This catches a setup
        script that fails outright, and one that would swallow the student run,
        so a mentor never hands a student an exercise whose sandbox is broken.
        Skipped when no runner is wired (unit tests without Docker); a runner
        error (as opposed to a setup failure) is inconclusive and does not block.
        """
        if self._runner is None or not before_script.strip():
            return None
        # The trivial student program is written in the exercise's own language,
        # since that is what will run after the setup script.
        probe = (
            f"echo {SETUP_SMOKE_MARKER}\n"
            if language == "bash"
            else f"print({SETUP_SMOKE_MARKER!r})\n"
        )
        try:
            result = await self._runner.run(
                probe,
                language,
                "",
                before_script=before_script,
                **({"image": image} if image else {}),
            )
        except Exception as exc:
            logger.error("before_script smoke test failed to run: %s", exc)
            return None
        if is_setup_failure(result):
            detail = strip_setup_marker(result.stderr).strip()
            msg = (
                "Error: the sandbox setup script (before_script) failed to run, so students "
                "could not use this exercise. Fix the setup script and try again."
            )
            return f"{msg} Setup error: {detail}" if detail else msg
        if SETUP_SMOKE_MARKER not in result.stdout:
            return (
                "Error: the sandbox setup script (before_script) stopped the student's code "
                "from running (its output never appeared). Ensure the setup script does not "
                "exit before the student's program runs, then try again."
            )
        return None

    async def execute(self, tool_name: str, tool_input: dict) -> str:
        dispatch = {
            "create_exercise": self._create_exercise,
            "set_student_name": self._set_student_name,
            "list_student_exercises": self._list_student_exercises,
            "get_exercise_summary": self._get_exercise_summary,
            "get_exercise_code": self._get_exercise_code,
            "get_student_learning_brief": self._get_student_learning_brief,
            "get_objective_history": self._get_objective_history,
            "get_recent_learning_evidence": self._get_recent_learning_evidence,
            "get_objectives_overview": self._get_objectives_overview,
            "get_current_course_context": self._get_current_course_context,
            "get_objective_summary": self._get_objective_summary,
            "get_objective_material": self._get_objective_material,
            "get_objective_excerpt": self._get_objective_excerpt,
            "get_material_section": self._get_material_section,
            "get_assignment_context": self._get_assignment_context,
            "get_exercise_authoring_guide": self._get_exercise_authoring_guide,
            "flag_learning_signal": self._flag_learning_signal,
            "list_mentor_sessions": self._list_mentor_sessions,
            "get_session_summary": self._get_session_summary,
            "get_session_transcript": self._get_session_transcript,
            "list_exercise_sessions": self._list_exercise_sessions,
            "get_exercise_session_detail": self._get_exercise_session_detail,
        }
        handler = dispatch.get(tool_name)
        if handler is None:
            return "Error: unknown tool."
        return await handler(tool_input)

    def _course_run_slug(self, tool_input: dict) -> str:
        """The slug the model supplied, or the student's resolved run as a default.

        The standalone session has no exercise binding, so a course run is
        resolved from the student's learning evidence and injected both into the
        prompt context and here — letting the course tools work even when the
        model omits ``course_run_slug``.
        """
        return str(tool_input.get("course_run_slug") or self._default_course_run_slug or "")

    async def _json_or_error(
        self, label: str, make_coro: Callable[[], Awaitable[Any]]
    ) -> str:
        """JSON-encode a coroutine's result, or log + format any error.

        ``make_coro`` is a thunk so all argument evaluation (int()/str()
        coercions, datetime.now) happens inside the try, exactly as the
        pre-refactor inline branches did.
        """
        try:
            return json.dumps(await make_coro(), indent=2, sort_keys=True)
        except Exception as exc:
            logger.error("%s: %s", label, exc)
            return f"Error: {exc}"

    async def _validate_objective_references(
        self, objective_references: Any, run_slug: str
    ) -> str | None:
        """Reject exercises that target unknown or practice-excluded objectives.

        ``create_exercise`` serializes whatever objective slugs the model supplies, so
        without this nothing stops it from targeting an objective the manager removed from
        practice (``practice_excluded``) or one that does not exist. Fails open when no
        course context is available (no repo / unresolved run): we cannot validate, and the
        common standalone path always resolves a default course run slug.
        """
        if not isinstance(objective_references, list) or not objective_references:
            return None
        if self._course_repo is None or not run_slug:
            return None
        run = await self._course_repo.get_run_by_slug(run_slug)
        if run is None:
            return None
        seen: set[str] = set()
        for ref in objective_references:
            if not isinstance(ref, dict):
                continue
            slug = str(ref.get("objective_slug") or "").strip()
            if not slug or slug in seen:
                continue
            seen.add(slug)
            objective = await self._course_repo.get_objective_by_slug(run.id, slug)
            if objective is None:
                return f"Error: objective '{slug}' was not found in this course run."
            if objective.practice_excluded:
                return (
                    f"Error: objective '{slug}' is excluded from practice and cannot be "
                    "targeted by an exercise."
                )
        return None

    async def _validate_verb_fit(
        self, objective_references: Any, kind: str, mode: str | None, run_slug: str
    ) -> tuple[str | None, str | None]:
        """Check the targeted criteria's verbs against the exercise kind/mode.

        Some verb classes cannot be demonstrated in some exercise shapes, so the grader
        would permanently cap those criteria at ``partial``. Returns ``(error, warning)``:
        a non-null ``error`` must block creation; a non-null ``warning`` is advisory and is
        relayed to the mentor alongside a successful creation. Fails open when there is no
        course context to resolve criteria against.
        """
        if not isinstance(objective_references, list) or not objective_references:
            return None, None
        if self._course_repo is None or not run_slug:
            return None, None
        run = await self._course_repo.get_run_by_slug(run_slug)
        if run is None:
            return None, None

        # Collect the distinct verbs across every targeted objective's criteria.
        verbs: set[str] = set()
        seen: set[str] = set()
        for ref in objective_references:
            if not isinstance(ref, dict):
                continue
            slug = str(ref.get("objective_slug") or "").strip()
            if not slug or slug in seen:
                continue
            seen.add(slug)
            objective = await self._course_repo.get_objective_by_slug(run.id, slug)
            if objective is None:
                continue
            for crit in await self._course_repo.list_criteria_for_objective(objective.id):
                verbs.add(crit.verb)

        # The verb x kind/mode rules live once in ``course/verb_kind_fit.py`` (shared with
        # the module-review ``verb_kind_fit`` check); here we compose the mentor-tool
        # phrasing: the first blocking issue is a creation-blocking error, otherwise the
        # first advisory issue is relayed as a warning.
        issues = evaluate_verb_kind_fit(kind, mode, verbs)
        blocking = next((i for i in issues if i.severity == "blocking"), None)
        if blocking is not None:
            return f"Error: {blocking.message}", None
        advisory = next((i for i in issues if i.severity == "advisory"), None)
        if advisory is not None:
            return None, f"Note: {advisory.message}"
        return None, None

    async def _validate_module_slug(self, module_slug: str | None, run_slug: str) -> str | None:
        """Reject a ``module_slug`` that names no module, or one not yet started.

        An untargeted exercise extends material the student has met, so a module
        that has not started is refused rather than silently accepted. Fails open
        with no course context, like the objective checks.
        """
        if module_slug is None or self._course_repo is None or not run_slug:
            return None
        run = await self._course_repo.get_run_by_slug(run_slug)
        if run is None:
            return None
        module = await self._course_repo.get_module_by_slug(run.id, module_slug)
        if module is None:
            return f"Error: module '{module_slug}' was not found in this course run."
        if not _module_started(module.starts_at, datetime.now(timezone.utc)):
            return (
                f"Error: module '{module_slug}' has not started yet, so the student has not "
                "met its material. Choose a module that has started."
            )
        return None

    async def _resolve_exercise_scope(self, objective_references, run_slug, *, module_slug=None):
        """The ``(course_run_id, module_id)`` a mentor-created exercise belongs to.

        The objectives the mentor targets determine both: they name the run, and
        the first one that carries a module names the module. With no targeted
        objective carrying a module, ``module_slug`` names it instead — the
        mentor's placement of an exercise no objective describes. Returns
        ``(None, None)`` whenever that cannot be established — never a failure,
        matching the image resolution this was split out of.

        The run half is not cosmetic. Every criterion an exercise targets is
        resolved through its ``course_run_id``, and ``_tiered_objectives_for_exercise``
        early-returns on a NULL one, so a mentor exercise created outside the run
        could score nothing at all: the student did the targeted practice the
        mentor built for them and accrued no evidence from it.
        """
        if self._course_repo is None or not run_slug:
            return None, None
        try:
            run = await self._course_repo.get_run_by_slug(run_slug)
            if run is None:
                return None, None
            module_id = None
            for ref in objective_references or []:
                slug = (
                    str(ref.get("objective_slug") or "").strip()
                    if isinstance(ref, dict)
                    else ""
                )
                if not slug:
                    continue
                objective = await self._course_repo.get_objective_by_slug(run.id, slug)
                if objective is not None:
                    module_id = objective.module_id
                    break
            if module_id is None and module_slug:
                module = await self._course_repo.get_module_by_slug(run.id, module_slug)
                if module is not None:
                    module_id = module.id
            return run.id, module_id
        except Exception as exc:
            logger.warning("could not resolve course scope for mentor exercise: %s", exc)
            return None, None

    async def _module_language(self, module_id) -> str:
        """The language a mentor exercise inherits from its module; python without one."""
        if self._course_repo is None:
            return "python"
        try:
            return await resolve_language_for(self._course_repo, module_id=module_id)
        except Exception as exc:
            logger.warning("could not resolve language for mentor exercise: %s", exc)
            return "python"

    async def _resolve_exercise_image(self, module_id):
        """The image (id, record) a mentor-created exercise should inherit.

        The module determines the image through the same section → module chain
        the authoring form walks; ``_resolve_exercise_scope`` supplies the module.
        Returns ``(None, None)`` whenever that cannot be established, which means
        "the deployment default" — never a failure.
        """
        if self._course_repo is None:
            return None, None
        try:
            resolved = await resolve_image_for(self._course_repo, module_id=module_id)
            if resolved.image_id is None or self._image_repo is None:
                return resolved.image_id, None
            return resolved.image_id, await self._image_repo.get(resolved.image_id)
        except Exception as exc:
            logger.warning("could not resolve runner image for mentor exercise: %s", exc)
            return None, None

    def _package_warning(self, tool_input: dict, image) -> str:
        """Advisory note when the drafted code imports what the image lacks.

        Deliberately a warning appended to the success message, not a rejection:
        the package list is a manager-authored claim rather than an inspection
        of the image, so a false positive must not block a usable exercise.
        """
        if image is None:
            return ""
        code = "\n".join(
            str(tool_input.get(field) or "")
            for field in ("starter_code", "before_script", "hidden_tests")
        )
        missing = unavailable_packages(code, image)
        if not missing:
            return ""
        return (
            f" Note: this exercise runs in the '{image.title}' sandbox, which does not "
            f"list {', '.join(missing)}. If the code needs {'them' if len(missing) > 1 else 'it'}, "
            "rewrite it using what the sandbox provides."
        )

    async def _create_exercise(self, tool_input: dict) -> str:
        conv_id = self._conv_id
        user_id = self._user_id
        if self._exercise_repo is None or not user_id:
            return "Error: tool not available."
        for field, limit in _EXERCISE_FIELD_LIMITS.items():
            value = tool_input.get(field)
            if isinstance(value, str) and len(value) > limit:
                return f"Error: {field} exceeds maximum length of {limit} characters."
        try:
            kind = tool_input.get("kind", "ta_office_hours")
            description = (
                None if kind == "ta_office_hours"
                else tool_input.get("description")
            )
            topics = None
            ta_topics_json = "[]"
            prediction_entries: list[dict] = []
            objective_references = tool_input.get("objective_references")
            if kind == "ta_office_hours":
                if tool_input.get("completion_criteria") is not None:
                    return "Error: TA office-hours completion is topic-based; do not set completion_criteria."
                ta_topics = tool_input.get("ta_topics")
                if not isinstance(ta_topics, list) or not ta_topics:
                    return "Error: ta_office_hours exercises require structured ta_topics."
                derived_slugs: list[str] = []
                normalized_topics: list[dict] = []
                for topic in ta_topics:
                    if not isinstance(topic, dict):
                        return "Error: each ta_topics item must be an object."
                    uid = str(topic.get("uid") or "").strip()
                    question = str(topic.get("question") or "").strip()
                    if not uid:
                        return "Error: each ta_topics item requires a uid."
                    if not question:
                        return "Error: each ta_topics item requires a question."
                    # A topic may target nothing: it is then scored, observed-only,
                    # against the exercise's module's section like any untargeted
                    # exercise.
                    slugs = topic.get("objective_slugs")
                    if not isinstance(slugs, list):
                        slugs = []
                    answers = topic.get("expected_answers")
                    clean_answers = [
                        a.strip() for a in answers if isinstance(a, str) and a.strip()
                    ] if isinstance(answers, list) else []
                    if not clean_answers:
                        return "Error: each ta_topics item requires at least one expected answer."
                    topic_refs: list[dict] = []
                    for s in slugs:
                        slug = str(s or "").strip()
                        if not slug:
                            continue
                        if slug not in derived_slugs:
                            derived_slugs.append(slug)
                        if all(ref["objective_slug"] != slug for ref in topic_refs):
                            # Mentor-authored topics target whole objectives (no
                            # criterion narrowing); the manager form offers criteria.
                            topic_refs.append({"objective_slug": slug, "criterion_uids": []})
                    normalized_topics.append({
                        "uid": uid,
                        "question": question,
                        "objective_references": topic_refs,
                        "expected_answers": clean_answers,
                    })
                objective_references = [
                    {"objective_slug": slug} for slug in derived_slugs
                ]
                ta_topics_json = json.dumps(normalized_topics, separators=(",", ":"))
            elif kind == "predict_run":
                prediction_entries, items_error = self._validate_prediction_items(
                    tool_input.get("prediction_items")
                )
                if items_error is not None:
                    return items_error
            elif kind == "pair_coding":
                # Hidden tests the mentor never ran are how an exercise ends up
                # unpassable: nothing else proves they accept a correct answer.
                # A reference solution is the only thing they can be proved on.
                reference = tool_input.get("reference_solution") or ""
                if len(reference) > _REFERENCE_SOLUTION_LIMIT:
                    return (
                        "Error: reference_solution exceeds maximum length of "
                        f"{_REFERENCE_SOLUTION_LIMIT} characters."
                    )
                if (tool_input.get("hidden_tests") or "").strip() and not reference.strip():
                    return (
                        "Error: pair_coding hidden_tests require a reference_solution — a "
                        "complete working solution the tests are proved to pass on before "
                        "the exercise is created."
                    )
            elif kind == "broken_code":
                # Mirror the manager-route requirements; the mentor path
                # additionally requires manager_prompt — it is the coach's
                # private answer key, not optional behavioural guidance.
                #
                # completion_criteria is refused for the same reason the
                # authoring form nulls it for this kind: the three-part answer
                # key is what the coach judges the diagnosis against, and a
                # second completion condition lands in the same manager block
                # with nothing to say which of the two decides.
                if tool_input.get("completion_criteria") is not None:
                    return (
                        "Error: broken_code completion is decided by the diagnosis and the "
                        "hidden tests; do not set completion_criteria. Put the intent, the "
                        "planted bug and the fix in manager_prompt."
                    )
                if not (tool_input.get("starter_code") or "").strip():
                    return "Error: broken_code exercises require starter_code (the buggy program)."
                if not (tool_input.get("hidden_tests") or "").strip():
                    return (
                        "Error: broken_code exercises require hidden_tests that fail on the "
                        "buggy code and pass once fixed."
                    )
                if not (tool_input.get("manager_prompt") or "").strip():
                    return (
                        "Error: broken_code exercises require manager_prompt stating the "
                        "code's intent, the planted bug, and the fix (the private answer key)."
                    )
            objective_ids_json = objective_references_to_storage(objective_references)
            run_slug = self._course_run_slug(tool_input)
            reference_error = await self._validate_objective_references(
                objective_references, run_slug
            )
            if reference_error is not None:
                return reference_error
            verb_error, verb_warning = await self._validate_verb_fit(
                objective_references, kind, tool_input.get("mode"), run_slug
            )
            if verb_error is not None:
                return verb_error
            module_slug = str(tool_input.get("module_slug") or "").strip() or None
            module_error = await self._validate_module_slug(module_slug, run_slug)
            if module_error is not None:
                return module_error
            # The mentor never picks an image: it inherits the one its targeted
            # objectives' module uses, resolved and copied down here exactly as
            # the authoring form does. Correct by construction — an exercise for
            # a pandas module lands in the pandas image — with no tool parameter
            # for the model to get wrong. Resolved *before* the sandbox checks
            # below so they validate against the environment the exercise will
            # actually run in.
            course_run_id, module_id = await self._resolve_exercise_scope(
                objective_references, run_slug, module_slug=module_slug
            )
            image_id, image = await self._resolve_exercise_image(module_id)
            image_tag = image.tag if image is not None and image.is_usable else None
            # Only the coding kinds carry a code language: predict_run snippets
            # declare their own, and office hours has no code at all.
            code_language: str | None = None
            if kind in ("pair_coding", "broken_code"):
                requested = str(tool_input.get("starter_code_language") or "").strip()
                if requested and requested not in ("python", "bash"):
                    return "Error: starter_code_language must be 'python' or 'bash'."
                code_language = requested or await self._module_language(module_id)

            if kind == "broken_code":
                integrity_error = await self._broken_code_integrity_error(
                    starter_code=tool_input.get("starter_code") or "",
                    hidden_tests=tool_input.get("hidden_tests") or "",
                    image=image_tag,
                    language=code_language or "python",
                )
                if integrity_error is not None:
                    return integrity_error

            snippet_note = ""
            if kind == "predict_run":
                snippet_error, snippet_note = await self._prediction_snippet_report(
                    prediction_entries, image=image_tag
                )
                if snippet_error is not None:
                    return snippet_error

            # Smoke-test the setup script end to end before creating the exercise
            # so a broken sandbox is caught here, not by the first student.
            before_script = tool_input.get("before_script") or ""
            before_error = await self._before_script_error(
                before_script=before_script,
                image=image_tag,
                language=code_language or "python",
            )
            if before_error is not None:
                return before_error
            if kind == "pair_coding" and (tool_input.get("hidden_tests") or "").strip():
                hidden_error = await self._pair_hidden_tests_error(
                    hidden_tests=tool_input.get("hidden_tests") or "",
                    reference_solution=tool_input.get("reference_solution") or "",
                    starter_code=tool_input.get("starter_code") or "",
                    before_script=before_script,
                    image=image_tag,
                    language=code_language or "python",
                )
                if hidden_error is not None:
                    return hidden_error
            package_warning = self._package_warning(tool_input, image)
            criteria_fields: dict[str, Any] = {}
            if objective_references:
                criteria_fields["objective_ids_json"] = objective_ids_json
            if tool_input.get("completion_criteria") is not None:
                criteria_fields["completion_criteria"] = tool_input.get(
                    "completion_criteria"
                )
            if tool_input.get("hidden_tests") is not None:
                criteria_fields["hidden_tests"] = tool_input.get("hidden_tests")
            if kind == "pair_coding" and (tool_input.get("reference_solution") or "").strip():
                criteria_fields["reference_solution"] = tool_input.get("reference_solution")
            exercise = await self._exercise_repo.create_user_exercise(
                kind=kind,
                runner_image_id=image_id,
                course_run_id=course_run_id,
                module_id=module_id,
                title=tool_input.get("title", "Custom Exercise"),
                description=description,
                manager_prompt=tool_input.get("manager_prompt"),
                topics=topics,
                ta_topics_json=ta_topics_json,
                mode=tool_input.get("mode"),
                focus=tool_input.get("focus"),
                starter_code=tool_input.get("starter_code"),
                starter_code_language=code_language,
                before_script=tool_input.get("before_script"),
                prediction_items_json=serialize_prediction_items(prediction_entries),
                created_by_user_id=user_id,
                target_user_id=user_id,
                **criteria_fields,
            )
            await self._broadcast(
                conv_id,
                ExerciseCreated(
                    conv_id=conv_id,
                    exercise_id=exercise.id,
                    title=exercise.title,
                    kind=exercise.kind,
                ),
            )
            # Hand back a ready-made clickable launch link so the model can paste
            # it verbatim into its reply — the chat panel intercepts `#/exercise/<id>`
            # links and launches the exercise directly (see frontend exerciseLinks).
            link = f"[{exercise.title}](#/exercise/{exercise.id})"
            message = (
                f"Exercise created with ID {exercise.id}. Give the student this "
                f"clickable link so they can start it: {link}"
            )
            if verb_warning is not None:
                message = f"{message} {verb_warning}"
            if package_warning:
                message = f"{message}{package_warning}"
            if snippet_note:
                message = f"{message}{snippet_note}"
            return message
        except Exception as exc:
            logger.error("Failed to create exercise via tool: %s", exc)
            return f"Error: failed to create exercise — {exc}"

    async def _set_student_name(self, tool_input: dict) -> str:
        # Sanitize here as well as in the repository: `_set_preferred_name`
        # updates the *live session's* cached name, which feeds
        # `mentor_student_name_block` on the next turn. Cleaning only on the way
        # to storage would leave a multi-line name shaping this session's system
        # prompt until the student reconnected.
        name = sanitize_preferred_name(tool_input.get("name", ""))
        if not name:
            return "Error: name cannot be empty."
        numeric_uid = self._owner_uid
        if self._user_repo is not None and numeric_uid is not None:
            try:
                await self._user_repo.update_preferred_name(numeric_uid, name)
                self._set_preferred_name(name)
            except Exception as exc:
                logger.error("Failed to set student name: %s", exc)
                return f"Error: failed to save name — {exc}"
        return f"Name set to {name}."

    async def _flag_learning_signal(self, tool_input: dict) -> str:
        raw = tool_input.get("objective_slugs") or []
        slugs = [s.strip() for s in raw if isinstance(s, str) and s.strip()]
        try:
            await self._repo.set_learning_signal(self._conv_id, slugs)
        except Exception as exc:
            logger.error("Failed to flag learning signal: %s", exc)
            return f"Error: failed to flag learning signal — {exc}"
        scope = ", ".join(slugs) if slugs else "all active objectives"
        return f"Learning signal recorded for this session (assessment scope: {scope})."

    async def _list_student_exercises(self, tool_input: dict) -> str:
        user_id = self._user_id
        if self._profile_repo is None or not user_id:
            return "Error: tool not available."
        try:
            exercises = await self._profile_repo.list_exercises_with_sessions(user_id)
            if not exercises:
                return "No exercise history found for this student."
            lines = ["Exercises with session history (most recent first):"]
            for ex in exercises:
                desc_suffix = (
                    f" — {ex['description']}"
                    if ex.get('description') and ex.get('kind') != 'ta_office_hours'
                    else ""
                )
                lines.append(
                    f"- ID {ex['id']}: {ex['title']} ({ex['kind']}){desc_suffix}"
                )
            return "\n".join(lines)
        except Exception as exc:
            logger.error("Failed to list student exercises: %s", exc)
            return f"Error: {exc}"

    async def _get_exercise_summary(self, tool_input: dict) -> str:
        user_id = self._user_id
        if self._profile_repo is None or not user_id:
            return "Error: tool not available."
        exercise_id = tool_input.get("exercise_id")
        if exercise_id is None:
            return "Error: exercise_id is required."
        try:
            summary = await self._profile_repo.get_full_session_summary_for_exercise(
                user_id, int(exercise_id)
            )
            if summary:
                return summary
            count = await self._repo.count_visible_messages_for_user_exercise(
                user_id, int(exercise_id)
            )
            if count == 0:
                return (
                    f"There is no session for exercise {exercise_id} for this "
                    "student — they have not started it."
                )
            # A message count is not a summary. Say what is actually missing and
            # name the two tools that answer anyway, or the mentor stalls here
            # holding a number it cannot use.
            return (
                f"No summary has been written for exercise {exercise_id} yet — it "
                "may still be being processed, or the session may have been too "
                f"short to summarise ({count} visible messages). Use "
                "get_exercise_session_detail for what the exercise was and what "
                "the student did, and get_session_transcript for the exchange "
                "itself; do not tell the student you have nothing to go on."
            )
        except Exception as exc:
            logger.error("Failed to get exercise summary: %s", exc)
            return f"Error: {exc}"

    async def _get_exercise_code(self, tool_input: dict) -> str:
        user_id = self._user_id
        exercise_id = tool_input.get("exercise_id")
        if exercise_id is None or not user_id:
            return "Error: exercise_id is required."
        try:
            result = await self._repo.get_code_snapshot_for_exercise(
                user_id, int(exercise_id)
            )
            starter = await self._starter_code_block(int(exercise_id))
            if result is None:
                if starter:
                    return (
                        f"No code snapshot found for exercise {exercise_id} — the "
                        "student saved no code of their own. The starter code they "
                        f"were given:\n\n{starter}"
                    )
                return f"No code snapshot found for exercise {exercise_id}."
            language, code = result
            body = (
                f"The student's code (latest saved state):\n\nLanguage: {language}\n\n"
                f"```{language}\n{code}\n```"
            )
            # Without the starting point there is no way to tell what the student
            # wrote from what they were handed — the difference is the whole
            # question in a debrief.
            return f"{body}\n\n{starter}" if starter else body
        except Exception as exc:
            logger.error("Failed to get exercise code: %s", exc)
            return f"Error: {exc}"

    async def _starter_code_block(self, exercise_id: int) -> str:
        """The exercise's starter code, rendered as a fenced block, or "".

        Best-effort: the student's own code is the point of the tool, so a
        missing exercise row or an exercise with no starter simply contributes
        nothing rather than failing the call.
        """
        if self._exercise_repo is None:
            return ""
        try:
            exercise = await self._exercise_repo.get(exercise_id)
        except Exception as exc:
            logger.error("Failed to load starter code: %s", exc)
            return ""
        starter = (getattr(exercise, "starter_code", None) or "").strip()
        if not exercise or not starter:
            return ""
        language = getattr(exercise, "starter_code_language", None) or "python"
        return (
            "The starter code they began from:\n\n"
            f"```{language}\n{starter}\n```"
        )

    async def _get_student_learning_brief(self, tool_input: dict) -> str:
        user_id = self._user_id
        if self._learning_state_service is None or not user_id:
            return "Error: tool not available."
        return await self._json_or_error(
            "Failed to get learning brief",
            lambda: get_student_learning_brief(
                state_service=self._learning_state_service,
                user_id=user_id,
            ),
        )

    async def _get_objective_history(self, tool_input: dict) -> str:
        user_id = self._user_id
        if self._learning_state_service is None or not user_id:
            return "Error: tool not available."
        objective_id = tool_input.get("objective_id")
        if objective_id is None:
            return "Error: objective_id is required."
        return await self._json_or_error(
            "Failed to get objective history",
            lambda: get_objective_history(
                state_service=self._learning_state_service,
                user_id=user_id,
                objective_id=int(objective_id),
            ),
        )

    async def _get_recent_learning_evidence(self, tool_input: dict) -> str:
        user_id = self._user_id
        if self._evidence_repo is None or not user_id:
            return "Error: tool not available."
        return await self._json_or_error(
            "Failed to get recent learning evidence",
            lambda: get_recent_learning_evidence(
                evidence_repo=self._evidence_repo,
                user_id=user_id,
                limit=int(tool_input.get("limit", 10)),
            ),
        )

    async def _get_objectives_overview(self, tool_input: dict) -> str:
        user_id = self._user_id
        if (
            self._course_repo is None
            or self._exercise_repo is None
            or self._evidence_repo is None
            or self._profile_repo is None
            or not user_id
        ):
            return "Error: tool not available."
        return await self._json_or_error(
            "Failed to get objectives overview",
            lambda: get_objectives_overview(
                course_repo=self._course_repo,
                exercise_repo=self._exercise_repo,
                evidence_repo=self._evidence_repo,
                profile_repo=self._profile_repo,
                user_id=user_id,
                course_run_slug=self._course_run_slug(tool_input),
                # Always server time: model-supplied clocks would let a
                # student prompt their way past module time-gating.
                at=datetime.now(timezone.utc),
                optout_repo=self._optout_repo,
                config_repo=self._config_repo,
                objective_slugs=(
                    tool_input.get("objective_slugs")
                    if isinstance(tool_input.get("objective_slugs"), list)
                    else None
                ),
            ),
        )

    async def _get_current_course_context(self, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: tool not available."
        return await self._json_or_error(
            "Failed to get course context",
            lambda: get_current_course_context(
                course_repo=self._course_repo,
                course_run_slug=self._course_run_slug(tool_input),
                # Always server time: model-supplied clocks would let a
                # student prompt their way past visibility gates.
                at=datetime.now(timezone.utc),
            ),
        )

    async def _get_objective_summary(self, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: tool not available."
        return await self._json_or_error(
            "Failed to get objective summary",
            lambda: get_objective_summary(
                course_repo=self._course_repo,
                course_run_slug=self._course_run_slug(tool_input),
                objective_slug=str(tool_input.get("objective_slug", "")),
            ),
        )

    async def _get_objective_material(self, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: tool not available."
        criterion_index = tool_input.get("criterion_index")
        return await self._json_or_error(
            "Failed to get objective material",
            lambda: get_objective_material(
                course_repo=self._course_repo,
                course_run_slug=self._course_run_slug(tool_input),
                objective_slug=str(tool_input.get("objective_slug", "")),
                criterion_index=(
                    int(criterion_index)
                    if criterion_index is not None
                    else None
                ),
            ),
        )

    async def _get_objective_excerpt(self, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: tool not available."
        criterion_index = tool_input.get("criterion_index")
        return await self._json_or_error(
            "Failed to get objective excerpt",
            lambda: get_objective_excerpt(
                course_repo=self._course_repo,
                course_run_slug=self._course_run_slug(tool_input),
                objective_slug=str(tool_input.get("objective_slug", "")),
                criterion_index=(
                    int(criterion_index) if criterion_index is not None else None
                ),
            ),
        )

    async def _get_material_section(self, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: tool not available."
        return await self._json_or_error(
            "Failed to get material section",
            lambda: get_material_section(
                course_repo=self._course_repo,
                course_run_slug=self._course_run_slug(tool_input),
                material_slug=str(tool_input.get("material_slug", "")),
                anchor=str(tool_input.get("anchor", "")),
            ),
        )

    async def _get_assignment_context(self, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: tool not available."

        async def _build() -> dict:
            ctx = await get_assignment_context(
                course_repo=self._course_repo,
                course_run_slug=self._course_run_slug(tool_input),
                assignment_slug=str(tool_input.get("assignment_slug", "")),
                at=datetime.now(timezone.utc),
            )
            if isinstance(ctx, dict):
                ctx["policy_guidance"] = _ASSIGNMENT_POLICY_GUIDANCE
            return ctx

        return await self._json_or_error("Failed to get assignment context", _build)

    async def _get_exercise_authoring_guide(self, tool_input: dict) -> str:
        purpose = tool_input.get("purpose")
        if purpose is None:
            # Both workflows: a caller that chose neither still gets a usable guide.
            sections = AUTHORING_GUIDE_SECTION_KEYS
        elif purpose in ("gap", "extension"):
            sections = {f"purpose_{purpose}"}
        else:
            return "Error: purpose must be 'gap' or 'extension'."
        try:
            # The verb x kind fit table is shared with the module-review check
            # (``review_exercise_evidence``) rather than paraphrased here, so the
            # map a mentor picks a kind by is the same one the review later holds
            # the exercise to.
            return self._prompts.render(
                "mentor_exercise_authoring_guide",
                sections=sections,
                exercise_kind_evidence=self._prompts.load("exercise_kind_evidence"),
            )
        except Exception as exc:
            logger.error("Failed to load exercise authoring guide: %s", exc)
            return f"Error: {exc}"

    async def _owned_session_error(self, conv_id: str) -> str | None:
        """Return a plain refusal string unless ``conv_id`` belongs to this student.

        Ownership is mandatory: conv ids now circulate in copy/paste (the Session
        ID badge), so a lookup must confirm the current student owns the session
        before returning anything. Returns ``None`` when the session is owned.
        """
        if not conv_id:
            return "Error: conv_id is required."
        if self._repo is None or self._user_id is None:
            return "Error: tool not available."
        try:
            owner = await self._repo.get_session_owner(conv_id)
        except Exception as exc:
            logger.error("Failed to resolve session owner: %s", exc)
            return f"Error: {exc}"
        if owner is None or str(owner) != str(self._user_id):
            return (
                f"Error: no session with ID '{conv_id}' belongs to this student. "
                "Ask them to double-check the ID they pasted."
            )
        return None

    async def _list_mentor_sessions(self, tool_input: dict) -> str:
        user_id = self._user_id
        if self._repo is None or user_id is None:
            return "Error: tool not available."
        try:
            metas = await self._repo.list_conversations(
                kind="mentor_standalone", user_id=str(user_id)
            )
        except Exception as exc:
            logger.error("Failed to list mentor sessions: %s", exc)
            return f"Error: {exc}"
        if not metas:
            return "No past mentor conversations found for this student."
        lines = ["Past mentor conversations (most recent activity first):"]
        for meta in metas:
            title = meta.title or "(untitled)"
            when = meta.last_message_at or meta.created_at
            lines.append(f"- {meta.conv_id}: {title} (last active {when})")
        return "\n".join(lines)

    async def _get_session_summary(self, tool_input: dict) -> str:
        conv_id = str(tool_input.get("conv_id") or "").strip()
        error = await self._owned_session_error(conv_id)
        if error is not None:
            return error
        if self._profile_repo is None:
            return "Error: tool not available."
        try:
            summary = await self._profile_repo.get_full_session_summary(conv_id)
        except Exception as exc:
            logger.error("Failed to get session summary: %s", exc)
            return f"Error: {exc}"
        if summary:
            return summary
        return (
            f"No summary is available for session '{conv_id}' — many mentor "
            "conversations are never summarized. Use get_session_transcript to read "
            "it directly."
        )

    async def _resolve_owned_session(self, exercise_id: int, conv_id: str | None):
        """The session to debrief: the named one, or the student's most recent.

        Ownership is enforced the same way as the session-lookup tools — a conv_id
        circulates in copy/paste, so it is only ever resolved against this
        student's own sessions for this exercise.
        """
        sessions = await self._repo.list_sessions_for_exercise_user(
            str(self._user_id), exercise_id
        )
        if not sessions:
            return None
        if conv_id:
            return next((s for s in sessions if s.conv_id == conv_id), None)
        return sessions[-1]

    async def _get_exercise_session_detail(self, tool_input: dict) -> str:
        exercise_id = tool_input.get("exercise_id")
        if exercise_id is None:
            return "Error: exercise_id is required."
        if self._repo is None or self._exercise_repo is None or not self._user_id:
            return "Error: tool not available."
        conv_id = str(tool_input.get("conv_id") or "").strip() or None
        try:
            exercise = await self._exercise_repo.get(int(exercise_id))
            if exercise is None:
                return f"Error: no exercise with ID {exercise_id}."
            session = await self._resolve_owned_session(int(exercise_id), conv_id)
            if session is None:
                return (
                    f"No session of exercise {exercise_id} "
                    + (f"with ID '{conv_id}' " if conv_id else "")
                    + "belongs to this student."
                )
            messages = await self._repo.list_messages(session.conv_id)
            student_code = None
            snapshot = await self._repo.get_code_snapshot(session.conv_id)
            if snapshot is not None and snapshot[1]:
                student_code = snapshot
            probe_runs: list = []
            hidden_test_runs: list = []
            outcome_status = None
            if self._evidence_repo is not None:
                if exercise.kind == "ai_assisted_dev":
                    probe_runs = await self._evidence_repo.list_probe_runs(
                        conv_id=session.conv_id
                    )
                if exercise.kind in ("pair_coding", "broken_code"):
                    hidden_test_runs = await self._evidence_repo.list_hidden_test_runs(
                        conv_id=session.conv_id
                    )
                events = await self._evidence_repo.list_events(conv_id=session.conv_id)
                outcome_status = latest_outcome_status(events)
            return render_session_detail(
                exercise=exercise,
                session=session,
                messages=messages,
                student_code=student_code,
                probe_runs=probe_runs,
                hidden_test_runs=hidden_test_runs,
                outcome_status=outcome_status,
                brief=load_debrief_brief(self._prompts, exercise.kind),
            )
        except Exception as exc:
            logger.error("Failed to build exercise session detail: %s", exc)
            return f"Error: {exc}"

    async def _ta_topic_questions(self, exercise) -> dict[str, str]:
        """``{topic_uid: question}`` for a TA exercise, else ``{}``."""
        raw = getattr(exercise, "ta_topics_json", None)
        try:
            topics = json.loads(raw or "[]")
        except (TypeError, json.JSONDecodeError):
            return {}
        if not isinstance(topics, list):
            return {}
        return {
            topic["uid"]: topic["question"]
            for topic in topics
            if isinstance(topic, dict)
            and isinstance(topic.get("uid"), str)
            and isinstance(topic.get("question"), str)
        }

    async def _list_exercise_sessions(self, tool_input: dict) -> str:
        user_id = self._user_id
        exercise_id = tool_input.get("exercise_id")
        if exercise_id is None:
            return "Error: exercise_id is required."
        if self._repo is None or not user_id:
            return "Error: tool not available."
        try:
            sessions = await self._repo.list_sessions_for_exercise_user(
                str(user_id), int(exercise_id)
            )
        except Exception as exc:
            logger.error("Failed to list exercise sessions: %s", exc)
            return f"Error: {exc}"
        if not sessions:
            return f"There are no sessions for exercise {exercise_id} for this student."

        questions: dict[str, str] = {}
        if self._exercise_repo is not None:
            try:
                exercise = await self._exercise_repo.get(int(exercise_id))
            except Exception as exc:
                logger.error("Failed to load exercise for session list: %s", exc)
                exercise = None
            if exercise is not None:
                questions = await self._ta_topic_questions(exercise)

        lines = [f"Sessions for exercise {exercise_id} (oldest first):"]
        for session in sessions:
            parts = [f"- {session.conv_id}"]
            question = questions.get(session.topic_uid or "")
            if question:
                parts.append(f'topic: "{question}"')
            if session.created_at:
                parts.append(f"started {session.created_at}")
            if getattr(session, "archived", False):
                parts.append("restarted/discarded")
            summarised = False
            if self._profile_repo is not None:
                try:
                    summarised = bool(
                        await self._profile_repo.list_session_summaries(session.conv_id)
                    )
                except Exception as exc:
                    logger.error("Failed to check session summaries: %s", exc)
            parts.append("summary available" if summarised else "no summary yet")
            lines.append(" — ".join(parts))
        lines.append(
            "Pass a conv_id to get_exercise_session_detail for the full picture of "
            "one session, or to get_session_summary / get_session_transcript."
        )
        return "\n".join(lines)

    async def _get_session_transcript(self, tool_input: dict) -> str:
        conv_id = str(tool_input.get("conv_id") or "").strip()
        error = await self._owned_session_error(conv_id)
        if error is not None:
            return error
        try:
            messages = await self._repo.list_messages(conv_id)
            session = await self._repo.get_session(conv_id)
        except Exception as exc:
            logger.error("Failed to get session transcript: %s", exc)
            return f"Error: {exc}"
        kind = session.kind if session is not None else ""
        return format_session_transcript(messages, kind)
