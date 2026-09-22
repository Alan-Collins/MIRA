"""One chat turn: history → LLM → persist → code run → emit."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from ..summarization.summarizer import Summarizer
    from ..exercise.file_service import ExerciseFileStore
    from ..playground.file_service import PlaygroundFileStore

from pydantic import BaseModel

from ..auth.models import UserRef
from ..ai_assisted_dev import checks_counts, checks_marker
from ..code_change import compose_chat_content, extract_code_change, split_code_change
from ..execution.aidev_checks import (
    build_check_script,
    decode_checks,
    generate_marker,
    parse_check_output,
)
from ..execution.aidev_sandbox import compose_before_script, tool_name_from_contract
from ..execution.base import CodeRunner
from ..execution.resource_report import build_resource_report, format_resource_lines
from ..execution.types import is_setup_failure, strip_setup_marker
from ..tasks import spawn
from ..course.objective_extraction_service import ObjectiveExtractionService
from ..llm.service import LLMService
from ..predict_run import (
    advance_item_uid,
    advance_marker,
    prediction_item_uid,
    run_output_item_uid,
)
from ..learning.mentor_tools import truncate_summary_body
from ..learning.state_service import LearningStateService
from .handlers import DispatchContext
from .handlers.base import notify_tool_use
from .prompt_context import (
    criteria_block,
    decision_points_block,
    has_hidden_tests,
    hidden_tests_block,
    manager_prompt_block,
    sandbox_files_block,
)
from .streaming import ReplyStream
from .tools.pair import (
    EDITOR_UNLOCKED_MARKER,
    RUN_HIDDEN_TESTS_TOOL,
    PairToolExecutor,
    has_hidden_test_tool,
)
from ..exercise.file_service import build_run_kwargs
from ..personas.ai_assisted_dev import RESPONSE_OUTPUT_CONFIG as AIDEV_OUTPUT_CONFIG
from ..personas.pair_coder import RESPONSE_OUTPUT_CONFIG as PAIR_OUTPUT_CONFIG
from ..personas.pair_coder import build_pair_coder_persona
from ..personas.prompt_loader import PromptLoader
from ..personas.registry import PersonaRegistry, kind_for_conv_id
from ..personas.student import RESPONSE_OUTPUT_CONFIG as STUDENT_OUTPUT_CONFIG
from ..personas.student import format_topics
from ..storage.base import POPUP_MARKER_ROLE, ConversationRepository, Message
from ..storage.config_repository import (
    DEFAULT_MENTOR_PERSONALITY,
    MENTOR_PERSONALITIES,
    ConfigRepository,
)
from ..storage.course_repository import CourseRepository
from ..storage.exercise_repository import Exercise, ExerciseRepository
from ..storage.evidence_repository import EvidenceRepository
from ..storage.profile_repository import ProfileRepository
from ..storage.user_exercise_state_repository import UserExerciseStateRepository
from ..ws.connection_manager import ConnectionManager
from ..llm.base import (
    SpendLimitExceededError,
    LLMProviderError,
    MaxTokensExceededError,
)
from ..llm.json_stream import visible_reply_text
from ..ws.protocol import (
    AidevDecision,
    AidevRevealedCheck,
    AidevRevealedHint,
    AidevState,
    CodeClear,
    CodeSnapshot,
    CodeUpdate,
    ConversationTitleUpdated,
    DiffUpdate,
    ExerciseReset,
    HistoryMessage,
    HistorySnapshot,
    PopupMarker,
    RateLimitedMessage,
    ServerChatMessage,
    SystemMessage,
    TerminalClear,
    TerminalLine,
    TerminalOutput,
)

_DRIVER_CODE_RE = re.compile(r'```(\w+)\n(.*?)```', re.DOTALL)

# ai_assisted_dev breadcrumb: the persona rewrote the tool, so the code surface
# (its --help output) is stale. Broadcast as a system message rather than a
# dedicated frame so it also survives in the transcript on refresh, matching the
# broken-code EDITOR_UNLOCKED precedent.
AIDEV_INTERFACE_CHANGED_MARKER = "[INTERFACE CHANGED]"

# predict_run transcript markers (like the broken-code EDITOR_UNLOCKED breadcrumb):
# the deterministic, refresh-safe source of truth for which items have been
# predicted/run/left behind, defined once in `mira.predict_run` so the summarizer
# reuses the exact same matcher when it scores predict-run completion.
_prediction_item_uid = prediction_item_uid
_run_output_item_uid = run_output_item_uid
_advance_item_uid = advance_item_uid


def _predict_run_items(exercise: Exercise | None) -> list[dict]:
    """Decode the exercise's ordered prediction items (empty for other kinds)."""
    if exercise is None:
        return []
    try:
        data = json.loads(exercise.prediction_items_json or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    return [it for it in data if isinstance(it, dict)] if isinstance(data, list) else []


def _format_prediction_items(items: list[dict]) -> str:
    """Render the item list for the persona's cached system prompt."""
    if not items:
        return "_no snippets configured_"
    blocks: list[str] = []
    for i, it in enumerate(items, 1):
        lang = it.get("language") or "python"
        code = it.get("code") or ""
        question = it.get("question") or "What will this output/do when run?"
        block = (
            f"### Item {i} (id: {it.get('item_uid', '')}, language: {lang})\n"
            f"Question: {question}\n```{lang}\n{code}\n```"
        )
        # The setup script contrives the environment this snippet runs against
        # (e.g. seeds files it reads). The student never sees it, but the coach
        # needs it to reason about the real output.
        before = (it.get("before_script") or "").strip()
        if before:
            block += f"\nSandbox setup (runs first, hidden from the student):\n```bash\n{before}\n```"
        blocks.append(block)
    return "\n\n".join(blocks)


logger = logging.getLogger(__name__)

_EMPTY_TRANSCRIPT = "_no student conversation yet_"

# Shown when a chat turn's LLM call fails with a transient API connection issue
# (Anthropic outage/overload). The turn is rolled back and marked retryable so the
# client offers a Retry button that resends the same text once the API recovers.
_CONNECTION_ISSUE_NOTICE = (
    "The assistant is temporarily unavailable due to a connection issue. "
    "Use the Retry button below to resend your message."
)

# A 401/403 is a credential/permission/configuration problem (bad or unscoped
# API key, a model the key isn't entitled to use, etc.) — it will not resolve on
# retry, so the notice is NOT retryable and asks an admin to check configuration.
_AUTH_ERROR_NOTICE = (
    "The assistant is unavailable due to a configuration problem "
    "(the AI provider rejected the request as unauthorized). "
    "This will not resolve by retrying — please contact your administrator."
)

# Backoff (seconds) between auto-greeting LLM retries on a transient LLMProviderError.
# Its length is the retry count: two entries means up to two retries after the
# initial attempt. Patched to zeros in tests.
_GREETING_RETRY_BACKOFF: tuple[float, ...] = (0.5, 1.0)

# Hidden seed turns for the tool-capable mentor first turns. They are a nudge to
# open the conversation, not a script — the persona's opening move is chosen from
# prompt sections. Kept generic so the same seed works across all opening modes.
#
# Phrased as a stage direction rather than a bare order. The previous wording was
# an instruction with no content of its own ("Do not quote or reference this
# instruction"), and gpt-5.6-terra refused it outright — "I'm sorry, but I cannot
# assist with that request." — in 3 of 9 standalone sessions in the 21 Sep UAT
# database. The seed is hidden, so the student opened their mentor chat to a
# refusal of a question they never asked. `_looks_like_refusal` catches the ones
# this rewording does not.
_MENTOR_AUTO_FIRST_TURN = (
    "[The student has just opened this conversation and has not typed anything "
    "yet. This turn is a placeholder written by the application, not by them.] "
    "Greet the student and open the conversation as your persona's opening "
    "guidance describes, without referring to this note."
)
_MENTOR_POPUP_AUTO_FIRST_TURN = (
    "[The student has just opened this help chat and has not typed anything yet. "
    "This turn is a placeholder written by the application, not by them.] Give a "
    "short opening as your persona's \"How to start\" guidance describes, without "
    "referring to this note."
)
# Used only when the model refuses the seed twice. Deliberately impersonal: the
# mentor's name and voice come from the configured personality, which this
# fallback cannot read, and inventing one would introduce a mentor the rest of
# the conversation does not match.
_MENTOR_FALLBACK_FIRST_TURN = "Hello — what would you like to work on today?"

# A refusal is short and leads with the apology; a mentor opening that happens to
# begin "I'm sorry to hear…" is neither. Both halves are required, because either
# alone has a false positive that costs a student a real greeting. Every refusal
# observed was 49 characters, every genuine opening over 200.
_REFUSAL_MAX_CHARS = 200
_REFUSAL_OPENING_RE = re.compile(
    r"^\W*(?:i\s*'?m\s+sorry|sorry|i\s+(?:can'?t|cannot|can\s+not|am\s+unable\s+to))\b",
    re.IGNORECASE,
)


def _looks_like_refusal(text: str) -> bool:
    """Whether a persona's turn is a flat refusal rather than a reply.

    Narrow on purpose: this decides whether to delete a stored turn, so a false
    positive throws away something the student was meant to read.
    """
    stripped = (text or "").strip()
    if not stripped or len(stripped) > _REFUSAL_MAX_CHARS:
        return False
    return _REFUSAL_OPENING_RE.match(stripped) is not None


def _history_entry(m: Message) -> dict:
    """One LLM-history message from a stored row.

    Structured tool turns (``content_json`` set) replay their content-block list
    verbatim so the assistant ``tool_use`` / user ``tool_result`` exchange is part
    of the cached prefix; ordinary rows pass their text through.
    """
    if m.content_json is not None:
        return {"role": m.role, "content": json.loads(m.content_json)}
    return {"role": m.role, "content": m.content}


def _to_llm_history(messages: list[Message]) -> list[dict]:
    """Build the LLM message list from stored rows, dropping display-only rows.

    ``EDITOR_UNLOCKED_MARKER`` breadcrumbs, ``popup_marker`` rows and the
    ``[CHECKS p/t]`` breadcrumb are UI/pipeline artefacts that must never enter
    the model's context — excluding them here (unconditionally, at every
    composition) preserves the byte-identical replay the prompt cache depends on.

    The filter is by *marker*, never by ``hidden``. ``hidden`` means "not shown
    to the student", and four of its five writers must keep being replayed: both
    halves of a tool round-trip (which also hold the cached prefix together), the
    auto-greeting seed the persona is answering, and the mentor share marker.

    The checks breadcrumb is the exception. It is written for the summariser, and
    handing it to the ``ai_assisted_dev`` persona would tell it a hidden suite
    exists, how many checks it holds and how many still fail — a graded
    distance-to-spec signal for the one persona built to never learn the spec.
    """
    return [
        _history_entry(m)
        for m in messages
        if m.content != EDITOR_UNLOCKED_MARKER
        and m.role != POPUP_MARKER_ROLE
        and checks_counts(m.content) is None
    ]


def _xml_escape(value: Any) -> str:
    text = "" if value is None else str(value)
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


class ChatService:
    def __init__(
        self,
        *,
        repo: ConversationRepository,
        llm: LLMService,
        runner: CodeRunner,
        prompt_loader: PromptLoader,
        personas: PersonaRegistry,
        conn_manager: ConnectionManager,
        exercise_repo: ExerciseRepository | None = None,
        exercise_file_store: "ExerciseFileStore | None" = None,
        playground_file_store: "PlaygroundFileStore | None" = None,
        exercise_sandbox_repo: Any | None = None,
        runner_image_repo: Any | None = None,
        user_exercise_state_repo: UserExerciseStateRepository | None = None,
        config_repo: ConfigRepository | None = None,
        profile_repo: ProfileRepository | None = None,
        user_repo: Any | None = None,
        evidence_repo: EvidenceRepository | None = None,
        course_repo: CourseRepository | None = None,
        objective_extraction_service: ObjectiveExtractionService | None = None,
        learning_state_service: LearningStateService | None = None,
        summarizer: "Summarizer | None" = None,
        optout_repo: Any | None = None,
    ) -> None:
        self._repo = repo
        self._llm = llm
        self._runner = runner
        self._prompts = prompt_loader
        self._personas = personas
        self._conns = conn_manager
        self._exercise_repo = exercise_repo
        self._file_store = exercise_file_store
        self._playground_file_store = playground_file_store
        self._sandbox_repo = exercise_sandbox_repo
        self._image_repo = runner_image_repo
        self._user_state_repo = user_exercise_state_repo
        self._config_repo = config_repo
        self._profile_repo = profile_repo
        self._user_repo = user_repo
        self._evidence_repo = evidence_repo
        self._optout_repo = optout_repo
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
        # conv_id → the ai_assisted_dev persona's current tool source. Held here
        # rather than in _code_state because it is the one artifact that must
        # never reach the client: _code_state feeds CodeUpdate broadcasts, and
        # this must not. Rehydrated from the transcript on join.
        self._aidev_solution: dict[str, str] = {}
        # conv_id → captured `--help` output for the current tool. The code
        # surface the student reads, produced by running the tool rather than by
        # asking the persona to describe it, so it cannot drift from what exists.
        self._aidev_help: dict[str, str] = {}
        # conv_id → the persona's latest decision_log, withheld until completion.
        self._aidev_decisions: dict[str, list[dict]] = {}
        # conv_id → submissions spent, the outcome of the last one, and which
        # failing checks the student has spent a reveal on.
        self._aidev_submissions: dict[str, int] = {}
        self._aidev_last_run: dict[str, list] = {}
        self._aidev_first_run: dict[str, list] = {}
        self._aidev_revealed: dict[str, list[str]] = {}
        # conv_id → the decision points still unpinned *as of the last
        # submission*, and the ones whose hint has been bought. A snapshot, not a
        # live figure: recomputed on every turn it would tick down as the student
        # talks, turning a verdict they spent a submission on into a counter to
        # hill-climb against without ever running the tool.
        self._aidev_open_points: dict[str, list[str]] = {}
        self._aidev_revealed_hints: dict[str, list[str]] = {}
        # Overridable in tests so a run's marker is predictable.
        self._aidev_marker: str | None = None
        # conv_id → topic index for student persona (None means all topics).
        # The TA topic a session is bound to, by **uid**. Resolved once at
        # join (see `_resolve_topic_uid`) so a manager reordering the topic
        # list cannot move a live session onto a different topic.
        self._session_topic_uid: dict[str, str | None] = {}
        # conv_id → the exercise's cached sandbox file listing, read once at join
        # time so rendering a system prompt never touches the DB (or a container).
        self._session_sandbox_listing: dict[str, Any] = {}
        # conv_id → mode override for pair_coder sessions.
        self._session_mode: dict[str, str | None] = {}
        # mentor-popup conv_id → (language, content) snapshot of the parent
        # session's live editor buffer, captured at popup-join time.
        self._session_parent_code: dict[str, tuple[str, str]] = {}
        # conv_id → the one UserRef for the joined owner (id is the canonical
        # storage key; username/role are for display and tool calls only).
        self._session_user: dict[str, UserRef] = {}
        # conv_ids for which the summarization pipeline has already been started.
        self._pipeline_started: set[str] = set()
        # conv_id → event set when its in-flight pipeline run finishes, so a
        # parent run can wait for a concurrently-running child popup to settle
        # before reading its evidence.
        self._pipeline_done: dict[str, asyncio.Event] = {}
        # conv_id → preferred name fetched at mentor_standalone join time.
        self._session_preferred_name: dict[str, str | None] = {}
        # conv_ids that are manager "test exercise" runs: their pipelines are
        # skipped and their LLM usage is labelled "test_*" so it lands in the
        # manager's "Test runs" spend category instead of student conversation.
        self._session_is_test: dict[str, bool] = {}
        # conv_ids with an auto-greeting task mid-flight right now. The DB seed row
        # alone can't distinguish "a previous attempt died, retry it" from
        # "another task is producing the reply this instant"; this in-process lock
        # supplies that, so two simultaneous joins still yield exactly one reply.
        self._greeting_in_flight: set[str] = set()

    def _session_uid(self, conv_id: str) -> int | None:
        """Numeric users.id for the conversation's joined owner, or None."""
        user = self._session_user.get(conv_id)
        return user.id if user is not None else None

    async def _owner_is_manager(self, user_id: int | str | None) -> bool:
        """True when the session owner is a manager (instructor) account.

        Managers are not tracked learners: their test-exercise runs, the mentor
        popups those spawn, and their "view as user" impersonation sessions must
        never write student learning evidence. Returns False when the role can't
        be determined (no user repo wired, or no owner id), leaving the pipeline's
        other gates in charge.
        """
        if self._user_repo is None or user_id is None:
            return False
        try:
            user = await self._user_repo.get_by_id(int(user_id))
        except Exception:
            logger.warning("owner-role lookup failed for user %s", user_id)
            return False
        return user is not None and user.role == "manager"

    def usage_label(self, conv_id: str, base: str) -> str:
        """Token-usage label for a turn, prefixing ``test_`` for test-exercise
        runs so their cost lands in the manager "Test runs" spend category."""
        return f"test_{base}" if self._session_is_test.get(conv_id) else base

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
        topic_uid: str | None = None,
        topic_index: int | None = None,
        mode: str | None = None,
        parent_code: str | None = None,
        parent_code_language: str | None = None,
    ) -> bool:
        """Join a conversation. Returns False when the caller is not the owner;
        in that case nothing (history, code state, greetings) is sent."""
        user_id = user.id if user is not None else None
        kind = kind_for_conv_id(conv_id)
        session = await self._repo.ensure_session(
            conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id
        )
        self._session_is_test[conv_id] = bool(session.is_test_run)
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
            resolved_topic_uid = self._resolve_topic_uid(
                exercise, topic_uid, topic_index
            )
            self._session_topic_uid[conv_id] = resolved_topic_uid or None
            if exercise is not None:
                await self._repo.set_session_exercise(conv_id, exercise.id)
                await self._repo.set_session_topic(
                    conv_id, resolved_topic_uid or None
                )
        elif (
            kind in ("pair_coder", "broken_code", "ai_assisted_dev")
            and self._exercise_repo is not None
        ):
            exercise = (
                await self._exercise_repo.get(exercise_id)
                if exercise_id is not None else None
            )
            self._session_exercise[conv_id] = exercise
            self._session_mode[conv_id] = mode
            await self._load_sandbox_listing(conv_id, exercise)
            if exercise is not None:
                await self._repo.set_session_exercise(conv_id, exercise.id)
        elif kind == "predict_run" and self._exercise_repo is not None:
            exercise = (
                await self._exercise_repo.get(exercise_id)
                if exercise_id is not None else None
            )
            self._session_exercise[conv_id] = exercise
            if exercise is not None:
                await self._repo.set_session_exercise(conv_id, exercise.id)
        # Opening the session is itself the "in progress" signal: waiting for the
        # first typed turn left a student who read the AI's greeting and left
        # still reported as Not Started. No-ops for the mentor kinds, which bind
        # no exercise above.
        await self._promote_progress(conv_id, user_id)
        if kind == "mentor_standalone" and user is not None:
            preferred_name = None
            if self._user_repo is not None:
                try:
                    preferred_name = await self._user_repo.get_preferred_name(user.id)
                except Exception:
                    logger.warning("preferred-name lookup failed for user %s", user.id)
            self._session_preferred_name[conv_id] = preferred_name

        if kind == "mentor" and is_popup and parent_code is not None:
            self._session_parent_code[conv_id] = (
                parent_code_language or "python",
                parent_code,
            )

        # Record "the student consulted their mentor here" in the parent exercise
        # conversation as a display-only marker (once per popup conversation) and
        # push it live so an open parent tab renders it without a reload. It is
        # excluded from the LLM history and the manager transcript (see
        # POPUP_MARKER_ROLE) so it never pollutes either.
        if kind == "mentor" and is_popup and parent_conv_id:
            marker = await self._repo.append_popup_marker_if_absent(
                parent_conv_id, conv_id
            )
            if marker is not None:
                await self._broadcast(
                    parent_conv_id,
                    PopupMarker(
                        conv_id=parent_conv_id,
                        mentor_conv_id=conv_id,
                        ts=marker.ts,
                    ),
                )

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

        # On a resumed broken-code session the buggy starter code is never a
        # stored message, so prepend it as the first snapshot. This lets the
        # student rewind history all the way back to the original code, and makes
        # clicking the coach's opening message resolve to the starter: its ts sits
        # at the first message, so every later edit sorts after it. Live sessions
        # (no stored messages) instead receive the starter via the code_update
        # emitted below, so this only applies on resume.
        if kind == "broken_code" and stored:
            exercise = self._session_exercise.get(conv_id)
            starter = (exercise.starter_code or "") if exercise else ""
            starter_lang = (
                (exercise.starter_code_language or "python") if exercise else "python"
            )
            earliest_ts = min((m.ts for m in stored), default="")
            code_history.insert(
                0,
                CodeSnapshot(language=starter_lang, content=starter, ts=earliest_ts),
            )

        snapshot = HistorySnapshot(
            conv_id=conv_id,
            messages=[
                HistoryMessage(role=m.role, content=_display_content(kind, m), ts=m.ts)
                for m in stored
                if not m.hidden
            ],
            code_history=code_history,
            editor_unlocked=any(m.content == EDITOR_UNLOCKED_MARKER for m in stored),
        )
        await ws.send_json(snapshot.model_dump())

        # A session the manager reset while the student was away. Nothing stops
        # a client rejoining an archived conversation — the flag governs listing
        # and summarisation, not the socket — so without this the student comes
        # back to a session that has quietly left the world and is told nothing.
        # The transcript above is still delivered, which is what lets the client
        # offer to read it rather than implying the work is gone.
        #
        # Gated on the student having actually said something: a session holding
        # only the AI's auto-greeting is one they opened and left, and telling
        # them it was reset would claim they lost work they never did. A
        # student-initiated restart never lands here either, because it re-mints
        # the stored conv_id and so never rejoins the archived one.
        if session.archived and any(
            m.role == "user" and not m.hidden for m in stored
        ):
            await ws.send_json(ExerciseReset().model_dump())

        if kind == "predict_run":
            state = await self._build_predict_run_state(conv_id)
            await ws.send_json(state.model_dump())

        if kind == "ai_assisted_dev":
            # The tool lives only in the transcript, so a refresh has to rebuild
            # it from there — otherwise the student returns to a session whose
            # tool has silently ceased to exist.
            self._rehydrate_aidev(conv_id, stored)
            await ws.send_json(self._build_aidev_state(conv_id).model_dump())

        # Trigger the auto first turn on "no assistant message yet" rather than
        # "no stored messages": a hidden seed turn (a greeting whose LLM call died,
        # or a `[SHARED EXERCISE]` marker) is not a delivered first turn, so the
        # greeting must still fire. `_begin_auto_greeting` re-checks and locks.
        has_assistant = any(m.role == "assistant" for m in stored)

        if kind == "student" and not has_assistant:
            spawn(self._send_auto_greeting(conv_id))

        if kind == "pair_coder" and not has_assistant:
            spawn(self._send_auto_pair_greeting(conv_id))

        if kind == "broken_code" and not has_assistant:
            spawn(self._send_auto_broken_code_greeting(conv_id))

        if kind == "ai_assisted_dev" and not has_assistant:
            spawn(self._send_auto_aidev_greeting(conv_id))

        if kind == "predict_run" and not has_assistant:
            spawn(self._send_auto_predict_run_greeting(conv_id))

        if kind == "testout" and not has_assistant:
            spawn(self._send_auto_assessor_greeting(conv_id))

        # Every new mentor_standalone conversation takes an auto first turn now
        # (not just the first-ever one) — including conversations seeded from a
        # share, which open with hidden `[SHARED EXERCISE]` markers. The opening
        # move is chosen from prompt sections inside the handler.
        if kind == "mentor_standalone" and not has_assistant:
            spawn(self._send_auto_mentor_greeting(conv_id))

        # The in-session popup mentor greets too: a short, context-aware opening
        # (it can already see the parent exercise and the student's live code).
        if kind == "mentor" and is_popup and not has_assistant:
            spawn(self._send_auto_popup_mentor_greeting(conv_id))

        if kind in ("pair_coder", "broken_code"):
            exercise = self._session_exercise.get(conv_id)
            snapshot = await self._repo.get_code_snapshot(conv_id)
            if snapshot:
                lang, code = snapshot
                filename = "solution.py" if lang == "python" else "solution.sh"
                await ws.send_json(
                    CodeUpdate(filename=filename, language=lang, content=code).model_dump()
                )
            elif exercise:
                # Sent even when the starter code is blank: the client's editor
                # language defaults to python and only ever changes on a
                # code_update, so a bash exercise with no starter code would
                # otherwise be edited — and run — as python.
                lang = exercise.starter_code_language or "python"
                filename = "solution.py" if lang == "python" else "solution.sh"
                await ws.send_json(
                    CodeUpdate(
                        filename=filename, language=lang, content=exercise.starter_code or ""
                    ).model_dump()
                )
        return True

    async def _load_sandbox_listing(self, conv_id: str, exercise: Exercise | None) -> None:
        """Cache the exercise's sandbox file listing for this session.

        Read once here rather than at render time: ``_render_*_system`` is sync and
        runs on every turn, and the listing is static for an exercise version, so
        it belongs in the cacheable system prefix and not in a per-turn query.
        """
        self._session_sandbox_listing[conv_id] = None
        if exercise is None or self._sandbox_repo is None:
            return
        try:
            self._session_sandbox_listing[conv_id] = await self._sandbox_repo.get(
                exercise.id
            )
        except Exception:
            logger.warning("sandbox listing lookup failed for exercise %s", exercise.id)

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
        self,
        exercise: Exercise | None,
        topic_uid: str | None = None,
        topic_index: int | None = None,
    ) -> str:
        """The topic this session is bound to, or '' for the parent row.

        A uid is honoured only when it names a topic the exercise still has: one
        left over from a topic the manager deleted must not silently bind the
        session to a neighbour. ``topic_index`` is the pre-uid fallback, used
        only when no uid is supplied — a tab that joined before a deploy still
        sends one.
        """
        if exercise is None or exercise.kind != "ta_office_hours":
            return ""
        try:
            topics = json.loads(exercise.ta_topics_json or "[]")
        except json.JSONDecodeError:
            return ""
        if not isinstance(topics, list):
            return ""
        entries = [item for item in topics if isinstance(item, dict)]
        if topic_uid:
            for topic in entries:
                if str(topic.get("uid", "")) == topic_uid:
                    return topic_uid
            return ""
        if topic_index is None or topic_index < 0 or topic_index >= len(entries):
            return ""
        return str(entries[topic_index].get("uid", ""))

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
            exercise, self._session_topic_uid.get(conv_id)
        )
        await self._user_state_repo.set_status(
            user_id, exercise.id, status=status, topic_uid=topic_uid
        )

    async def _promote_progress(self, conv_id: str, user_id: int | None) -> None:
        """Mark the current (user, exercise, topic) started, never lowering it.

        Same no-op conditions as ``_record_progress``; the difference is that
        this one can only lift ``not_started``, so it is safe to call on every
        join — including a return visit to a topic the student marked finished.
        """
        if self._user_state_repo is None or not user_id:
            return
        exercise = self._session_exercise.get(conv_id)
        if exercise is None:
            return
        topic_uid = self._resolve_topic_uid(
            exercise, self._session_topic_uid.get(conv_id)
        )
        await self._user_state_repo.promote_to_in_progress(
            user_id, exercise.id, topic_uid=topic_uid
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
        await self._repo.archive_session(conv_id)
        await self._broadcast(conv_id, TerminalClear())
        await self._broadcast(conv_id, CodeClear())

    async def on_archive_session(self, conv_id: str, user: UserRef | None = None) -> None:
        if not await self._require_owner(conv_id, user):
            return
        await self._repo.archive_session(conv_id)
        self._code_state.pop(conv_id, None)
        self._session_exercise.pop(conv_id, None)

    async def on_chat_message(
        self,
        *,
        conv_id: str,
        content: str,
        code: str | None = None,
        code_language: str | None = None,
        terminal_output: str | None = None,
        user: UserRef | None = None,
    ) -> None:
        if not await self._require_owner(conv_id, user):
            return
        user_id = user.id if user is not None else None
        kind = kind_for_conv_id(conv_id)
        prediction_uid = _prediction_item_uid(content) if kind == "predict_run" else None
        if prediction_uid is not None:
            # Deterministic ordering gate: a prediction is only accepted for the
            # current (first not-yet-run) item, and never persisted otherwise, so a
            # non-UI client can't commit predictions out of order or after the run.
            _, _, _, current, _ = await self._predict_run_progress(conv_id)
            if current is None or prediction_uid != current:
                await self._broadcast(
                    conv_id,
                    SystemMessage(content="That snippet isn't the active one — predict the current snippet."),
                )
                return
        if kind == "ai_assisted_dev":
            # Everything the persona learns, the student typed on purpose. The
            # client rides the editor contents (`[CODE CHANGE]`) and any pending
            # run output (`[TERMINAL OUTPUT]`) along with each turn; both are
            # implicit context here. The probe script is the worse of the two —
            # it exposes every edge case the student thought to test, which is a
            # direct read on the spec the persona is deliberately denied. The
            # student may still paste output deliberately; that is typed text
            # and survives. Stripped server-side as well as client-side so a
            # stale or hand-rolled client cannot reopen the channel.
            content = split_code_change(content)[0]
            code = code_language = terminal_output = None
        # The three parts arrive separately so each can carry its own budget, and
        # become one message here — the stored wire format is unchanged, so
        # transcripts, the display strip and ``extract_code_change`` below all
        # keep reading what they always read.
        content = compose_chat_content(
            content,
            code=code,
            language=code_language,
            terminal_output=terminal_output,
        )
        user_message = await self._repo.append_message(conv_id, "user", content)
        # A [CODE CHANGE] message rides the student's edited code along with the
        # chat turn. Persist it as the current snapshot so tools like
        # run_hidden_tests test what the student is editing — but do not re-run
        # the code (the editor already holds it client-side).
        edited = extract_code_change(content)
        if edited is not None:
            snap_language, snap_code = edited
            self._code_state[conv_id] = (snap_language, snap_code)
            await self._repo.save_code_snapshot(conv_id, snap_language, snap_code)
        await self._record_progress(conv_id, user_id, "in_progress")
        if prediction_uid is not None:
            # The prediction now exists, so the server unlocks Run for this item.
            # Broadcast before the (slower) LLM ack so the button enables promptly.
            await self._broadcast_predict_run_state(conv_id)
        history = _to_llm_history(await self._repo.list_messages(conv_id))

        try:
            await self._dispatch_llm(
                conv_id=conv_id,
                kind=kind,
                history=history,
                user_id=user_id,
            )
        except SpendLimitExceededError:
            # The turn was rejected pre-flight (over daily cap) with no AI reply.
            # Roll back the just-persisted user message so a later retry of the
            # same text doesn't leave a duplicate turn in the transcript once the
            # cap resets. The client keeps the text and offers a Retry button.
            if user_message is not None:
                await self._repo.delete_message(user_message.id)
            await self._broadcast(conv_id, RateLimitedMessage(reason="spend_limit"))
        except LLMProviderError as exc:
            # The error is raised by the LLM call before any reply is persisted,
            # so — exactly like the daily-cap path — roll back the just-persisted
            # user message either way. What differs is whether the client should
            # retry: a 401/403 is an auth/permission/configuration failure that
            # will not fix itself on retry, whereas outages/overloads (5xx/429/
            # network) are transient and worth resending once the API recovers.
            is_auth_error = exc.status_code in (401, 403)
            if is_auth_error:
                logger.error(
                    "LLM call rejected as unauthorized (status=%s) for %s — "
                    "check the provider API key / model permissions",
                    exc.status_code,
                    conv_id,
                )
            else:
                logger.exception("LLM call failed with a connection issue for %s", conv_id)
            if user_message is not None:
                await self._repo.delete_message(user_message.id)
            notice = _AUTH_ERROR_NOTICE if is_auth_error else _CONNECTION_ISSUE_NOTICE
            await self._broadcast(
                conv_id, SystemMessage(content=notice, retryable=not is_auth_error)
            )

        # Summarisation is NOT fired here: running the pipeline every few turns is
        # expensive (the manager-profile rebuild re-synthesises the whole profile
        # each time) and provides no in-session value — the popup mentor reads the
        # live transcript directly, not the pipeline's cross-session learning brief.
        # It now runs only on session end: end_session / last-socket disconnect /
        # archive_session / chat_cleared.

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
        on_preamble=None,
    ) -> str:
        """One pair-coder LLM call, with the hidden-test tool when the exercise has one."""
        if self._has_hidden_test_tool(exercise):
            return await self._llm.complete_with_tools(
                system=system,
                messages=messages,
                tools=[RUN_HIDDEN_TESTS_TOOL],
                tool_executor=self._pair_tool_call(
                    conv_id=conv_id, user_id=user_id, exercise=exercise
                ),
                output_config=output_config,
                cache=True,
                user_id=user_id,
                label=self.usage_label(conv_id, "pair_coder"),
                conv_id=conv_id,
                on_delta=on_delta,
                on_preamble=on_preamble,
                on_tool_use=lambda name: notify_tool_use(self, conv_id, name),
            )
        return await self._llm.complete(
            system=system,
            messages=messages,
            output_config=output_config,
            cache=True,
            user_id=user_id,
            label=self.usage_label(conv_id, "pair_coder"),
            conv_id=conv_id,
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
        handler = self._personas.resolve_handler(conv_id)
        await handler.dispatch(
            DispatchContext(
                svc=self, conv_id=conv_id, history=history, user_id=user_id
            )
        )

    async def maybe_run_pipeline(
        self,
        conv_id: str,
        user_id: int | None,
        summarizer: "Summarizer",
    ) -> bool:
        """Fire the summarisation pipeline if there is new unsummarised work.

        Returns True only when the pipeline actually ran (or opened a batch for)
        this session, and False for every declined or no-op path. The backstop
        sweep reports that count, so it must mean work done: counting the *call*
        instead made a sweep that did nothing log as though it had.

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
            return False
        self._pipeline_started.add(conv_id)
        self._pipeline_done[conv_id] = asyncio.Event()
        try:
            kind = kind_for_conv_id(conv_id)
            # `mentor` (the in-session popup) is deliberately absent: its turns are
            # spliced into its parent exercise session's pass, so summarising it
            # here would both double-bill and produce a verdict drawn from help
            # with no sight of the work it fed into.
            if kind not in (
                "student", "pair_coder", "mentor_standalone",
                "broken_code", "predict_run", "ai_assisted_dev", "testout",
            ):
                logger.debug("summarisation pipeline skipped: unsupported kind=%s for %s", kind, conv_id)
                return False
            # Manager "test exercise" runs never feed summarization/analytics:
            # they exist only for the manager to preview the exercise. Check the
            # persisted flag (the in-memory map may be empty in the sweep path).
            session = await self._repo.get_session(conv_id)
            if session is not None and session.is_test_run:
                logger.debug("summarisation pipeline skipped: test run for %s", conv_id)
                return False
            # Manager-owned sessions never feed learning-evidence extraction. A
            # manager is an instructor, not a tracked learner, so their practice
            # must never write student evidence. This is the catch-all for the
            # cases the is_test_run flag above does NOT cover: a mentor popup
            # opened during a test-exercise run (owned by the manager, but carrying
            # no test flag of its own) and a manager "view as user" impersonation
            # session (an ordinary student-kind session owned by the manager).
            owner_id = user_id if user_id is not None else (
                session.user_id if session is not None else None
            )
            if await self._owner_is_manager(owner_id):
                logger.debug(
                    "summarisation pipeline skipped: manager-owned session %s", conv_id,
                )
                return False
            # Mentor standalone sessions are not summarized by default: most carry no
            # learning signal (logistics, meta, exercise-design chats). The mentor sets
            # the learning_signal flag when the conversation becomes a mentor-mentee
            # discussion of course concepts worth scoring. Gating here (the single
            # pipeline chokepoint) also keeps the backstop sweep and the manager-analytics
            # branch from running on unflagged mentor sessions.
            if kind == "mentor_standalone" and not (
                session is not None and session.learning_signal
            ):
                logger.debug(
                    "summarisation pipeline skipped: mentor session not flagged with "
                    "learning_signal for %s", conv_id,
                )
                return False

            messages = await self._repo.list_messages(conv_id)
            if not messages:
                return False
            # A session already queued on a batch must not be re-submitted. Its
            # watermark is deliberately unadvanced until results land, so the
            # backstop sweep keeps listing it — without this guard every sweep
            # tick would open another batch for work already in flight, which
            # would multiply cost rather than reduce it. A failed or expired
            # batch moves the session out of 'queued', making it eligible again.
            if await self._repo.get_pipeline_status(conv_id) == "queued":
                logger.debug(
                    "summarisation pipeline skipped: %s is already queued on a batch",
                    conv_id,
                )
                return False
            watermark = await self._repo.get_last_summarized_message_id(conv_id)
            max_message_id = max(m.id for m in messages)
            if max_message_id <= watermark:
                logger.debug(
                    "summarisation pipeline skipped: nothing new for %s (watermark=%d, latest=%d)",
                    conv_id, watermark, max_message_id,
                )
                return False
            # What counts as a turn. content_json rows are tool_result plumbing
            # (role="user"), and hidden rows are system-written seeds — the
            # auto-greeting the persona is answering, the `[SHARED EXERCISE]`
            # marker, the `[CHECKS p/t]` breadcrumb. Neither is a human turn, and
            # with a floor of one a seed alone would otherwise summarise a session
            # the student never spoke in.
            #
            # The warm-up floor is measured against the WHOLE conversation, not
            # just the turns since the watermark: once a session has cleared its
            # low-signal preamble it has cleared it for good, so a short trailing
            # burst after an earlier summary — exactly where late, high-signal
            # turns land — must still be summarised. "Is there anything new at
            # all?" is the watermark guard above, a concern kept separate from
            # this maturity gate.
            total_user_turns = [
                m for m in messages
                if m.role == "user" and m.content_json is None and not m.hidden
            ]
            # One genuine human turn, for every kind. The floor used to vary
            # (3 for office hours, 2 for pair coding / test-out / standalone
            # mentor) on the assumption that open-ended dialogue spends its first
            # exchanges on preamble that carries no scorable signal. User testing
            # says otherwise: students jump straight into informative messages, so
            # the higher floors were mostly discarding real sessions rather than
            # filtering noise.
            min_turns = 1
            # pair_coding also reaches completion via its hidden tests: a passing
            # run means the task is done even if the student solved it below the
            # floor, so a passing run bypasses the threshold entirely (mirrors the
            # summarizer's completion signal in _normalize_exercise_outcome_by_kind).
            completion_bypass = (
                kind == "pair_coder" and await self._pair_coding_tests_passed(conv_id)
            )
            if not completion_bypass and len(total_user_turns) < min_turns:
                logger.debug(
                    "summarisation pipeline skipped: only %d user turn(s) in "
                    "conversation %s (need %d)",
                    len(total_user_turns), conv_id, min_turns,
                )
                # Every caller here is terminal (end/archive/clear) or the
                # backstop sweep (which only dispatches disconnected sessions),
                # so too-few-turns means this session is wrapped up with nothing
                # worth summarizing. Mark it settled so the sweep stops
                # re-dispatching it every interval; if the student returns and
                # adds turns, the new max_id passes this mark and re-includes it.
                await self._repo.set_sweep_settled_message_id(conv_id, max_message_id)
                return False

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
                if await self._should_batch_summaries():
                    await self._queue_pipeline_batch(
                        conv_id, user_id, persona_name, messages,
                        prior_events=prior_events,
                        max_message_id=max_message_id,
                    )
                    # Deliberately no watermark advance and no 'complete': the
                    # work is queued, not done. The batch handler finishes both
                    # when results land (see summarization/batch_handler.py).
                    return True
                await summarizer.run_pipeline(
                    conv_id, user_id, persona_name, messages,
                    prior_events=prior_events,
                )
                await self._repo.set_last_summarized_message_id(conv_id, max_message_id)
                await self._repo.set_pipeline_status(conv_id, "complete")
            except SpendLimitExceededError:
                # The student is over their daily cap, so the (uncached) pipeline
                # call was rejected pre-flight — no cost, no output. This is a
                # deferral, not a failure: leave the watermark unadvanced so the
                # backstop sweep retries after the cap resets next UTC day. Mark
                # it distinctly so it doesn't flap as 'failed' or alarm in logs.
                logger.info(
                    "summarisation pipeline deferred (daily cap) for %s; "
                    "will retry after reset", conv_id,
                )
                await self._repo.set_pipeline_status(conv_id, "deferred_cap")
            except Exception as exc:
                # Parked, not retried. The provider SDK has already exhausted its
                # own transport retries by this point, so what is left either
                # needs a human or cannot succeed at all — and where the failure
                # came *after* a billed response, re-firing it every sweep spends
                # the student's own limit until it locks them out. The reason is
                # stored so a manager can tell those apart.
                logger.error("summarisation pipeline failed for %s", conv_id, exc_info=True)
                await self._repo.record_pipeline_failure(
                    conv_id, f"{type(exc).__name__}: {exc}"
                )
            # Reached after a completed run, a spend deferral or a parked
            # failure alike: the pipeline was dispatched either way, and what
            # became of it is the pipeline_status, not the sweep's business.
            return True
        finally:
            # In-flight lock releases on every exit path so subsequent calls
            # can re-fire once new messages accumulate.
            self._pipeline_started.discard(conv_id)
            done = self._pipeline_done.pop(conv_id, None)
            if done is not None:
                done.set()

    async def _should_batch_summaries(self) -> bool:
        """Whether session summaries go through the provider's batch API.

        On by default: batching roughly halves the price of a summary, and a
        one-session batch measurably returns in minutes against a contractual
        24h window. The trade is still real — a student could in principle open
        the mentor before their debrief exists — so a deployment opts out with
        the ``batch_session_summaries`` config key, and the toggle is inert
        unless the active provider can actually batch.
        """
        if self._config_repo is None or self._llm is None:
            return False
        enabled = await self._config_repo.get("batch_session_summaries")
        if str(enabled).lower() not in ("1", "true", "yes", "on"):
            return False
        try:
            return await self._llm.batch_supported()
        except Exception:  # noqa: BLE001 - never let a config probe break a turn
            logger.exception("could not determine batch support; summarising live")
            return False

    async def _queue_pipeline_batch(
        self,
        conv_id: str,
        user_id: int,
        persona_name: str,
        messages: list,
        *,
        prior_events: list[dict] | None,
        max_message_id: int,
    ) -> None:
        """Submit this session's extraction as deferred batch work."""
        from ..summarization.batch_handler import SESSION_SUMMARY_KIND

        llm_kwargs, payload = await self._summarizer.prepare_batch_submission(
            conv_id, user_id, persona_name, messages, prior_events=prior_events,
        )
        # The watermark to advance once results land, captured now so a session
        # that keeps growing cannot have later messages marked as summarised.
        payload["max_message_id"] = max_message_id
        batch_id = await self._llm.submit_batch(
            kind=SESSION_SUMMARY_KIND,
            items=[(conv_id, llm_kwargs)],
            payload={conv_id: payload},
        )
        await self._repo.set_pipeline_status(conv_id, "queued")
        logger.info("queued batched summary for %s in batch %s", conv_id, batch_id)

    async def _pair_coding_tests_passed(self, conv_id: str) -> bool:
        """True if the pair-coding session's latest hidden-test run passed.

        Mirrors the summarizer's completion signal
        (``_normalize_exercise_outcome_by_kind``): a passing run means the task
        is verifiably complete, so the session is worth summarising even if the
        student solved it in a single turn — below the normal warm-up floor.
        """
        if self._evidence_repo is None:
            return False
        runs = await self._evidence_repo.list_hidden_test_runs(conv_id=conv_id)
        return bool(runs) and runs[-1].status == "passed"

    def clear_session_state(self, conv_id: str) -> None:
        """Drop per-conversation in-memory context.

        Called when the last socket for a conversation disconnects; everything
        here is re-populated by the next join, so the dicts must not grow for
        the lifetime of the process.
        """
        self._code_state.pop(conv_id, None)
        self._session_exercise.pop(conv_id, None)
        self._session_topic_uid.pop(conv_id, None)
        self._session_mode.pop(conv_id, None)
        self._session_parent_code.pop(conv_id, None)
        self._session_user.pop(conv_id, None)
        self._session_preferred_name.pop(conv_id, None)
        self._session_is_test.pop(conv_id, None)

    @staticmethod
    async def resolve_playground_image(image_repo, slug: str | None) -> dict:
        """Resolve a client-supplied playground image slug to runner kwargs.

        The playground is the only session with no exercise, so its image comes
        from the client. The slug is therefore **looked up**, never used as a
        tag: passing a client string through to ``containers.create`` would let
        a hand-rolled client run any image on the host. Anything unknown or not
        yet built resolves to the default rather than failing the run, so a
        stale picker selection still executes somewhere sensible.
        """
        if image_repo is None or not slug:
            return {}
        image = await image_repo.get_by_slug(slug)
        if image is None or not image.is_usable:
            return {}
        kwargs: dict = {"image": image.tag}
        if image.default_mem_limit_mb is not None:
            kwargs["mem_limit_mb"] = image.default_mem_limit_mb
        return kwargs

    def _playground_run_kwargs(
        self,
        conv_id: str,
        before_script: str | None,
        user: UserRef | None,
        mem_limit_mb: int | None = None,
        timeout_s: int | None = None,
    ) -> dict:
        """Mounted files, setup script and resource limits for a playground run.

        All of it is the manager's own: the files from their per-user scratch
        area, the rest off the run frame — the editor's current, unsaved text,
        as every authoring diagnostic already does. Files are keyed on
        ``users.id`` rather than the conversation, so a re-minted playground
        conv_id still finds them.

        The limits are applied *after* the image's own floor, mirroring how an
        exercise's overrides beat the image default: the manager set these to
        find out what an exercise will need, so nothing may quietly widen them.
        """
        if kind_for_conv_id(conv_id) != "playground":
            return {}
        kwargs: dict = {}
        if before_script and before_script.strip():
            kwargs["before_script"] = before_script
        if mem_limit_mb is not None:
            kwargs["mem_limit_mb"] = mem_limit_mb
        if timeout_s is not None:
            kwargs["timeout_s"] = timeout_s
        ref = user or self._session_user.get(conv_id)
        if self._playground_file_store is not None and ref is not None:
            files = self._playground_file_store.files_for_run(ref.id)
            if files:
                kwargs["data_files"] = files
        return kwargs

    async def on_run_code(
        self,
        *,
        conv_id: str,
        language: str,
        content: str,
        args: str = "",
        image_slug: str | None = None,
        before_script: str | None = None,
        mem_limit_mb: int | None = None,
        timeout_s: int | None = None,
        user: UserRef | None = None,
    ) -> None:
        if not await self._require_owner(conv_id, user):
            return
        if kind_for_conv_id(conv_id) == "predict_run":
            # The runner is the answer key: ignore any client-supplied code and run
            # the current item's stored snippet verbatim, gated on a prediction.
            await self._handle_predict_run_run(conv_id, user)
            return
        # Broken-code sessions stay locked until the coach unlocks the editor;
        # reject run requests until then so a non-UI client cannot bypass the gate.
        if kind_for_conv_id(conv_id) == "broken_code" and not await self._is_editor_unlocked(conv_id):
            await self._broadcast(
                conv_id,
                SystemMessage(content="Submit a sound diagnosis before running the code."),
            )
            return
        await self._handle_code_emission(
            conv_id,
            language=self._run_language(conv_id, language),
            content=content,
            args=args,
            image_slug=image_slug,
            # Playground-only, exactly like image_slug. Everywhere else the
            # exercise owns the setup script and the limits, and honouring a
            # client's would let a hand-rolled one overwrite the exercise's
            # mounted data files, replace the bytecode tool an ai_assisted_dev
            # session installs, or lift its own memory cap and timeout.
            before_script=(
                before_script if kind_for_conv_id(conv_id) == "playground" else None
            ),
            mem_limit_mb=mem_limit_mb if kind_for_conv_id(conv_id) == "playground" else None,
            timeout_s=timeout_s if kind_for_conv_id(conv_id) == "playground" else None,
            user=user,
        )

    def _run_language(self, conv_id: str, client_language: str) -> str:
        """Resolve the language a run executes in, preferring the exercise's.

        The client sends the language its editor is showing, but that is only a
        hint: an exercise that declares one is the authority, so neither a stale
        editor default nor a hand-rolled WebSocket client can run bash source
        through python3. Sessions with no exercise (the code playground) or an
        exercise that declares no language keep the client's choice.

        ``ai_assisted_dev`` is the exception, and in the opposite direction: what
        runs there is the student's *probe script*, which is bash by construction
        (the view has no language control at all). The exercise row is pinned to
        bash at save, but rows written before that pin — or by a course import —
        can still say python, and honouring one would run every probe through
        python3. Pinning here repairs them without a migration.
        """
        if kind_for_conv_id(conv_id) == "ai_assisted_dev":
            return "bash"
        exercise = self._session_exercise.get(conv_id)
        if exercise is None:
            return client_language
        return exercise.starter_code_language or client_language

    async def notify_exercise_reset(self, conv_ids: Sequence[str]) -> None:
        """Tell exactly these sessions they have been archived.

        Takes conversations rather than an exercise id because the caller is the
        only one that knows which sessions an edit actually reached: a TA
        office-hours edit is scoped to one topic, and the sessions in the other
        topics must hear nothing at all.
        """
        msg = ExerciseReset()
        for conv_id in conv_ids:
            await self._broadcast(conv_id, msg)

    async def notify_exercise_updated(
        self, conv_ids: Sequence[str], *, severity: str = "divergent"
    ) -> None:
        """Tell these sessions the exercise changed but they were kept."""
        from ..ws.protocol import ExerciseUpdated
        msg = ExerciseUpdated(severity=severity)
        for conv_id in conv_ids:
            await self._broadcast(conv_id, msg)

    def _has_hidden_test_tool(self, exercise: Exercise | None) -> bool:
        return has_hidden_test_tool(exercise, evidence_repo=self._evidence_repo)

    def _pair_tool_call(self, *, conv_id, user_id, exercise):
        """Bind a 2-arg tool_executor for the pair/broken-code hidden-test tool.

        Broken-code sessions also expose ``unlock_editor``, handled here (rather
        than in ``PairToolExecutor``) because granting edit access broadcasts to
        the client and persists session state via ChatService helpers.
        """
        executor = PairToolExecutor(
            runner=self._runner,
            evidence_repo=self._evidence_repo,
            conv_repo=self._repo,
            file_store=self._file_store,
            image_repo=self._image_repo,
        )

        async def _run(tool_name: str, tool_input: dict) -> str:
            if tool_name == "unlock_editor":
                return await self._unlock_broken_code_editor(conv_id)
            return await executor.execute(
                conv_id=conv_id,
                user_id=user_id,
                exercise=exercise,
                code_state_fallback=self._code_state.get(conv_id),
                tool_name=tool_name,
                tool_input=tool_input,
            )

        return _run

    async def _is_editor_unlocked(self, conv_id: str) -> bool:
        """True once the coach has unlocked the broken-code editor for this session."""
        return any(
            m.content == EDITOR_UNLOCKED_MARKER
            for m in await self._repo.list_messages(conv_id)
        )

    async def _unlock_broken_code_editor(self, conv_id: str) -> str:
        """Grant the student edit/run access: persist a hidden breadcrumb (idempotent)
        and notify the live client. Returns the tool result for the coach."""
        from ..ws.protocol import EditorUnlocked

        if not await self._is_editor_unlocked(conv_id):
            await self._repo.append_message(
                conv_id, "assistant", EDITOR_UNLOCKED_MARKER, hidden=True
            )
        await self._broadcast(conv_id, EditorUnlocked(conv_id=conv_id))
        return "The editor is now unlocked; the student can edit and run the code."

    # ---- Student reply handling --------------------------------------------

    async def _handle_student_reply(
        self,
        conv_id: str,
        raw: str,
        stream: ReplyStream | None = None,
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

    async def _handle_ai_assisted_dev_reply(
        self,
        conv_id: str,
        raw: str,
        stream: ReplyStream | None = None,
        ts: str | None = None,
        exercise=None,
    ) -> None:
        """Apply an AI-assisted-development reply, keeping the code server-side.

        The mirror image of ``_handle_pair_reply``'s navigator branch: the
        ``response_message`` is broadcast exactly as usual, and the ``code`` is
        deliberately *not*. It never becomes a ``CodeUpdate``, so it never
        crosses the socket — the student's only access to it is through running
        the tool. ``decision_log`` is likewise held back; it is the debrief's
        material, not the session's.
        """
        streamed = stream is not None and await stream.end(ts=ts)
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning(
                "ai_assisted_dev reply was not valid JSON on %s; raw=%r", conv_id, raw
            )
            parsed = {"response_message": raw, "code": {"language": "none"}}

        message_body = parsed.get("response_message", "")
        if message_body and not streamed:
            await self._broadcast(
                conv_id,
                ServerChatMessage(
                    conv_id=conv_id, sender="AI Coder", content=message_body
                ),
            )

        log = parsed.get("decision_log")
        if isinstance(log, list):
            self._aidev_decisions[conv_id] = log

        code = parsed.get("code") or {}
        if code.get("language") == "python" and (code.get("content") or "").strip():
            previous = self._aidev_solution.get(conv_id)
            self._aidev_solution[conv_id] = code["content"]
            if previous != code["content"]:
                # The code surface (the tool's --help) is now stale. Refresh it
                # in the same turn, and drop a breadcrumb: without one the
                # student writes probes against an interface that has already
                # moved and loses time to a phantom bug.
                await self._capture_aidev_help(conv_id)
                await self._broadcast(
                    conv_id, SystemMessage(content=AIDEV_INTERFACE_CHANGED_MARKER)
                )
        await self._broadcast_aidev_state(conv_id)

    def _aidev_solution_code(self, conv_id: str) -> str | None:
        """The persona's current tool source, or None before it has written any."""
        return self._aidev_solution.get(conv_id)

    # ---- ai_assisted_dev: code surface, submission, reveal -----------------

    async def _capture_aidev_help(self, conv_id: str) -> None:
        """Refresh the code surface by running the tool's own ``--help``.

        Executed rather than authored: a panel the persona *describes* can drift
        from the tool that exists, and the student has no way to tell. Running it
        makes the surface true by construction. A tool with no working ``--help``
        shows whatever it actually said (including an error), which is itself
        information the student can act on.
        """
        solution = self._aidev_solution.get(conv_id)
        exercise = self._session_exercise.get(conv_id)
        tool = tool_name_from_contract(
            exercise.invocation_contract if exercise else None
        )
        if not solution or not tool:
            return
        # The whole capture is best-effort: the surface is a convenience, and a
        # sandbox that refuses to start must not take the conversation turn down
        # with it. The student keeps a stale panel rather than a dead session.
        try:
            run_kwargs = await build_run_kwargs(
                exercise, self._file_store, self._image_repo
            )
            run_kwargs["before_script"] = compose_before_script(
                run_kwargs.get("before_script"),
                solution,
                exercise.invocation_contract if exercise else None,
            )
            result = await self._runner.run(f"{tool} --help", "bash", "", **run_kwargs)
            text = (result.stdout or "").strip() or (result.stderr or "").strip()
        except Exception:
            logger.warning("aidev help capture failed on %s", conv_id, exc_info=True)
            return
        self._aidev_help[conv_id] = strip_setup_marker(text)

    def _aidev_decisions_for_debrief(self, conv_id: str) -> list[AidevDecision]:
        """The exercise's decision points paired with what the persona did.

        Only reached once the exercise is complete. A point the persona never
        logged still appears — "not recorded" is honest, and a missing row would
        read as though the brief had covered it.
        """
        exercise = self._session_exercise.get(conv_id)
        try:
            points = json.loads(exercise.decision_points_json or "[]") if exercise else []
        except json.JSONDecodeError:
            points = []
        logged = {
            str(entry.get("point_uid", "")): entry
            for entry in self._aidev_decisions.get(conv_id, [])
            if isinstance(entry, dict)
        }
        decisions: list[AidevDecision] = []
        for point in points:
            if not isinstance(point, dict):
                continue
            uid = str(point.get("point_uid", ""))
            entry = logged.get(uid, {})
            decisions.append(AidevDecision(
                point_uid=uid,
                text=str(point.get("text", "")),
                reading=str(entry.get("reading", "")) or "not recorded",
                pinned_by_student=bool(entry.get("pinned_by_student", False)),
            ))
        return decisions

    def _rehydrate_aidev(self, conv_id: str, stored: list) -> None:
        """Rebuild the tool and decision log from the transcript.

        The persona's replies are persisted raw, so the newest one carrying code
        is the current tool. Reading backwards means a later turn that answered a
        question without rewriting anything does not erase it.
        """
        if conv_id in self._aidev_solution:
            return
        for msg in reversed(stored):
            if msg.role != "assistant":
                continue
            try:
                parsed = json.loads(msg.content)
            except (json.JSONDecodeError, TypeError):
                continue
            code = (parsed.get("code") or {}).get("content") or ""
            if code.strip():
                self._aidev_solution[conv_id] = code
                log = parsed.get("decision_log")
                if isinstance(log, list):
                    self._aidev_decisions.setdefault(conv_id, log)
                return

    async def _send_auto_aidev_greeting(self, conv_id: str) -> None:
        """The opening turn, which inverts every other kind's.

        Elsewhere the persona greets knowing the exercise. Here it opens by
        saying it does not know what it is building and asking — which is the
        clearest possible statement of who holds the specification.
        """
        greeting = "Hi."
        if not await self._begin_auto_greeting(conv_id, greeting):
            return
        try:
            raw = await self._run_greeting_llm(conv_id, lambda: self._llm.complete(
                system=self._render_ai_assisted_dev_system(conv_id),
                messages=[{"role": "user", "content": greeting}],
                output_config=AIDEV_OUTPUT_CONFIG,
                cache=True,
                user_id=self._session_uid(conv_id),
                label=self.usage_label(conv_id, "ai_assisted_dev"),
                conv_id=conv_id,
            ))
            if raw is None:
                return
            await self._repo.append_message(conv_id, "assistant", raw)
            await self._handle_ai_assisted_dev_reply(conv_id, raw)
        finally:
            self._greeting_in_flight.discard(conv_id)

    def _aidev_points(self, conv_id: str) -> list[dict]:
        """The exercise's authored decision points, or an empty list."""
        exercise = self._session_exercise.get(conv_id)
        try:
            points = json.loads(exercise.decision_points_json or "[]") if exercise else []
        except json.JSONDecodeError:
            return []
        return [p for p in points if isinstance(p, dict) and str(p.get("text", "")).strip()]

    def _aidev_unpinned_uids(self, conv_id: str) -> list[str]:
        """Points the student's instructions have not settled, in authored order.

        A point the persona never logged counts as open: "not recorded" is not
        "settled", and the debrief already reads it that way. Judged from the
        persona's own log, which is why this is feedback and never the completion
        gate — a check is measured, this is the persona's opinion of what the
        student's words covered.
        """
        logged = {
            str(entry.get("point_uid", "")): entry
            for entry in self._aidev_decisions.get(conv_id, [])
            if isinstance(entry, dict)
        }
        return [
            uid for uid in (str(p.get("point_uid", "")) for p in self._aidev_points(conv_id))
            if not bool(logged.get(uid, {}).get("pinned_by_student", False))
        ]

    def _build_aidev_state(self, conv_id: str) -> AidevState:
        exercise = self._session_exercise.get(conv_id)
        outcomes = self._aidev_last_run.get(conv_id, [])
        failed = [o for o in outcomes if not o.passed]
        submitted = conv_id in self._aidev_last_run
        complete = submitted and not failed
        revealed_uids = self._aidev_revealed.get(conv_id, [])
        by_uid = {o.check_uid: o for o in outcomes}
        hints = {
            str(p.get("point_uid", "")): str(p.get("hint", ""))
            for p in self._aidev_points(conv_id)
        }
        return AidevState(
            conv_id=conv_id,
            invocation_contract=(exercise.invocation_contract or "") if exercise else "",
            help_text=self._aidev_help.get(conv_id),
            tool_exists=bool(self._aidev_solution.get(conv_id)),
            submissions_used=self._aidev_submissions.get(conv_id, 0),
            submission_limit=exercise.submission_limit if exercise else 3,
            checks_total=len(outcomes),
            checks_failed=len(failed),
            submitted=submitted,
            complete=complete,
            revealed=[
                AidevRevealedCheck(
                    check_uid=uid,
                    label=by_uid[uid].label,
                    message=by_uid[uid].message,
                )
                for uid in revealed_uids if uid in by_uid
            ],
            # Both are `None` until a submission has been spent — see AidevState.
            decisions_open=(
                len(self._aidev_open_points[conv_id])
                if conv_id in self._aidev_open_points else None
            ),
            decisions_total=(
                len(self._aidev_points(conv_id))
                if conv_id in self._aidev_open_points else None
            ),
            revealed_hints=[
                AidevRevealedHint(point_uid=uid, hint=hints[uid])
                for uid in self._aidev_revealed_hints.get(conv_id, [])
                if uid in hints
            ],
            decisions=self._aidev_decisions_for_debrief(conv_id) if complete else [],
            # The coverage gap, shown only at the end: which checks were still
            # failing the first time the student said they were done. Semantically
            # diffing their probe script against the checks is not computable;
            # this is, and it is the same question.
            missed_first_time=[
                o.label for o in self._aidev_first_run.get(conv_id, []) if not o.passed
            ] if complete else [],
        )

    async def _broadcast_aidev_state(self, conv_id: str) -> None:
        await self._broadcast(conv_id, self._build_aidev_state(conv_id))

    async def on_aidev_submit(self, *, conv_id: str, user: UserRef | None = None) -> None:
        """Spend one submission running the exercise's hidden checks.

        Reports how many failed and nothing more. Handing over the failing
        assertion here would turn the checks into the student's test suite, which
        is the exact substitution the budget exists to prevent — the assertions
        are reachable, one at a time, through ``on_aidev_reveal``.
        """
        if not await self._require_owner(conv_id, user):
            return
        exercise = self._session_exercise.get(conv_id)
        solution = self._aidev_solution.get(conv_id)
        if not solution:
            await self._broadcast(conv_id, SystemMessage(
                content="The AI hasn't written the tool yet — describe what you need first."
            ))
            await self._broadcast_aidev_state(conv_id)
            return
        checks = decode_checks(exercise.hidden_checks_json if exercise else None)
        if not checks:
            await self._broadcast(conv_id, SystemMessage(
                content="This exercise has no checks configured. Ask your instructor."
            ))
            await self._broadcast_aidev_state(conv_id)
            return
        limit = exercise.submission_limit if exercise else 3
        used = self._aidev_submissions.get(conv_id, 0)
        # 0 is a real value meaning unlimited, so compare explicitly rather than
        # treating a falsy limit as "no budget".
        if limit > 0 and used >= limit:
            await self._broadcast(conv_id, SystemMessage(
                content="You have no submissions left. Keep testing the tool yourself, "
                        "or reveal one of the failing checks."
            ))
            await self._broadcast_aidev_state(conv_id)
            return

        marker = self._aidev_marker or generate_marker()
        run_kwargs = await build_run_kwargs(exercise, self._file_store, self._image_repo)
        run_kwargs["before_script"] = compose_before_script(
            run_kwargs.get("before_script"),
            solution,
            exercise.invocation_contract if exercise else None,
        )
        result = await self._runner.run(
            build_check_script(checks, marker), "bash", "", **run_kwargs
        )
        self._aidev_submissions[conv_id] = used + 1
        outcomes = parse_check_output(result.stdout, checks, marker)
        self._aidev_last_run[conv_id] = outcomes
        # The first submission is the honest measure of the student's own
        # verification — whatever failed there is exactly what their probing had
        # not caught before they were willing to call the tool done. A later
        # clean pass must not erase it, so it is recorded once and never again.
        self._aidev_first_run.setdefault(conv_id, outcomes)
        # A resubmission is a fresh verdict: reveals from the previous run refer
        # to check outcomes that no longer hold. Bought *hints* are not cleared —
        # a hint is not a verdict on one run, and the student paid for the words.
        self._aidev_revealed[conv_id] = []
        # What the brief still leaves open, frozen at the moment of the
        # submission. The checks say whether the tool is right; this says how
        # much the student has still not told it — the question no arrangement of
        # checks can answer once several decisions compose into one output.
        self._aidev_open_points[conv_id] = self._aidev_unpinned_uids(conv_id)
        passed = sum(1 for o in outcomes if o.passed)
        # The deterministic breadcrumb the summarizer reads for completion. The
        # student never learns which checks failed, so a narrative verdict would
        # have nothing reliable to anchor to.
        await self._repo.append_message(
            conv_id, "user", checks_marker(passed, len(outcomes)), hidden=True
        )
        await self._record_progress(
            conv_id, self._session_uid(conv_id),
            "finished" if passed == len(outcomes) else "in_progress",
        )
        await self._broadcast_aidev_state(conv_id)

    async def on_aidev_reveal(
        self,
        *,
        conv_id: str,
        target: str = "check",
        user: UserRef | None = None,
    ) -> None:
        """Reveal one more failing check's message, or one open point's hint.

        Unlimited and free: the budget's job is to stop the checks replacing the
        student's own testing, not to leave a stuck student with nowhere to go.
        The count is recorded, which makes it a difficulty signal rather than a
        penalty.

        Both kinds are earned by a submission: a check message describes that
        run's failure, and an open point is only known to be open as of the
        snapshot that submission took.
        """
        if not await self._require_owner(conv_id, user):
            return
        if target == "decision":
            self._reveal_next_hint(conv_id)
            await self._broadcast_aidev_state(conv_id)
            return
        outcomes = self._aidev_last_run.get(conv_id)
        if not outcomes:
            return
        revealed = self._aidev_revealed.setdefault(conv_id, [])
        for outcome in outcomes:
            if not outcome.passed and outcome.check_uid not in revealed:
                revealed.append(outcome.check_uid)
                break
        await self._broadcast_aidev_state(conv_id)

    def _reveal_next_hint(self, conv_id: str) -> None:
        """Buy the hint for the first open point that has one.

        A point authored without a hint is skipped rather than revealed empty:
        hints are optional, so an exercise written before they existed still
        reports its open count and simply has nothing to sell.
        """
        open_uids = self._aidev_open_points.get(conv_id)
        if not open_uids:
            return
        hints = {
            str(p.get("point_uid", "")): str(p.get("hint", "")).strip()
            for p in self._aidev_points(conv_id)
        }
        bought = self._aidev_revealed_hints.setdefault(conv_id, [])
        for uid in open_uids:
            if hints.get(uid) and uid not in bought:
                bought.append(uid)
                return

    async def _handle_pair_reply(
        self,
        conv_id: str,
        mode: str,
        raw: str,
        stream: ReplyStream | None = None,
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
            # Navigator code is saved + shown but not executed; the student runs it.
            await self._handle_code_emission(
                conv_id,
                language=language,
                content=code.get("content", "") or "",
                args=code.get("args", "") or "",
                run=False,
            )

    async def _handle_code_emission(
        self,
        conv_id: str,
        *,
        language: str,
        content: str,
        args: str,
        run: bool = True,
        image_slug: str | None = None,
        before_script: str | None = None,
        mem_limit_mb: int | None = None,
        timeout_s: int | None = None,
        user: UserRef | None = None,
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

        # Navigator emission (run=False) saves + broadcasts the code but never
        # executes it: the student must click Run so the persona's "what would
        # this output?" question isn't answered by an automatic run (note 37).
        if not run:
            return

        exercise = self._session_exercise.get(conv_id)
        run_kwargs = await build_run_kwargs(exercise, self._file_store, self._image_repo)
        if kind_for_conv_id(conv_id) == "ai_assisted_dev":
            # The persona's tool is installed by the setup script, as bytecode
            # only, so it is invokable from the student's probe but not readable
            # in the container it runs in.
            run_kwargs["before_script"] = compose_before_script(
                run_kwargs.get("before_script"),
                self._aidev_solution_code(conv_id),
                exercise.invocation_contract if exercise else None,
            )
        if exercise is None:
            # Playground: no exercise to inherit from, so the client picks. Every
            # other session ignores image_slug — the exercise is the authority.
            run_kwargs.update(
                await self.resolve_playground_image(self._image_repo, image_slug)
            )
            run_kwargs.update(
                self._playground_run_kwargs(
                    conv_id, before_script, user, mem_limit_mb, timeout_s
                )
            )
        # Only the playground measures. It is the one place the numbers are for
        # the person watching — a manager sizing an exercise's limits — and the
        # instrumented run.sh costs a little on every other session's runs.
        is_playground = kind_for_conv_id(conv_id) == "playground"
        if is_playground:
            run_kwargs["collect_metrics"] = True
        result = await self._runner.run(content, language, args, **run_kwargs)
        resource_lines = (
            format_resource_lines(
                build_resource_report(
                    result,
                    mem_limit_mb=run_kwargs.get("mem_limit_mb"),
                    timeout_s=run_kwargs.get("timeout_s"),
                )
            )
            if is_playground
            else []
        )
        if result.exit_code != 0 and "code runner busy" in result.stderr:
            await self._broadcast(
                conv_id,
                SystemMessage(
                    content="The code runner is currently busy. Please try again in a moment."
                ),
            )
            return
        if is_setup_failure(result) and kind_for_conv_id(conv_id) == "playground":
            # The playground's setup script is the manager's own, and debugging
            # it is most of why it exists — so its error is the diagnostic, not
            # something to hide behind the notice below.
            await self._broadcast(
                conv_id,
                TerminalOutput(
                    lines=[
                        TerminalLine(
                            stream="info", text="Setup script failed — your code did not run."
                        ),
                        TerminalLine(
                            stream="stderr", text=strip_setup_marker(result.stderr).strip()
                        ),
                        # A setup script that dies for want of memory looks like
                        # any other failure without these.
                        *(TerminalLine(stream="info", text=t) for t in resource_lines),
                    ]
                ),
            )
            return
        if is_setup_failure(result):
            # The exercise's sandbox setup script failed. Never reveal the
            # script or its output to the student; log the setup stderr so a
            # manager can diagnose, and show a generic message.
            logger.warning(
                "before_script failed for %s (exercise %s): %s",
                conv_id,
                exercise.id if exercise is not None else "?",
                strip_setup_marker(result.stderr).strip(),
            )
            await self._broadcast(
                conv_id,
                SystemMessage(
                    content="This exercise's setup failed to run. "
                    "Please report this to your instructor."
                ),
            )
            return
        await self._record_probe_run(conv_id, exercise, content, args, result)
        interpreter = "python3" if language == "python" else "bash"
        stdin_line = f"{interpreter} {filename} {args}".rstrip()
        lines = [TerminalLine(stream="stdin", text=stdin_line)]
        if result.stdout:
            lines.append(TerminalLine(stream="stdout", text=result.stdout))
        if result.stderr:
            lines.append(TerminalLine(stream="stderr", text=result.stderr))
        lines.extend(TerminalLine(stream="info", text=t) for t in resource_lines)
        await self._broadcast(conv_id, TerminalOutput(lines=lines))

    async def _record_probe_run(
        self, conv_id: str, exercise, script: str, args: str, result
    ) -> None:
        """Keep an ``ai_assisted_dev`` probe: the script and what it printed.

        Only this kind. Everywhere else the code surface is the student's
        *solution*, already recorded as a snapshot and judged by hidden tests. In
        aidev the student never sees the tool's source, so what they run is not
        an attempt at a solution — it is an experiment, and the sequence of them
        is the exercise. Nothing else in the session records it: the snapshot
        column holds one script (each Run overwrites the last) and the output was
        broadcast to the browser and dropped.

        Deliberately not a message row. ``hidden`` does not keep a row out of the
        model's context, so a probe stored as a message would feed the student's
        experiments straight back to the persona — the specification leak this
        kind is built to prevent, and the reason the ``[CODE CHANGE]`` rider is
        stripped upstream.

        Best-effort: a probe that ran and printed something has already served
        the student, so a failure to file it must never surface as a failed run.
        """
        if kind_for_conv_id(conv_id) != "ai_assisted_dev":
            return
        if self._evidence_repo is None or exercise is None:
            return
        try:
            await self._evidence_repo.create_probe_run(
                conv_id=conv_id,
                exercise_id=exercise.id,
                user_id=self._session_uid(conv_id),
                script=script,
                args=args,
                exit_code=result.exit_code,
                stdout=result.stdout,
                stderr=result.stderr,
            )
        except Exception:  # noqa: BLE001 - evidence capture never breaks a run
            logger.exception("failed to record probe run for %s", conv_id)

    # ---- Auto-title --------------------------------------------------------

    async def _generate_auto_title(
        self,
        conv_id: str,
        messages: list[Message],
        *,
        user_id: int | None = None,
    ) -> None:
        try:
            convo = "\n".join(
                f"{m.role.upper()}: {m.content}"
                for m in messages
                if not m.hidden and m.content_json is None and m.role != POPUP_MARKER_ROLE
            )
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
                await self._broadcast(
                    conv_id,
                    ConversationTitleUpdated(conv_id=conv_id, title=stripped),
                )
            else:
                logger.warning("auto-title returned empty string for %s", conv_id)
        except Exception:
            logger.exception("auto-title generation failed for %s", conv_id)

    # ---- Auto-greeting -----------------------------------------------------

    async def _has_assistant_message(self, conv_id: str) -> bool:
        return any(m.role == "assistant" for m in await self._repo.list_messages(conv_id))

    async def _seed_auto_greeting(self, conv_id: str, greeting: str) -> None:
        """Seed the hidden greeting turn idempotently.

        ``append_message_if_absent`` inserts only when the conversation is empty,
        so a re-fire (seed already present from a prior attempt) is a safe no-op.
        Falls back to a plain append for repositories (test fakes) without it —
        but only when the seed is genuinely missing, so re-fires don't duplicate.
        """
        append_if_absent = getattr(self._repo, "append_message_if_absent", None)
        if append_if_absent is not None:
            await append_if_absent(conv_id, "user", greeting, hidden=True)
            return
        stored = await self._repo.list_messages(conv_id)
        if not any(m.role == "user" and m.hidden for m in stored):
            await self._repo.append_message(conv_id, "user", greeting, hidden=True)

    async def _begin_auto_greeting(self, conv_id: str, greeting: str) -> bool:
        """Decide whether this task should produce the auto greeting, and lock it.

        Returns True (and seeds the hidden turn) only when no greeting is already
        in flight for this conv AND no assistant reply exists yet. The caller must
        ``self._greeting_in_flight.discard(conv_id)`` in a ``finally`` once done.
        The in-process lock is the concurrency guard: because the check-and-add is
        synchronous (no await between them) the event loop cannot interleave a
        second fire past it, so two simultaneous joins yield exactly one reply.
        """
        if conv_id in self._greeting_in_flight:
            return False
        self._greeting_in_flight.add(conv_id)
        if await self._has_assistant_message(conv_id):
            self._greeting_in_flight.discard(conv_id)
            return False
        await self._seed_auto_greeting(conv_id, greeting)
        return True

    async def _run_greeting_llm(self, conv_id: str, factory) -> str | None:
        """Run an auto-greeting LLM call with bounded retry on transient errors.

        ``factory`` is a zero-arg coroutine function returning the raw reply.
        Returns the reply, or None when the greeting should be abandoned: a
        truncated (MaxTokens) reply is skipped silently; an ``LLMProviderError`` that
        survives every retry broadcasts the retryable connection notice (the
        seed is left in place so the next join re-fires).
        """
        for attempt in range(len(_GREETING_RETRY_BACKOFF) + 1):
            try:
                return await factory()
            except MaxTokensExceededError:
                logger.warning("auto-greeting truncated for %s; skipping", conv_id)
                return None
            except LLMProviderError:
                if attempt < len(_GREETING_RETRY_BACKOFF):
                    await asyncio.sleep(_GREETING_RETRY_BACKOFF[attempt])
                    continue
                logger.exception(
                    "auto-greeting LLM call failed for %s after %d retries",
                    conv_id, len(_GREETING_RETRY_BACKOFF),
                )
                await self._broadcast(
                    conv_id,
                    SystemMessage(content=_CONNECTION_ISSUE_NOTICE, retryable=True),
                )
                return None
        return None

    async def _send_auto_greeting(self, conv_id: str) -> None:
        greeting = "Hi, how can I help?"
        if not await self._begin_auto_greeting(conv_id, greeting):
            return
        try:
            persona = self._personas.resolve(conv_id)
            exercise = self._session_exercise.get(conv_id)
            topic_uid = self._session_topic_uid.get(conv_id)
            system = self._prompts.render(
                persona.prompt_template, topics=format_topics(exercise, topic_uid)
            )
            if exercise and exercise.manager_prompt:
                system += "\n\n" + manager_prompt_block(exercise.manager_prompt)
            raw = await self._run_greeting_llm(conv_id, lambda: self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                output_config=STUDENT_OUTPUT_CONFIG,
                cache=True,
                user_id=self._session_uid(conv_id),
                label=self.usage_label(conv_id, "student"),
                conv_id=conv_id,
            ))
            if raw is None:
                return
            await self._repo.append_message(conv_id, "assistant", raw)
            await self._handle_student_reply(conv_id, raw)
        finally:
            self._greeting_in_flight.discard(conv_id)

    def _render_pair_system(self, conv_id: str) -> str:
        exercise = self._session_exercise.get(conv_id)
        mode = (exercise.mode or "driver") if exercise else "driver"
        focus = (exercise.focus or "medium") if exercise else "medium"
        persona = build_pair_coder_persona(mode)
        return self._prompts.render(
            persona.prompt_template,
            sections={"hidden_tests"} if has_hidden_tests(exercise) else set(),
            focus=focus,
            exercise_description=(exercise.description or "") if exercise else "",
            manager_prompt=manager_prompt_block(
                "\n\n".join(
                    part for part in [
                        exercise.manager_prompt if exercise else "",
                        criteria_block(exercise),
                    ] if part
                )
            ) if exercise else "",
            starter_code=(exercise.starter_code or "") if exercise else "",
            hidden_tests=hidden_tests_block(exercise),
            sandbox_files=sandbox_files_block(self._session_sandbox_listing.get(conv_id)),
        )

    def _render_ai_assisted_dev_system(self, conv_id: str) -> str:
        """System prompt for the AI-assisted-development persona.

        Deliberately narrow: the persona gets the invocation contract, the open
        decision points, and the manager's behavioural instructions — and
        nothing else. No ``exercise_description``, no hidden checks, no
        ``focus``. The asymmetry between what the student knows and what the
        persona knows *is* the exercise, so every omission here is load-bearing
        rather than an oversight. The template carries no placeholder for the
        withheld fields either, so a careless kwarg cannot reintroduce them.

        Note the manager block omits ``criteria_block`` (which pair coding
        includes): mastery criteria are phrased as things the student must
        demonstrate, so they routinely restate the task the persona is supposed
        not to know.
        """
        exercise = self._session_exercise.get(conv_id)
        return self._prompts.render(
            "ai_assisted_dev_persona",
            invocation_contract=(
                (exercise.invocation_contract or "") if exercise else ""
            ),
            decision_points=decision_points_block(exercise),
            manager_prompt=manager_prompt_block(
                exercise.manager_prompt or ""
            ) if exercise else "",
        )

    async def _send_auto_pair_greeting(self, conv_id: str) -> None:
        greeting = "Hi."
        if not await self._begin_auto_greeting(conv_id, greeting):
            return
        try:
            exercise = self._session_exercise.get(conv_id)
            mode = (exercise.mode or "driver") if exercise else "driver"
            system = self._render_pair_system(conv_id)
            raw = await self._run_greeting_llm(conv_id, lambda: self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                output_config=PAIR_OUTPUT_CONFIG if mode == "navigator" else None,
                cache=True,
                user_id=self._session_uid(conv_id),
                label=self.usage_label(conv_id, "pair_coder"),
                conv_id=conv_id,
            ))
            if raw is None:
                return
            await self._repo.append_message(conv_id, "assistant", raw)
            await self._handle_pair_reply(conv_id, mode, raw)
        finally:
            self._greeting_in_flight.discard(conv_id)

    def _render_broken_code_system(self, conv_id: str) -> str:
        exercise = self._session_exercise.get(conv_id)
        manager_block = ""
        if exercise is not None:
            combined = "\n\n".join(
                part for part in [
                    exercise.manager_prompt or "",
                    criteria_block(exercise),
                ] if part
            )
            manager_block = manager_prompt_block(combined)
        return self._prompts.render(
            "broken_code_persona",
            sections={"hidden_tests"} if has_hidden_tests(exercise) else set(),
            exercise_description=(exercise.description or "") if exercise else "",
            starter_code=(exercise.starter_code or "") if exercise else "",
            language=(exercise.starter_code_language or "python") if exercise else "python",
            manager_prompt=manager_block,
            hidden_tests=hidden_tests_block(exercise),
            sandbox_files=sandbox_files_block(self._session_sandbox_listing.get(conv_id)),
        )

    async def _send_auto_broken_code_greeting(self, conv_id: str) -> None:
        greeting = "Hi."
        if not await self._begin_auto_greeting(conv_id, greeting):
            return
        try:
            system = self._render_broken_code_system(conv_id)
            reply = await self._run_greeting_llm(conv_id, lambda: self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                cache=True,
                user_id=self._session_uid(conv_id),
                label=self.usage_label(conv_id, "broken_code"),
                conv_id=conv_id,
            ))
            if reply is None:
                return
            await self._repo.append_message(conv_id, "assistant", reply)
            await self._broadcast(
                conv_id,
                ServerChatMessage(conv_id=conv_id, sender="Debugging Coach", content=reply),
            )
        finally:
            self._greeting_in_flight.discard(conv_id)

    # ---- Predict-then-run --------------------------------------------------

    async def _predict_run_progress(
        self, conv_id: str
    ) -> tuple[list[dict], set[str], set[str], str | None, bool]:
        """Derive predict-run state from the transcript (the source of truth).

        Returns (items, predicted_uids, ran_uids, current_uid, complete). The
        current item is the first item the student has not pressed Next on — *not*
        the first not-yet-run one, because the reveal opens the reconciliation beat
        rather than closing the item. Complete is True once every item has been
        run; the last item stays current through its closing discussion."""
        exercise = self._session_exercise.get(conv_id)
        items = _predict_run_items(exercise)
        predicted: set[str] = set()
        ran: set[str] = set()
        advanced: set[str] = set()
        for m in await self._repo.list_messages(conv_id):
            if m.role != "user":
                continue
            uid = _prediction_item_uid(m.content)
            if uid is not None:
                predicted.add(uid)
            run_uid = _run_output_item_uid(m.content)
            if run_uid is not None:
                ran.add(run_uid)
            next_uid = _advance_item_uid(m.content)
            if next_uid is not None:
                advanced.add(next_uid)
        order = [str(it.get("item_uid", "")) for it in items]
        current = next((u for u in order if u not in advanced), None)
        complete = bool(items) and all(u in ran for u in order)
        return items, predicted, ran, current, complete

    async def _build_predict_run_state(self, conv_id: str):
        from ..ws.protocol import PredictRunItem, PredictRunState

        items, predicted, ran, current, complete = await self._predict_run_progress(conv_id)
        order = [str(it.get("item_uid", "")) for it in items]
        return PredictRunState(
            conv_id=conv_id,
            items=[
                PredictRunItem(
                    item_uid=str(it.get("item_uid", "")),
                    language=(it.get("language") or "python"),
                    code=(it.get("code") or ""),
                    question=(it.get("question") or ""),
                )
                for it in items
            ],
            predicted_uids=[u for u in order if u in predicted],
            ran_uids=[u for u in order if u in ran],
            current_uid=current,
            complete=complete,
        )

    async def _broadcast_predict_run_state(self, conv_id: str) -> None:
        state = await self._build_predict_run_state(conv_id)
        await self._broadcast(conv_id, state)

    def _render_predict_run_system(self, conv_id: str) -> str:
        exercise = self._session_exercise.get(conv_id)
        manager_block = ""
        if exercise is not None:
            combined = "\n\n".join(
                part for part in [
                    exercise.manager_prompt or "",
                    criteria_block(exercise),
                ] if part
            )
            manager_block = manager_prompt_block(combined)
        return self._prompts.render(
            "predict_run_persona",
            exercise_description=(exercise.description or "") if exercise else "",
            prediction_items=_format_prediction_items(_predict_run_items(exercise)),
            manager_prompt=manager_block,
        )

    async def _send_auto_predict_run_greeting(self, conv_id: str) -> None:
        greeting = "Hi."
        if not await self._begin_auto_greeting(conv_id, greeting):
            return
        try:
            system = self._render_predict_run_system(conv_id)
            reply = await self._run_greeting_llm(conv_id, lambda: self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                cache=True,
                user_id=self._session_uid(conv_id),
                label=self.usage_label(conv_id, "predict_run"),
                conv_id=conv_id,
            ))
            if reply is None:
                return
            await self._repo.append_message(conv_id, "assistant", reply)
            await self._broadcast(
                conv_id,
                ServerChatMessage(conv_id=conv_id, sender="Prediction Coach", content=reply),
            )
        finally:
            self._greeting_in_flight.discard(conv_id)

    @staticmethod
    def _format_run_output(result) -> str:
        parts = [p for p in (result.stdout, result.stderr) if p]
        text = "\n".join(parts).strip() or "(no output)"
        return text[:2000]

    async def _handle_predict_run_run(self, conv_id: str, user: UserRef | None) -> None:
        """Run the current predict-run item's stored snippet, then hand the reveal
        to the persona for reconciliation. Server-authoritative gate: the item must
        exist and already carry a prediction."""
        user_id = user.id if user is not None else None
        items, predicted, ran, current, _ = await self._predict_run_progress(conv_id)
        if current is None:
            await self._broadcast(
                conv_id, SystemMessage(content="You've run every snippet in this exercise.")
            )
            return
        if current in ran:
            # The item is already revealed and a prediction cannot be taken back,
            # so a second run would only let a non-UI client re-roll the output.
            await self._broadcast(
                conv_id,
                SystemMessage(content="You've already run this snippet."),
            )
            return
        if current not in predicted:
            await self._broadcast(
                conv_id,
                SystemMessage(content="Commit a prediction for this snippet before running it."),
            )
            return
        item = next((it for it in items if str(it.get("item_uid", "")) == current), None)
        if item is None:
            return
        language = item.get("language") or "python"
        code = item.get("code") or ""
        exercise = self._session_exercise.get(conv_id)
        run_kwargs = await build_run_kwargs(exercise, self._file_store, self._image_repo)
        # Predict-run setup is per-snippet: each item's own before_script is the
        # authoritative setup run before that snippet, overriding any
        # exercise-level default so snippets stay independently contrived.
        item_before = (item.get("before_script") or "").strip()
        if item_before:
            run_kwargs["before_script"] = item["before_script"]
        else:
            run_kwargs.pop("before_script", None)
        result = await self._runner.run(code, language, "", **run_kwargs)
        if result.exit_code != 0 and "code runner busy" in result.stderr:
            await self._broadcast(
                conv_id,
                SystemMessage(content="The code runner is currently busy. Please try again in a moment."),
            )
            return
        if is_setup_failure(result):
            logger.warning(
                "before_script failed for predict_run %s (exercise %s): %s",
                conv_id,
                exercise.id if exercise is not None else "?",
                strip_setup_marker(result.stderr).strip(),
            )
            await self._broadcast(
                conv_id,
                SystemMessage(
                    content="This exercise's setup failed to run. "
                    "Please report this to your instructor."
                ),
            )
            return
        interpreter = "python3" if language == "python" else "bash"
        filename = "solution.py" if language == "python" else "solution.sh"
        lines = [TerminalLine(stream="stdin", text=f"{interpreter} {filename}".rstrip())]
        if result.stdout:
            lines.append(TerminalLine(stream="stdout", text=result.stdout))
        if result.stderr:
            lines.append(TerminalLine(stream="stderr", text=result.stderr))
        await self._broadcast(conv_id, TerminalOutput(lines=lines))
        # The reveal: persist as a user turn so it is part of the transcript (after
        # the prediction) for both the persona's reconciliation and the grader.
        await self._repo.append_message(
            conv_id, "user", f"[RUN OUTPUT item-{current}]\n{self._format_run_output(result)}"
        )
        await self._record_progress(conv_id, user_id, "in_progress")
        await self._broadcast_predict_run_state(conv_id)
        await self._dispatch_predict_run_turn(conv_id, user_id, "reconciliation")

    async def _dispatch_predict_run_turn(
        self, conv_id: str, user_id: int | None, what: str
    ) -> None:
        """Give the coach a turn on a server-authored breadcrumb (a reveal or an
        advance). Unlike a student chat turn there is no message to roll back, so a
        failure just surfaces as a notice."""
        history = _to_llm_history(await self._repo.list_messages(conv_id))
        try:
            await self._dispatch_llm(
                conv_id=conv_id, kind="predict_run", history=history, user_id=user_id
            )
        except SpendLimitExceededError:
            await self._broadcast(conv_id, RateLimitedMessage(reason="spend_limit"))
        except LLMProviderError:
            logger.exception("predict_run %s LLM call failed for %s", what, conv_id)
            await self._broadcast(
                conv_id, SystemMessage(content=_CONNECTION_ISSUE_NOTICE, retryable=False)
            )

    async def on_predict_run_next(
        self, conv_id: str, user: UserRef | None = None
    ) -> None:
        """Close the current snippet and move to the next one.

        The student owns this transition, not the runner and not the coach: the
        reveal is where the discussion starts, so ending it is a decision only the
        student can make. Gated on the current item actually having been revealed,
        so pressing Next can never skip a snippet.
        """
        if not await self._require_owner(conv_id, user):
            return
        if kind_for_conv_id(conv_id) != "predict_run":
            return
        user_id = user.id if user is not None else None
        items, _, ran, current, _ = await self._predict_run_progress(conv_id)
        if current is None:
            return
        if current not in ran:
            await self._broadcast(
                conv_id,
                SystemMessage(content="Run this snippet before moving on to the next one."),
            )
            return
        order = [str(it.get("item_uid", "")) for it in items]
        if not order or order[-1] == current:
            # Nothing to advance to — the last item stays current so the closing
            # discussion has somewhere to live.
            return
        await self._repo.append_message(conv_id, "user", advance_marker(current))
        await self._record_progress(conv_id, user_id, "in_progress")
        await self._broadcast_predict_run_state(conv_id)
        await self._dispatch_predict_run_turn(conv_id, user_id, "advance")

    async def _send_auto_assessor_greeting(self, conv_id: str) -> None:
        """Seed a hidden opening turn so the assessor introduces the test-out
        before the student types, matching the other session kinds. The opening
        message itself (its format/expectations) is driven by the persona's
        "How to start" section."""
        # Local import avoids a module-load cycle (handlers import ChatService
        # only under TYPE_CHECKING).
        from .handlers.assessor import _load_target_objective, _objective_block

        greeting = "Hi."
        if not await self._begin_auto_greeting(conv_id, greeting):
            return
        try:
            persona = self._personas.resolve(conv_id)
            objective = await _load_target_objective(self, conv_id)
            system = self._prompts.render(
                persona.prompt_template,
                objective_block=await _objective_block(
                    objective=objective,
                    user_id=self._session_uid(conv_id),
                    course_repo=self._course_repo,
                    evidence_repo=self._evidence_repo,
                ),
            )
            reply = await self._run_greeting_llm(conv_id, lambda: self._llm.complete(
                system=system,
                messages=[{"role": "user", "content": greeting}],
                cache=True,
                user_id=self._session_uid(conv_id),
                label=self.usage_label(conv_id, "testout"),
            ))
            if reply is None:
                return
            await self._repo.append_message(conv_id, "assistant", reply)
            await self._broadcast(
                conv_id,
                ServerChatMessage(conv_id=conv_id, sender="Assessor", content=reply),
            )
        finally:
            self._greeting_in_flight.discard(conv_id)

    async def _send_auto_mentor_greeting(self, conv_id: str) -> None:
        """Auto first turn for a standalone mentor conversation.

        Runs through the normal ``mentor_standalone`` handler (not a hand-rolled
        LLM call) so the mentor has its full toolset — it can pull a shared
        exercise's summary, ask the student's name, propose a focus — and so any
        tool cycle persists as ``content_json`` rows the prompt cache can replay.
        The opening move (introduce / welcome back / dig into shared exercises) is
        chosen from prompt sections keyed on the conversation's opening state.
        """
        if not await self._begin_auto_greeting(conv_id, _MENTOR_AUTO_FIRST_TURN):
            return
        try:
            await self._dispatch_auto_first_turn(conv_id, "mentor_standalone")
        finally:
            self._greeting_in_flight.discard(conv_id)

    async def _send_auto_popup_mentor_greeting(self, conv_id: str) -> None:
        """Auto first turn for the in-session popup mentor.

        A real, context-aware LLM call through the popup handler (it can already
        see the parent exercise and the student's live code), not canned text.
        Short: acknowledge what it sees and ask what the student needs.
        """
        if not await self._begin_auto_greeting(conv_id, _MENTOR_POPUP_AUTO_FIRST_TURN):
            return
        try:
            await self._dispatch_auto_first_turn(conv_id, "mentor")
        finally:
            self._greeting_in_flight.discard(conv_id)

    async def _dispatch_auto_first_turn(
        self, conv_id: str, kind: str, *, retry_refusal: bool = True
    ) -> None:
        """Produce a tool-capable auto first turn via the normal persona handler.

        The hidden seed turn (and any ``[SHARED EXERCISE]`` markers) are the final
        user turn(s) in the replayed history, so the handler streams, persists, and
        broadcasts the reply exactly as it would for a typed message. A transient
        ``LLMProviderError`` broadcasts the retryable notice; because the join trigger is
        "no assistant message yet", the next join re-fires this turn.

        ``retry_refusal`` guards the one case the persona handlers cannot: a reply
        that arrived intact and says the model will not answer. It is checked here
        rather than in the two ``_send_auto_*`` callers so both mentor kinds are
        covered by one rule, and cleared on the retry so a refusing model costs
        exactly two calls.
        """
        history = [_history_entry(m) for m in await self._repo.list_messages(conv_id)]
        user_id = self._session_uid(conv_id)
        try:
            await self._dispatch_llm(
                conv_id=conv_id, kind=kind, history=history, user_id=user_id
            )
        except SpendLimitExceededError:
            await self._broadcast(conv_id, RateLimitedMessage(reason="spend_limit"))
            return
        except LLMProviderError:
            logger.exception("auto first-turn LLM call failed for %s", conv_id)
            await self._broadcast(
                conv_id, SystemMessage(content=_CONNECTION_ISSUE_NOTICE, retryable=True)
            )
            return
        if retry_refusal:
            await self._replace_refused_first_turn(conv_id, kind)

    async def _replace_refused_first_turn(self, conv_id: str, kind: str) -> None:
        """Drop a refused opening, try once more, and settle for a plain greeting.

        The refusal has already streamed into the browser and been persisted by the
        time it can be judged — the handler owns both — so this repairs after the
        fact and re-sends the transcript, which is what clears what the client
        already drew (``seedFromHistory`` replaces the entry list wholesale).

        A retry that *fails* rather than refuses leaves the conversation with its
        seed and no assistant turn: that is the existing recovery state, and the
        next join re-fires the greeting. Writing the fallback there instead would
        mark the conversation as greeted and disable that path.
        """
        refused = await self._first_refused_reply(conv_id, kind)
        if refused is None:
            return
        logger.warning("auto first turn refused for %s; retrying", conv_id)
        await self._repo.delete_message(refused.id)
        await self._dispatch_auto_first_turn(conv_id, kind, retry_refusal=False)

        refused_again = await self._first_refused_reply(conv_id, kind)
        if refused_again is not None:
            logger.warning(
                "auto first turn refused twice for %s; using the plain greeting", conv_id
            )
            await self._repo.delete_message(refused_again.id)
            await self._repo.append_message(
                conv_id, "assistant", _MENTOR_FALLBACK_FIRST_TURN
            )
        await self._broadcast_transcript_snapshot(conv_id, kind)

    async def _first_refused_reply(self, conv_id: str, kind: str) -> Message | None:
        """The conversation's opening persona turn, if it is a refusal.

        Only the *first* visible reply is ever judged: a refusal mid-conversation
        is the model answering something the student actually asked, and is theirs
        to see.
        """
        for msg in await self._repo.list_messages(conv_id):
            if msg.role != "assistant" or msg.hidden or msg.content_json is not None:
                continue
            return msg if _looks_like_refusal(_display_content(kind, msg)) else None
        return None

    async def _broadcast_transcript_snapshot(self, conv_id: str, kind: str) -> None:
        """Re-send the visible transcript to every socket on this conversation.

        The mentor kinds have no editor, so the code history and unlock flag a
        join would carry are empty by construction here.
        """
        stored = await self._repo.list_messages(conv_id)
        await self._broadcast(
            conv_id,
            HistorySnapshot(
                conv_id=conv_id,
                messages=[
                    HistoryMessage(role=m.role, content=_display_content(kind, m), ts=m.ts)
                    for m in stored
                    if not m.hidden
                ],
                code_history=[],
            ),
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
        return _format_transcript(
            messages, session_kind=kind_for_conv_id(parent_id)
        )

    def _render_current_code(self, mentor_conv_id: str) -> str:
        """Render the student's live editor buffer captured at popup-join time.

        Returns ``<current_code/>`` when the parent session has no editor (e.g.
        TA office hours) or sent nothing, so the prompt stays well-formed.
        """
        snapshot = self._session_parent_code.get(mentor_conv_id)
        if snapshot is None:
            return "<current_code/>"
        language, content = snapshot
        if not content.strip():
            return "<current_code/>"
        return (
            f'<current_code language="{language}">\n{content}\n</current_code>'
        )

    async def _build_popup_exercise_context(self, conv_id: str) -> tuple[str, bool]:
        """The scoped exercise context injected into popup mentor prompts, and
        whether the popup's exercise targets no resolvable objective.

        The second half selects the popup persona's ``untargeted_exercise`` help
        policy. Its Socratic-only row is scoped by the targeted objectives, so
        an exercise targeting none left every question — the task itself
        included — under "free help". False when there is no exercise at all:
        there is then no task to protect.
        """
        session = await self._repo.get_session(conv_id)
        if session is None or session.parent_conv_id is None:
            return "<exercise_context/>", False
        parent = await self._repo.get_session(session.parent_conv_id)
        if parent is None or parent.exercise_id is None:
            return "<exercise_context/>", False
        if self._exercise_repo is None or self._course_repo is None:
            return "<exercise_context/>", False
        exercise = await self._exercise_repo.get(parent.exercise_id)
        if exercise is None:
            return "<exercise_context/>", False
        if exercise.course_run_id is None:
            return "<exercise_context/>", True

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
            criteria_by_id = {criterion.id: criterion for criterion in criteria}

            criteria_xml = "".join(
                f'    <criterion position="{criterion.position}">'
                f"{_xml_escape(criterion.label)}</criterion>\n"
                for criterion in criteria
            )

            summaries = await self._course_repo.list_summaries_for_objective(objective.id)
            summaries_xml_parts: list[str] = []
            material_slugs: dict[int, str] = {}
            for summary in summaries:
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
        ), not objective_blocks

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

    async def _load_personality_block(self, conv_id: str) -> str:
        # A student's own setting wins; otherwise the course-wide config value;
        # otherwise the system default (socratic).
        personality: str | None = None
        uid = self._session_uid(conv_id)
        getter = getattr(self._user_repo, "get_mentor_personality", None)
        if getter is not None and uid is not None:
            personality = await getter(uid)
        if not personality and self._config_repo is not None:
            personality = await self._config_repo.get("mentor_personality")
        if personality not in MENTOR_PERSONALITIES:
            personality = DEFAULT_MENTOR_PERSONALITY
        personalities_dir = self._prompts.prompts_dir / "mentor" / "personalities"
        path = personalities_dir / f"{personality}.md"
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError:
            logger.warning(
                "personality file not found for %r, falling back to %s",
                personality,
                DEFAULT_MENTOR_PERSONALITY,
            )
            return (personalities_dir / f"{DEFAULT_MENTOR_PERSONALITY}.md").read_text(
                encoding="utf-8"
            )

    async def _broadcast(self, conv_id: str, msg: BaseModel) -> None:
        await self._conns.broadcast(conv_id, msg.model_dump())


_TERMINAL_OUTPUT_RE = re.compile(r'\[TERMINAL OUTPUT\]\n```\n.*?```\n\n?', re.DOTALL)


def _display_content(kind: str, msg: Message) -> str:
    """What a human may see of a stored message.

    ``kind`` is kept for call-site clarity but no longer selects the rule: an
    assistant turn stored as a JSON persona payload surfaces only its
    ``response_message`` whatever the session kind (see ``visible_reply_text``).
    """
    if msg.role == "assistant":
        return visible_reply_text(msg.content)
    if msg.role == "user":
        return _TERMINAL_OUTPUT_RE.sub('', msg.content)
    return msg.content


# Who is who in a parent transcript, per session kind: (human label, AI label).
# TA office hours is the one kind that inverts them — the human is the teaching
# assistant and the persona is the confused student. Labelling every kind that
# way told the popup mentor the AI had written the student's turns and vice
# versa, in exactly the sessions where it is looking at the student's own code.
_TRANSCRIPT_ROLE_LABELS: dict[str, tuple[str, str]] = {
    "student": ("Teaching Assistant", "Student"),
    "pair_coder": ("Student", "Pair Partner"),
    "broken_code": ("Student", "Debugging Coach"),
    "predict_run": ("Student", "Prediction Coach"),
    "ai_assisted_dev": ("Student", "AI Coder"),
}


def _format_transcript(messages: list[Message], *, session_kind: str = "student") -> str:
    human_label, ai_label = _TRANSCRIPT_ROLE_LABELS.get(
        session_kind, ("Student", "AI")
    )
    blocks: list[str] = []
    for m in messages:
        if m.hidden:
            continue
        if m.role == "user":
            blocks.append(f"**{human_label}:** {m.content}")
        elif m.role == "assistant":
            body = _display_content(session_kind, m)
            blocks.append(f"**{ai_label}:** {body}")
    return "\n\n".join(blocks) if blocks else _EMPTY_TRANSCRIPT
