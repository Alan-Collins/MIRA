"""Pipeline: summarize a session transcript and merge it into learning profiles."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from mira.llm.anthropic_client import AnthropicClient
from mira.personas.profile_screener import RESPONSE_OUTPUT_CONFIG as _SCREEN_OUTPUT_CONFIG
from mira.personas.prompt_loader import PromptLoader
from mira.storage.base import Message
from mira.storage.profile_repository import ProfileRepository

logger = logging.getLogger(__name__)

_SUMMARIZE_MAX_TOKENS = 4096
_MERGE_MAX_TOKENS = 4096

# Sentinel passed as the user turn to the summarization LLM calls.
_USER_TURN = "Generate the profile now."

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
    ) -> None:
        self._llm = llm
        self._profile_repo = profile_repo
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
                max_tokens=128,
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

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _format_transcript(messages: list[Message]) -> str:
        def _label(role: str) -> str:
            return "HUMAN USER" if role == "user" else "AI PERSONA"

        return "\n\n".join(
            f"{_label(msg.role)}: {msg.content}" for msg in messages if not msg.hidden
        )
