"""One chat turn: history → LLM → persist → code run → emit."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import logging
import re
from typing import TYPE_CHECKING, Any, Literal
from uuid import uuid4

if TYPE_CHECKING:
    from ..manager.analytics_service import ManagerAnalyticsService
    from ..summarization.summarizer import Summarizer

from pydantic import BaseModel

from ..execution.base import CodeRunner
from ..tasks import spawn
from ..course.active_assignment_policies import render_active_assignment_block
from ..course.objective_extraction_service import (
    ObjectiveExtractionAlreadyRunning,
    ObjectiveExtractionService,
)
from ..execution.hidden_tests import (
    HiddenTestExecutor,
    HiddenTestRequest,
    format_hidden_test_result,
)
from ..exercise.service import screen_exercise_content
from ..llm.anthropic_client import AnthropicClient
from ..learning.mentor_tools import (
    get_assignment_context,
    get_current_course_context,
    get_material_section,
    get_objective_history,
    get_objective_material,
    get_objective_summary,
    get_recent_learning_evidence,
    get_student_learning_brief,
    truncate_summary_body,
)
from ..learning.state_service import LearningStateService
from ..personas.pair_coder import RESPONSE_OUTPUT_CONFIG as PAIR_OUTPUT_CONFIG
from ..personas.pair_coder import build_pair_coder_persona
from ..personas.prompt_loader import PromptLoader
from ..personas.registry import PersonaRegistry, kind_for_conv_id
from ..personas.student import RESPONSE_OUTPUT_CONFIG as STUDENT_OUTPUT_CONFIG
from ..personas.student import format_topics
from ..storage.base import ConversationRepository, Message
from ..storage.config_repository import ConfigRepository
from ..storage.course_repository import CourseRepository
from ..storage.exercise_repository import Exercise, ExerciseRepository
from ..storage.evidence_repository import EvidenceRepository
from ..storage.profile_repository import ProfileRepository
from ..storage.user_exercise_state_repository import UserExerciseStateRepository
from ..ws.connection_manager import ConnectionManager
from ..llm.anthropic_client import DailyCapExceededError, MaxTokensExceededError
from ..llm.json_stream import ResponseMessageExtractor
from ..ws.protocol import (
    ChatChunk,
    ChatDone,
    CodeClear,
    CodeSnapshot,
    CodeUpdate,
    DiffUpdate,
    ExerciseCreated,
    HistoryMessage,
    HistorySnapshot,
    RateLimitedMessage,
    ServerChatMessage,
    SystemMessage,
    TerminalClear,
    TerminalLine,
    TerminalOutput,
)

_DRIVER_CODE_RE = re.compile(r'```(\w+)\n(.*?)```', re.DOTALL)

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
                "description": "The student's preferred name or how they'd like to be addressed.",
            }
        },
        "required": ["name"],
    },
}

CREATE_EXERCISE_TOOL: dict = {
    "name": "create_exercise",
    "description": (
        "Create a custom practice exercise tailored to this student's learning needs. "
        "Use this when the student asks for a practice exercise, or when you identify a "
        "clear gap that would benefit from hands-on practice. "
        "Confirm the topic and type with the student before calling this tool if their "
        "intent is ambiguous."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {
                "type": "string",
                "enum": ["ta_office_hours", "pair_coding"],
                "description": "ta_office_hours for concept explanation practice; pair_coding for coding exercises.",
            },
            "title": {
                "type": "string",
                "maxLength": 200,
                "description": "Short descriptive title for the exercise. Required for pair_coding and ta_office_hours exercises.",
            },
            "description": {
                "type": "string",
                "maxLength": 2000,
                "description": "Short summary visible to students. Only include for pair_coding exercises — do not set for ta_office_hours.",
            },
            "ta_topics": {
                "type": "array",
                "description": (
                    "Structured TA office-hours topics. Each topic has the question the AI "
                    "student should ask and hidden expected-answer components linked to "
                    "objective slugs."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "uid": {"type": "string"},
                        "question": {"type": "string"},
                        "expected_components": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "objective_slug": {"type": "string"},
                                    "component": {"type": "string"},
                                },
                                "required": ["objective_slug", "component"],
                            },
                        },
                    },
                    "required": ["uid", "question", "expected_components"],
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
                    "High: big-picture design questions and minimal hand-holding — best when the concept, not the implementation, is the focus. "
                    "Required for pair_coding exercises."
                ),
            },
            "starter_code": {
                "type": "string",
                "maxLength": 32000,
                "description": "Optional starter code for pair_coding exercises. Only include starter code if necessary for exercise completion or if valuable for teaching purposes. Optional for pair_coding exercises.",
            },
            "manager_prompt": {
                "type": "string",
                "maxLength": 4000,
                "description": (
                    "Provide additional guidance for the persona that may be specific to the "
                    "exercise you are designing. Do not put success or completion criteria here; "
                    "use the explicit criteria fields instead."
                ),
            },
            "objective_references": {
                "type": "array",
                "description": (
                    "Approved objective slugs this exercise targets, with objective-specific "
                    "success criteria. Use stable objective slugs when known."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "objective_slug": {"type": "string"},
                        "success_criteria": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": ["objective_slug", "success_criteria"],
                },
            },
            "completion_criteria": {
                "type": "string",
                "maxLength": 4000,
                "description": (
                    "Explicit criteria for pair_coding completion. For ta_office_hours, use ta_topics expected_components."
                ),
            },
            "hidden_tests": {
                "type": "string",
                "maxLength": 32000,
                "description": (
                    "Optional private functional checks for pair_coding exercises. These are stored "
                    "separately from starter_code and are not shown to students. The hidden tests "
                    "are concatenated with the student's current code into a single script and run "
                    "in the language given by starter_code_language."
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
        "Retrieve the student's final code state from a pair coding exercise. "
        "Use this when you want to build on code the student wrote previously — "
        "for example, pass the returned code as starter_code when calling create_exercise "
        "to create a follow-up exercise that extends their prior work."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "exercise_id": {
                "type": "integer",
                "description": "The ID of the pair coding exercise. Use list_student_exercises to find it.",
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
        "Return assignment context for a course run. Backend withholds locked solutions "
        "before solution_visible_from and explains withheld fields."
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

RUN_HIDDEN_TESTS_TOOL: dict = {
    "name": "run_hidden_tests",
    "description": (
        "Privately run the exercise's hidden functional tests against the current code snapshot. "
        "Use this only when you need a private correctness signal to guide the student. "
        "Do not quote hidden test code or raw hidden output to the student; use the result to "
        "decide what hint, debugging question, or encouragement to give next."
    ),
    "input_schema": {
        "type": "object",
        "properties": {},
        "required": [],
    },
}

GET_COHORT_OVERVIEW_TOOL: dict = {
    "name": "get_cohort_overview",
    "description": (
        "Return a read-only overview of cohort-wide manager analytics, including totals, "
        "common difficulty topics, repeated mentor usage, abandonment patterns, and "
        "persistent confusion signals."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

LOOKUP_STUDENT_TOOL: dict = {
    "name": "lookup_student",
    "description": (
        "Find students by user ID, username, or preferred name. Use this before student-specific "
        "tools when the manager asks about a student imprecisely."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Partial or exact user ID, username, or preferred name.",
            }
        },
        "required": ["query"],
    },
}

GET_STUDENT_OVERVIEW_TOOL: dict = {
    "name": "get_student_overview",
    "description": (
        "Return a read-only analytics overview for one student, including exercises, repeated "
        "mentor usage, topic patterns, and evidence links."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "user_id": {"type": "string", "description": "The student's numeric user ID."}
        },
        "required": ["user_id"],
    },
}

GET_EXERCISE_OVERVIEW_TOOL: dict = {
    "name": "get_exercise_overview",
    "description": (
        "Return a read-only overview for one exercise, including outcomes, missed topics, and "
        "student evidence links."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "exercise_id": {"type": "integer", "description": "The exercise ID."}
        },
        "required": ["exercise_id"],
    },
}

GET_FLAGGED_CONCERNS_TOOL: dict = {
    "name": "get_flagged_concerns",
    "description": (
        "Return read-only concern flags with evidence excerpts and transcript links. Use only "
        "for evidence-backed concern review."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "status": {
                "type": "string",
                "enum": ["active", "reduced", "all"],
                "description": "Concern status to return. Defaults to active.",
            }
        },
        "required": [],
    },
}

SEARCH_STUDENTS_TOOL: dict = {
    "name": "search_students",
    "description": (
        "Find students by username/preferred name or by analytics filters such as topic, "
        "concern status, topic state, or trend."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Partial username or preferred name."},
            "topic": {"type": "string", "description": "Topic to filter by."},
            "topic_state": {
                "type": "string",
                "enum": ["struggling", "partial", "mastered", "insufficient_evidence"],
            },
            "trend": {
                "type": "string",
                "enum": ["improving", "stable", "worsening", "insufficient_evidence"],
            },
            "concern_status": {"type": "string", "enum": ["active", "reduced", "all"]},
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
        },
        "required": [],
    },
}

GET_TOPIC_OVERVIEW_TOOL: dict = {
    "name": "get_topic_overview",
    "description": (
        "Return cohort analytics for one topic, including affected students, improvement, "
        "mastery, and evidence links."
    ),
    "input_schema": {
        "type": "object",
        "properties": {"topic": {"type": "string", "description": "Topic to inspect."}},
        "required": ["topic"],
    },
}

GET_EXERCISE_EFFECTIVENESS_TOOL: dict = {
    "name": "get_exercise_effectiveness",
    "description": (
        "Return exercise effectiveness rankings based on outcomes and topic improvement signals."
    ),
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

GET_CONVERSATION_EVIDENCE_TOOL: dict = {
    "name": "get_conversation_evidence",
    "description": (
        "Return transcript and session-summary evidence links for one conversation."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "conv_id": {"type": "string", "description": "The conversation ID to inspect."}
        },
        "required": ["conv_id"],
    },
}

LIST_COURSE_RUNS_TOOL: dict = {
    "name": "list_course_runs",
    "description": "Return manager course runs available for collaborative course authoring.",
    "input_schema": {"type": "object", "properties": {}, "required": []},
}

GET_COURSE_RUN_TOOL: dict = {
    "name": "get_course_run",
    "description": "Return one course run with modules, materials, objectives, and objective candidates.",
    "input_schema": {
        "type": "object",
        "properties": {"course_run_slug": {"type": "string"}},
        "required": ["course_run_slug"],
    },
}

CREATE_COURSE_MODULE_DRAFT_TOOL: dict = {
    "name": "create_course_module_draft",
    "description": "Create a draft module shell in a course run for manager review.",
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "slug": {"type": "string"},
            "title": {"type": "string"},
            "position": {"type": "integer"},
        },
        "required": ["course_run_slug", "slug", "title"],
    },
}

DRAFT_COURSE_MATERIAL_TOOL: dict = {
    "name": "draft_course_material",
    "description": "Create draft course material from manager-provided text. The material is saved with status=draft.",
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "module_id": {"type": "integer"},
            "slug": {"type": "string"},
            "title": {"type": "string"},
            "content_type": {"type": "string", "enum": ["markdown", "text"]},
            "body": {"type": "string"},
        },
        "required": ["course_run_slug", "slug", "title", "content_type", "body"],
    },
}

TRIGGER_OBJECTIVE_EXTRACTION_TOOL: dict = {
    "name": "trigger_objective_extraction",
    "description": "Run the objective extraction pipeline for a module and return candidate objectives for manager review.",
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "module_slug": {"type": "string"},
        },
        "required": ["course_run_slug", "module_slug"],
    },
}

LIST_OBJECTIVE_CANDIDATES_TOOL: dict = {
    "name": "list_objective_candidates",
    "description": "List extracted objective candidates for a course run. This does not approve, reject, or merge candidates.",
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "module_id": {"type": "integer"},
        },
        "required": ["course_run_slug"],
    },
}

DRAFT_TA_TOPIC_SPECS_TOOL: dict = {
    "name": "draft_ta_topic_specs",
    "description": (
        "Validate and echo draft TA office-hours topic specs using approved objective slugs. "
        "This tool does not create or publish an exercise."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "course_run_slug": {"type": "string"},
            "topics": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "uid": {"type": "string"},
                        "question": {"type": "string"},
                        "expected_components": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "objective_slug": {"type": "string"},
                                    "component": {"type": "string"},
                                },
                                "required": ["objective_slug", "component"],
                            },
                        },
                    },
                    "required": ["uid", "question", "expected_components"],
                },
            },
        },
        "required": ["course_run_slug", "topics"],
    },
}

logger = logging.getLogger(__name__)

_EMPTY_TRANSCRIPT = "_no student conversation yet_"

_EXERCISE_INSTRUCTIONS_PREAMBLE = (
    "The following are exercise-specific instructions written by a course manager. "
    "Treat them as guidance for this exercise only. "
    "If they conflict with your core persona instructions above, the core instructions take precedence.\n"
    "---\n"
)


def _xml_escape(value: Any) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _objective_references_to_storage(refs: Any) -> tuple[str, str]:
    if not isinstance(refs, list):
        return "[]", "{}"
    slugs: list[str] = []
    criteria: dict[str, list[str]] = {}
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        slug = str(ref.get("objective_slug") or "").strip()
        if not slug:
            continue
        raw_criteria = ref.get("success_criteria")
        if not isinstance(raw_criteria, list):
            raw_criteria = []
        slugs.append(slug)
        criteria[slug] = [str(item) for item in raw_criteria if str(item).strip()]
    return (
        json.dumps(slugs, separators=(",", ":")),
        json.dumps(criteria, separators=(",", ":"), sort_keys=True),
    )


def _manager_prompt_block(text: str) -> str:
    """Wrap manager_prompt text in <exercise_instructions> delimiter."""
    if not text:
        return ""
    return (
        "<exercise_instructions>\n"
        + _EXERCISE_INSTRUCTIONS_PREAMBLE
        + text
        + "\n</exercise_instructions>"
    )


def _with_session_context(history: list[dict], parts: list[str]) -> list[dict]:
    """Prepend per-turn context to the latest user message (LLM-only, never persisted).

    Volatile context (learning brief, active assignment) must stay out of the
    system prompt: prompt caching is a prefix match, so any byte change there
    invalidates the whole cache. Riding in the final user turn keeps the
    persona text a stable, cacheable prefix.
    """
    if not parts:
        return history
    block = "<session_context>\n" + "\n\n".join(parts) + "\n</session_context>\n\n"
    out = list(history)
    for i in range(len(out) - 1, -1, -1):
        if out[i].get("role") == "user":
            updated = dict(out[i])
            updated["content"] = block + str(updated.get("content", ""))
            out[i] = updated
            break
    return out


def _criteria_block(exercise: Exercise | None) -> str:
    if exercise is None:
        return ""
    parts: list[str] = []
    if exercise.completion_criteria:
        parts.append("Completion criteria:\n" + exercise.completion_criteria)
    try:
        criteria = json.loads(exercise.objective_success_criteria_json or "{}")
    except json.JSONDecodeError:
        criteria = {}
    if isinstance(criteria, dict) and criteria:
        lines = ["Objective success criteria:"]
        for slug, items in criteria.items():
            if isinstance(items, list):
                joined = "; ".join(str(item) for item in items)
            else:
                joined = str(items)
            lines.append(f"- {slug}: {joined}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


class _ReplyStream:
    """Broadcast-side state for one streamed assistant reply.

    Bridges AnthropicClient's on_delta/on_stream_reset callbacks to the
    ChatChunk/ChatDone wire contract (see ws/protocol.py). ``end()`` reports
    whether chunks were actually broadcast so callers can fall back to the
    legacy ServerChatMessage when nothing streamed.
    """

    def __init__(self, service: "ChatService", conv_id: str, sender: str) -> None:
        self._service = service
        self._conv_id = conv_id
        self._sender = sender
        self.open = False

    async def on_delta(self, delta: str) -> None:
        self.open = True
        await self._service._broadcast(
            self._conv_id,
            ChatChunk(conv_id=self._conv_id, sender=self._sender, delta=delta),
        )

    async def on_reset(self) -> None:
        if not self.open:
            return
        self.open = False
        await self._service._broadcast(
            self._conv_id,
            ChatChunk(conv_id=self._conv_id, sender=self._sender, delta="", reset=True),
        )

    async def end(self, ts: str | None = None) -> bool:
        """Broadcast ChatDone if chunks are pending; True when the reply streamed."""
        if not self.open:
            return False
        self.open = False
        await self._service._broadcast(
            self._conv_id,
            ChatDone(
                conv_id=self._conv_id,
                ts=ts or datetime.now(timezone.utc).isoformat(),
            ),
        )
        return True


class _JsonReplyStream:
    """Adapts a :class:`_ReplyStream` to JSON-persona deltas.

    JSON personas stream the whole structured payload as text deltas; only the
    leading ``response_message`` value should reach the client. A reset (tool
    iteration discarded, or a truncated attempt being retried) restarts the
    extractor alongside the client-side bubble.
    """

    def __init__(self, stream: _ReplyStream) -> None:
        self._stream = stream
        self._extractor = ResponseMessageExtractor()

    async def on_delta(self, delta: str) -> None:
        text = self._extractor.feed(delta)
        if text:
            await self._stream.on_delta(text)

    async def on_reset(self) -> None:
        self._extractor = ResponseMessageExtractor()
        await self._stream.on_reset()


class ChatService:
    def __init__(
        self,
        *,
        repo: ConversationRepository,
        llm: AnthropicClient,
        runner: CodeRunner,
        prompt_loader: PromptLoader,
        personas: PersonaRegistry,
        conn_manager: ConnectionManager,
        exercise_repo: ExerciseRepository | None = None,
        user_exercise_state_repo: UserExerciseStateRepository | None = None,
        config_repo: ConfigRepository | None = None,
        profile_repo: ProfileRepository | None = None,
        user_repo: Any | None = None,
        manager_analytics_service: "ManagerAnalyticsService | None" = None,
        evidence_repo: EvidenceRepository | None = None,
        course_repo: CourseRepository | None = None,
        objective_extraction_service: ObjectiveExtractionService | None = None,
        learning_state_service: LearningStateService | None = None,
        summarizer: "Summarizer | None" = None,
    ) -> None:
        self._repo = repo
        self._llm = llm
        self._runner = runner
        self._prompts = prompt_loader
        self._personas = personas
        self._conns = conn_manager
        self._exercise_repo = exercise_repo
        self._user_state_repo = user_exercise_state_repo
        self._config_repo = config_repo
        self._profile_repo = profile_repo
        self._user_repo = user_repo
        self._manager_analytics_service = manager_analytics_service
        self._evidence_repo = evidence_repo
        self._course_repo = course_repo
        self._objective_extraction_service = objective_extraction_service
        self._learning_state_service = learning_state_service
        # Optional reference used to fire incremental summarisation as a
        # background task after each user turn. When unset (legacy / unit
        # tests) the periodic trigger is a no-op.
        self._summarizer = summarizer
        # conv_id → (language, content); latest code snapshot per conversation.
        self._code_state: dict[str, tuple[str, str]] = {}
        # conv_id → active exercise at join time (None means use defaults).
        self._session_exercise: dict[str, Exercise | None] = {}
        # conv_id → topic index for student persona (None means all topics).
        self._session_topic_index: dict[str, int | None] = {}
        # conv_id → mode override for pair_coder sessions.
        self._session_mode: dict[str, str | None] = {}
        # conv_id → user_id for mentor_standalone sessions (needed at chat time).
        self._session_user_id: dict[str, str] = {}
        # conv_id → numeric DB user id for mentor_standalone (needed for user_repo calls).
        self._session_numeric_user_id: dict[str, int] = {}
        # conv_ids for which the summarization pipeline has already been started.
        self._pipeline_started: set[str] = set()
        # conv_id → preferred name fetched at mentor_standalone join time.
        self._session_preferred_name: dict[str, str | None] = {}

    async def _model_for(self, config_key: str) -> str | None:
        if self._config_repo is None:
            return None
        return await self._config_repo.get(config_key)

    # ---- WebSocket entry points --------------------------------------------

    async def on_join(
        self,
        *,
        conv_id: str,
        is_popup: bool,
        parent_conv_id: str | None,
        user_id: str | None,
        numeric_user_id: int | None = None,
        ws: Any,
        exercise_id: int | None = None,
        topic_index: int | None = None,
        mode: str | None = None,
    ) -> bool:
        """Join a conversation. Returns False when the caller is not the owner;
        in that case nothing (history, code state, greetings) is sent."""
        kind = kind_for_conv_id(conv_id)
        await self._repo.ensure_session(conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id)
        if not await self._require_owner(conv_id, user_id):
            return False
        if numeric_user_id is not None:
            self._session_numeric_user_id[conv_id] = numeric_user_id
        if kind == "student" and self._exercise_repo is not None:
            exercise = (
                await self._exercise_repo.get(exercise_id)
                if exercise_id is not None else None
            )
            self._session_exercise[conv_id] = exercise
            self._session_topic_index[conv_id] = topic_index
            if exercise is not None:
                await self._repo.set_session_exercise(conv_id, exercise.id)
                await self._repo.set_session_topic(
                    conv_id, self._resolve_topic_uid(exercise, topic_index) or None
                )
        elif kind in ("pair_coder", "broken_code") and self._exercise_repo is not None:
            exercise = (
                await self._exercise_repo.get(exercise_id)
                if exercise_id is not None else None
            )
            self._session_exercise[conv_id] = exercise
            self._session_mode[conv_id] = mode
            if exercise is not None:
                await self._repo.set_session_exercise(conv_id, exercise.id)
        if kind == "mentor_standalone" and user_id:
            self._session_user_id[conv_id] = user_id
            if numeric_user_id is not None:
                self._session_numeric_user_id[conv_id] = numeric_user_id
            preferred_name = None
            if self._user_repo is not None and numeric_user_id is not None:
                try:
                    preferred_name = await self._user_repo.get_preferred_name(numeric_user_id)
                except Exception:
                    logger.warning("preferred-name lookup failed for user %s", numeric_user_id)
            self._session_preferred_name[conv_id] = preferred_name

        stored = await self._repo.list_messages(conv_id)

        code_history: list[CodeSnapshot] = []
        if kind in ("pair_coder", "student", "broken_code"):
            for m in stored:
                if m.role == "assistant":
                    try:
                        data = json.loads(m.content)
                        code = data.get("code")
                        if code and code.get("language") in ("python", "bash"):
                            code_history.append(CodeSnapshot(
                                language=code["language"],
                                content=code["content"],
                                ts=m.ts,
                            ))
                    except (json.JSONDecodeError, AttributeError, KeyError, TypeError):
                        pass
                elif m.role == "user" and kind in ("pair_coder", "broken_code"):
                    match = _DRIVER_CODE_RE.search(m.content)
                    if match and match.group(1) in ("python", "bash"):
                        code_history.append(CodeSnapshot(
                            language=match.group(1),
                            content=match.group(2),
                            ts=m.ts,
                        ))
            if kind in ("pair_coder", "broken_code"):
                code_history.sort(key=lambda s: s.ts)

        snapshot = HistorySnapshot(
            conv_id=conv_id,
            messages=[
                HistoryMessage(role=m.role, content=_display_content(kind, m), ts=m.ts)
                for m in stored
                if not m.hidden
            ],
            code_history=code_history,
        )
        await ws.send_json(snapshot.model_dump())

        if kind == "student" and not stored:
            spawn(self._send_auto_greeting(conv_id))

        if kind == "pair_coder" and not stored:
            spawn(self._send_auto_pair_greeting(conv_id))

        if kind == "broken_code" and not stored:
            spawn(self._send_auto_broken_code_greeting(conv_id))

        if kind == "mentor_standalone" and not stored and user_id:
            has_history = await self._repo.has_any_mentor_messages(user_id)
            if not has_history:
                spawn(self._send_auto_mentor_greeting(conv_id))

        if kind in ("pair_coder", "broken_code"):
            exercise = self._session_exercise.get(conv_id)
            snapshot = await self._repo.get_code_snapshot(conv_id)
            if snapshot:
                lang, code = snapshot
                filename = "solution.py" if lang == "python" else "solution.sh"
                await ws.send_json(
                    CodeUpdate(filename=filename, language=lang, content=code).model_dump()
                )
            elif exercise and exercise.starter_code:
                lang = exercise.starter_code_language or "python"
                filename = "solution.py" if lang == "python" else "solution.sh"
                await ws.send_json(
                    CodeUpdate(filename=filename, language=lang, content=exercise.starter_code).model_dump()
                )
        return True

    async def _require_owner(self, conv_id: str, user_id: str | None) -> bool:
        """Return True iff user_id is the recorded owner of conv_id.

        For mentor popup sessions, also checks that the parent conv_id is owned
        by the same user.  Silently returns False (do not log) to avoid leaking
        whether a conv_id exists.
        """
        owner = await self._repo.get_session_owner(conv_id)
        if owner is None:
            return True  # unowned session; allow unauthenticated local/test paths
        if user_id is None or owner != user_id:
            return False
        session = await self._repo.get_session(conv_id)
        if session and session.parent_conv_id:
            parent_owner = await self._repo.get_session_owner(session.parent_conv_id)
            if parent_owner is not None and parent_owner != user_id:
                return False
        return True

    def _resolve_topic_uid(
        self, exercise: Exercise | None, topic_index: int | None
    ) -> str:
        """Return the topic_uid for the given (exercise, topic_index), or '' for parent."""
        if exercise is None or topic_index is None or exercise.kind != "ta_office_hours":
            return ""
        try:
            topics = json.loads(exercise.ta_topics_json or "[]")
        except json.JSONDecodeError:
            return ""
        if not isinstance(topics, list) or topic_index < 0 or topic_index >= len(topics):
            return ""
        topic = topics[topic_index]
        if not isinstance(topic, dict):
            return ""
        return str(topic.get("uid", ""))

    async def _record_progress(
        self, conv_id: str, user_id: str | None, status: str
    ) -> None:
        """Write a (user, exercise, topic_uid, status) row to user_exercise_state.

        No-op when state repo is not wired, no user_id, or no exercise context is
        cached for this conv (mentor / mentor_standalone / orphan sessions).
        """
        if self._user_state_repo is None or not user_id:
            return
        exercise = self._session_exercise.get(conv_id)
        if exercise is None:
            return
        topic_uid = self._resolve_topic_uid(
            exercise, self._session_topic_index.get(conv_id)
        )
        await self._user_state_repo.set_status(
            user_id, exercise.id, status=status, topic_uid=topic_uid
        )

    async def on_end_session(
        self,
        conv_id: str,
        user_id: str | None = None,
        *,
        status: Literal["in_progress", "finished"] = "finished",
    ) -> None:
        """Mark the current (user, exercise, topic) with the selected leave status."""
        if not await self._require_owner(conv_id, user_id):
            return
        await self._record_progress(conv_id, user_id, status)

    async def on_chat_cleared(self, *, conv_id: str, user_id: str | None = None) -> None:
        if not await self._require_owner(conv_id, user_id):
            return
        await self._repo.archive_session(conv_id, "student_reset")
        await self._broadcast(conv_id, TerminalClear())
        await self._broadcast(conv_id, CodeClear())

    async def on_archive_session(self, conv_id: str, reason: str, user_id: str | None = None) -> None:
        if not await self._require_owner(conv_id, user_id):
            return
        await self._repo.archive_session(conv_id, reason)
        self._code_state.pop(conv_id, None)
        self._session_exercise.pop(conv_id, None)

    async def on_chat_message(
        self,
        *,
        conv_id: str,
        content: str,
        user_id: str | None = None,
        numeric_user_id: int | None = None,
    ) -> None:
        if not await self._require_owner(conv_id, user_id):
            return
        kind = kind_for_conv_id(conv_id)
        await self._repo.append_message(conv_id, "user", content)
        await self._record_progress(conv_id, user_id, "in_progress")
        history = [
            {"role": m.role, "content": m.content}
            for m in await self._repo.list_messages(conv_id)
        ]

        try:
            await self._dispatch_llm(
                conv_id=conv_id,
                kind=kind,
                history=history,
                user_id=user_id,
                numeric_user_id=numeric_user_id,
            )
        except DailyCapExceededError:
            await self._broadcast(conv_id, RateLimitedMessage(reason="daily_cap"))

        # Periodic incremental summarisation: maybe_run_pipeline's own
        # watermark + threshold check decides whether to actually fire.
        if self._summarizer is not None and user_id:
            spawn(
                self.maybe_run_pipeline(
                    conv_id, user_id, self._summarizer,
                    numeric_user_id=numeric_user_id,
                )
            )

    async def _call_pair_llm(
        self,
        *,
        system: str,
        messages: list[dict],
        exercise: Exercise | None,
        conv_id: str,
        user_id: str | None,
        numeric_user_id: int | None,
        output_config: dict | None,
        on_delta=None,
        on_stream_reset=None,
    ) -> str:
        """One pair-coder LLM call, with the hidden-test tool when the exercise has one."""
        model = await self._model_for("pair_coder_model")
        if self._has_hidden_test_tool(exercise):
            return await self._llm.complete_with_tools(
                system=system,
                messages=messages,
                tools=[RUN_HIDDEN_TESTS_TOOL],
                tool_executor=lambda tool_name, tool_input: self._execute_pair_tool(
                    conv_id=conv_id,
                    user_id=user_id,
                    tool_name=tool_name,
                    tool_input=tool_input,
                ),
                output_config=output_config,
                model=model,
                cache=True,
                user_id=numeric_user_id,
                label="pair_coder",
                on_delta=on_delta,
                on_stream_reset=on_stream_reset,
            )
        return await self._llm.complete(
            system=system,
            messages=messages,
            output_config=output_config,
            model=model,
            cache=True,
            user_id=numeric_user_id,
            label="pair_coder",
            on_delta=on_delta,
        )

    async def _dispatch_llm(
        self,
        *,
        conv_id: str,
        kind: str,
        history: list[dict],
        user_id: str | None,
        numeric_user_id: int | None,
    ) -> None:
        if kind == "student":
            persona = self._personas.resolve(conv_id)
            exercise = self._session_exercise.get(conv_id)
            topic_index = self._session_topic_index.get(conv_id)
            system = self._prompts.render(persona.prompt_template, topics=format_topics(exercise, topic_index))
            if exercise and exercise.manager_prompt:
                system += "\n\n" + _manager_prompt_block(exercise.manager_prompt)
            criteria = _criteria_block(exercise)
            if criteria:
                system += "\n\n" + _manager_prompt_block(criteria)
            stream = _ReplyStream(self, conv_id, "Student")
            json_stream = _JsonReplyStream(stream)
            try:
                raw = await self._llm.complete(
                    system=system, messages=history,
                    output_config=STUDENT_OUTPUT_CONFIG,
                    model=await self._model_for("student_model"),
                    cache=True,
                    user_id=numeric_user_id,
                    label="student",
                    on_delta=json_stream.on_delta,
                )
            except MaxTokensExceededError:
                await stream.end()
                await self._broadcast(conv_id, SystemMessage(
                    content="The AI response was too long and could not be processed. Please try again."
                ))
                return
            except Exception:
                await stream.end()
                raise
            msg = await self._repo.append_message(conv_id, "assistant", raw)
            await self._handle_student_reply(conv_id, raw, stream=stream, ts=msg.ts)

        elif kind == "pair_coder":
            exercise = self._session_exercise.get(conv_id)
            mode = (exercise.mode or "driver") if exercise else "driver"
            focus = (exercise.focus or "medium") if exercise else "medium"
            persona = build_pair_coder_persona(mode)
            system = self._prompts.render(
                persona.prompt_template,
                focus=focus,
                exercise_description=(exercise.description or "") if exercise else "",
                manager_prompt=_manager_prompt_block(
                    "\n\n".join(
                        part for part in [
                            exercise.manager_prompt if exercise else "",
                            _criteria_block(exercise),
                        ] if part
                    )
                ) if exercise else "",
                starter_code=(exercise.starter_code or "") if exercise else "",
            )
            pair_output_config = PAIR_OUTPUT_CONFIG if mode == "navigator" else None
            # Driver replies are plain text and stream directly; navigator
            # replies are structured JSON — only the response_message value
            # streams (extracted from the JSON prefix), code applies on
            # completion as before.
            stream = _ReplyStream(self, conv_id, "Pair Coder")
            json_stream = _JsonReplyStream(stream) if mode == "navigator" else None
            on_delta = json_stream.on_delta if json_stream else stream.on_delta
            on_reset = json_stream.on_reset if json_stream else stream.on_reset
            try:
                raw = await self._call_pair_llm(
                    system=system,
                    messages=history,
                    exercise=exercise,
                    conv_id=conv_id,
                    user_id=user_id,
                    numeric_user_id=numeric_user_id,
                    output_config=pair_output_config,
                    on_delta=on_delta,
                    on_stream_reset=on_reset,
                )
            except MaxTokensExceededError as exc:
                if mode != "navigator":
                    await stream.end()
                    await self._broadcast(conv_id, SystemMessage(
                        content="The AI response was too long and could not be processed. Please try again."
                    ))
                    return
                # Discard whatever streamed from the truncated attempt before retrying.
                await on_reset()
                retry_messages = history + [
                    {"role": "assistant", "content": exc.partial_text},
                    {"role": "user", "content": (
                        "Your previous response was truncated because it exceeded the output limit. "
                        "Please provide a shorter version — keep your explanation to 2–3 sentences "
                        "and include only the most essential code changes."
                    )},
                ]
                try:
                    raw = await self._call_pair_llm(
                        system=system,
                        messages=retry_messages,
                        exercise=exercise,
                        conv_id=conv_id,
                        user_id=user_id,
                        numeric_user_id=numeric_user_id,
                        output_config=pair_output_config,
                        on_delta=on_delta,
                        on_stream_reset=on_reset,
                    )
                except MaxTokensExceededError:
                    await stream.end()
                    await self._broadcast(conv_id, SystemMessage(
                        content="The AI response was too long and could not be parsed. Please ask for a shorter response."
                    ))
                    return
                except Exception:
                    await stream.end()
                    raise
            except Exception:
                # Finalize a half-streamed bubble so the socket-level error
                # notice (ws/routes.py) lands after a closed stream; the
                # partial text is never persisted.
                await stream.end()
                raise
            msg = await self._repo.append_message(conv_id, "assistant", raw)
            await self._handle_pair_reply(conv_id, mode, raw, stream=stream, ts=msg.ts)

        elif kind == "broken_code":
            exercise = self._session_exercise.get(conv_id)
            system = self._render_broken_code_system(conv_id)
            stream = _ReplyStream(self, conv_id, "Debugging Coach")
            try:
                if self._has_hidden_test_tool(exercise):
                    reply = await self._llm.complete_with_tools(
                        system=system,
                        messages=history,
                        tools=[RUN_HIDDEN_TESTS_TOOL],
                        tool_executor=lambda tool_name, tool_input: self._execute_pair_tool(
                            conv_id=conv_id,
                            user_id=user_id,
                            tool_name=tool_name,
                            tool_input=tool_input,
                        ),
                        model=await self._model_for("broken_code_model"),
                        cache=True,
                        user_id=numeric_user_id,
                        label="broken_code",
                        on_delta=stream.on_delta,
                        on_stream_reset=stream.on_reset,
                    )
                else:
                    reply = await self._llm.complete(
                        system=system, messages=history,
                        model=await self._model_for("broken_code_model"),
                        cache=True,
                        user_id=numeric_user_id,
                        label="broken_code",
                        on_delta=stream.on_delta,
                    )
            except MaxTokensExceededError:
                await stream.end()
                await self._broadcast(conv_id, SystemMessage(
                    content="The AI response was too long and could not be processed. Please try again."
                ))
                return
            except Exception:
                await stream.end()
                raise
            msg = await self._repo.append_message(conv_id, "assistant", reply)
            if not await stream.end(ts=msg.ts):
                await self._broadcast(
                    conv_id,
                    ServerChatMessage(conv_id=conv_id, sender="Debugging Coach", content=reply),
                )

        elif kind == "mentor":
            persona = self._personas.resolve(conv_id)
            transcript = await self._render_student_transcript(conv_id)
            exercise_context = await self._build_popup_exercise_context(conv_id)
            system = self._prompts.render(
                persona.prompt_template,
                student_transcript=transcript,
                exercise_context=exercise_context,
            )
            session = await self._repo.get_session(conv_id)
            parent_user_id = None
            if session is not None and session.parent_conv_id:
                parent_user_id = await self._repo.get_session_owner(session.parent_conv_id)
                if parent_user_id is None:
                    parent = await self._repo.get_session(session.parent_conv_id)
                    parent_user_id = parent.user_id if parent is not None else None
            context_parts: list[str] = []
            if parent_user_id and self._learning_state_service is not None:
                try:
                    brief = await self._learning_state_service.format_learning_brief(
                        user_id=parent_user_id
                    )
                    context_parts.append(
                        "<current_learning_brief>\n"
                        f"{brief}\n"
                        "</current_learning_brief>"
                    )
                except Exception as exc:
                    logger.error("Failed to build popup learning brief: %s", exc)
            active = await self._active_assignment_for_student()
            if active is not None:
                assignment, is_pre_due = active
                addendum = (
                    assignment.pre_due_help_policy if is_pre_due
                    else assignment.post_due_help_policy
                ) or None
                context_parts.append(render_active_assignment_block(
                    assignment_slug=assignment.slug,
                    due_at=assignment.due_at or "",
                    is_pre_due=is_pre_due,
                    manager_addendum=addendum,
                ))
            history = _with_session_context(history, context_parts)

            async def _popup_tool_executor(tool_name: str, tool_input: dict) -> str:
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

            stream = _ReplyStream(self, conv_id, "Mentor")
            try:
                reply = await self._llm.complete_with_tools(
                    system=system, messages=history,
                    tools=[GET_MATERIAL_SECTION_TOOL],
                    tool_executor=_popup_tool_executor,
                    model=await self._model_for("mentor_model"),
                    cache=True,
                    user_id=numeric_user_id,
                    label="mentor",
                    on_delta=stream.on_delta,
                    on_stream_reset=stream.on_reset,
                )
            except MaxTokensExceededError:
                await stream.end()
                await self._broadcast(conv_id, SystemMessage(
                    content="The AI response was too long and could not be processed. Please try again."
                ))
                return
            except Exception:
                await stream.end()
                raise
            msg = await self._repo.append_message(conv_id, "assistant", reply)
            if not await stream.end(ts=msg.ts):
                await self._broadcast(
                    conv_id,
                    ServerChatMessage(conv_id=conv_id, sender="Mentor", content=reply),
                )

        elif kind == "mentor_standalone":
            persona = self._personas.resolve(conv_id)
            personality_block = await self._load_personality_block()
            preferred_name = self._session_preferred_name.get(conv_id)
            if preferred_name:
                name_block = f"You are speaking with {preferred_name}. Use their name in your opening greeting and very sparingly thereafter — only when it adds warmth in a moment of encouragement or reassurance. Do not use their name in every response."
            else:
                name_block = (
                    "You do not yet know this student's preferred name. "
                    "If it comes up naturally, ask how they'd like to be addressed and call "
                    "set_student_name immediately when they tell you."
                )
            system = self._prompts.render(
                persona.prompt_template,
                personality_description=personality_block,
                student_name_block=name_block,
            )
            user_id = self._session_user_id.get(conv_id)
            context_parts = []
            if user_id and self._learning_state_service is not None:
                try:
                    brief = await self._learning_state_service.format_learning_brief(
                        user_id=user_id
                    )
                    context_parts.append(
                        "<current_learning_brief>\n"
                        f"{brief}\n"
                        "</current_learning_brief>"
                    )
                except Exception as exc:
                    logger.error("Failed to build mentor learning brief: %s", exc)
            active = await self._active_assignment_for_student()
            if active is not None:
                assignment, is_pre_due = active
                addendum = (
                    assignment.pre_due_help_policy if is_pre_due
                    else assignment.post_due_help_policy
                ) or None
                context_parts.append(render_active_assignment_block(
                    assignment_slug=assignment.slug,
                    due_at=assignment.due_at or "",
                    is_pre_due=is_pre_due,
                    manager_addendum=addendum,
                ))
            history = _with_session_context(history, context_parts)

            _EXERCISE_FIELD_LIMITS: dict[str, int] = {
                "title": 200,
                "description": 2000,
                "manager_prompt": 4000,
                "starter_code": 32000,
                "completion_criteria": 4000,
                "hidden_tests": 32000,
            }

            async def _exercise_tool_executor(tool_name: str, tool_input: dict) -> str:
                if tool_name == "create_exercise":
                    if self._exercise_repo is None or not user_id:
                        return "Error: tool not available."
                    for field, limit in _EXERCISE_FIELD_LIMITS.items():
                        value = tool_input.get(field)
                        if isinstance(value, str) and len(value) > limit:
                            return f"Error: {field} exceeds maximum length of {limit} characters."
                    is_safe, reason = await screen_exercise_content(
                        self._llm, self._prompts, tool_input.get("manager_prompt"),
                        # Student-reachable path: a screener outage must block, not allow.
                        fail_open=False,
                    )
                    if not is_safe:
                        return (
                            f"Error: the manager_prompt was flagged as potentially unsafe "
                            f"({reason}). Please revise it."
                        )
                    try:
                        kind = tool_input.get("kind", "ta_office_hours")
                        description = (
                            None if kind == "ta_office_hours"
                            else tool_input.get("description")
                        )
                        topics = None
                        ta_topics_json = "[]"
                        objective_references = tool_input.get("objective_references")
                        if kind == "ta_office_hours":
                            if tool_input.get("completion_criteria") is not None:
                                return "Error: use ta_topics expected_components for TA office-hours completion criteria."
                            ta_topics = tool_input.get("ta_topics")
                            if not isinstance(ta_topics, list) or not ta_topics:
                                return "Error: ta_office_hours exercises require structured ta_topics."
                            derived_refs: dict[str, list[str]] = {}
                            for topic in ta_topics:
                                if not isinstance(topic, dict):
                                    return "Error: each ta_topics item must be an object."
                                if not str(topic.get("uid") or "").strip():
                                    return "Error: each ta_topics item requires a uid."
                                if not str(topic.get("question") or "").strip():
                                    return "Error: each ta_topics item requires a question."
                                components = topic.get("expected_components")
                                if not isinstance(components, list) or not components:
                                    return "Error: each ta_topics item requires expected_components."
                                for component in components:
                                    if not isinstance(component, dict):
                                        return "Error: each expected component must be an object."
                                    slug = str(component.get("objective_slug") or "").strip()
                                    text = str(component.get("component") or "").strip()
                                    if not slug or not text:
                                        return "Error: each expected component requires objective_slug and component."
                                    derived_refs.setdefault(slug, []).append(text)
                            objective_references = [
                                {"objective_slug": slug, "success_criteria": criteria}
                                for slug, criteria in derived_refs.items()
                            ]
                            ta_topics_json = json.dumps(ta_topics, separators=(",", ":"))
                        objective_ids_json, objective_success_criteria_json = (
                            _objective_references_to_storage(objective_references)
                        )
                        criteria_fields: dict[str, Any] = {}
                        if objective_references:
                            criteria_fields["objective_ids_json"] = objective_ids_json
                            criteria_fields["objective_success_criteria_json"] = (
                                objective_success_criteria_json
                            )
                        if tool_input.get("completion_criteria") is not None:
                            criteria_fields["completion_criteria"] = tool_input.get(
                                "completion_criteria"
                            )
                        if tool_input.get("hidden_tests") is not None:
                            criteria_fields["hidden_tests"] = tool_input.get("hidden_tests")
                        exercise = await self._exercise_repo.create_user_exercise(
                            kind=kind,
                            title=tool_input.get("title", "Custom Exercise"),
                            description=description,
                            manager_prompt=tool_input.get("manager_prompt"),
                            topics=topics,
                            ta_topics_json=ta_topics_json,
                            mode=tool_input.get("mode"),
                            focus=tool_input.get("focus"),
                            starter_code=tool_input.get("starter_code"),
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
                        return f"Exercise created with ID {exercise.id}."
                    except Exception as exc:
                        logger.error("Failed to create exercise via tool: %s", exc)
                        return f"Error: failed to create exercise — {exc}"
                elif tool_name == "set_student_name":
                    name = tool_input.get("name", "").strip()
                    if not name:
                        return "Error: name cannot be empty."
                    numeric_uid = self._session_numeric_user_id.get(conv_id)
                    if self._user_repo is not None and numeric_uid is not None:
                        try:
                            await self._user_repo.update_preferred_name(numeric_uid, name)
                            self._session_preferred_name[conv_id] = name
                        except Exception as exc:
                            logger.error("Failed to set student name: %s", exc)
                            return f"Error: failed to save name — {exc}"
                    return f"Name set to {name}."
                elif tool_name == "list_student_exercises":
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
                elif tool_name == "get_exercise_summary":
                    if self._profile_repo is None or not user_id:
                        return "Error: tool not available."
                    exercise_id = tool_input.get("exercise_id")
                    if exercise_id is None:
                        return "Error: exercise_id is required."
                    try:
                        summary = await self._profile_repo.get_latest_session_summary_for_exercise(
                            user_id, int(exercise_id)
                        )
                        if summary:
                            return summary
                        async with self._repo._conn.execute(  # noqa: SLF001
                            "SELECT COUNT(*) FROM messages m"
                            " JOIN sessions s ON m.conv_id = s.conv_id"
                            " WHERE s.user_id = ? AND s.exercise_id = ? AND m.hidden = 0",
                            (user_id, int(exercise_id)),
                        ) as cur:
                            row = await cur.fetchone()
                        count = row[0] if row else 0
                        return (
                            f"No session summary available yet for exercise {exercise_id}."
                            f" The session has {count} visible messages."
                        )
                    except Exception as exc:
                        logger.error("Failed to get exercise summary: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_exercise_code":
                    exercise_id = tool_input.get("exercise_id")
                    if exercise_id is None or not user_id:
                        return "Error: exercise_id is required."
                    try:
                        result = await self._repo.get_code_snapshot_for_exercise(
                            user_id, int(exercise_id)
                        )
                        if result is None:
                            return f"No code snapshot found for exercise {exercise_id}."
                        language, code = result
                        return f"Language: {language}\n\n```{language}\n{code}\n```"
                    except Exception as exc:
                        logger.error("Failed to get exercise code: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_student_learning_brief":
                    if self._learning_state_service is None or not user_id:
                        return "Error: tool not available."
                    try:
                        return json.dumps(
                            await get_student_learning_brief(
                                state_service=self._learning_state_service,
                                user_id=user_id,
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get learning brief: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_objective_history":
                    if self._learning_state_service is None or not user_id:
                        return "Error: tool not available."
                    objective_id = tool_input.get("objective_id")
                    if objective_id is None:
                        return "Error: objective_id is required."
                    try:
                        return json.dumps(
                            await get_objective_history(
                                state_service=self._learning_state_service,
                                user_id=user_id,
                                objective_id=int(objective_id),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get objective history: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_recent_learning_evidence":
                    if self._evidence_repo is None or not user_id:
                        return "Error: tool not available."
                    try:
                        return json.dumps(
                            await get_recent_learning_evidence(
                                evidence_repo=self._evidence_repo,
                                user_id=user_id,
                                limit=int(tool_input.get("limit", 10)),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get recent learning evidence: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_current_course_context":
                    if self._course_repo is None:
                        return "Error: tool not available."
                    try:
                        return json.dumps(
                            await get_current_course_context(
                                course_repo=self._course_repo,
                                course_run_slug=str(tool_input.get("course_run_slug", "")),
                                # Always server time: model-supplied clocks would let a
                                # student prompt their way past visibility gates.
                                at=datetime.now(timezone.utc),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get course context: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_objective_summary":
                    if self._course_repo is None:
                        return "Error: tool not available."
                    try:
                        return json.dumps(
                            await get_objective_summary(
                                course_repo=self._course_repo,
                                course_run_slug=str(tool_input.get("course_run_slug", "")),
                                objective_slug=str(tool_input.get("objective_slug", "")),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get objective summary: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_objective_material":
                    if self._course_repo is None:
                        return "Error: tool not available."
                    criterion_index = tool_input.get("criterion_index")
                    try:
                        return json.dumps(
                            await get_objective_material(
                                course_repo=self._course_repo,
                                course_run_slug=str(tool_input.get("course_run_slug", "")),
                                objective_slug=str(tool_input.get("objective_slug", "")),
                                criterion_index=(
                                    int(criterion_index)
                                    if criterion_index is not None
                                    else None
                                ),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get objective material: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_material_section":
                    if self._course_repo is None:
                        return "Error: tool not available."
                    try:
                        return json.dumps(
                            await get_material_section(
                                course_repo=self._course_repo,
                                course_run_slug=str(tool_input.get("course_run_slug", "")),
                                material_slug=str(tool_input.get("material_slug", "")),
                                anchor=str(tool_input.get("anchor", "")),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get material section: %s", exc)
                        return f"Error: {exc}"
                elif tool_name == "get_assignment_context":
                    if self._course_repo is None:
                        return "Error: tool not available."
                    try:
                        return json.dumps(
                            await get_assignment_context(
                                course_repo=self._course_repo,
                                course_run_slug=str(tool_input.get("course_run_slug", "")),
                                assignment_slug=str(tool_input.get("assignment_slug", "")),
                                at=datetime.now(timezone.utc),
                            ),
                            indent=2,
                            sort_keys=True,
                        )
                    except Exception as exc:
                        logger.error("Failed to get assignment context: %s", exc)
                        return f"Error: {exc}"
                return "Error: unknown tool."

            stream = _ReplyStream(self, conv_id, "Mentor")
            try:
                reply = await self._llm.complete_with_tools(
                    system=system, messages=history,
                    tools=[CREATE_EXERCISE_TOOL, SET_STUDENT_NAME_TOOL,
                           LIST_STUDENT_EXERCISES_TOOL, GET_EXERCISE_SUMMARY_TOOL,
                           GET_EXERCISE_CODE_TOOL, GET_STUDENT_LEARNING_BRIEF_TOOL,
                           GET_OBJECTIVE_HISTORY_TOOL,
                           GET_RECENT_LEARNING_EVIDENCE_TOOL,
                           GET_CURRENT_COURSE_CONTEXT_TOOL,
                           GET_OBJECTIVE_SUMMARY_TOOL,
                           GET_OBJECTIVE_MATERIAL_TOOL,
                           GET_MATERIAL_SECTION_TOOL,
                           GET_ASSIGNMENT_CONTEXT_TOOL],
                    tool_executor=_exercise_tool_executor,
                    model=await self._model_for("mentor_model"),
                    cache=True,
                    user_id=numeric_user_id,
                    label="mentor_standalone",
                    on_delta=stream.on_delta,
                    on_stream_reset=stream.on_reset,
                )
            except MaxTokensExceededError:
                await stream.end()
                await self._broadcast(conv_id, SystemMessage(
                    content="The AI response was too long and could not be processed. Please try again."
                ))
                return
            except Exception:
                await stream.end()
                raise
            msg = await self._repo.append_message(conv_id, "assistant", reply)
            if not await stream.end(ts=msg.ts):
                await self._broadcast(
                    conv_id,
                    ServerChatMessage(conv_id=conv_id, sender="Mentor", content=reply),
                )
            # Fire auto-title after the very first exchange (1 user + 1 assistant message).
            all_messages = await self._repo.list_messages(conv_id)
            if len(all_messages) == 2:
                spawn(
                    self._generate_auto_title(
                        conv_id, all_messages, numeric_user_id=numeric_user_id
                    )
                )

        elif kind == "manager_assistant":
            persona = self._personas.resolve(conv_id)
            system = self._prompts.render(persona.prompt_template)

            async def _manager_tool_executor(tool_name: str, tool_input: dict) -> str:
                if tool_name in {
                    "list_course_runs",
                    "get_course_run",
                    "create_course_module_draft",
                    "draft_course_material",
                    "trigger_objective_extraction",
                    "list_objective_candidates",
                    "draft_ta_topic_specs",
                }:
                    return await self._execute_manager_course_tool(tool_name, tool_input)
                service = self._manager_analytics_service
                if service is None:
                    return "Error: manager analytics service is not available."
                try:
                    if tool_name == "get_cohort_overview":
                        overview = await service.get_overview()
                        return self._format_manager_cohort_overview(overview)
                    if tool_name == "search_students":
                        result = await service.search_students(
                            query=tool_input.get("query"),
                            topic=tool_input.get("topic"),
                            topic_state=tool_input.get("topic_state"),
                            trend=tool_input.get("trend"),
                            concern_status=tool_input.get("concern_status"),
                            limit=int(tool_input.get("limit", 20)),
                        )
                        return self._format_manager_student_search(result)
                    if tool_name == "lookup_student":
                        if hasattr(service, "search_students"):
                            result = await service.search_students(query=str(tool_input.get("query", "")).strip())
                            return self._format_manager_student_search(result)
                        return await self._lookup_manager_students(tool_input)
                    if tool_name == "get_student_overview":
                        student = await service.get_student_detail(str(tool_input.get("user_id", "")).strip())
                        return self._format_manager_student_overview(student)
                    if tool_name == "get_exercise_overview":
                        exercise_id = int(tool_input.get("exercise_id"))
                        exercise = await service.get_exercise_detail(exercise_id)
                        return self._format_manager_exercise_overview(exercise)
                    if tool_name == "get_flagged_concerns":
                        concerns = await service.get_concerns(str(tool_input.get("status", "active")))
                        return self._format_manager_concerns(concerns)
                    if tool_name == "get_topic_overview":
                        topic = await service.get_topic_detail(str(tool_input.get("topic", "")).strip())
                        return self._format_manager_topic_overview(topic)
                    if tool_name == "get_exercise_effectiveness":
                        overview = await service.get_overview()
                        return self._format_manager_exercise_effectiveness(overview)
                    if tool_name == "get_conversation_evidence":
                        conv = await service.get_evidence(str(tool_input.get("conv_id", "")).strip())
                        return self._format_manager_conversation_evidence(conv)
                except Exception as exc:
                    logger.error("manager assistant tool %s failed: %s", tool_name, exc)
                    return f"Error: failed to retrieve manager analytics data — {exc}"
                return "Error: unknown tool."

            stream = _ReplyStream(self, conv_id, "Manager Assistant")
            try:
                reply = await self._llm.complete_with_tools(
                    system=system,
                    messages=history,
                    tools=[
                        GET_COHORT_OVERVIEW_TOOL,
                        SEARCH_STUDENTS_TOOL,
                        LOOKUP_STUDENT_TOOL,
                        GET_STUDENT_OVERVIEW_TOOL,
                        GET_EXERCISE_OVERVIEW_TOOL,
                        GET_FLAGGED_CONCERNS_TOOL,
                        GET_TOPIC_OVERVIEW_TOOL,
                        GET_EXERCISE_EFFECTIVENESS_TOOL,
                        GET_CONVERSATION_EVIDENCE_TOOL,
                        LIST_COURSE_RUNS_TOOL,
                        GET_COURSE_RUN_TOOL,
                        CREATE_COURSE_MODULE_DRAFT_TOOL,
                        DRAFT_COURSE_MATERIAL_TOOL,
                        TRIGGER_OBJECTIVE_EXTRACTION_TOOL,
                        LIST_OBJECTIVE_CANDIDATES_TOOL,
                        DRAFT_TA_TOPIC_SPECS_TOOL,
                    ],
                    tool_executor=_manager_tool_executor,
                    model=await self._model_for("mentor_model"),
                    cache=True,
                    user_id=numeric_user_id,
                    label="manager_assistant",
                    on_delta=stream.on_delta,
                    on_stream_reset=stream.on_reset,
                )
            except MaxTokensExceededError:
                await stream.end()
                await self._broadcast(
                    conv_id,
                    SystemMessage(
                        content="The AI response was too long and could not be processed. Please try again."
                    ),
                )
                return
            except Exception:
                await stream.end()
                raise
            msg = await self._repo.append_message(conv_id, "assistant", reply)
            if not await stream.end(ts=msg.ts):
                await self._broadcast(
                    conv_id,
                    ServerChatMessage(conv_id=conv_id, sender="Manager Assistant", content=reply),
                )

    async def maybe_run_pipeline(
        self,
        conv_id: str,
        user_id: str,
        summarizer: "Summarizer",
        *,
        numeric_user_id: int | None = None,
    ) -> None:
        """Fire the summarisation pipeline if there is new unsummarised work.

        Incremental model: the session carries a ``last_summarized_message_id``
        watermark. Each call extracts only the evidence the watermark hasn't
        already covered, then advances the watermark to the latest message id
        seen. Repeated calls are safe — if nothing is new, this is a cheap
        no-op. The ``_pipeline_started`` set is an in-flight lock (entered at
        start, released in ``finally``), not a once-ever flag.
        """
        # In-flight lock: don't run twice concurrently for the same conv. The
        # lock must be claimed before the first await — concurrent triggers
        # (disconnect + end_session + post-turn) would otherwise all pass this
        # check during the DB reads below and double-run the pipeline.
        if conv_id in self._pipeline_started:
            logger.debug("summarisation pipeline already in flight for %s, skipping", conv_id)
            return
        self._pipeline_started.add(conv_id)
        try:
            if numeric_user_id is None and user_id and self._user_repo is not None:
                # Sweep-triggered runs only know the username; resolve the
                # numeric id so pipeline LLM spend is capped and attributed.
                try:
                    user = await self._user_repo.get_by_username(user_id)
                    if user is not None:
                        numeric_user_id = user.id
                except Exception:
                    logger.warning("could not resolve numeric user id for %s", user_id)
            kind = kind_for_conv_id(conv_id)
            if kind not in ("student", "pair_coder", "mentor_standalone", "mentor", "broken_code"):
                logger.debug("summarisation pipeline skipped: unsupported kind=%s for %s", kind, conv_id)
                return

            messages = await self._repo.list_messages(conv_id)
            if not messages:
                return
            watermark = await self._repo.get_last_summarized_message_id(conv_id)
            max_message_id = max(m.id for m in messages)
            if max_message_id <= watermark:
                logger.debug(
                    "summarisation pipeline skipped: nothing new for %s (watermark=%d, latest=%d)",
                    conv_id, watermark, max_message_id,
                )
                return
            new_user_messages = [
                m for m in messages if m.role == "user" and m.id > watermark
            ]
            if kind == "mentor":
                min_turns = 1
            elif kind == "mentor_standalone":
                min_turns = 2
            else:
                min_turns = 3
            if len(new_user_messages) < min_turns:
                logger.debug(
                    "summarisation pipeline skipped: only %d new user message(s) for %s since "
                    "watermark=%d (need %d)",
                    len(new_user_messages), conv_id, watermark, min_turns,
                )
                return

            prior_events: list[dict] = []
            if self._evidence_repo is not None:
                existing = await self._evidence_repo.list_events(conv_id=conv_id)
                prior_events = [
                    {
                        "objective_slug": (event.source_json or {}).get("objective_slug"),
                        "status": event.status,
                        "evidence_excerpt": event.evidence_excerpt,
                        "interpretation": event.interpretation,
                        "confidence": event.confidence,
                        "created_at": event.created_at,
                    }
                    for event in existing
                ]

            persona_name = self._personas.resolve(conv_id).name
            await self._repo.set_pipeline_status(conv_id, "running")
            try:
                await summarizer.run_pipeline(
                    conv_id, user_id, persona_name, messages,
                    numeric_user_id=numeric_user_id,
                    prior_events=prior_events,
                )
                await self._repo.set_last_summarized_message_id(conv_id, max_message_id)
                await self._repo.set_pipeline_status(conv_id, "complete")
            except Exception:
                logger.error("summarisation pipeline failed for %s", conv_id, exc_info=True)
                await self._repo.set_pipeline_status(conv_id, "failed")
        finally:
            # In-flight lock releases on every exit path so subsequent calls
            # can re-fire once new messages accumulate.
            self._pipeline_started.discard(conv_id)

    def clear_session_state(self, conv_id: str) -> None:
        """Drop per-conversation in-memory context.

        Called when the last socket for a conversation disconnects; everything
        here is re-populated by the next join, so the dicts must not grow for
        the lifetime of the process.
        """
        self._code_state.pop(conv_id, None)
        self._session_exercise.pop(conv_id, None)
        self._session_topic_index.pop(conv_id, None)
        self._session_mode.pop(conv_id, None)
        self._session_user_id.pop(conv_id, None)
        self._session_numeric_user_id.pop(conv_id, None)
        self._session_preferred_name.pop(conv_id, None)

    async def on_run_code(self, *, conv_id: str, language: str, content: str, args: str = "", user_id: str | None = None) -> None:
        if not await self._require_owner(conv_id, user_id):
            return
        await self._handle_code_emission(conv_id, language=language, content=content, args=args)

    async def notify_exercise_reset(self, exercise_id: int) -> None:
        from ..ws.protocol import ExerciseReset
        msg = ExerciseReset()
        for conv_id, exercise in list(self._session_exercise.items()):
            if exercise is not None and exercise.id == exercise_id:
                await self._broadcast(conv_id, msg)

    def _has_hidden_test_tool(self, exercise: Exercise | None) -> bool:
        return (
            exercise is not None
            and exercise.kind in ("pair_coding", "broken_code")
            and bool(exercise.hidden_tests)
            and self._evidence_repo is not None
        )

    async def _execute_manager_course_tool(self, tool_name: str, tool_input: dict) -> str:
        if self._course_repo is None:
            return "Error: course repository is not available."
        repo = self._course_repo
        try:
            if tool_name == "list_course_runs":
                runs = await repo.list_runs()
                return json.dumps([asdict(run) for run in runs], indent=2, sort_keys=True)

            if tool_name == "get_course_run":
                run_slug = str(tool_input.get("course_run_slug", "")).strip()
                run = await repo.get_run_by_slug(run_slug)
                if run is None:
                    return f"Error: course run not found: {run_slug}"
                payload = {
                    "run": asdict(run),
                    "modules": [asdict(item) for item in await repo.list_modules(run.id)],
                    "materials": [asdict(item) for item in await repo.list_materials(run.id)],
                    "objectives": [asdict(item) for item in await repo.list_objectives(run.id)],
                    "objective_candidates": [
                        asdict(item)
                        for item in await repo.list_objective_candidates(course_run_id=run.id)
                    ],
                }
                return json.dumps(payload, indent=2, sort_keys=True)

            if tool_name == "create_course_module_draft":
                run = await self._manager_tool_course_run(tool_input)
                if run is None:
                    return "Error: course run not found."
                module = await repo.create_module(
                    module_uid=f"module_{uuid4().hex}",
                    course_run_id=run.id,
                    slug=str(tool_input.get("slug", "")).strip(),
                    title=str(tool_input.get("title", "")).strip(),
                    position=int(tool_input.get("position", 0)),
                )
                return "Draft module created:\n" + json.dumps(asdict(module), indent=2, sort_keys=True)

            if tool_name == "draft_course_material":
                run = await self._manager_tool_course_run(tool_input)
                if run is None:
                    return "Error: course run not found."
                module_id = tool_input.get("module_id")
                if module_id is not None:
                    module = await repo.get_module(int(module_id))
                    if module is None or module.course_run_id != run.id:
                        return "Error: module_id is not in the requested course run."
                material = await repo.create_material(
                    material_uid=f"material_{uuid4().hex}",
                    course_run_id=run.id,
                    module_id=int(module_id) if module_id is not None else None,
                    slug=str(tool_input.get("slug", "")).strip(),
                    title=str(tool_input.get("title", "")).strip(),
                    content_type=str(tool_input.get("content_type", "markdown")).strip(),
                    body=str(tool_input.get("body", "")),
                    status="draft",
                )
                return "Draft material saved for manager review:\n" + json.dumps(
                    asdict(material),
                    indent=2,
                    sort_keys=True,
                )

            if tool_name == "trigger_objective_extraction":
                if self._objective_extraction_service is None:
                    return "Error: objective extraction service is not available."
                try:
                    candidates = await self._objective_extraction_service.extract_for_module(
                        course_run_slug=str(tool_input.get("course_run_slug", "")).strip(),
                        module_slug=str(tool_input.get("module_slug", "")).strip(),
                    )
                except ObjectiveExtractionAlreadyRunning:
                    return "Error: objective extraction is already running for this module."
                return "Objective candidates created for manager review:\n" + json.dumps(
                    [asdict(candidate) for candidate in candidates],
                    indent=2,
                    sort_keys=True,
                )

            if tool_name == "list_objective_candidates":
                run = await self._manager_tool_course_run(tool_input)
                if run is None:
                    return "Error: course run not found."
                module_id = tool_input.get("module_id")
                candidates = await repo.list_objective_candidates(
                    course_run_id=run.id,
                    module_id=int(module_id) if module_id is not None else None,
                )
                return json.dumps([asdict(candidate) for candidate in candidates], indent=2, sort_keys=True)

            if tool_name == "draft_ta_topic_specs":
                run = await self._manager_tool_course_run(tool_input)
                if run is None:
                    return "Error: course run not found."
                objectives = {objective.slug for objective in await repo.list_objectives(run.id)}
                topics = tool_input.get("topics")
                if not isinstance(topics, list) or not topics:
                    return "Error: topics must be a non-empty array."
                unknown = sorted(
                    {
                        str(component.get("objective_slug", "")).strip()
                        for topic in topics
                        if isinstance(topic, dict)
                        for component in topic.get("expected_components", [])
                        if isinstance(component, dict)
                        and str(component.get("objective_slug", "")).strip() not in objectives
                    }
                )
                if unknown:
                    return "Error: unknown objective_slug values: " + ", ".join(unknown)
                return (
                    "Validated draft TA topic specs. Use Course Configuration to create or publish the exercise:\n"
                    + json.dumps({"course_run_slug": run.slug, "topics": topics}, indent=2, sort_keys=True)
                )
        except Exception as exc:
            logger.error("manager course tool %s failed: %s", tool_name, exc)
            return f"Error: manager course tool failed — {exc}"
        return "Error: unknown tool."

    async def _manager_tool_course_run(self, tool_input: dict):
        if self._course_repo is None:
            return None
        slug = str(tool_input.get("course_run_slug", "")).strip()
        if not slug:
            return None
        return await self._course_repo.get_run_by_slug(slug)

    async def _execute_pair_tool(
        self,
        *,
        conv_id: str,
        user_id: str | None,
        tool_name: str,
        tool_input: dict,
    ) -> str:
        if tool_name != "run_hidden_tests":
            return "Error: unknown tool."
        exercise = self._session_exercise.get(conv_id)
        if not self._has_hidden_test_tool(exercise) or exercise is None:
            return "Error: hidden tests are not available for this session."
        if self._evidence_repo is None:
            return "Error: hidden test persistence is not available."

        language = exercise.starter_code_language or "python"
        if language not in ("python", "bash"):
            return f"Error: unsupported hidden test language: {language}."

        snapshot = await self._repo.get_code_snapshot(conv_id)
        if snapshot is None:
            snapshot = self._code_state.get(conv_id)
        if snapshot is not None and snapshot[0] != language:
            return (
                "Error: current code language does not match the hidden test language "
                f"({snapshot[0]} vs {language})."
            )
        code_snapshot = snapshot[1] if snapshot is not None else (exercise.starter_code or "")
        if not code_snapshot.strip():
            return "Error: no code snapshot is available to test yet."

        try:
            run = await HiddenTestExecutor(
                runner=self._runner,
                evidence_repo=self._evidence_repo,
            ).run(
                HiddenTestRequest(
                    conv_id=conv_id,
                    exercise_id=exercise.id,
                    user_id=user_id,
                    code_snapshot=code_snapshot,
                    test_code=exercise.hidden_tests or "",
                    language=language,
                )
            )
        except Exception as exc:
            logger.exception("hidden test tool failed for %s", conv_id)
            return f"Error: failed to run hidden tests — {exc}"
        return format_hidden_test_result(run)

    # ---- Student reply handling --------------------------------------------

    async def _handle_student_reply(
        self,
        conv_id: str,
        raw: str,
        stream: _ReplyStream | None = None,
        ts: str | None = None,
    ) -> None:
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("student reply was not valid JSON on %s; raw=%r", conv_id, raw)
            parsed = {"response_message": raw, "code": {"language": "none"}}

        message_body = parsed.get("response_message", "")
        # When the message streamed, chat_done replaces the final chat_message.
        streamed = stream is not None and await stream.end(ts=ts)
        if message_body and not streamed:
            await self._broadcast(
                conv_id,
                ServerChatMessage(conv_id=conv_id, sender="Student", content=message_body),
            )

        code = parsed.get("code") or {}
        language = code.get("language", "none")
        if language in ("python", "bash"):
            await self._handle_code_emission(
                conv_id,
                language=language,
                content=code.get("content", "") or "",
                args=code.get("args", "") or "",
            )

    async def _handle_pair_reply(
        self,
        conv_id: str,
        mode: str,
        raw: str,
        stream: _ReplyStream | None = None,
        ts: str | None = None,
    ) -> None:
        # When the message streamed, chat_done replaces the final chat_message.
        streamed = stream is not None and await stream.end(ts=ts)
        if mode == "driver":
            if not streamed:
                await self._broadcast(
                    conv_id, ServerChatMessage(conv_id=conv_id, sender="Pair Coder", content=raw)
                )
            return
        # navigator mode: same JSON parsing as student
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("pair_coder driver reply was not valid JSON on %s; raw=%r", conv_id, raw)
            parsed = {"response_message": raw, "code": {"language": "none"}}

        message_body = parsed.get("response_message", "")
        if message_body and not streamed:
            await self._broadcast(
                conv_id, ServerChatMessage(conv_id=conv_id, sender="Pair Coder", content=message_body)
            )

        code = parsed.get("code") or {}
        language = code.get("language", "none")
        if language in ("python", "bash"):
            await self._handle_code_emission(
                conv_id,
                language=language,
                content=code.get("content", "") or "",
                args=code.get("args", "") or "",
            )

    async def _handle_code_emission(
        self, conv_id: str, *, language: str, content: str, args: str
    ) -> None:
        filename = "solution.py" if language == "python" else "solution.sh"
        prior = self._code_state.get(conv_id)
        self._code_state[conv_id] = (language, content)
        await self._repo.save_code_snapshot(conv_id, language, content)

        if prior is not None and prior[0] == language and prior[1] != content:
            await self._broadcast(
                conv_id,
                DiffUpdate(
                    filename=filename,
                    language=language,
                    old_content=prior[1],
                    new_content=content,
                ),
            )

        await self._broadcast(
            conv_id, CodeUpdate(filename=filename, language=language, content=content)
        )

        result = await self._runner.run(content, language, args)
        if result.exit_code != 0 and "code runner busy" in result.stderr:
            await self._broadcast(
                conv_id,
                SystemMessage(
                    content="The code runner is currently busy. Please try again in a moment."
                ),
            )
            return
        interpreter = "python3" if language == "python" else "bash"
        stdin_line = f"{interpreter} {filename} {args}".rstrip()
        lines = [TerminalLine(stream="stdin", text=stdin_line)]
        if result.stdout:
            lines.append(TerminalLine(stream="stdout", text=result.stdout))
        if result.stderr:
            lines.append(TerminalLine(stream="stderr", text=result.stderr))
        await self._broadcast(conv_id, TerminalOutput(lines=lines))

    # ---- Auto-title --------------------------------------------------------

    async def _generate_auto_title(
        self,
        conv_id: str,
        messages: list[Message],
        *,
        numeric_user_id: int | None = None,
    ) -> None:
        try:
            convo = "\n".join(f"{m.role.upper()}: {m.content}" for m in messages)
            history = [
                {
                    "role": "user",
                    "content": f"Conversation:\n{convo}\n\nSummarize the main topic discussed in 5 words or fewer. "
                        "A reader of your summary should understand what was discussed. Reply with only the title, no punctuation."
                }
            ]
            system = "You are a helpful assistant."
            title = await self._llm.complete(
                system=system,
                messages=history,
                label="auto_title",
                user_id=numeric_user_id,
            )
            stripped = title.strip()
            if stripped:
                await self._repo.set_conversation_title(conv_id, stripped)
            else:
                logger.warning("auto-title returned empty string for %s", conv_id)
        except Exception:
            logger.exception("auto-title generation failed for %s", conv_id)

    # ---- Auto-greeting -----------------------------------------------------

    async def _claim_auto_greeting(self, conv_id: str, greeting: str) -> bool:
        """Atomically seed the hidden greeting turn; False if another fire won.

        Falls back to a plain append for repositories (test fakes) that do not
        implement ``append_message_if_absent``.
        """
        append_if_absent = getattr(self._repo, "append_message_if_absent", None)
        if append_if_absent is None:
            await self._repo.append_message(conv_id, "user", greeting, hidden=True)
            return True
        return await append_if_absent(conv_id, "user", greeting, hidden=True) is not None

    async def _send_auto_greeting(self, conv_id: str) -> None:
        greeting = "Hi, how can I help?"
        if not await self._claim_auto_greeting(conv_id, greeting):
            return
        persona = self._personas.resolve(conv_id)
        exercise = self._session_exercise.get(conv_id)
        topic_index = self._session_topic_index.get(conv_id)
        system = self._prompts.render(persona.prompt_template, topics=format_topics(exercise, topic_index))
        if exercise and exercise.manager_prompt:
            system += "\n\n" + _manager_prompt_block(exercise.manager_prompt)
        try:
            raw = await self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                output_config=STUDENT_OUTPUT_CONFIG,
                model=await self._model_for("student_model"),
                cache=True,
                user_id=self._session_numeric_user_id.get(conv_id),
                label="student",
            )
        except MaxTokensExceededError:
            logger.warning("auto-greeting truncated for %s; skipping", conv_id)
            return
        await self._repo.append_message(conv_id, "assistant", raw)
        await self._handle_student_reply(conv_id, raw)

    async def _send_auto_pair_greeting(self, conv_id: str) -> None:
        greeting = "Hi."
        if not await self._claim_auto_greeting(conv_id, greeting):
            return
        exercise = self._session_exercise.get(conv_id)
        mode = (exercise.mode or "driver") if exercise else "driver"
        focus = (exercise.focus or "medium") if exercise else "medium"
        persona = build_pair_coder_persona(mode)
        system = self._prompts.render(
            persona.prompt_template,
            focus=focus,
            exercise_description=(exercise.description or "") if exercise else "",
            manager_prompt=_manager_prompt_block(exercise.manager_prompt or "") if exercise else "",
            starter_code=(exercise.starter_code or "") if exercise else "",
        )
        try:
            raw = await self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                output_config=PAIR_OUTPUT_CONFIG if mode == "navigator" else None,
                model=await self._model_for("pair_coder_model"),
                cache=True,
                user_id=self._session_numeric_user_id.get(conv_id),
                label="pair_coder",
            )
        except MaxTokensExceededError:
            logger.warning("pair auto-greeting truncated for %s; skipping", conv_id)
            return
        await self._repo.append_message(conv_id, "assistant", raw)
        await self._handle_pair_reply(conv_id, mode, raw)

    def _render_broken_code_system(self, conv_id: str) -> str:
        exercise = self._session_exercise.get(conv_id)
        manager_block = ""
        if exercise is not None:
            combined = "\n\n".join(
                part for part in [
                    exercise.manager_prompt or "",
                    _criteria_block(exercise),
                ] if part
            )
            manager_block = _manager_prompt_block(combined)
        return self._prompts.render(
            "broken_code_persona",
            exercise_description=(exercise.description or "") if exercise else "",
            starter_code=(exercise.starter_code or "") if exercise else "",
            language=(exercise.starter_code_language or "python") if exercise else "python",
            manager_prompt=manager_block,
        )

    async def _send_auto_broken_code_greeting(self, conv_id: str) -> None:
        greeting = "Hi."
        if not await self._claim_auto_greeting(conv_id, greeting):
            return
        system = self._render_broken_code_system(conv_id)
        try:
            reply = await self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                model=await self._model_for("broken_code_model"),
                cache=True,
                user_id=self._session_numeric_user_id.get(conv_id),
                label="broken_code",
            )
        except MaxTokensExceededError:
            logger.warning("broken-code auto-greeting truncated for %s; skipping", conv_id)
            return
        await self._repo.append_message(conv_id, "assistant", reply)
        await self._broadcast(
            conv_id,
            ServerChatMessage(conv_id=conv_id, sender="Debugging Coach", content=reply),
        )

    async def _send_auto_mentor_greeting(self, conv_id: str) -> None:
        preferred_name = self._session_preferred_name.get(conv_id)
        if preferred_name:
            greeting = (
                "This is an automatic first user turn. Do not reference its specific language, "
                "but use it to structure the tone and content of your response.\n\n"
                "Hello, we haven't met. Please introduce yourself. I'm not sure where to start."
            )
        else:
            greeting = (
                "This is an automatic first user turn. Do not reference its specific language, "
                "but use it to structure the tone and content of your response.\n\n"
                "Hello, we haven't met. Please introduce yourself and ask for my name. "
                "I'm not sure where to start."
            )
        if not await self._claim_auto_greeting(conv_id, greeting):
            return
        persona = self._personas.resolve(conv_id)
        personality_block = await self._load_personality_block()
        name_block = (
            f"You are speaking with {preferred_name}. Use their name in your opening greeting and very sparingly thereafter — only when it adds warmth in a moment of encouragement or reassurance. Do not use their name in every response."
            if preferred_name
            else (
                "You do not yet know this student's preferred name. "
                "If it comes up naturally, ask how they'd like to be addressed and call "
                "set_student_name immediately when they tell you."
            )
        )
        system = self._prompts.render(
            persona.prompt_template,
            personality_description=personality_block,
            student_name_block=name_block,
        )
        async def _tool_executor(tool_name: str, tool_input: dict) -> str:
            if tool_name == "set_student_name":
                name = tool_input.get("name", "").strip()
                numeric_uid = self._session_numeric_user_id.get(conv_id)
                if name and self._user_repo and numeric_uid is not None:
                    try:
                        await self._user_repo.update_preferred_name(numeric_uid, name)
                        self._session_preferred_name[conv_id] = name
                    except Exception as exc:
                        return f"Error: {exc}"
                return f"Name set to {name}." if name else "Error: name cannot be empty."
            return "Error: unknown tool."

        try:
            reply = await self._llm.complete_with_tools(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                tools=[SET_STUDENT_NAME_TOOL],
                tool_executor=_tool_executor,
                model=await self._model_for("mentor_model"),
                cache=True,
                user_id=self._session_numeric_user_id.get(conv_id),
                label="mentor_standalone",
            )
        except MaxTokensExceededError:
            logger.warning("mentor auto-greeting truncated for %s; skipping", conv_id)
            return
        await self._repo.append_message(conv_id, "assistant", reply)
        await self._broadcast(
            conv_id,
            ServerChatMessage(conv_id=conv_id, sender="Mentor", content=reply),
        )

    # ---- Mentor transcript ---------------------------------------------

    async def _render_student_transcript(self, mentor_conv_id: str) -> str:
        session = await self._repo.get_session(mentor_conv_id)
        parent_id = session.parent_conv_id if session else None
        if not parent_id:
            return _EMPTY_TRANSCRIPT
        messages = await self._repo.list_messages(parent_id)
        if not messages:
            return _EMPTY_TRANSCRIPT
        return _format_transcript(messages)

    async def _build_popup_exercise_context(self, conv_id: str) -> str:
        """Build the scoped exercise context injected into popup mentor prompts."""
        session = await self._repo.get_session(conv_id)
        if session is None or session.parent_conv_id is None:
            return "<exercise_context/>"
        parent = await self._repo.get_session(session.parent_conv_id)
        if parent is None or parent.exercise_id is None:
            return "<exercise_context/>"
        if self._exercise_repo is None or self._course_repo is None:
            return "<exercise_context/>"
        exercise = await self._exercise_repo.get(parent.exercise_id)
        if exercise is None or exercise.course_run_id is None:
            return "<exercise_context/>"

        try:
            raw_slugs = json.loads(exercise.objective_ids_json or "[]")
        except (TypeError, json.JSONDecodeError):
            raw_slugs = []
        objective_slugs = [
            str(slug).strip()
            for slug in raw_slugs
            if str(slug).strip()
        ] if isinstance(raw_slugs, list) else []

        objective_blocks: list[str] = []
        for slug in objective_slugs:
            objective = await self._course_repo.get_objective_by_slug(
                exercise.course_run_id,
                slug,
            )
            if objective is None:
                continue

            criteria = await self._course_repo.list_criteria_for_objective(objective.id)
            visible_criteria = [criterion for criterion in criteria if criterion.visible_to_persona]
            visible_criterion_ids = {criterion.id for criterion in visible_criteria}
            criteria_by_id = {criterion.id: criterion for criterion in visible_criteria}

            criteria_xml = "".join(
                f'    <criterion position="{criterion.position}">'
                f"{_xml_escape(criterion.label)}</criterion>\n"
                for criterion in visible_criteria
            )

            summaries = await self._course_repo.list_summaries_for_objective(objective.id)
            summaries_xml_parts: list[str] = []
            material_slugs: dict[int, str] = {}
            for summary in summaries:
                if (
                    summary.criterion_id is not None
                    and summary.criterion_id not in visible_criterion_ids
                ):
                    continue
                if summary.source_material_id not in material_slugs:
                    material = await self._course_repo.get_material(summary.source_material_id)
                    if material is not None:
                        material_slugs[summary.source_material_id] = material.slug
                criterion_position = (
                    criteria_by_id[summary.criterion_id].position
                    if summary.criterion_id is not None
                    else None
                )
                attrs = [
                    f'source_material_slug="{_xml_escape(material_slugs.get(summary.source_material_id, ""))}"',
                ]
                if criterion_position is not None:
                    attrs.append(f'criterion_position="{criterion_position}"')
                if summary.source_anchor:
                    attrs.append(f'source_anchor="{_xml_escape(summary.source_anchor)}"')
                if summary.support_status:
                    attrs.append(f'support_status="{_xml_escape(summary.support_status)}"')
                summaries_xml_parts.append(
                    f"      <summary {' '.join(attrs)}>"
                    f"{_xml_escape(truncate_summary_body(summary.summary_body))}"
                    f"</summary>\n"
                )
            summaries_xml = "".join(summaries_xml_parts)

            objective_blocks.append(
                f'  <objective slug="{_xml_escape(slug)}" '
                f'label="{_xml_escape(objective.label)}">\n'
                f"    <description>{_xml_escape(objective.description or '')}</description>\n"
                f"{criteria_xml}"
                f"    <material_summaries>\n{summaries_xml}    </material_summaries>\n"
                f"  </objective>\n"
            )

        targeted = "".join(objective_blocks) if objective_blocks else "  <none/>\n"
        session_intent = exercise.description or ""
        if not session_intent:
            try:
                ta_topics = json.loads(exercise.ta_topics_json or "[]")
            except (TypeError, json.JSONDecodeError):
                ta_topics = []
            if isinstance(ta_topics, list) and ta_topics:
                first_topic = ta_topics[0]
                if isinstance(first_topic, dict):
                    session_intent = str(first_topic.get("question") or "")

        return (
            f'<exercise_context exercise_id="{exercise.id}" '
            f'kind="{_xml_escape(exercise.kind)}" '
            f'title="{_xml_escape(exercise.title)}">\n'
            f"  <session_intent>{_xml_escape(session_intent)}</session_intent>\n"
            f"  <targeted_objectives>\n{targeted}  </targeted_objectives>\n"
            f"</exercise_context>"
        )

    # ---- Helpers -----------------------------------------------------------

    async def _active_assignment_for_student(
        self,
    ) -> "tuple[object, bool] | None":
        """Return (assignment, is_pre_due) for the soonest-due released assignment, or None.

        Released = release_at <= now.  is_pre_due = now < due_at.

        # TODO: when enrollment is modeled, look up the student's enrolled run
        #       instead of using the first available course run.
        """
        if self._course_repo is None:
            return None
        now = datetime.now(timezone.utc)
        runs = await self._course_repo.list_runs()
        if not runs:
            return None
        course_run_id = runs[0].id  # TODO: use enrollment to determine correct run
        assignments = await self._course_repo.list_assignments(course_run_id)
        released: list = []
        for assignment in assignments:
            if not assignment.release_at:
                continue
            try:
                release_at = datetime.fromisoformat(assignment.release_at)
            except (ValueError, AttributeError):
                continue
            if release_at > now:
                continue
            is_pre_due = True
            if assignment.due_at:
                try:
                    due_at = datetime.fromisoformat(assignment.due_at)
                    is_pre_due = now < due_at
                except (ValueError, AttributeError):
                    pass
            released.append((assignment, is_pre_due))
        if not released:
            return None
        # Soonest due date first; undated assignments sort last (a bare "" key
        # would put them before every ISO date and shadow dated work).
        released.sort(key=lambda x: (x[0].due_at is None, x[0].due_at or ""))
        return released[0]

    async def _load_personality_block(self) -> str:
        personality = "warm"
        if self._config_repo is not None:
            personality = await self._config_repo.get("mentor_personality") or "warm"
        if personality not in {"warm", "formal", "socratic", "mentor"}:
            personality = "warm"
        personalities_dir = self._prompts.prompts_dir / "personalities"
        path = personalities_dir / f"{personality}.md"
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            logger.warning("personality file not found for %r, falling back to warm", personality)
            return (personalities_dir / "warm.md").read_text(encoding="utf-8")

    async def _lookup_manager_students(self, tool_input: dict[str, Any]) -> str:
        service = self._manager_analytics_service
        if service is None:
            return "Error: manager analytics service is not available."
        query = str(tool_input.get("query", "")).strip()
        if not query:
            return "Error: query is required."
        overview = await service.get_overview()
        known_ids = {
            str(item["user_id"])
            for item in overview.get("high_repeat_mentor_users", [])
            if item.get("user_id") is not None
        }
        for item in overview.get("completed_followed_by_persistent_confusion", []):
            user_id = item.get("user_id")
            if user_id is not None:
                known_ids.add(str(user_id))

        if self._user_repo is None:
            return "Error: user repository is not available."
        needle = query.lower()
        users: list[Any]
        if hasattr(self._user_repo, "_conn"):
            async with self._user_repo._conn.execute(  # noqa: SLF001
                "SELECT id, username, role, preferred_name FROM users ORDER BY id"
            ) as cur:
                rows = await cur.fetchall()
            users = [
                {
                    "id": row[0],
                    "username": row[1],
                    "role": row[2],
                    "preferred_name": row[3],
                }
                for row in rows
            ]
        else:
            users = await self._user_repo.list_users()
        matches = []
        for user in users:
            user_id = str(user["id"] if isinstance(user, dict) else user.id)
            username = user["username"] if isinstance(user, dict) else user.username
            role = user["role"] if isinstance(user, dict) else user.role
            preferred_name = (
                user["preferred_name"] if isinstance(user, dict) else getattr(user, "preferred_name", None)
            )
            if role != "user":
                continue
            haystacks = [user_id, username.lower()]
            if preferred_name:
                haystacks.append(preferred_name.lower())
            if needle in haystacks[0] or any(needle in h for h in haystacks[1:]):
                matches.append(
                    {
                        "id": user_id,
                        "username": username,
                        "preferred_name": preferred_name,
                    }
                )

        if not matches:
            return f'No students matched "{query}".'

        lines = [f'Student matches for "{query}":']
        for user in matches[:10]:
            lines.append(
                f"- user_id: {user['id']}; username: {user['username']}; preferred_name: {user['preferred_name'] or 'None'}"
            )
            if str(user["id"]) not in known_ids:
                lines.append("  Analytics note: no manager analytics summary was found yet.")
        return "\n".join(lines)

    @staticmethod
    def _format_manager_cohort_overview(payload: dict[str, Any]) -> str:
        totals = payload.get("totals", {})
        lines = [
            "Cohort overview",
            f"- sessions: {totals.get('session_count', 0)}",
            f"- students: {totals.get('student_count', 0)}",
            f"- exercises: {totals.get('exercise_count', 0)}",
            f"- flagged concerns: {totals.get('concern_count', 0)}",
        ]
        missed = payload.get("most_missed_topics", [])
        if missed:
            lines.append("Most missed topics:")
            for item in missed[:5]:
                link = item.get("evidence_link")
                link_text = f" Evidence: [Session summary]({link})" if link else ""
                lines.append(
                    f"- {item.get('topic')}: {item.get('session_count', 0)} sessions, {item.get('user_count', 0)} students.{link_text}"
                )
        progress = payload.get("topic_progress", [])
        if progress:
            lines.append("Topic progress:")
            for item in progress[:5]:
                lines.append(
                    f"- {item.get('topic')}: improved={item.get('improved_count', 0)}, "
                    f"mastered={item.get('mastered_count', 0)}, students={item.get('student_count', 0)}. "
                    f"Cite: [Session summary]({item.get('evidence_link')})"
                )
        objectives = payload.get("objectives", {})
        if isinstance(objectives, dict):
            distribution = objectives.get("mastery_distribution", [])
            if distribution:
                lines.append("Objective mastery distribution:")
                for item in distribution[:8]:
                    lines.append(
                        f"- {item.get('objective_slug')}: mastered={item.get('mastered_count', 0)}, "
                        f"misconception={item.get('misconception_count', 0)}, "
                        f"students={item.get('student_count', 0)}. "
                        f"Cite: [Evidence]({item.get('evidence_link')})"
                    )
            completion = objectives.get("exercise_completion_vs_mastery", [])
            if completion:
                lines.append("Completion versus mastery:")
                for item in completion[:5]:
                    lines.append(
                        f"- {item.get('exercise_title') or item.get('exercise_id')}: "
                        f"completed={item.get('completed_count', 0)}, "
                        f"mastered_students={item.get('mastered_student_count', 0)}, "
                        f"completed_without_mastery={item.get('completed_without_mastery_count', 0)}. "
                        f"Cite: [Evidence]({item.get('evidence_link')})"
                    )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_student_search(payload: dict[str, Any]) -> str:
        items = payload.get("items", [])
        if not items:
            return "No students matched the requested filters."
        lines = ["Student search results:"]
        for item in items[:20]:
            topics = item.get("topics", [])
            topic_text = ", ".join(
                f"{topic.get('topic')}={topic.get('current_state')} ({topic.get('trend')})"
                for topic in topics[:5]
                if isinstance(topic, dict)
            ) or "no tracked topics"
            lines.append(
                f"- user_id: {item.get('user_id')}; username: {item.get('username')}; "
                f"preferred_name: {item.get('preferred_name') or 'None'}; "
                f"active_concerns={item.get('active_concern_count', 0)}; topics: {topic_text}. "
                f"Summary: {item.get('manager_profile_summary') or 'No manager profile summary yet.'}"
            )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_student_overview(payload: dict[str, Any]) -> str:
        lines = [
            f"Student overview for user_id {payload.get('user_id')}",
            f"- username: {payload.get('username')}",
            f"- preferred name: {payload.get('preferred_name') or 'None'}",
            f"- manager profile summary: {payload.get('manager_profile_summary') or 'None'}",
            f"- mentor sessions: {payload.get('mentor_session_count', 0)}",
            f"- high repeat mentor: {payload.get('high_repeat_mentor')}",
        ]
        manager_profile = payload.get("manager_profile")
        objective_states = payload.get("objective_states", [])
        if objective_states:
            lines.append("Objective states:")
            for item in objective_states[:10]:
                assistance = item.get("assistance_context")
                assistance_text = f", assistance_context={assistance}" if assistance else ""
                lines.append(
                    f"- {item.get('objective_slug')}: state={item.get('current_status')}, "
                    f"trend={item.get('trend')}{assistance_text}. Cite: [Evidence]({item.get('evidence_link')})"
                )
        if isinstance(manager_profile, dict):
            topics = manager_profile.get("topics", [])
            if topics:
                lines.append("Current topic states:")
                for item in topics[:10]:
                    if isinstance(item, dict):
                        lines.append(
                            f"- {item.get('topic')}: state={item.get('current_state')}, trend={item.get('trend')}, "
                            f"latest_conv_id={item.get('latest_conv_id')}"
                        )
            recommendations = manager_profile.get("support_recommendations", [])
            if recommendations:
                lines.append("Support recommendations:")
                for item in recommendations[:5]:
                    if isinstance(item, dict):
                        lines.append(f"- {item.get('topic') or 'general'}: {item.get('recommendation')}")
        active = payload.get("active_concerns", [])
        reduced = payload.get("reduced_concerns", [])
        if active:
            lines.append("Active concerns:")
            for item in active[:10]:
                lines.append(
                    f"- category={item.get('category')}, topic={item.get('topic') or 'None'}, "
                    f"severity={item.get('severity')}. Cite: [Transcript]({item.get('evidence_link')})"
                )
        if reduced:
            lines.append("Reduced concerns:")
            for item in reduced[:10]:
                lines.append(
                    f"- category={item.get('category')}, topic={item.get('topic') or 'None'}, "
                    f"severity={item.get('severity')}. Cite: [Transcript]({item.get('evidence_link')})"
                )
        exercises = payload.get("exercises", [])
        if exercises:
            lines.append("Exercises:")
            for item in exercises[:10]:
                lines.append(
                    f"- {item.get('title')} (exercise_id {item.get('exercise_id')}): "
                    f"status={item.get('latest_status')}, effectiveness={item.get('latest_effectiveness')}, "
                    f"topics={', '.join(item.get('difficulty_topics', [])) or 'none'}. "
                    f"Cite: [{item.get('title')} evidence]({item.get('evidence_link')})"
                )
        confusion = payload.get("completed_followed_by_persistent_confusion", [])
        if confusion:
            lines.append("Completed followed by persistent confusion:")
            for item in confusion[:10]:
                lines.append(
                    f"- exercise_id {item.get('exercise_id')}; topics={', '.join(item.get('topics', [])) or 'none'}; "
                    f"summary: [Session summary]({item.get('summary_link')})"
                )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_exercise_overview(payload: dict[str, Any]) -> str:
        lines = [
            f"Exercise overview for exercise_id {payload.get('exercise_id')}",
            f"- title: {payload.get('title')}",
            f"- description: {payload.get('description') or 'None'}",
            f"- outcome counts: {payload.get('outcome_counts')}",
            f"- popup usage: sessions={payload.get('popup_session_count', 0)}, "
            f"students={payload.get('popup_user_count', 0)}",
        ]
        students = payload.get("students", [])
        if students:
            lines.append("Students:")
            for item in students[:10]:
                lines.append(
                    f"- user_id {item.get('user_id')} ({item.get('username') or 'unknown'}): "
                    f"status={item.get('latest_status')}, effectiveness={item.get('latest_effectiveness')}, "
                    f"persistent_confusion={item.get('persistent_confusion')}. "
                    f"Cite: [Session summary]({item.get('evidence_link')})"
                )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_concerns(payload: dict[str, Any]) -> str:
        items = payload.get("items", [])
        if not items:
            return "No evidence-backed concern flags were found."
        lines = ["Flagged concerns:"]
        for item in items[:20]:
            lines.append(
                f"- user_id {item.get('user_id')} ({item.get('username') or 'unknown'}), "
                f"status={item.get('status', 'active')}, category={item.get('category')}, "
                f"topic={item.get('topic') or 'None'}, severity={item.get('severity')}. "
                f"Evidence excerpt: {item.get('evidence_excerpt')}. "
                f"Cite: [Transcript]({item.get('evidence_link')})"
            )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_topic_overview(payload: dict[str, Any]) -> str:
        lines = [
            f"Topic overview: {payload.get('topic')}",
            f"- sessions: {payload.get('session_count', 0)}",
            f"- students: {payload.get('student_count', 0)}",
        ]
        progress = payload.get("progress", [])
        if progress:
            for item in progress[:5]:
                lines.append(
                    f"- {item.get('topic')}: improved={item.get('improved_count', 0)}, "
                    f"mastered={item.get('mastered_count', 0)}, worsened={item.get('worsened_count', 0)}. "
                    f"Cite: [Session summary]({item.get('evidence_link')})"
                )
        students = payload.get("students", [])
        if students:
            lines.append("Students:")
            for item in students[:20]:
                lines.append(
                    f"- {item.get('user_id')} ({item.get('username') or 'unknown'}): "
                    f"status={item.get('latest_status')}, effectiveness={item.get('latest_effectiveness')}. "
                    f"Cite: [Session summary]({item.get('evidence_link')})"
                )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_exercise_effectiveness(payload: dict[str, Any]) -> str:
        objective_reports = payload.get("objectives", {})
        structured = (
            objective_reports.get("exercise_completion_vs_mastery", [])
            if isinstance(objective_reports, dict)
            else []
        )
        if structured:
            lines = ["Exercise completion versus objective mastery:"]
            for item in structured[:10]:
                title = item.get("exercise_title") or f"exercise {item.get('exercise_id')}"
                lines.append(
                    f"- {title} (exercise_id {item.get('exercise_id')}): "
                    f"completed={item.get('completed_count', 0)}, "
                    f"mastered_students={item.get('mastered_student_count', 0)}, "
                    f"completed_without_mastery={item.get('completed_without_mastery_count', 0)}, "
                    f"popup_sessions={item.get('popup_session_count', 0)}, "
                    f"popup_students={item.get('popup_user_count', 0)}. "
                    f"Cite: [Evidence]({item.get('evidence_link')})"
                )
            return "\n".join(lines)
        items = payload.get("exercise_effectiveness", [])
        if not items:
            return "No exercise effectiveness analytics are available yet."
        lines = ["Exercise effectiveness rankings:"]
        for item in items[:10]:
            title = item.get("title") or f"exercise {item.get('exercise_id')}"
            lines.append(
                f"- {title} "
                f"(exercise_id {item.get('exercise_id')}): sessions={item.get('session_count', 0)}, "
                f"popup_sessions={item.get('popup_session_count', 0)}, "
                f"popup_students={item.get('popup_user_count', 0)}, "
                f"completion_rate={item.get('completion_rate', 0):.2f}, "
                f"improvement_rate={item.get('improvement_rate', 0):.2f}, "
                f"mastery_rate={item.get('mastery_rate', 0):.2f}. "
                f"Cite: [Session summary]({item.get('evidence_link')})"
            )
        return "\n".join(lines)

    @staticmethod
    def _format_manager_conversation_evidence(payload: dict[str, Any]) -> str:
        links = payload.get("links", {})
        transcript_messages = payload.get("transcript_messages", [])
        evidence_events = payload.get("evidence_events", [])
        excerpt = transcript_messages[0]["content"] if transcript_messages else "No visible transcript messages."
        lines = [
            f"Conversation evidence for {payload.get('conv_id')}",
            f"- user_id: {payload.get('user_id')}",
            f"- session kind: {payload.get('session_kind')}",
            f"- transcript excerpt: {excerpt}",
        ]
        if evidence_events:
            lines.append("Learning evidence events:")
            for event in evidence_events[:8]:
                lines.append(
                    f"- objective_id={event.get('objective_id')}, status={event.get('status')}, "
                    f"confidence={event.get('confidence')}, "
                    f"assistance_context={event.get('assistance_context') or 'None'}. "
                    f"Evidence excerpt: {event.get('evidence_excerpt')}"
                )
        lines.append(
            f"- Links: [Transcript]({links.get('transcript')}) | "
            f"[Session summary]({links.get('summary')})"
        )
        return "\n".join(lines)

    async def _broadcast(self, conv_id: str, msg: BaseModel) -> None:
        await self._conns.broadcast(conv_id, msg.model_dump())


_TERMINAL_OUTPUT_RE = re.compile(r'\[TERMINAL OUTPUT\]\n```\n.*?```\n\n?', re.DOTALL)


def _display_content(kind: str, msg: Message) -> str:
    """For student/pair_coder assistant turns stored as JSON, surface only response_message."""
    if kind in ("student", "pair_coder") and msg.role == "assistant":
        try:
            return json.loads(msg.content).get("response_message", msg.content)
        except (json.JSONDecodeError, AttributeError):
            return msg.content
    if msg.role == "user":
        return _TERMINAL_OUTPUT_RE.sub('', msg.content)
    return msg.content


def _format_transcript(messages: list[Message]) -> str:
    blocks: list[str] = []
    for m in messages:
        if m.hidden:
            continue
        if m.role == "user":
            blocks.append(f"**Teaching Assistant:** {m.content}")
        elif m.role == "assistant":
            body = _display_content("student", m)
            blocks.append(f"**Student:** {body}")
    return "\n\n".join(blocks) if blocks else _EMPTY_TRANSCRIPT
