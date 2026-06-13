"""Manager-assistant tools: read-only cohort analytics + draft course authoring.

Holds the tool-schema constants, the payload→text formatters (which render the
``ManagerAnalyticsService`` payloads for the LLM), and ``ManagerToolExecutor``.
"""

from __future__ import annotations

from dataclasses import asdict
import json
import logging
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ...course.objective_extraction_service import (
    ObjectiveExtractionAlreadyRunning,
    ObjectiveExtractionService,
)
from ...storage.course_repository import CourseRepository

if TYPE_CHECKING:
    from ...manager.analytics_service import ManagerAnalyticsService

logger = logging.getLogger(__name__)


# ---- Tool schemas ----------------------------------------------------------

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

# Cohort-analytics tools dispatched through ManagerAnalyticsService.
_ANALYTICS_TOOLS = [
    GET_COHORT_OVERVIEW_TOOL,
    SEARCH_STUDENTS_TOOL,
    LOOKUP_STUDENT_TOOL,
    GET_STUDENT_OVERVIEW_TOOL,
    GET_EXERCISE_OVERVIEW_TOOL,
    GET_FLAGGED_CONCERNS_TOOL,
    GET_TOPIC_OVERVIEW_TOOL,
    GET_EXERCISE_EFFECTIVENESS_TOOL,
    GET_CONVERSATION_EVIDENCE_TOOL,
]

# Draft course-authoring tools dispatched through CourseRepository.
_COURSE_TOOLS = [
    LIST_COURSE_RUNS_TOOL,
    GET_COURSE_RUN_TOOL,
    CREATE_COURSE_MODULE_DRAFT_TOOL,
    DRAFT_COURSE_MATERIAL_TOOL,
    TRIGGER_OBJECTIVE_EXTRACTION_TOOL,
    LIST_OBJECTIVE_CANDIDATES_TOOL,
    DRAFT_TA_TOPIC_SPECS_TOOL,
]

_COURSE_TOOL_NAMES = {tool["name"] for tool in _COURSE_TOOLS}

MANAGER_ASSISTANT_TOOLS: list[dict] = _ANALYTICS_TOOLS + _COURSE_TOOLS


# ---- Payload formatters ----------------------------------------------------


def format_cohort_overview(payload: dict[str, Any]) -> str:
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


def format_student_search(payload: dict[str, Any]) -> str:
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


def format_student_overview(payload: dict[str, Any]) -> str:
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


def format_exercise_overview(payload: dict[str, Any]) -> str:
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


def format_concerns(payload: dict[str, Any]) -> str:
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


def format_topic_overview(payload: dict[str, Any]) -> str:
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


def format_exercise_effectiveness(payload: dict[str, Any]) -> str:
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


def format_conversation_evidence(payload: dict[str, Any]) -> str:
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


# ---- Executor --------------------------------------------------------------


class ManagerToolExecutor:
    """Runs the manager-assistant analytics + draft-authoring tools."""

    def __init__(
        self,
        *,
        analytics_service: "ManagerAnalyticsService | None",
        course_repo: CourseRepository | None,
        objective_extraction_service: ObjectiveExtractionService | None,
        user_repo: Any | None,
    ) -> None:
        self._analytics_service = analytics_service
        self._course_repo = course_repo
        self._objective_extraction_service = objective_extraction_service
        self._user_repo = user_repo

    async def execute(self, tool_name: str, tool_input: dict) -> str:
        if tool_name in _COURSE_TOOL_NAMES:
            return await self.execute_course_tool(tool_name, tool_input)
        service = self._analytics_service
        if service is None:
            return "Error: manager analytics service is not available."
        try:
            if tool_name == "get_cohort_overview":
                overview = await service.get_overview()
                return format_cohort_overview(overview)
            if tool_name == "search_students":
                result = await service.search_students(
                    query=tool_input.get("query"),
                    topic=tool_input.get("topic"),
                    topic_state=tool_input.get("topic_state"),
                    trend=tool_input.get("trend"),
                    concern_status=tool_input.get("concern_status"),
                    limit=int(tool_input.get("limit", 20)),
                )
                return format_student_search(result)
            if tool_name == "lookup_student":
                if hasattr(service, "search_students"):
                    result = await service.search_students(query=str(tool_input.get("query", "")).strip())
                    return format_student_search(result)
                return await self._lookup_students(tool_input)
            if tool_name == "get_student_overview":
                student = await service.get_student_detail(str(tool_input.get("user_id", "")).strip())
                return format_student_overview(student)
            if tool_name == "get_exercise_overview":
                exercise_id = int(tool_input.get("exercise_id"))
                exercise = await service.get_exercise_detail(exercise_id)
                return format_exercise_overview(exercise)
            if tool_name == "get_flagged_concerns":
                concerns = await service.get_concerns(str(tool_input.get("status", "active")))
                return format_concerns(concerns)
            if tool_name == "get_topic_overview":
                topic = await service.get_topic_detail(str(tool_input.get("topic", "")).strip())
                return format_topic_overview(topic)
            if tool_name == "get_exercise_effectiveness":
                overview = await service.get_overview()
                return format_exercise_effectiveness(overview)
            if tool_name == "get_conversation_evidence":
                conv = await service.get_evidence(str(tool_input.get("conv_id", "")).strip())
                return format_conversation_evidence(conv)
        except Exception as exc:
            logger.error("manager assistant tool %s failed: %s", tool_name, exc)
            return f"Error: failed to retrieve manager analytics data — {exc}"
        return "Error: unknown tool."

    async def execute_course_tool(self, tool_name: str, tool_input: dict) -> str:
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
                run = await self._course_run(tool_input)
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
                run = await self._course_run(tool_input)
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
                run = await self._course_run(tool_input)
                if run is None:
                    return "Error: course run not found."
                module_id = tool_input.get("module_id")
                candidates = await repo.list_objective_candidates(
                    course_run_id=run.id,
                    module_id=int(module_id) if module_id is not None else None,
                )
                return json.dumps([asdict(candidate) for candidate in candidates], indent=2, sort_keys=True)

            if tool_name == "draft_ta_topic_specs":
                run = await self._course_run(tool_input)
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

    async def _course_run(self, tool_input: dict):
        if self._course_repo is None:
            return None
        slug = str(tool_input.get("course_run_slug", "")).strip()
        if not slug:
            return None
        return await self._course_repo.get_run_by_slug(slug)

    async def _lookup_students(self, tool_input: dict[str, Any]) -> str:
        service = self._analytics_service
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
        users: list[Any] = await self._user_repo.list_users()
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
