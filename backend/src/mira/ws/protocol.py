"""Pydantic models for the WebSocket wire format.

Single source of truth — mirrored by ``frontend/src/lib/protocol.ts``. Use
:data:`CLIENT_MESSAGE` / :data:`SERVER_MESSAGE` TypeAdapters to parse/validate
raw JSON into the correct variant.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

from mira.code_change import (
    MAX_CHAT_CODE_CHARS,
    MAX_CHAT_CONTENT_CHARS,
    MAX_TERMINAL_ATTACHMENT_CHARS,
    MAX_TERMINAL_FRAME_CHARS,
)

__all__ = [
    "MAX_CHAT_CODE_CHARS",
    "MAX_CHAT_CONTENT_CHARS",
    "MAX_TERMINAL_ATTACHMENT_CHARS",
    "MAX_TERMINAL_FRAME_CHARS",
]

Language = Literal["python", "bash", "none"]
Stream = Literal["stdout", "stderr", "stdin", "info"]


# ---- Client → server ---------------------------------------------------------


class JoinMessage(BaseModel):
    type: Literal["join"] = "join"
    conv_id: str
    is_popup: bool = False
    parent_conv_id: str | None = None
    user_id: str | None = None
    exercise_id: int | None = None
    # TA office hours: which topic this session is for. `topic_uid` is
    # authoritative; `topic_index` is the pre-uid fallback, still accepted so
    # a tab that joined before a deploy keeps working (see
    # `ChatService._resolve_topic_uid`).
    topic_uid: str | None = None
    topic_index: int | None = None
    mode: str | None = None
    # Snapshot of the student's live editor buffer at the moment the mentor popup
    # opens, so the mentor sees code typed-but-not-yet-submitted in the parent
    # session. Only sent by popup joins; capped to avoid oversized frames.
    parent_code: Annotated[str | None, Field(max_length=50000)] = None
    parent_code_language: str | None = None


class ClientChatMessage(BaseModel):
    type: Literal["chat_message"] = "chat_message"
    conv_id: str
    # Only what the student typed. The editor buffer and the pending run output
    # ride along as their own fields below, each with its own budget, and the
    # server composes the three into the stored message (``compose_chat_content``).
    # They used to arrive pre-composed in this one field, which meant a 2,000-char
    # cap on *everything* — so a short question about a 600-line file was refused
    # for being "over 2,000 characters for chat".
    content: Annotated[str, Field(max_length=MAX_CHAT_CONTENT_CHARS)]
    # The student's current editor contents, sent only when they changed since the
    # last turn. ``code_language`` must accompany it or the code is dropped.
    code: Annotated[str | None, Field(max_length=MAX_CHAT_CODE_CHARS)] = None
    code_language: Language | None = None
    # Output from runs the student has not yet talked about. Clipped, not refused
    # — see MAX_TERMINAL_FRAME_CHARS.
    terminal_output: Annotated[str | None, Field(max_length=MAX_TERMINAL_FRAME_CHARS)] = None
    # A resend of the last message after a retryable failure. Retries bypass the
    # inter-message rate limiter (the client gates resend-spam with a button cooldown).
    is_retry: bool = False


class ChatCleared(BaseModel):
    type: Literal["chat_cleared"] = "chat_cleared"
    conv_id: str


class CodePayload(BaseModel):
    language: Language
    content: Annotated[str, Field(max_length=32000)]
    args: Annotated[str, Field(max_length=500)] = ""
    # Code-playground only: which runner image to execute in. Every other
    # session takes its image from the exercise, so this is ignored there. It is
    # a *slug*, looked up in runner_images — never a tag, so a hand-rolled
    # client cannot name an arbitrary registry image.
    image_slug: Annotated[str | None, Field(max_length=120)] = None
    # Code-playground only, for the same reason: the playground has no exercise
    # to hold a sandbox setup script, so the manager's editor sends its current
    # text with the run. The server drops this for every other kind — see
    # ``ChatService.on_run_code`` — where the exercise is the authority.
    before_script: Annotated[str | None, Field(max_length=32000)] = None
    # Also code-playground only, and bounded to the same range the exercise form
    # accepts: it is where a manager works out which limits an exercise needs,
    # so it must be able to reach the same values — and no further.
    mem_limit_mb: Annotated[int | None, Field(ge=64, le=4096)] = None
    timeout_s: Annotated[int | None, Field(ge=1, le=120)] = None


class RunCodeRequest(BaseModel):
    type: Literal["run_code"] = "run_code"
    conv_id: str
    code: CodePayload


class PredictRunNextRequest(BaseModel):
    """Predict-then-run only: the student is done with the revealed snippet and
    wants the next one. The reveal opens the reconciliation beat, so this — not
    the run — is what advances the exercise."""

    type: Literal["predict_run_next"] = "predict_run_next"
    conv_id: str


class AidevSubmitRequest(BaseModel):
    """AI-assisted development only: spend one submission on the hidden checks.

    Separate from ``run_code`` because the two are metered differently — probing
    the tool is unlimited (it is the interrogation loop), while submitting for
    checking is budgeted so the student's own verification stays the primary
    strategy rather than the checks becoming their test suite."""

    type: Literal["aidev_submit"] = "aidev_submit"
    conv_id: str


class AidevRevealRequest(BaseModel):
    """Reveal one more failing check's message, or one open decision's hint.

    Unlimited but recorded: the point is that nobody abandons the exercise, and
    how many reveals a student needed is a difficulty signal worth measuring
    rather than a penalty worth charging.

    ``target`` defaults to ``check`` so the frame a client sent before hints
    existed still means what it meant."""

    type: Literal["aidev_reveal"] = "aidev_reveal"
    conv_id: str
    target: Literal["check", "decision"] = "check"


class ArchiveSession(BaseModel):
    type: Literal["archive_session"] = "archive_session"
    conv_id: str


class EndSession(BaseModel):
    type: Literal["end_session"] = "end_session"
    conv_id: str
    status: Literal["in_progress", "finished"] = "finished"


ClientMessage = Annotated[
    Union[
        JoinMessage,
        ClientChatMessage,
        ChatCleared,
        RunCodeRequest,
        PredictRunNextRequest,
        AidevSubmitRequest,
        AidevRevealRequest,
        ArchiveSession,
        EndSession,
    ],
    Field(discriminator="type"),
]
CLIENT_MESSAGE: TypeAdapter = TypeAdapter(ClientMessage)


# ---- Server → client ---------------------------------------------------------


class HistoryMessage(BaseModel):
    role: str
    content: str
    ts: str


class CodeSnapshot(BaseModel):
    language: Language
    content: str
    ts: str


class HistorySnapshot(BaseModel):
    type: Literal["history_snapshot"] = "history_snapshot"
    conv_id: str
    messages: list[HistoryMessage]
    code_history: list[CodeSnapshot] = []
    # Broken-code only: True once the coach has unlocked the editor for this
    # session (see EditorUnlocked). Lets a reconnecting client restore the
    # unlocked state instead of re-locking the editor.
    editor_unlocked: bool = False


class ServerChatMessage(BaseModel):
    type: Literal["chat_message"] = "chat_message"
    conv_id: str
    sender: str
    content: str
    timestamp: str | None = None


class PopupMarker(BaseModel):
    """A "you consulted your mentor here" notice pushed into the parent
    (exercise) conversation when the student opens the popup mentor. It carries
    the popup ``mentor_conv_id`` so the client can open its read-only transcript.
    Persisted as a display-only ``popup_marker`` row (see storage.base) and also
    broadcast live so an open parent tab renders it without a reload.
    """

    type: Literal["popup_marker"] = "popup_marker"
    conv_id: str
    mentor_conv_id: str
    ts: str


class ChatChunk(BaseModel):
    """One incremental piece of a streamed assistant reply.

    Streaming contract: while a plain-text persona reply streams, the server
    broadcasts ``chat_chunk`` frames (the client accumulates them into a single
    growing bubble) and finishes with ``chat_done`` — it does **not** send the
    final ``chat_message`` for that reply, so clients must not expect one.
    ``ServerChatMessage`` remains the persisted form used by history snapshots,
    reconnects, and non-streamed replies (e.g. auto-greetings).

    ``reset=True`` means "discard the accumulated text and start over": the
    attempt streamed so far is being thrown away (e.g. a truncated navigator
    reply that will be retried). Tool-use preambles are NOT discarded — they are
    finalized with ``chat_done`` and kept as their own message; the post-tool
    reply then streams into a fresh bubble.
    """

    type: Literal["chat_chunk"] = "chat_chunk"
    conv_id: str
    sender: str
    delta: str
    reset: bool = False


class ChatDone(BaseModel):
    """Terminates a ``chat_chunk`` stream; ``ts`` is the persisted timestamp."""

    type: Literal["chat_done"] = "chat_done"
    conv_id: str
    ts: str


class CodeUpdate(BaseModel):
    type: Literal["code_update"] = "code_update"
    filename: str
    language: Language
    content: str


class DiffUpdate(BaseModel):
    type: Literal["diff_update"] = "diff_update"
    filename: str
    language: Language
    old_content: str
    new_content: str


class TerminalLine(BaseModel):
    stream: Stream
    text: str


class TerminalOutput(BaseModel):
    type: Literal["terminal_output"] = "terminal_output"
    lines: list[TerminalLine]


class TerminalClear(BaseModel):
    type: Literal["terminal_clear"] = "terminal_clear"


class CodeClear(BaseModel):
    type: Literal["code_clear"] = "code_clear"


class SystemMessage(BaseModel):
    type: Literal["system"] = "system"
    content: str
    # When True, the notice represents a failed send the client can resend
    # verbatim (e.g. a transient API connection issue). The client shows a
    # "Retry last message" bar so the student need not retype.
    retryable: bool = False


class ExerciseReset(BaseModel):
    type: Literal["exercise_reset"] = "exercise_reset"
    message: str = "This exercise has been updated by your manager. Your session has been archived."


class ExerciseUpdated(BaseModel):
    """The exercise changed underneath a session that is being kept.

    The counterpart to ``ExerciseReset``: same trigger, opposite outcome. The
    session carries on and will pick up the new exercise at its next join, so
    this is a notice rather than an eviction — the student decides whether to
    start over. ``severity`` is the edit-impact verdict, which is what lets the
    client pitch a cosmetic fix differently from one that leaves the
    conversation disagreeing with the brief.
    """

    type: Literal["exercise_updated"] = "exercise_updated"
    severity: str = "divergent"


class ExerciseCreated(BaseModel):
    type: Literal["exercise_created"] = "exercise_created"
    conv_id: str
    exercise_id: int
    title: str
    kind: str


class ConversationTitleUpdated(BaseModel):
    """A background pipeline (auto-title) renamed a conversation. The client patches
    the matching entry in its conversation sidebar without refetching the list."""

    type: Literal["conversation_title"] = "conversation_title"
    conv_id: str
    title: str


class RateLimitedMessage(BaseModel):
    """Throttle notice. ``reason`` says which budget was hit, because the notice
    renders in the chat panel: a throttled *run* worded as a message reads as
    "your run was sent to the AI", which is the one thing it never is."""

    type: Literal["rate_limited"] = "rate_limited"
    reason: Literal["too_fast", "too_fast_run", "spend_limit"] = "too_fast"
    retry_after_seconds: float | None = None


class EditorUnlocked(BaseModel):
    """Broken-code only: the coach judged the diagnosis sound and granted the
    student edit/run access. The client unlocks the editor and Run button."""

    type: Literal["editor_unlocked"] = "editor_unlocked"
    conv_id: str


class PredictRunItem(BaseModel):
    """One predict-then-run snippet the student works through, in order."""

    item_uid: str
    language: Language
    code: str
    question: str = ""


class PredictRunState(BaseModel):
    """Predict-then-run only: the full ordered item list plus deterministic,
    server-authoritative progress. Sent on join and after every prediction and
    run so the client always knows which snippet is current, whether Run is
    unlocked (``current_uid`` in ``predicted_uids``), and whether the exercise is
    complete. ``current_uid`` is the first not-yet-run item, or ``None`` when all
    items have been run."""

    type: Literal["predict_run_state"] = "predict_run_state"
    conv_id: str
    items: list[PredictRunItem]
    predicted_uids: list[str] = []
    ran_uids: list[str] = []
    current_uid: str | None = None
    complete: bool = False


class AidevRevealedCheck(BaseModel):
    """A failing check the student has spent a reveal on."""

    check_uid: str
    label: str
    message: str


class AidevRevealedHint(BaseModel):
    """An open decision point the student has spent a reveal on.

    Carries the manager's *hint*, never the point's own text: the text names the
    behaviour, and naming it is what the exercise asks the student to do. The
    point's text is theirs only at the debrief, once it can no longer be used.
    """

    point_uid: str
    hint: str


class AidevDecision(BaseModel):
    """One decision point, revealed only after the exercise is complete.

    ``reading`` is what the persona actually did with it. Withheld during the
    session — noticing what a brief leaves open is the skill — and shown at the
    end so a student who missed two of three learns what they missed."""

    point_uid: str
    text: str
    reading: str = ""
    pinned_by_student: bool = False


class AidevState(BaseModel):
    """AI-assisted development only: everything the student may know.

    Deliberately narrow. The tool's source is absent by construction — the only
    view of it is ``help_text``, captured by actually running ``--help`` in the
    sandbox rather than authored, so it cannot drift from the tool that exists.
    """

    type: Literal["aidev_state"] = "aidev_state"
    conv_id: str
    invocation_contract: str = ""
    # None until the persona has written the tool.
    help_text: str | None = None
    tool_exists: bool = False
    submissions_used: int = 0
    # 0 means unlimited.
    submission_limit: int = 3
    checks_total: int = 0
    checks_failed: int = 0
    submitted: bool = False
    complete: bool = False
    revealed: list[AidevRevealedCheck] = []
    # How many decision points the student's instructions have still not
    # settled, as of their last submission. `None` until they have submitted:
    # this is a verdict, priced like every other verdict here, and shown live it
    # would be a counter to hill-climb rather than a reason to probe. It is a
    # snapshot, not a live figure, for the same reason — see
    # `ChatService._aidev_open_points`.
    decisions_open: int | None = None
    decisions_total: int | None = None
    # Hints bought against those open points, in the order they were bought.
    revealed_hints: list[AidevRevealedHint] = []
    # Populated only once complete — the end-of-exercise debrief.
    decisions: list[AidevDecision] = []
    # Labels of the checks still failing on the student'''s *first* submission:
    # what their own probing had not caught before they called the tool done.
    missed_first_time: list[str] = []


class AssessmentStatus(BaseModel):
    """Test-out only: signals that an independent assessment is being graded so
    the client can show an "assessing" indicator and the student knows to wait.
    ``running`` is emitted when ``submit_for_assessment`` starts; ``done`` when
    it finishes (including on error)."""

    type: Literal["assessment_status"] = "assessment_status"
    conv_id: str
    state: Literal["running", "done"]


ServerMessage = Annotated[
    Union[
        HistorySnapshot,
        ServerChatMessage,
        ChatChunk,
        ChatDone,
        CodeUpdate,
        DiffUpdate,
        TerminalOutput,
        TerminalClear,
        CodeClear,
        SystemMessage,
        ExerciseReset,
        ExerciseUpdated,
        ExerciseCreated,
        ConversationTitleUpdated,
        RateLimitedMessage,
        EditorUnlocked,
        PredictRunState,
        AidevState,
        AssessmentStatus,
    ],
    Field(discriminator="type"),
]
SERVER_MESSAGE: TypeAdapter = TypeAdapter(ServerMessage)
