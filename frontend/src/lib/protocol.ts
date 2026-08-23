export type Language = 'python' | 'bash' | 'none';
export type Stream = 'stdout' | 'stderr' | 'stdin' | 'info';
export type Role = 'user' | 'assistant';

export interface JoinMessage {
  type: 'join';
  conv_id: string;
  is_popup: boolean;
  parent_conv_id?: string | null;
  user_id?: string | null;
  exercise_id?: number | null;
  // TA office hours: which topic this session is for. `topic_uid` is
  // authoritative; `topic_index` is the pre-uid fallback the server still
  // accepts for a tab that joined before a deploy.
  topic_uid?: string | null;
  topic_index?: number | null;
  mode?: string | null;
  // Snapshot of the student's live editor buffer at the moment the mentor popup
  // opens, so the mentor sees code typed-but-not-yet-submitted. Popup joins only.
  parent_code?: string | null;
  parent_code_language?: Language | null;
}

export interface ClientChatMessage {
  type: 'chat_message';
  conv_id: string;
  // Only what the student typed. The editor buffer and pending run output ride
  // along as their own fields, each with its own budget, and the server composes
  // the three into the stored message. They used to be composed here, which put
  // one 2,000-char cap across all three — so a short question about a long file
  // was refused for a chat limit the student had not come near.
  content: string;
  code?: string | null;
  code_language?: Language | null;
  terminal_output?: string | null;
  // A resend after a retryable failure. Retries bypass the server-side rate
  // limiter (resend-spam is gated by the ChatPanel button cooldown instead).
  is_retry?: boolean;
}

export interface ChatCleared {
  type: 'chat_cleared';
  conv_id: string;
}

export interface CodePayload {
  language: Language;
  content: string;
  args?: string;
  // Both are code-playground only — it is the one session with no exercise to
  // take an image or a sandbox setup script from. The server ignores them
  // everywhere else, where the exercise is the authority.
  image_slug?: string;
  before_script?: string;
}

export interface RunCodeRequest {
  type: 'run_code';
  conv_id: string;
  code: CodePayload;
}

export type ArchiveSession = {
  type: 'archive_session';
  conv_id: string;
};

export type EndSession = {
  type: 'end_session';
  conv_id: string;
  status?: 'in_progress' | 'finished';
};

/** Predict-then-run only: the student is done discussing the revealed snippet
 *  and wants the next one. The reveal opens the reconciliation beat, so this —
 *  not the run — is what advances the exercise. */
export interface PredictRunNextRequest {
  type: 'predict_run_next';
  conv_id: string;
}

/** AI-assisted development only: spend one submission on the hidden checks.
 *  Separate from `run_code` because the two are metered differently — probing
 *  the tool is unlimited, submitting for checking is budgeted. */
export interface AidevSubmitRequest {
  type: 'aidev_submit';
  conv_id: string;
}

/** Reveal one more failing check's message, or one open decision's hint.
 *  Unlimited but recorded. `target` defaults to `check` server-side. */
export interface AidevRevealRequest {
  type: 'aidev_reveal';
  conv_id: string;
  target?: 'check' | 'decision';
}

export type ClientMessage = JoinMessage | ClientChatMessage | ChatCleared | RunCodeRequest | PredictRunNextRequest | AidevSubmitRequest | AidevRevealRequest | ArchiveSession | EndSession;

export interface HistoryMessage {
  // 'popup_marker' is a display-only row (see PopupMarker): its `content` is the
  // popup mentor conv_id, rendered as a clickable "you consulted your mentor
  // here" notice rather than a chat bubble.
  role: Role | 'popup_marker';
  content: string;
  ts: string;
}

export interface CodeSnapshot {
  language: Language;
  content: string;
  ts: string;
}

export interface HistorySnapshot {
  type: 'history_snapshot';
  conv_id: string;
  messages: HistoryMessage[];
  code_history: CodeSnapshot[];
  /** Broken-code only: true once the coach has unlocked the editor for this session. */
  editor_unlocked?: boolean;
}

export interface ServerChatMessage {
  type: 'chat_message';
  conv_id: string;
  sender: string;
  content: string;
  timestamp?: string | null;
}

/**
 * One incremental piece of a streamed assistant reply.
 *
 * Streaming contract: while a plain-text persona reply streams, the server
 * broadcasts `chat_chunk` frames (accumulate them into a single growing
 * bubble) and finishes with `chat_done` — it does NOT send a final
 * `chat_message` for that reply. `ServerChatMessage` remains the persisted
 * form used by history snapshots, reconnects, and non-streamed replies
 * (e.g. auto-greetings).
 *
 * `reset: true` means "discard the accumulated text and start over": the
 * attempt streamed so far is being thrown away (e.g. a truncated navigator
 * reply that will be retried). Tool-use preambles are NOT discarded — they are
 * finalized with `chat_done` and kept as their own message; the post-tool
 * reply then streams into a fresh bubble.
 */
export interface ChatChunk {
  type: 'chat_chunk';
  conv_id: string;
  sender: string;
  delta: string;
  reset?: boolean;
}

/** Terminates a `chat_chunk` stream; `ts` is the persisted timestamp. */
export interface ChatDone {
  type: 'chat_done';
  conv_id: string;
  ts: string;
}

export interface CodeUpdate {
  type: 'code_update';
  filename: string;
  language: Language;
  content: string;
}

export interface DiffUpdate {
  type: 'diff_update';
  filename: string;
  language: Language;
  old_content: string;
  new_content: string;
}

export interface TerminalLine {
  stream: Stream;
  text: string;
}

export interface TerminalOutput {
  type: 'terminal_output';
  lines: TerminalLine[];
}

export interface TerminalClear {
  type: 'terminal_clear';
}

export interface CodeClear {
  type: 'code_clear';
}

export interface SystemMessage {
  type: 'system';
  content: string;
  // When true, the notice represents a failed send the client can resend
  // verbatim (e.g. a transient API connection issue) — the "Retry last message"
  // bar is shown so the student need not retype.
  retryable?: boolean;
}

export interface ExerciseReset {
  type: 'exercise_reset';
  message: string;
}

/**
 * The exercise changed underneath a session that is being *kept*.
 *
 * The counterpart to `exercise_reset`: same trigger, opposite outcome. The
 * session carries on and picks up the new exercise at its next join, so this is
 * a notice rather than an eviction — the student decides whether to start over.
 */
export interface ExerciseUpdated {
  type: 'exercise_updated';
  severity: string;
}

export interface ExerciseCreated {
  type: 'exercise_created';
  conv_id: string;
  exercise_id: number;
  title: string;
  kind: string;
}

export interface RateLimitedMessage {
  type: 'rate_limited';
  /**
   * Which budget was hit. `too_fast_run` is a throttled *run*, metered against
   * sandbox containers rather than LLM turns — the notice renders in the chat
   * panel, so it must not read as though a message went to the persona.
   */
  reason: 'too_fast' | 'too_fast_run' | 'spend_limit';
  retry_after_seconds: number | null;
}

/** A background pipeline (auto-title) renamed a conversation. */
export interface ConversationTitleUpdated {
  type: 'conversation_title';
  conv_id: string;
  title: string;
}

/** Pushed into a parent exercise conversation when the student opens the popup
 *  mentor: a persistent, clickable "you consulted your mentor here" notice. */
export interface PopupMarker {
  type: 'popup_marker';
  conv_id: string;
  mentor_conv_id: string;
  ts: string;
}

/** Broken-code only: the coach judged the diagnosis sound and granted edit/run access. */
export interface EditorUnlocked {
  type: 'editor_unlocked';
  conv_id: string;
}

/** Test-out only: an independent assessment is being graded ('running') or has
 *  finished ('done'); the client shows an "assessing" indicator while running. */
export interface AssessmentStatus {
  type: 'assessment_status';
  conv_id: string;
  state: 'running' | 'done';
}

/** One predict-then-run snippet the student works through, in order. */
export interface PredictRunItem {
  item_uid: string;
  language: Language;
  code: string;
  question: string;
}

/** Predict-then-run only: the ordered item list plus deterministic,
 *  server-authoritative progress. `current_uid` is the first item the student
 *  has not pressed Next on — the reveal starts the discussion of an item rather
 *  than ending it, so a snippet stays current after its run. Each item passes
 *  through three phases, all derivable here: predicting (`current_uid` not in
 *  `predicted_uids`), armed (predicted, not in `ran_uids` — Run is available),
 *  and revealed (in `ran_uids` — Next is available). `complete` means every item
 *  has been run; the last one stays current through its closing discussion.
 *  Sent on join and after each prediction, run and advance. */
export interface PredictRunState {
  type: 'predict_run_state';
  conv_id: string;
  items: PredictRunItem[];
  predicted_uids: string[];
  ran_uids: string[];
  current_uid: string | null;
  complete: boolean;
}

/** A failing check the student has spent a reveal on. */
export interface AidevRevealedCheck {
  check_uid: string;
  label: string;
  message: string;
}

/** An open decision point the student has spent a reveal on. Carries the
 *  manager's hint, never the point's own text — the text names the behaviour,
 *  and naming it is what the student is being asked to do. */
export interface AidevRevealedHint {
  point_uid: string;
  hint: string;
}

/** One decision point, revealed only after the exercise is complete. */
export interface AidevDecision {
  point_uid: string;
  text: string;
  reading: string;
  pinned_by_student: boolean;
}

/** AI-assisted development only: everything the student may know about the
 *  tool. Deliberately narrow — the source is absent by construction, and
 *  `help_text` is captured by running `--help` rather than authored, so it
 *  cannot drift from the tool that exists. */
export interface AidevState {
  type: 'aidev_state';
  conv_id: string;
  invocation_contract: string;
  /** null until the AI has written the tool. */
  help_text: string | null;
  tool_exists: boolean;
  submissions_used: number;
  /** 0 means unlimited. */
  submission_limit: number;
  checks_total: number;
  checks_failed: number;
  submitted: boolean;
  complete: boolean;
  revealed: AidevRevealedCheck[];
  /** How many decision points the student's instructions still haven't settled,
   *  as of their last submission. null until they have submitted: it is a
   *  verdict, priced like the check counts, and a live figure would be a
   *  counter to hill-climb rather than a reason to probe. */
  decisions_open: number | null;
  decisions_total: number | null;
  /** Hints bought against those open points. */
  revealed_hints: AidevRevealedHint[];
  /** Populated only once complete — the end-of-exercise debrief. */
  decisions: AidevDecision[];
  /** Labels of the checks still failing on the student's *first* submission:
   *  what their own probing had not caught before they called the tool done. */
  missed_first_time: string[];
}

export type ServerMessage =
  | HistorySnapshot
  | ServerChatMessage
  | ChatChunk
  | ChatDone
  | CodeUpdate
  | DiffUpdate
  | TerminalOutput
  | TerminalClear
  | CodeClear
  | SystemMessage
  | ExerciseReset
  | ExerciseUpdated
  | ExerciseCreated
  | RateLimitedMessage
  | ConversationTitleUpdated
  | PopupMarker
  | EditorUnlocked
  | PredictRunState
  | AidevState
  | AssessmentStatus;
