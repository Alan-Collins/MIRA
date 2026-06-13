"""One chat turn: history → LLM → persist → code run → emit."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from ..manager.analytics_service import ManagerAnalyticsService
    from ..summarization.summarizer import Summarizer

from pydantic import BaseModel

from ..auth.models import UserRef
from ..execution.base import CodeRunner
from ..tasks import spawn
from ..course.active_assignment_policies import render_active_assignment_block
from ..course.objective_extraction_service import ObjectiveExtractionService
from ..llm.anthropic_client import AnthropicClient
from ..learning.mentor_tools import truncate_summary_body
from ..learning.state_service import LearningStateService
from .tools.manager import MANAGER_ASSISTANT_TOOLS, ManagerToolExecutor
from .tools.mentor import (
    MENTOR_POPUP_TOOLS,
    MENTOR_STANDALONE_TOOLS,
    SET_STUDENT_NAME_TOOL,
    MentorPopupToolExecutor,
    MentorStandaloneToolExecutor,
)
from .tools.pair import RUN_HIDDEN_TESTS_TOOL, PairToolExecutor, has_hidden_test_tool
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
        # conv_id → the one UserRef for the joined owner (id is the canonical
        # storage key; username/role are for display and tool calls only).
        self._session_user: dict[str, UserRef] = {}
        # conv_ids for which the summarization pipeline has already been started.
        self._pipeline_started: set[str] = set()
        # conv_id → preferred name fetched at mentor_standalone join time.
        self._session_preferred_name: dict[str, str | None] = {}

    async def _model_for(self, config_key: str) -> str | None:
        if self._config_repo is None:
            return None
        return await self._config_repo.get(config_key)

    def _session_uid(self, conv_id: str) -> int | None:
        """Numeric users.id for the conversation's joined owner, or None."""
        user = self._session_user.get(conv_id)
        return user.id if user is not None else None

    # ---- WebSocket entry points --------------------------------------------

    async def on_join(
        self,
        *,
        conv_id: str,
        is_popup: bool,
        parent_conv_id: str | None,
        user: UserRef | None,
        ws: Any,
        exercise_id: int | None = None,
        topic_index: int | None = None,
        mode: str | None = None,
    ) -> bool:
        """Join a conversation. Returns False when the caller is not the owner;
        in that case nothing (history, code state, greetings) is sent."""
        user_id = user.id if user is not None else None
        kind = kind_for_conv_id(conv_id)
        await self._repo.ensure_session(conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id)
        if not await self._require_owner(conv_id, user):
            return False
        if user is not None:
            self._session_user[conv_id] = user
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
        if kind == "mentor_standalone" and user is not None:
            preferred_name = None
            if self._user_repo is not None:
                try:
                    preferred_name = await self._user_repo.get_preferred_name(user.id)
                except Exception:
                    logger.warning("preferred-name lookup failed for user %s", user.id)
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

    async def _require_owner(self, conv_id: str, user: UserRef | None) -> bool:
        """Return True iff ``user`` is the recorded owner (users.id) of conv_id.

        For mentor popup sessions, also checks that the parent conv_id is owned
        by the same user.  Silently returns False (do not log) to avoid leaking
        whether a conv_id exists.
        """
        user_id = user.id if user is not None else None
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
        self, conv_id: str, user_id: int | None, status: str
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
        user: UserRef | None = None,
        *,
        status: Literal["in_progress", "finished"] = "finished",
    ) -> None:
        """Mark the current (user, exercise, topic) with the selected leave status."""
        if not await self._require_owner(conv_id, user):
            return
        await self._record_progress(conv_id, user.id if user else None, status)

    async def on_chat_cleared(self, *, conv_id: str, user: UserRef | None = None) -> None:
        if not await self._require_owner(conv_id, user):
            return
        await self._repo.archive_session(conv_id, "student_reset")
        await self._broadcast(conv_id, TerminalClear())
        await self._broadcast(conv_id, CodeClear())

    async def on_archive_session(self, conv_id: str, reason: str, user: UserRef | None = None) -> None:
        if not await self._require_owner(conv_id, user):
            return
        await self._repo.archive_session(conv_id, reason)
        self._code_state.pop(conv_id, None)
        self._session_exercise.pop(conv_id, None)

    async def on_chat_message(
        self,
        *,
        conv_id: str,
        content: str,
        user: UserRef | None = None,
    ) -> None:
        if not await self._require_owner(conv_id, user):
            return
        user_id = user.id if user is not None else None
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
            )
        except DailyCapExceededError:
            await self._broadcast(conv_id, RateLimitedMessage(reason="daily_cap"))

        # Periodic incremental summarisation: maybe_run_pipeline's own
        # watermark + threshold check decides whether to actually fire.
        if self._summarizer is not None and user_id is not None:
            spawn(
                self.maybe_run_pipeline(conv_id, user_id, self._summarizer)
            )

    async def _call_pair_llm(
        self,
        *,
        system: str,
        messages: list[dict],
        exercise: Exercise | None,
        conv_id: str,
        user_id: int | None,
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
                tool_executor=self._pair_tool_call(
                    conv_id=conv_id, user_id=user_id, exercise=exercise
                ),
                output_config=output_config,
                model=model,
                cache=True,
                user_id=user_id,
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
            user_id=user_id,
            label="pair_coder",
            on_delta=on_delta,
        )

    async def _dispatch_llm(
        self,
        *,
        conv_id: str,
        kind: str,
        history: list[dict],
        user_id: int | None,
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
                    user_id=user_id,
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
                        tool_executor=self._pair_tool_call(
                            conv_id=conv_id, user_id=user_id, exercise=exercise
                        ),
                        model=await self._model_for("broken_code_model"),
                        cache=True,
                        user_id=user_id,
                        label="broken_code",
                        on_delta=stream.on_delta,
                        on_stream_reset=stream.on_reset,
                    )
                else:
                    reply = await self._llm.complete(
                        system=system, messages=history,
                        model=await self._model_for("broken_code_model"),
                        cache=True,
                        user_id=user_id,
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

            popup_tools = MentorPopupToolExecutor(course_repo=self._course_repo)
            stream = _ReplyStream(self, conv_id, "Mentor")
            try:
                reply = await self._llm.complete_with_tools(
                    system=system, messages=history,
                    tools=MENTOR_POPUP_TOOLS,
                    tool_executor=popup_tools.execute,
                    model=await self._model_for("mentor_model"),
                    cache=True,
                    user_id=user_id,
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
            # The authenticated caller's id (threaded in) keys storage, the daily
            # cap, and auto-title — falling back to the joined owner when the
            # caller is unattributed (e.g. local/test paths without a user).
            if user_id is None:
                user_id = self._session_uid(conv_id)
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

            standalone_tools = MentorStandaloneToolExecutor(
                conv_id=conv_id,
                user_id=user_id,
                owner_uid=self._session_uid(conv_id),
                exercise_repo=self._exercise_repo,
                profile_repo=self._profile_repo,
                conv_repo=self._repo,
                user_repo=self._user_repo,
                evidence_repo=self._evidence_repo,
                course_repo=self._course_repo,
                learning_state_service=self._learning_state_service,
                llm=self._llm,
                prompts=self._prompts,
                broadcast=self._broadcast,
                set_preferred_name=lambda name: self._session_preferred_name.update(
                    {conv_id: name}
                ),
            )

            stream = _ReplyStream(self, conv_id, "Mentor")
            try:
                reply = await self._llm.complete_with_tools(
                    system=system, messages=history,
                    tools=MENTOR_STANDALONE_TOOLS,
                    tool_executor=standalone_tools.execute,
                    model=await self._model_for("mentor_model"),
                    cache=True,
                    user_id=user_id,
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
                        conv_id, all_messages, user_id=user_id
                    )
                )

        elif kind == "manager_assistant":
            persona = self._personas.resolve(conv_id)
            system = self._prompts.render(persona.prompt_template)

            manager_tools = ManagerToolExecutor(
                analytics_service=self._manager_analytics_service,
                course_repo=self._course_repo,
                objective_extraction_service=self._objective_extraction_service,
                user_repo=self._user_repo,
            )
            stream = _ReplyStream(self, conv_id, "Manager Assistant")
            try:
                reply = await self._llm.complete_with_tools(
                    system=system,
                    messages=history,
                    tools=MANAGER_ASSISTANT_TOOLS,
                    tool_executor=manager_tools.execute,
                    model=await self._model_for("mentor_model"),
                    cache=True,
                    user_id=user_id,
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
        user_id: int | None,
        summarizer: "Summarizer",
    ) -> None:
        """Fire the summarisation pipeline if there is new unsummarised work.

        ``user_id`` is the numeric users.id (the WS path passes the joined
        owner's id; the backstop sweep passes the id read from ``sessions``).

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
        self._session_user.pop(conv_id, None)
        self._session_preferred_name.pop(conv_id, None)

    async def on_run_code(self, *, conv_id: str, language: str, content: str, args: str = "", user: UserRef | None = None) -> None:
        if not await self._require_owner(conv_id, user):
            return
        await self._handle_code_emission(conv_id, language=language, content=content, args=args)

    async def notify_exercise_reset(self, exercise_id: int) -> None:
        from ..ws.protocol import ExerciseReset
        msg = ExerciseReset()
        for conv_id, exercise in list(self._session_exercise.items()):
            if exercise is not None and exercise.id == exercise_id:
                await self._broadcast(conv_id, msg)

    def _has_hidden_test_tool(self, exercise: Exercise | None) -> bool:
        return has_hidden_test_tool(exercise, evidence_repo=self._evidence_repo)

    def _pair_tool_call(self, *, conv_id, user_id, exercise):
        """Bind a 2-arg tool_executor for the pair/broken-code hidden-test tool."""
        executor = PairToolExecutor(
            runner=self._runner,
            evidence_repo=self._evidence_repo,
            conv_repo=self._repo,
        )

        async def _run(tool_name: str, tool_input: dict) -> str:
            return await executor.execute(
                conv_id=conv_id,
                user_id=user_id,
                exercise=exercise,
                code_state_fallback=self._code_state.get(conv_id),
                tool_name=tool_name,
                tool_input=tool_input,
            )

        return _run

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
        user_id: int | None = None,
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
                user_id=user_id,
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
                user_id=self._session_uid(conv_id),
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
                user_id=self._session_uid(conv_id),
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
                user_id=self._session_uid(conv_id),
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
                numeric_uid = self._session_uid(conv_id)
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
                user_id=self._session_uid(conv_id),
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
