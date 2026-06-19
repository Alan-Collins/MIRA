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
from ...manager.analytics_formatters import (
    format_cohort_overview,
    format_concerns,
    format_conversation_evidence,
    format_exercise_effectiveness,
    format_exercise_overview,
    format_student_overview,
    format_student_search,
    format_topic_overview,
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
                # Include reviewed concerns so the assistant can still surface ones the
                # manager has cleared from the UI (and report that they were reviewed).
                concerns = await service.get_concerns(
                    str(tool_input.get("status", "active")), include_reviewed=True
                )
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
                    manager_id = (
                        await self._user_repo.get_sole_manager_id()
                        if self._user_repo is not None
                        else None
                    )
                    candidates = await self._objective_extraction_service.extract_for_module(
                        course_run_slug=str(tool_input.get("course_run_slug", "")).strip(),
                        module_slug=str(tool_input.get("module_slug", "")).strip(),
                        triggered_by_user_id=manager_id,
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
