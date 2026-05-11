"""Pipeline: summarize a session transcript and merge it into learning profiles."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

from mira.llm.anthropic_client import AnthropicClient
from mira.personas.profile_screener import RESPONSE_OUTPUT_CONFIG as _SCREEN_OUTPUT_CONFIG
from mira.personas.prompt_loader import PromptLoader
from mira.storage.base import Message
from mira.storage.evidence_repository import EvidenceRepository, HiddenTestRun
from mira.storage.manager_analytics_repository import (
    ManagerConcernEventInput,
    ManagerAnalyticsRepository,
    ManagerConcernFlagInput,
)
from mira.storage.profile_repository import ProfileRepository

if TYPE_CHECKING:
    from mira.manager.profile_service import ManagerProfileService

logger = logging.getLogger(__name__)

_SUMMARIZE_MAX_TOKENS = 4096
_MERGE_MAX_TOKENS = 4096
_MANAGER_ANALYTICS_MAX_TOKENS = 2048

# Sentinel passed as the user turn to the summarization LLM calls.
_USER_TURN = "Generate the profile now."

_ELIGIBLE_MANAGER_ANALYTICS_KINDS = {"student", "pair_coder", "mentor_standalone"}

_SCENARIO_DESCRIPTIONS: dict[str, str] = {
    "student": (
        "The HUMAN USER is playing the role of a teaching assistant or explainer. "
        "The AI PERSONA is playing the role of a confused student asking questions. "
        "Even if the HUMAN USER's explanations contain errors, those are USER_ERRORs. "
        "Even if the AI PERSONA asks insightful questions or expresses skepticism, "
        "those are role-playing behaviors — not the AI's genuine understanding."
    ),
    "pair_coder": (
        "The HUMAN USER and the AI PERSONA are pair coding together. "
        "Errors made by the HUMAN USER are USER_ERRORs. "
        "Deliberate mistakes introduced by the AI PERSONA are PERSONA_ERRORs."
    ),
    "mentor_standalone": (
        "The HUMAN USER is a student receiving mentorship and guidance. "
        "The AI PERSONA is a genuine academic mentor — not playing a pedagogical "
        "role and not introducing deliberate errors. "
        "There are no PERSONA_ERRORs in mentor sessions."
    ),
}

_DEFAULT_SCENARIO_DESCRIPTION = (
    "The HUMAN USER is the student whose learning we are tracking. "
    "The AI PERSONA is playing a role in the exercise."
)


class Summarizer:
    def __init__(
        self,
        *,
        llm: AnthropicClient,
        profile_repo: ProfileRepository,
        prompts_dir: str | Path,
        manager_analytics_repo: ManagerAnalyticsRepository | None = None,
        manager_profile_service: "ManagerProfileService | None" = None,
        evidence_repo: EvidenceRepository | None = None,
    ) -> None:
        self._llm = llm
        self._profile_repo = profile_repo
        self._manager_analytics_repo = manager_analytics_repo
        self._manager_profile_service = manager_profile_service
        self._evidence_repo = evidence_repo
        self._loader = PromptLoader(prompts_dir)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def run_pipeline(self, conv_id: str, user_id: str, persona_name: str, messages: list[Message]) -> None:
        """Summarize *messages*, merge into per-persona profile, then rebuild unified profile."""

        # 1. Assign a session ID (1-based count for this user+persona pair).
        count = await self._profile_repo.count_persona_sessions(user_id, persona_name)
        session_id = f"{user_id}_{persona_name}_{count + 1}"

        # 2. Summarise the session transcript.
        scenario_description = _SCENARIO_DESCRIPTIONS.get(persona_name, _DEFAULT_SCENARIO_DESCRIPTION)
        is_mentor = persona_name == "mentor_standalone"
        summarize_template = "summarize_mentor_session" if is_mentor else "summarize_session"
        merge_template = "merge_mentor" if is_mentor else "merge_persona"
        session_summary = await self.summarize_session(
            messages=messages,
            persona_name=persona_name,
            session_id=session_id,
            scenario_description=scenario_description,
            template_name=summarize_template,
        )

        # 3. Persist the raw session summary.
        await self._profile_repo.save_session_summary(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_id=session_id,
            summary_text=session_summary,
        )

        await self._maybe_extract_manager_analytics(
            conv_id=conv_id,
            user_id=user_id,
            persona_name=persona_name,
            session_summary=session_summary,
            messages=messages,
        )

        # 4. Merge into per-persona profile.
        existing = await self._profile_repo.get_profile(user_id, persona_name)
        if existing is None:
            updated_persona_profile = session_summary
        else:
            earliest = await self._profile_repo.get_earliest_session_id(user_id, persona_name)
            updated_persona_profile = await self.merge_persona_profile(
                persona_name=persona_name,
                existing_profile=existing,
                new_session_summary=session_summary,
                earliest_session_id=earliest or session_id,
                most_recent_session_id=session_id,
                new_session_id=session_id,
                template_name=merge_template,
            )

        if await self._screen_profile(updated_persona_profile):
            await self._profile_repo.upsert_profile(user_id, persona_name, updated_persona_profile)
        else:
            logger.info(
                "persona profile update suppressed for user %s, persona %s", user_id, persona_name
            )

        # 5. Rebuild unified profile from all per-persona profiles.
        all_profiles = await self._profile_repo.get_all_persona_profiles(user_id)
        if all_profiles:
            unified = await self.merge_unified_profile(persona_profiles=all_profiles)
            if await self._screen_profile(unified):
                await self._profile_repo.upsert_profile(user_id, "unified", unified)
            else:
                logger.info("unified profile update suppressed for user %s", user_id)

    async def summarize_session(
        self,
        *,
        messages: list[Message],
        persona_name: str,
        session_id: str,
        scenario_description: str = _DEFAULT_SCENARIO_DESCRIPTION,
        template_name: str = "summarize_session",
    ) -> str:
        transcript = self._format_transcript(messages)
        system = self._loader.render(
            template_name,
            persona_name=persona_name,
            session_id=session_id,
            scenario_description=scenario_description,
            conversation=transcript,
        )
        return await self._llm.complete(
            system=system,
            messages=[{"role": "user", "content": _USER_TURN}],
            max_tokens=_SUMMARIZE_MAX_TOKENS,
            label="summarizer",
        )

    async def merge_persona_profile(
        self,
        *,
        persona_name: str,
        existing_profile: str,
        new_session_summary: str,
        earliest_session_id: str,
        most_recent_session_id: str,
        new_session_id: str,
        template_name: str = "merge_persona",
    ) -> str:
        system = self._loader.render(
            template_name,
            persona_name=persona_name,
            earliest_session_id=earliest_session_id,
            most_recent_session_id=most_recent_session_id,
            existing_profile=existing_profile,
            new_session_id=new_session_id,
            new_session_summary=new_session_summary,
        )
        return await self._llm.complete(
            system=system,
            messages=[{"role": "user", "content": _USER_TURN}],
            max_tokens=_MERGE_MAX_TOKENS,
            label="merge_persona",
        )

    async def merge_unified_profile(self, *, persona_profiles: dict[str, str]) -> str:
        profiles_block = "\n---\n\n".join(
            f"PROFILE — {name}\n\n{text}" for name, text in persona_profiles.items()
        )
        system = self._loader.render(
            "merge_unified",
            persona_profiles=profiles_block,
        )
        return await self._llm.complete(
            system=system,
            messages=[{"role": "user", "content": _USER_TURN}],
            max_tokens=_MERGE_MAX_TOKENS,
            label="merge_unified",
        )

    async def _screen_profile(self, profile_text: str) -> bool:
        """Return True if the profile is safe to persist, False if it should be rejected."""
        try:
            prompt = self._loader.render("screen_profile_update", profile_text=profile_text)
            response = await self._llm.complete(
                system="",
                messages=[{"role": "user", "content": prompt}],
                output_config=_SCREEN_OUTPUT_CONFIG,
                model="claude-haiku-4-5-20251001",
                max_tokens=1024,
                label="screener",
            )
            result = json.loads(response.strip())
            if not result.get("is_safe", True):
                logger.warning("profile update rejected by screen: %s", result.get("reason"))
                return False
            return True
        except Exception as exc:
            logger.error("profile screening failed (allowing update): %s", exc)
            return True

    async def _maybe_extract_manager_analytics(
        self,
        *,
        conv_id: str,
        user_id: str,
        persona_name: str,
        session_summary: str,
        messages: list[Message],
    ) -> None:
        if self._manager_analytics_repo is None:
            return

        try:
            session_kind, exercise_id = await self._get_session_metadata(
                conv_id, fallback_kind=persona_name
            )
            if session_kind not in _ELIGIBLE_MANAGER_ANALYTICS_KINDS:
                return

            extracted = await self.extract_manager_insights(
                conv_id=conv_id,
                session_kind=session_kind,
                persona_name=persona_name,
                exercise_id=exercise_id,
                scenario_description=_SCENARIO_DESCRIPTIONS.get(
                    persona_name, _DEFAULT_SCENARIO_DESCRIPTION
                ),
                session_summary=session_summary,
                messages=messages,
            )
            await self._manager_analytics_repo.upsert_session_insight(
                conv_id=conv_id,
                user_id=user_id,
                session_kind=session_kind,
                exercise_id=exercise_id,
                summary_text=session_summary,
                exercise_outcome=extracted["exercise_outcome"],
                effectiveness=extracted["effectiveness"],
                difficulty_topics=extracted["difficulty_topics"],
                topic_progress=extracted.get("topic_progress", []),
                concerns=extracted["concerns"],
                support_recommendations=extracted.get("support_recommendations", []),
                engagement_signals=extracted["engagement_signals"],
                extraction_version=2,
            )
            concern_events = extracted.get("concern_events")
            if concern_events is None:
                concern_events = [
                    {"event_type": "opened", **flag}
                    for flag in extracted.get("concern_flags", [])
                ]
            await self._manager_analytics_repo.apply_concern_events(
                user_id=user_id,
                conv_id=conv_id,
                exercise_id=exercise_id,
                events=[
                    ManagerConcernEventInput(
                        event_type=event["event_type"],
                        category=event["category"],
                        severity=event["severity"],
                        description=event["description"],
                        evidence_excerpt=event["evidence_excerpt"],
                        topic=event.get("topic"),
                    )
                    for event in concern_events
                ],
            )
            await self._manager_analytics_repo.replace_concern_flags(
                conv_id,
                [
                    ManagerConcernFlagInput(
                        user_id=user_id,
                        conv_id=conv_id,
                        exercise_id=exercise_id,
                        category=event["category"],
                        severity=event["severity"],
                        description=event["description"],
                        evidence_excerpt=event["evidence_excerpt"],
                    )
                    for event in concern_events
                    if event.get("event_type") in {"opened", "reinforced"}
                ],
            )
            if self._manager_profile_service is not None:
                insight = await self._manager_analytics_repo.get_session_insight(conv_id)
                if insight is not None:
                    await self._manager_profile_service.update_student_profile(
                        user_id=user_id,
                        insight=insight,
                    )
        except Exception:
            logger.exception("manager analytics extraction failed for conv_id=%s", conv_id)

    async def extract_manager_insights(
        self,
        *,
        conv_id: str,
        session_kind: str,
        persona_name: str,
        exercise_id: int | None,
        session_summary: str,
        messages: list[Message],
        scenario_description: str = _DEFAULT_SCENARIO_DESCRIPTION,
    ) -> dict:
        transcript = self._format_transcript(messages)
        hidden_test_context = await self._format_hidden_test_context(conv_id)
        system = self._loader.render(
            "extract_manager_insights",
            conv_id=conv_id,
            session_kind=session_kind,
            persona_name=persona_name,
            exercise_id=str(exercise_id) if exercise_id is not None else "none",
            scenario_description=scenario_description,
            session_summary=session_summary,
            conversation=transcript,
            hidden_test_context=hidden_test_context,
        )
        response = await self._llm.complete(
            system=system,
            messages=[{"role": "user", "content": _USER_TURN}],
            output_config=self._manager_analytics_output_config(conv_id),
            max_tokens=_MANAGER_ANALYTICS_MAX_TOKENS,
            label="manager_analytics",
        )
        return json.loads(response.strip())

    async def _get_session_metadata(
        self, conv_id: str, *, fallback_kind: str
    ) -> tuple[str, int | None]:
        async with self._profile_repo._conn.execute(
            "SELECT kind, exercise_id FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return fallback_kind, None
        return (row[0] or fallback_kind), row[1]

    async def _format_hidden_test_context(self, conv_id: str) -> str:
        if self._evidence_repo is None:
            return "_No hidden test runs available._"
        runs = await self._evidence_repo.list_hidden_test_runs(conv_id=conv_id)
        if not runs:
            return "_No hidden test runs available._"
        return "\n\n".join(self._format_hidden_test_run(run) for run in runs)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _format_hidden_test_run(run: HiddenTestRun) -> str:
        parts = [
            f"- run_uid: {run.run_uid}",
            f"- status: {run.status}",
            f"- exit_code: {run.exit_code}",
        ]
        if run.stdout:
            parts.append("- stdout:\n" + run.stdout)
        if run.stderr:
            parts.append("- stderr:\n" + run.stderr)
        return "\n".join(parts)

    @staticmethod
    def _format_transcript(messages: list[Message]) -> str:
        def _label(role: str) -> str:
            return "HUMAN USER" if role == "user" else "AI PERSONA"

        return "\n\n".join(
            f"{_label(msg.role)}: {msg.content}" for msg in messages if not msg.hidden
        )

    @staticmethod
    def _manager_analytics_output_config(conv_id: str) -> dict:
        category_enum = ["stress", "below_level", "repetition", "self_doubt", "other"]
        severity_enum = ["low", "medium", "high"]
        topic_schema = {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "minLength": 1},
                "evidence_excerpt": {"type": "string", "minLength": 1},
            },
            "required": ["topic", "evidence_excerpt"],
            "additionalProperties": False,
        }
        concern_schema = {
            "type": "object",
            "properties": {
                "category": {"type": "string", "enum": category_enum},
                "severity": {"type": "string", "enum": severity_enum},
                "description": {"type": "string", "minLength": 1},
                "evidence_excerpt": {"type": "string", "minLength": 1},
            },
            "required": ["category", "severity", "description", "evidence_excerpt"],
            "additionalProperties": False,
        }
        flag_schema = {
            "type": "object",
            "properties": {
                "conv_id": {"type": "string", "const": conv_id},
                "category": {"type": "string", "enum": category_enum},
                "severity": {"type": "string", "enum": severity_enum},
                "description": {"type": "string", "minLength": 1},
                "evidence_excerpt": {"type": "string", "minLength": 1},
            },
            "required": ["conv_id", "category", "severity", "description", "evidence_excerpt"],
            "additionalProperties": False,
        }
        return {
            "format": {
                "type": "json_schema",
                "schema": {
                    "type": "object",
                    "properties": {
                        "exercise_outcome": {
                            "type": "object",
                            "properties": {
                                "status": {
                                    "type": "string",
                                    "enum": [
                                        "completed",
                                        "abandoned",
                                        "in_progress",
                                        "not_applicable",
                                        "insufficient_evidence",
                                    ],
                                },
                                "rationale": {"type": "string"},
                            },
                            "required": ["status", "rationale"],
                            "additionalProperties": False,
                        },
                        "effectiveness": {
                            "type": "object",
                            "properties": {
                                "rating": {
                                    "type": "string",
                                    "enum": [
                                        "effective",
                                        "mixed",
                                        "ineffective",
                                        "insufficient_evidence",
                                    ],
                                },
                                "rationale": {"type": "string"},
                            },
                            "required": ["rating", "rationale"],
                            "additionalProperties": False,
                        },
                        "difficulty_topics": {
                            "type": "array",
                            "items": topic_schema,
                        },
                        "topic_progress": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "topic": {"type": "string", "minLength": 1},
                                    "initial_state": {
                                        "type": "string",
                                        "enum": [
                                            "struggling",
                                            "partial",
                                            "mastered",
                                            "not_observed",
                                            "insufficient_evidence",
                                        ],
                                    },
                                    "end_state": {
                                        "type": "string",
                                        "enum": [
                                            "struggling",
                                            "partial",
                                            "mastered",
                                            "not_observed",
                                            "insufficient_evidence",
                                        ],
                                    },
                                    "improvement": {
                                        "type": "string",
                                        "enum": [
                                            "worsened",
                                            "none",
                                            "some",
                                            "mastered",
                                            "insufficient_evidence",
                                        ],
                                    },
                                    "evidence_excerpt": {"type": "string", "minLength": 1},
                                },
                                "required": [
                                    "topic",
                                    "initial_state",
                                    "end_state",
                                    "improvement",
                                    "evidence_excerpt",
                                ],
                                "additionalProperties": False,
                            },
                        },
                        "concerns": {
                            "type": "array",
                            "items": concern_schema,
                        },
                        "support_recommendations": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "topic": {"type": "string"},
                                    "recommendation": {"type": "string", "minLength": 1},
                                    "evidence_excerpt": {"type": "string", "minLength": 1},
                                },
                                "required": ["recommendation", "evidence_excerpt"],
                                "additionalProperties": False,
                            },
                        },
                        "engagement_signals": {
                            "type": "object",
                            "properties": {
                                "level": {
                                    "type": "string",
                                    "enum": [
                                        "high",
                                        "mixed",
                                        "low",
                                        "disengaged",
                                        "insufficient_evidence",
                                    ],
                                },
                                "rationale": {"type": "string"},
                            },
                            "required": ["level", "rationale"],
                            "additionalProperties": False,
                        },
                        "concern_flags": {
                            "type": "array",
                            "items": flag_schema,
                        },
                        "concern_events": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "event_type": {
                                        "type": "string",
                                        "enum": ["opened", "reinforced", "reduced"],
                                    },
                                    "category": {"type": "string", "enum": category_enum},
                                    "topic": {"type": "string"},
                                    "severity": {"type": "string", "enum": severity_enum},
                                    "description": {"type": "string", "minLength": 1},
                                    "evidence_excerpt": {"type": "string", "minLength": 1},
                                },
                                "required": [
                                    "event_type",
                                    "category",
                                    "severity",
                                    "description",
                                    "evidence_excerpt",
                                ],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": [
                        "exercise_outcome",
                        "effectiveness",
                        "difficulty_topics",
                        "topic_progress",
                        "concerns",
                        "support_recommendations",
                        "engagement_signals",
                        "concern_flags",
                        "concern_events",
                    ],
                    "additionalProperties": False,
                },
            }
        }
