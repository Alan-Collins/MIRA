import { useEffect, useMemo, useRef, useState } from 'react';
import { getToken, getUsername, authedFetch } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { HelpIcon } from '../components/HelpIcon';
import { ChangelogModal, type ChangelogEntry } from '../components/ChangelogModal';
import { fetchSelectableImages, type RunnerImageSummary } from '../lib/runnerImages';
import { CodeField } from '../components/code/CodeField';
import type { Language } from '../lib/protocol';
import { ExerciseDataFilesSection } from '../components/ExerciseDataFilesSection';
import { SandboxFilesSection } from '../components/SandboxFilesSection';
import { RunResourceReport, type RunResources } from '../components/RunResourceReport';
import { ObjectivePicker, type PickableObjective } from '../components/ObjectivePicker';
import { EvidenceScopePicker, type EvidenceScopeValue } from '../components/EvidenceScopePicker';
import {
  ObjectivesReferencePanel,
  type PanelObjective,
} from '../components/manager/ObjectivesReferencePanel';
import { verbFitWarnings } from '../lib/verbFit';
import { summarizeTaTopic } from '../lib/taTopicSummary';
import { summarizePredictionSnippet } from '../lib/predictSnippetSummary';
import { slugify } from '../lib/slugify';
import { downloadBlob } from '../lib/packageTransfer';
import { errorDetail } from '../lib/errorDetail';
import { DraftExerciseModal } from '../components/DraftExerciseModal';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import {
  createTestDraft,
  createTestSession,
  deleteTestSession,
  listTestSessions,
  type TestSessionItem,
} from '../lib/testExercise';
import type { Exercise } from '../lib/exerciseTypes';


type PredictionItemDraft = {
  // Client-side identity, editor-only: it keys which snippet is expanded and its
  // test-run output, so both survive a reorder. Never sent to the server —
  // `item_uid` (present only once saved) is the persisted identity.
  uid: string;
  item_uid?: string;
  language: string;
  code: string;
  question: string;
  before_script: string;
};

type CourseRun = {
  id: number;
  slug: string;
  title: string;
};

type CourseModule = {
  id: number;
  course_run_id: number;
  section_id: number;
  slug: string;
  title: string;
  // null = inherit the section's language.
  language: string | null;
  // null = inherit the section's sandbox image.
  runner_image_id: number | null;
};

type CourseSection = {
  id: number;
  slug: string;
  title: string;
  language: string;
  // null = the deployment's default sandbox image.
  runner_image_id: number | null;
};

type CourseObjective = {
  id: number;
  course_run_id: number;
  module_id: number | null;
  slug: string;
  label: string;
  description: string | null;
};

type CourseDetail = {
  run: CourseRun;
  sections: CourseSection[];
  modules: CourseModule[];
  objectives: CourseObjective[];
};

// While editing, an objective reference holds the selected mastery-criterion uids
// the exercise targets. An empty list means "target all of the objective's
// criteria".
type ObjectiveReferenceDraft = {
  objective_slug: string;
  criterion_uids: string[];
};

type TaTopic = {
  uid: string;
  question: string;
  // Per-topic mastery scope (objectives/criteria the session is scored against).
  objective_references: ObjectiveReferenceDraft[];
  // Free-text answers the AI persona must hear before it stops probing; also the
  // basis of the completion flag. Never used for mastery scoring.
  expected_answers: string[];
};

type MetaFormState = {
  slug: string;
  course_run_id: string;
  module_id: string;
  status: string;
  available_from: string;
  available_until: string;
  archived_at: string;
  objective_references: ObjectiveReferenceDraft[];
  // Sections/modules (by slug) scored only when a session shows them.
  evidence_scope: EvidenceScopeValue;
  // Subset of the targeted criteria (by uid) whose demonstration defines
  // completion. Empty ⇒ legacy free-text completion.
  completion_criterion_uids: string[];
  completion_criteria: string;
  hidden_tests: string;
};

type TabKind = 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run' | 'ai_assisted_dev';

// Tab order and labels. Single source for the tab bar and for the objectives
// panel, which names the kind it is reporting verb fit against.
const TABS: { kind: TabKind; label: string }[] = [
  { kind: 'ta_office_hours', label: 'TA Office Hours' },
  { kind: 'pair_coding', label: 'Pair Coding' },
  { kind: 'broken_code', label: 'Broken Code' },
  { kind: 'predict_run', label: 'Predict & Run' },
  { kind: 'ai_assisted_dev', label: 'AI-Assisted Dev' },
];

function makeSnippetUid(): string {
  return `snippet-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

type DecisionPointDraft = { uid: string; point_uid?: string; text: string; hint: string };
type HiddenCheckDraft = { uid: string; check_uid?: string; label: string; code: string };

function makeDecisionPoint(): DecisionPointDraft {
  return { uid: makeSnippetUid(), text: '', hint: '' };
}

function makeHiddenCheck(): HiddenCheckDraft {
  return { uid: makeSnippetUid(), label: '', code: '' };
}

function makePredictionItem(language = 'python'): PredictionItemDraft {
  return { uid: makeSnippetUid(), language, code: '', question: '', before_script: '' };
}

// `ai_assisted_dev` runs the student's probe script, which is bash and only bash
// (AiAssistedDevView has no language control). A run resolves its language from
// the exercise row, so anything else here runs the probe through the wrong
// interpreter. Pinned identically on the backend; a Python *library* mode may
// give this a real choice one day.
const AIDEV_LANGUAGE = 'bash';

/** The tool's command name, per `aidev_sandbox.tool_name_from_contract`. */
function aidevToolName(contract: string): string | null {
  const first = (contract || '').trim().split(/\s+/)[0];
  return first && /^[A-Za-z0-9._-]+$/.test(first) ? first : null;
}

/**
 * The authoring floor for `ai_assisted_dev`, checked before the round trip.
 *
 * Deliberately a mirror of the backend's `_validate_ai_assisted_dev` rather than
 * a replacement for it — the server stays the authority, and these messages are
 * worded to match. Catching them here is what turns "Save failed (422)" into a
 * sentence naming the field, without the manager losing a round trip to find it.
 */
export function validateAiAssistedDev(
  contract: string,
  points: { text: string }[],
  checks: { code: string }[],
): string | null {
  const tool = aidevToolName(contract);
  if (!tool) {
    return "AI-assisted development exercises need an invocation contract starting with "
      + "the tool's command name, e.g. 'seqstat <file>'.";
  }
  if (!points.some((p) => p.text.trim())) {
    return 'AI-assisted development exercises require at least one decision point — '
      + 'the questions your brief deliberately leaves open.';
  }
  const written = checks.filter((c) => c.code.trim());
  if (!written.length) {
    return 'AI-assisted development exercises require at least one check.';
  }
  const orphan = written.findIndex((c) => !c.code.includes(tool));
  if (orphan !== -1) {
    return `Check ${orphan + 1} never invokes '${tool}'. Checks must run the tool named `
      + 'in the invocation contract.';
  }
  return null;
}

// Repeatable form items arriving from anywhere but their make* factory — the
// server, an AI draft, a hand-written stash — get a client-side uid here, so
// every item in state can be identified while it is collapsed, moved, or
// carrying its own test-run output.
function withClientUids<T extends { uid: string }>(items: T[]): T[] {
  return items.map((it) => (it.uid ? it : { ...it, uid: makeSnippetUid() }));
}

type TaFormState = {
  title: string;
  ta_topics: TaTopic[];
  manager_prompt: string;
  allow_student_reset: boolean;
};

type PairFormState = {
  title: string;
  description: string;
  manager_prompt: string;
  // Broken-code only: the answer key, authored as three fields and composed
  // into manager_prompt on save (see composeBrokenCodePrompt / parseBrokenCodePrompt).
  intended_behavior: string;
  the_bug: string;
  the_fix: string;
  mode: string;
  focus: string;
  starter_code: string;
  starter_code_language: string;
  before_script: string;
  // Optional sandbox resource overrides, held as raw input strings ('' = default).
  run_mem_limit_mb: string;
  // '' = the module/section default. Stored concretely on save (copy-down).
  runner_image_id: string;
  run_timeout_s: string;
  allow_student_reset: boolean;
};

type HiddenTestsDebugResult = {
  status: 'passed' | 'failed' | 'timeout' | 'runner_error';
  exit_code: number;
  stdout: string;
  stderr: string;
  language: string;
  // Measured cost of this run against the exercise's limits. Optional so a
  // run whose resources could not be measured still renders its output.
  resources?: RunResources;
};

/** Per-check verdicts from the ai_assisted_dev check harness. Mirrors the
 *  `/exercises/debug/aidev-checks` response. */
type AidevChecksDebugResult = {
  results: { check_uid: string; label: string; passed: boolean; message: string }[];
  passed_count: number;
  total_count: number;
  /** The setup script failed, so no tool was installed and every check failed
   *  for the same uninteresting reason. */
  setup_failed: boolean;
  /** The whole run's raw output. The per-check messages only cover what a check
   *  printed between its own markers, so a setup script that died (its stderr)
   *  and a check script that never reached a marker are visible only here. */
  exit_code: number;
  stdout: string;
  stderr: string;
  resources?: RunResources;
};

type SnippetDebugResult = {
  exit_code: number;
  stdout: string;
  stderr: string;
  language: string;
  setup_failed: boolean;
  resources?: RunResources;
};

function makeTaTopic(): TaTopic {
  return {
    uid: `topic-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    question: '',
    objective_references: [],
    expected_answers: [''],
  };
}

function emptyTaForm(): TaFormState {
  return { title: '', ta_topics: [makeTaTopic()], manager_prompt: '', allow_student_reset: true };
}
const EMPTY_PAIR_FORM: PairFormState = {
  title: '', description: '', manager_prompt: '',
  intended_behavior: '', the_bug: '', the_fix: '',
  mode: 'driver', focus: 'medium', starter_code: '', starter_code_language: 'python', before_script: '',
  run_mem_limit_mb: '', run_timeout_s: '', runner_image_id: '', allow_student_reset: true,
};

// Broken-code answer key is authored as three fields plus optional coaching
// guidance, all stored in the single manager_prompt column. Compose on save with
// stable headers; parse back on edit. The "Manager guidance" section is appended
// only when non-empty so a blank guidance field leaves no stray header behind.
function composeBrokenCodePrompt(intent: string, bug: string, fix: string, guidance: string): string {
  const parts = [
    `## Intended behavior\n${intent.trim()}`,
    `## The bug\n${bug.trim()}`,
    `## The fix\n${fix.trim()}`,
  ];
  if (guidance.trim()) parts.push(`## Manager guidance\n${guidance.trim()}`);
  return parts.join('\n\n');
}

// Returns the answer-key fields, plus a manager_prompt (coaching guidance) key
// ONLY when text is present — i.e. only for broken_code. Callers spread this over
// a form seeded with the raw manager_prompt, so omitting the key for null input
// (the non-broken call sites) preserves those forms' own manager_prompt.
function parseBrokenCodePrompt(
  text: string | null,
): { intended_behavior: string; the_bug: string; the_fix: string; manager_prompt?: string } {
  const empty = { intended_behavior: '', the_bug: '', the_fix: '' };
  if (!text) return empty;
  const re = /^##\s+(Intended behavior|The bug|The fix|Manager guidance)\s*$/gim;
  const matches = [...text.matchAll(re)];
  if (matches.length === 0) {
    // Legacy free-text answer key: keep it rather than silently dropping it.
    return { ...empty, intended_behavior: text.trim(), manager_prompt: '' };
  }
  const sections: Record<string, string> = {};
  matches.forEach((m, i) => {
    const start = (m.index ?? 0) + m[0].length;
    const end = i + 1 < matches.length ? (matches[i + 1].index ?? text.length) : text.length;
    sections[m[1].toLowerCase()] = text.slice(start, end).trim();
  });
  return {
    intended_behavior: sections['intended behavior'] ?? '',
    the_bug: sections['the bug'] ?? '',
    the_fix: sections['the fix'] ?? '',
    manager_prompt: sections['manager guidance'] ?? '',
  };
}
const EMPTY_META_FORM: MetaFormState = {
  slug: '',
  course_run_id: '',
  module_id: '',
  status: 'draft',
  available_from: '',
  available_until: '',
  archived_at: '',
  objective_references: [],
  evidence_scope: { sections: [], modules: [] },
  completion_criterion_uids: [],
  completion_criteria: '',
  hidden_tests: '',
};

// The detail of a save the server holds back until the manager confirms that
// the exercise will reach students targeting no objective. Returns the server's
// own sentence — it names the scope sessions will be scored against, which only
// the server can resolve — or null for any other response.
const UNTARGETED_CONFIRMATION_CODE = 'untargeted_confirmation_required';

function untargetedConfirmationMessage(status: number, body: unknown): string | null {
  if (status !== 409) return null;
  const detail = (body as { detail?: unknown } | null)?.detail as
    | { code?: unknown; message?: unknown }
    | undefined;
  if (!detail || typeof detail !== 'object' || detail.code !== UNTARGETED_CONFIRMATION_CODE) {
    return null;
  }
  return typeof detail.message === 'string' ? detail.message : 'This exercise targets no objectives.';
}

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

// The open exercise-config form is stashed to localStorage so unsaved work
// survives interruptions: launching a test session (which navigates away to the
// live view), a browser reload, or an idle logout (clearToken deliberately
// leaves this key alone).
//
// Stashes are keyed per exercise — an existing exercise's id, or 'new' for one
// not yet saved — so editing one exercise never clobbers unsaved work on
// another, and reopening an exercise with an unresolved stash can offer to
// restore it. `activeKey` records which form was open at the last write, so a
// navigate-away and return remounts that exact form (without a banner).
//
// Bump the version suffix whenever the persisted form shape changes: an older
// build's stash is simply ignored rather than restored into an incompatible
// render. v4 = the ai_assisted_dev fields and both candidate solutions (a v3
// entry restored under v4 would blank them, since a snapshot is applied whole);
// v3 = per-exercise keyed stash (was a single-slot snapshot); v2 was per-topic
// TA objectives + expected_answers.
//
// Each form is stored under its own key (`…:entry:<key>`) and a tiny pointer
// (`…:active`) names the form open at the last write. Per-form keys keep the
// hot path — persisting on every keystroke — a single small write, never a
// read-modify-write of one big blob holding every exercise's stash.
const STASH_PREFIX = 'mira:exercise-config-stash:v4';
const STASH_ACTIVE_KEY = `${STASH_PREFIX}:active`;
function stashEntryStorageKey(key: string): string {
  return `${STASH_PREFIX}:entry:${key}`;
}

// Everything the manager can author, so an idle logout or a reload gives the
// whole form back rather than most of it. Purely derived or transient state is
// deliberately out: loaded course data, the diagnostics' run output, and which
// topic/snippet happens to be expanded.
type FormSnapshot = {
  activeTab: TabKind;
  editingId: number | null;
  testDraftId: number | null;
  taForm: TaFormState;
  pairForm: PairFormState;
  metaForm: MetaFormState;
  // "Draft with AI" modal inputs, persisted so reopening the modal in the same
  // in-progress form prefills the prior selection to tweak and retry. Optional
  // for backward compatibility with snapshots written before this feature.
  draftSelection?: Record<string, string[]>;
  draftSubject?: string;
  predictionItems?: PredictionItemDraft[];
  // ai_assisted_dev fields, which live outside pairForm/metaForm.
  aidevContract?: string;
  aidevSubmissionLimit?: string;
  decisionPoints?: DecisionPointDraft[];
  hiddenChecks?: HiddenCheckDraft[];
  // The manager's worked solution for the form's own test runs, per kind. Saved
  // with the exercise too (`reference_solution`), but stashed all the same:
  // that only covers what has been saved, and this is the unsaved half.
  hiddenTestsCandidate?: string;
  aidevCandidate?: string;
};

// A stash entry pairs the form snapshot with when it was last touched and the
// exercise version (`updated_at`) the edits branched from (null for a new
// exercise), so the restore banner can report the stash's age.
type StashEntry = { snapshot: FormSnapshot; savedAt: string; baseUpdatedAt: string | null };

// Stash identity for a given form: an existing exercise's id, or 'new'.
function formStashKey(editingId: number | null): string {
  return editingId === null ? 'new' : String(editingId);
}

function readStashEntry(key: string): StashEntry | null {
  try {
    const raw = localStorage.getItem(stashEntryStorageKey(key));
    return raw ? (JSON.parse(raw) as StashEntry) : null;
  } catch {
    return null;
  }
}

// The entry for the form open at the last write — drives auto-restore when the
// view remounts after navigating away (e.g. returning from a test session).
function readActiveStash(): StashEntry | null {
  const active = localStorage.getItem(STASH_ACTIVE_KEY);
  return active ? readStashEntry(active) : null;
}

// Persist (or overwrite) one form's stash and mark it the active form.
function putStashEntry(key: string, entry: StashEntry): void {
  try {
    localStorage.setItem(stashEntryStorageKey(key), JSON.stringify(entry));
    localStorage.setItem(STASH_ACTIVE_KEY, key);
  } catch {
    /* ignore quota / serialization errors */
  }
}

// Drop one form's stash (on save, cancel, or explicit discard). Also clears the
// active pointer when it named the dropped form, so a later remount won't reopen it.
function dropStashEntry(key: string): void {
  localStorage.removeItem(stashEntryStorageKey(key));
  if (localStorage.getItem(STASH_ACTIVE_KEY) === key) {
    localStorage.removeItem(STASH_ACTIVE_KEY);
  }
}

// The exercise-list module filter is remembered so a manager building a course
// one module at a time stays scoped to that module across visits and tab
// switches. moduleId '' = none chosen yet, 'unassigned' = the no-module bucket.
// sectionId narrows the module dropdown; 'all' = every section. It is remembered
// too, so a manager deep in their second section isn't re-scoped to the first on
// every visit.
const FILTER_KEY = 'mira:exercise-config-filter';

type FilterSelection = { courseRunId: string; moduleId: string; sectionId: string };

const NO_FILTER: FilterSelection = { courseRunId: '', moduleId: '', sectionId: 'all' };

function readFilterSelection(): FilterSelection {
  try {
    const raw = localStorage.getItem(FILTER_KEY);
    if (!raw) return NO_FILTER;
    const parsed = JSON.parse(raw) as Partial<FilterSelection>;
    return {
      courseRunId: parsed.courseRunId ?? '',
      moduleId: parsed.moduleId ?? '',
      sectionId: parsed.sectionId ?? 'all',
    };
  } catch {
    return NO_FILTER;
  }
}

function writeFilterSelection(selection: FilterSelection): void {
  try {
    localStorage.setItem(FILTER_KEY, JSON.stringify(selection));
  } catch {
    /* ignore quota / serialization errors */
  }
}

// Objectives reference panel geometry. Remembered like the other resizable
// panels in the app (see PairCodingView) so a manager who works with it open
// does not re-open and re-size it on every visit. Closed by default: it is a
// reference for workflow 2 (objectives first), not something workflow 1 needs.
const PANEL_OPEN_KEY = 'mira_objectives_panel_open';
const PANEL_WIDTH_KEY = 'mira_objectives_panel_px';
const PANEL_MIN_PX = 240;
const PANEL_MAX_PX = 620;

function clampPanelWidth(px: number): number {
  return Math.min(PANEL_MAX_PX, Math.max(PANEL_MIN_PX, px));
}

async function fetchExercises(kind: TabKind): Promise<Exercise[]> {
  const resp = await authedFetch(`/exercises?kind=${kind}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load exercises (${resp.status})`);
  return resp.json();
}

async function fetchCourseRuns(): Promise<CourseRun[]> {
  const resp = await authedFetch('/courses', { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load course runs (${resp.status})`);
  const data = await resp.json();
  return Array.isArray(data) ? data : [];
}

async function fetchCourseDetail(slug: string): Promise<CourseDetail> {
  const resp = await authedFetch(`/courses/${slug}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load course detail (${resp.status})`);
  return resp.json();
}

type CoverageCriterion = {
  criterion_uid: string;
  label: string;
  position: number;
  verb?: string;
};

type CoverageEntry = {
  objective: CourseObjective & { practice_excluded?: boolean };
  covered: boolean;
  practice_excluded: boolean;
  status: string;
  criteria?: CoverageCriterion[];
  // Criteria of a covered objective no active exercise targets — drives the
  // per-criterion color coding in the picker.
  untargeted_criteria?: Array<{ criterion_uid: string; label: string }>;
  // The active exercises already targeting this objective, shown (behind a toggle)
  // in the objectives reference panel: extending one of these often beats
  // authoring a new exercise for the same gap.
  targeting_exercises?: Array<{ id: number; title: string; kind: string }>;
};

async function fetchCoverage(slug: string): Promise<CoverageEntry[]> {
  const resp = await authedFetch(`/courses/${slug}/coverage`, { headers: authHeaders() });
  if (!resp.ok) return [];
  const data = await resp.json();
  return Array.isArray(data?.objectives) ? data.objectives : [];
}

function toInputDateTime(value: string | null | undefined): string {
  if (!value) return '';
  return value.slice(0, 16);
}

// Human-friendly timestamp for the unsaved-changes restore banner.
function formatStashTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'a previous session';
  return d.toLocaleString();
}

export type ExerciseConfigRouteState = {
  /** A mentor-authored exercise to adopt: opens the form prefilled, in create
   *  mode, so nothing is written until the manager saves. */
  promoteFrom?: Exercise;
};

/** What saving the current payload would do to the sessions running in the exercise. */
type EditImpact = {
  severity: 'silent' | 'cosmetic' | 'divergent' | 'breaking';
  fields: Array<{
    field: string;
    label: string;
    severity: string;
    reason: string;
    topic_uid: string | null;
    concealed: boolean;
  }>;
  topic_uids: string[];
  exercise_scoped: boolean;
  conceals_content: boolean;
  active_session_count: number;
  affected_session_count: number;
  students_touched: boolean;
};

type ManagerChangelog = { timezone: string; entries: ChangelogEntry[] };

export function ExerciseConfigView({
  routeState,
}: {
  routeState?: ExerciseConfigRouteState;
} = {}) {
  const restoredStash = useRef<StashEntry | null>(readActiveStash()).current;
  const restored = restoredStash?.snapshot ?? null;
  const [activeTab, setActiveTab] = useState<TabKind>(restored?.activeTab ?? 'ta_office_hours');
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [runnerImages, setRunnerImages] = useState<RunnerImageSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Why the last save attempt did not go through — either the backend's own
  // reason or a pre-flight one. Distinct from `error` (page-level, list/load
  // failures) because it belongs beside the button that was clicked.
  const [saveError, setSaveError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(restored != null);
  const [editingId, setEditingId] = useState<number | null>(restored?.editingId ?? null);
  // When promoting a mentor-authored exercise, the student's original this form
  // was prefilled from. Sent with the POST so the new row records where it came
  // from — which marks the source as adopted and archives the copy for that one
  // student. Null for every ordinary create.
  const [promotedFromId, setPromotedFromId] = useState<number | null>(null);
  // The exercise this view was navigated to in order to promote, held until the
  // tab matches its kind (see the effect below). Cleared once the form is open.
  const [pendingPromote, setPendingPromote] = useState<Exercise | null>(
    routeState?.promoteFrom ?? null,
  );
  const [taForm, setTaForm] = useState<TaFormState>(() => restored?.taForm ?? emptyTaForm());
  // Which TA topic is expanded. Each topic's editor runs to a screenful (the
  // objective tree alone is one), so only one is open at a time. `undefined`
  // means "the manager hasn't chosen yet", which opens a lone topic — a form
  // showing a single collapsed row would look broken — and otherwise leaves the
  // set collapsed so the topic list reads as an overview.
  const [openTopicUid, setOpenTopicUid] = useState<string | null | undefined>(undefined);
  const [pairForm, setPairForm] = useState<PairFormState>(restored?.pairForm ?? EMPTY_PAIR_FORM);
  // Whether the author has explicitly chosen the starter-code language. Until they
  // do, a new exercise's language follows its module/section default (copy-down).
  const [langOverridden, setLangOverridden] = useState(restored != null);
  const [imageOverridden, setImageOverridden] = useState(restored != null);
  // Bumped after a data-file upload/delete so the derived working-directory
  // listing beside the upload controls reloads.
  const [sandboxReloadToken, setSandboxReloadToken] = useState(0);
  // While creating, the slug auto-follows the title until the manager edits the
  // slug field themselves; a restored/edited form leaves it alone (like langOverridden).
  const [slugEdited, setSlugEdited] = useState(restored != null);
  // predict_run only: the ordered snippet items (reuses pairForm for title /
  // description / manager_prompt / allow_student_reset).
  const [predictionItems, setPredictionItems] = useState<PredictionItemDraft[]>(
    restored?.predictionItems ? withClientUids(restored.predictionItems) : [makePredictionItem()],
  );
  // Which snippet is expanded, with the same rule as TA topics above: a snippet's
  // editor is a screenful (code, prompt, setup script and the test-run panel), so
  // only one opens at a time, `undefined` opening a lone snippet and otherwise
  // leaving the list collapsed as an overview.
  const [openSnippetUid, setOpenSnippetUid] = useState<string | null | undefined>(undefined);
  // ai_assisted_dev only. All three are required by the backend: without a
  // contract the checks cannot name the tool they invoke, without decision
  // points a capable model just writes correct code, without checks there is
  // no completion.
  const [aidevContract, setAidevContract] = useState(restored?.aidevContract ?? '');
  const [aidevSubmissionLimit, setAidevSubmissionLimit] = useState(
    restored?.aidevSubmissionLimit ?? '3',
  );
  const [decisionPoints, setDecisionPoints] = useState<DecisionPointDraft[]>(
    restored?.decisionPoints?.length
      ? withClientUids(restored.decisionPoints)
      : [makeDecisionPoint()],
  );
  const [hiddenChecks, setHiddenChecks] = useState<HiddenCheckDraft[]>(
    restored?.hiddenChecks?.length ? withClientUids(restored.hiddenChecks) : [makeHiddenCheck()],
  );
  const [metaForm, setMetaForm] = useState<MetaFormState>(
    restored?.metaForm ? { ...EMPTY_META_FORM, ...restored.metaForm } : EMPTY_META_FORM,
  );
  // Manager "test exercise" state for the open form.
  const [testDraftId, setTestDraftId] = useState<number | null>(restored?.testDraftId ?? null);
  // The exercise version the open edit branched from — stashed so the restore
  // banner can report its age, and preserved across a navigate-away/return.
  const [editBaseUpdatedAt, setEditBaseUpdatedAt] = useState<string | null>(restoredStash?.baseUpdatedAt ?? null);
  // When set, a stash for the just-reopened exercise is offered for restore; the
  // snapshot effect is suspended until the manager restores or discards it, so
  // loading the server copy can't overwrite the stashed edits first.
  const [stashOffer, setStashOffer] = useState<{ key: string; savedAt: string } | null>(null);
  const [testSessions, setTestSessions] = useState<TestSessionItem[]>([]);
  const [showTestConfirm, setShowTestConfirm] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);
  // Set by a card's "Test" button: openEdit loads the saved exercise into the
  // form, then this effect launches the test once the form state has settled so
  // buildExercisePayload sees the populated form.
  const [pendingTestId, setPendingTestId] = useState<number | null>(null);
  const [transcriptConv, setTranscriptConv] = useState<string | null>(null);
  const firstRun = useRef(true);
  const [courseRuns, setCourseRuns] = useState<CourseRun[]>([]);
  const [courseDetail, setCourseDetail] = useState<CourseDetail | null>(null);
  const [coverage, setCoverage] = useState<CoverageEntry[]>([]);
  // When set, the un-exclude confirmation modal is shown for this objective; the
  // pending callback applies the selection after the objective is un-excluded.
  const [excludeConfirm, setExcludeConfirm] = useState<{ objective: PickableObjective; apply: () => void } | null>(null);
  const [availabilityDebug, setAvailabilityDebug] = useState<Record<string, unknown> | null>(null);
  const [debugExerciseId, setDebugExerciseId] = useState<string>('');
  const [debugAt, setDebugAt] = useState('');
  const [deleteTarget, setDeleteTarget] = useState<Exercise | null>(null);
  const [editImpact, setEditImpact] = useState<EditImpact | null>(null);
  // The server's "this targets no objectives" sentence while its confirmation
  // is on screen; and whether the manager has confirmed for the save in hand.
  // A ref, not state: the confirmed resend runs in the same tick as the click.
  const [untargetedPrompt, setUntargetedPrompt] = useState<string | null>(null);
  const untargetedConfirmedRef = useRef(false);
  const [resetSessions, setResetSessions] = useState(false);
  const [studentNote, setStudentNote] = useState('');
  const [internalNote, setInternalNote] = useState('');
  const [changelogOpen, setChangelogOpen] = useState(false);
  const [changelog, setChangelog] = useState<ManagerChangelog>({ timezone: 'UTC', entries: [] });
  const [hiddenTestsCandidate, setHiddenTestsCandidate] = useState(
    restored?.hiddenTestsCandidate ?? '',
  );
  const [hiddenTestsRunning, setHiddenTestsRunning] = useState(false);
  const [hiddenTestsResult, setHiddenTestsResult] = useState<HiddenTestsDebugResult | null>(null);
  const [hiddenTestsError, setHiddenTestsError] = useState<string | null>(null);
  // ai_assisted_dev check harness: a manager-written stand-in for the tool the
  // persona will build, so the checks can be exercised before any session runs.
  const [aidevCandidate, setAidevCandidate] = useState(restored?.aidevCandidate ?? '');
  const [aidevChecksRunning, setAidevChecksRunning] = useState(false);
  const [aidevChecksResult, setAidevChecksResult] = useState<AidevChecksDebugResult | null>(null);
  const [aidevChecksError, setAidevChecksError] = useState<string | null>(null);
  // Per-snippet "test run" diagnostic (predict_run), keyed by the snippet's
  // client-side uid so a reorder can't hand one snippet another's output.
  const [snippetRunningUid, setSnippetRunningUid] = useState<string | null>(null);
  const [snippetResults, setSnippetResults] = useState<Record<string, SnippetDebugResult>>({});
  const [snippetErrors, setSnippetErrors] = useState<Record<string, string>>({});
  // "Draft with AI" modal: targeted-objective selection, subject hint, and request state.
  const [showDraftModal, setShowDraftModal] = useState(false);
  const [draftSelection, setDraftSelection] = useState<Record<string, string[]>>(restored?.draftSelection ?? {});
  const [draftSubject, setDraftSubject] = useState(restored?.draftSubject ?? '');
  const [drafting, setDrafting] = useState(false);
  const [draftError, setDraftError] = useState<string | null>(null);
  const safeCourseRuns = Array.isArray(courseRuns) ? courseRuns : [];
  const safeModules = Array.isArray(courseDetail?.modules) ? courseDetail.modules : [];

  // Exercise-list module filter (independent of the open form's course/module).
  const initialFilter = useRef<FilterSelection>(readFilterSelection()).current;
  const [filterRuns, setFilterRuns] = useState<CourseRun[]>([]);
  const [filterModules, setFilterModules] = useState<CourseModule[]>([]);
  const [filterSections, setFilterSections] = useState<CourseSection[]>([]);
  // Objectives of the filtered run, kept only so the cards can name an
  // exercise's targets by label — targeting itself is stored by slug.
  const [filterObjectives, setFilterObjectives] = useState<CourseObjective[]>([]);
  const [filterCourseRunId, setFilterCourseRunId] = useState(initialFilter.courseRunId);
  const [filterModuleId, setFilterModuleId] = useState(initialFilter.moduleId);
  const [filterSectionId, setFilterSectionId] = useState(initialFilter.sectionId);
  // Coverage for the *filtered* run, feeding the objectives reference panel. Kept
  // apart from `coverage` (which follows the open form's course run) so browsing
  // the list never disturbs the form's picker, and vice versa.
  const [filterCoverage, setFilterCoverage] = useState<CoverageEntry[]>([]);
  const [panelOpen, setPanelOpen] = useState(
    () => localStorage.getItem(PANEL_OPEN_KEY) === '1',
  );
  const [panelWidth, setPanelWidth] = useState(
    () => clampPanelWidth(Number(localStorage.getItem(PANEL_WIDTH_KEY)) || 320),
  );
  const panelWidthStartRef = useRef(panelWidth);

  const objectiveLabelBySlug = useMemo(() => {
    const map = new Map<string, string>();
    for (const entry of coverage) map.set(entry.objective.slug, entry.objective.label);
    for (const objective of filterObjectives) map.set(objective.slug, objective.label);
    return map;
  }, [coverage, filterObjectives]);

  // Objectives for the shared picker, sourced from coverage (approved objectives
  // with exclusion + targeting flags). Modules drive grouping order.
  const pickableObjectives = useMemo<PickableObjective[]>(
    () => coverage.map((entry) => ({
      id: entry.objective.id,
      slug: entry.objective.slug,
      label: entry.objective.label,
      module_id: entry.objective.module_id,
      practice_excluded: entry.practice_excluded,
      covered: entry.covered,
      criteria: entry.criteria ?? [],
      untargeted_criteria: entry.untargeted_criteria ?? [],
    })),
    [coverage],
  );
  const selectedModuleId = metaForm.module_id ? Number(metaForm.module_id) : null;

  // The list is scoped by module only once the course actually has modules; a
  // course with none has nothing to narrow, so everything shows (legacy path).
  const filterHasModules = filterModules.length > 0;
  const filterModuleChosen = filterModuleId !== '';

  // The section dropdown scopes the module dropdown; 'all' leaves it whole. The
  // module list keeps the backend's section-then-position order either way.
  const visibleFilterModules = useMemo(
    () =>
      filterSectionId === 'all'
        ? filterModules
        : filterModules.filter((m) => String(m.section_id) === filterSectionId),
    [filterModules, filterSectionId],
  );

  // Switching section abandons a module that isn't in it — the alternative is a
  // module dropdown showing a value it no longer lists.
  function handleFilterSectionChange(sectionId: string) {
    setFilterSectionId(sectionId);
    if (sectionId === 'all' || filterModuleId === '' || filterModuleId === 'unassigned') return;
    const stillListed = filterModules.some(
      (m) => String(m.id) === filterModuleId && String(m.section_id) === sectionId,
    );
    if (!stillListed) setFilterModuleId('');
  }

  const visibleExercises = useMemo(() => {
    if (!filterHasModules) return exercises;
    if (!filterModuleChosen) return [];
    if (filterModuleId === 'unassigned') return exercises.filter((ex) => ex.module_id == null);
    return exercises.filter((ex) => String(ex.module_id) === filterModuleId);
  }, [exercises, filterHasModules, filterModuleChosen, filterModuleId]);

  // The objectives reference panel follows the exercise list's module filter, so
  // scoping the list and scoping the reference are one action rather than two.
  const panelModuleTitle = useMemo(() => {
    if (filterModuleId === '') return null;
    if (filterModuleId === 'unassigned') return 'No module';
    return filterModules.find((m) => String(m.id) === filterModuleId)?.title ?? null;
  }, [filterModuleId, filterModules]);

  const panelObjectives = useMemo<PanelObjective[]>(() => {
    if (filterModuleId === '') return [];
    return filterCoverage
      .filter((entry) =>
        filterModuleId === 'unassigned'
          ? entry.objective.module_id == null
          : String(entry.objective.module_id) === filterModuleId,
      )
      .map((entry) => ({
        slug: entry.objective.slug,
        label: entry.objective.label,
        description: entry.objective.description,
        covered: entry.covered,
        practice_excluded: entry.practice_excluded,
        criteria: entry.criteria ?? [],
        untargeted_criteria: entry.untargeted_criteria ?? [],
        targeting_exercises: entry.targeting_exercises ?? [],
      }));
  }, [filterCoverage, filterModuleId]);

  // What an empty evidence scope falls back to, spelled out beside the picker:
  // the targeted objectives' sections, or the exercise's own section when it
  // targets nothing (TA office hours target per topic).
  const exerciseTargetsAnything =
    activeTab === 'ta_office_hours'
      ? taForm.ta_topics.some((topic) => topic.objective_references.length > 0)
      : metaForm.objective_references.length > 0;
  const ownSectionTitle = useMemo(() => {
    const mod = safeModules.find((m) => m.id === selectedModuleId);
    return courseDetail?.sections?.find((s) => s.id === mod?.section_id)?.title ?? null;
  }, [safeModules, selectedModuleId, courseDetail]);

  // Copy-down language default: a module override wins, else the module's section
  // language, else python. Feeds a new exercise's starter_code_language until the
  // author overrides it (langOverridden) — existing exercises keep their stored
  // value (guarded by editingId below).
  const resolvedDefaultLanguage = useMemo(() => {
    const mod = safeModules.find((m) => m.id === selectedModuleId);
    if (mod?.language) return mod.language;
    const section = courseDetail?.sections?.find((s) => s.id === mod?.section_id);
    return section?.language ?? 'python';
  }, [safeModules, selectedModuleId, courseDetail]);

  // Copy-down sandbox image, on exactly the same rule as the language above: a
  // module override wins, else the module's section image, else the deployment
  // default. Resolved here at authoring time and written concretely onto the
  // exercise, so changing a module's image later never silently re-points an
  // exercise that was already built and tested against a different one.
  const resolvedDefaultImageId = useMemo(() => {
    const mod = safeModules.find((m) => m.id === selectedModuleId);
    if (mod?.runner_image_id != null) return String(mod.runner_image_id);
    const section = courseDetail?.sections?.find((s) => s.id === mod?.section_id);
    return section?.runner_image_id != null ? String(section.runner_image_id) : '';
  }, [safeModules, selectedModuleId, courseDetail]);

  // Only for a *new* exercise, and only until the author picks their own: an
  // existing exercise keeps whatever image it was saved with.
  useEffect(() => {
    if (editingId !== null || imageOverridden) return;
    setPairForm((f) =>
      f.runner_image_id === resolvedDefaultImageId
        ? f
        : { ...f, runner_image_id: resolvedDefaultImageId },
    );
  }, [resolvedDefaultImageId, editingId, imageOverridden]);

  useEffect(() => {
    if (editingId !== null || langOverridden) return;
    setPairForm((f) =>
      f.starter_code_language === resolvedDefaultLanguage
        ? f
        : { ...f, starter_code_language: resolvedDefaultLanguage },
    );
    // predict_run stores language per snippet, not on pairForm, so copy the
    // default down onto every snippet the author hasn't overridden yet.
    setPredictionItems((items) =>
      items.every((it) => it.language === resolvedDefaultLanguage)
        ? items
        : items.map((it) => ({ ...it, language: resolvedDefaultLanguage })),
    );
  }, [resolvedDefaultLanguage, editingId, langOverridden]);

  // On a real tab switch (not the initial mount), tear down the open form and
  // show the loading state. Adjusting state during render is React's recommended
  // alternative to a setState-in-effect reset; `loading` already inits to true so
  // the first mount needs no reset here.
  const [prevActiveTab, setPrevActiveTab] = useState(activeTab);
  if (activeTab !== prevActiveTab) {
    setPrevActiveTab(activeTab);
    setLoading(true);
    setShowForm(false);
    setError(null);
    setTestDraftId(null);
    setTestSessions([]);
  }

  useEffect(() => {
    // Restore a saved form on the initial mount only; a tab switch (handled
    // above) has already closed any open form.
    if (firstRun.current) {
      firstRun.current = false;
      if (restored != null) {
        void loadCourseData(restored.metaForm.course_run_id ? Number(restored.metaForm.course_run_id) : null);
        const listId = restored.editingId ?? restored.testDraftId;
        if (listId != null) void loadTestSessions(listId);
      }
    }
    fetchExercises(activeTab)
      .then((data) => { setExercises(data); setLoading(false); })
      .catch((e: Error) => { setError(e.message); setLoading(false); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeTab]);

  // Load the list-filter course runs + modules once on mount, after the
  // exercises fetch above so the initial GET /exercises stays first.
  useEffect(() => {
    void loadFilterData(initialFilter.courseRunId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Selectable sandbox images for the exercise's image picker. Best-effort and
  // last, so it cannot disturb the ordering of the fetches above: a failure
  // leaves the picker offering only the default rather than blocking authoring.
  useEffect(() => {
    let cancelled = false;
    fetchSelectableImages()
      .then((list) => { if (!cancelled) setRunnerImages(list); })
      .catch(() => { /* picker falls back to the default image */ });
    return () => { cancelled = true; };
  }, []);

  // Remember the filter selection across visits and tab switches.
  useEffect(() => {
    writeFilterSelection({
      courseRunId: filterCourseRunId,
      moduleId: filterModuleId,
      sectionId: filterSectionId,
    });
  }, [filterCourseRunId, filterModuleId, filterSectionId]);

  useEffect(() => {
    localStorage.setItem(PANEL_OPEN_KEY, panelOpen ? '1' : '0');
  }, [panelOpen]);

  useEffect(() => {
    localStorage.setItem(PANEL_WIDTH_KEY, String(panelWidth));
  }, [panelWidth]);

  // Keep the form's stash in sync so navigating away (to a test session), a
  // reload, or an idle logout leaves the unsaved work recoverable. Cleared on
  // save/cancel/delete. Suspended while a restore is being offered so loading
  // the server copy can't overwrite the very stash the banner is offering.
  useEffect(() => {
    if (!showForm) return;
    if (stashOffer) return;
    putStashEntry(formStashKey(editingId), {
      snapshot: {
        activeTab, editingId, testDraftId, taForm, pairForm, metaForm,
        draftSelection, draftSubject, predictionItems,
        aidevContract, aidevSubmissionLimit, decisionPoints, hiddenChecks,
        hiddenTestsCandidate, aidevCandidate,
      },
      savedAt: new Date().toISOString(),
      baseUpdatedAt: editBaseUpdatedAt,
    });
  }, [showForm, stashOffer, activeTab, editingId, testDraftId, taForm, pairForm, metaForm, draftSelection, draftSubject, predictionItems, aidevContract, aidevSubmissionLimit, decisionPoints, hiddenChecks, hiddenTestsCandidate, aidevCandidate, editBaseUpdatedAt]);

  // Once the card-triggered edit form is populated for the pending exercise,
  // launch its test session. Guarded so it fires exactly once per request.
  useEffect(() => {
    if (pendingTestId === null) return;
    if (!showForm || editingId !== pendingTestId) return;
    setPendingTestId(null);
    void launchTest();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingTestId, showForm, editingId]);

  // Arriving from the custom-exercise report to adopt a mentor-authored
  // exercise. Two passes on purpose: `openEdit` populates whichever form the
  // active tab names, so the tab has to become the source's kind before the
  // prefill runs, and a `setActiveTab` in the same pass would not be visible yet.
  useEffect(() => {
    if (pendingPromote === null) return;
    if (activeTab !== pendingPromote.kind) {
      setActiveTab(pendingPromote.kind as TabKind);
      return;
    }
    setPendingPromote(null);
    openEdit(pendingPromote, { promote: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingPromote, activeTab]);

  // Card "Test" button: load the saved exercise into the form, then test it.
  function startTestFromCard(ex: Exercise) {
    openEdit(ex);
    // Testing from a card runs against the saved copy — don't let a pending
    // restore offer suspend the snapshot the test-launch flow needs to write.
    setStashOffer(null);
    setPendingTestId(ex.id);
  }

  async function loadTestSessions(exerciseId: number) {
    setTestSessions(await listTestSessions(exerciseId));
  }

  async function loadCourseData(courseRunId?: number | null) {
    try {
      const runs = await fetchCourseRuns();
      setCourseRuns(runs);
      const selected = courseRunId
        ? runs.find((run) => run.id === courseRunId)
        : runs[0];
      if (selected) {
        const detail = await fetchCourseDetail(selected.slug);
        setCourseDetail(detail);
        setCoverage(await fetchCoverage(selected.slug));
        setMetaForm((f) => ({
          ...f,
          course_run_id: f.course_run_id || String(selected.id),
        }));
      }
    } catch {
      setCourseRuns([]);
      setCourseDetail(null);
      setCoverage([]);
    }
  }

  // Load the course runs and the selected run's modules that back the list
  // filter. Kept separate from loadCourseData so switching the filter never
  // disturbs an open form's course/module selection.
  async function loadFilterData(preferredRunId: string) {
    try {
      const runs = await fetchCourseRuns();
      setFilterRuns(runs);
      if (runs.length === 0) {
        setFilterModules([]);
        setFilterSections([]);
        setFilterObjectives([]);
        return;
      }
      const chosen = runs.find((r) => String(r.id) === preferredRunId) ?? runs[0];
      setFilterCourseRunId(String(chosen.id));
      const detail = await fetchCourseDetail(chosen.slug);
      const mods = Array.isArray(detail.modules) ? detail.modules : [];
      const secs = Array.isArray(detail.sections) ? detail.sections : [];
      setFilterModules(mods);
      setFilterSections(secs);
      setFilterObjectives(Array.isArray(detail.objectives) ? detail.objectives : []);
      setFilterCoverage(await fetchCoverage(chosen.slug));
      // Drop a remembered section that no longer exists in this run, then a
      // remembered module the surviving section no longer lists.
      const sectionId = secs.some((s) => String(s.id) === filterSectionId) ? filterSectionId : 'all';
      setFilterSectionId(sectionId);
      setFilterModuleId((prev) =>
        prev === '' ||
        prev === 'unassigned' ||
        mods.some(
          (m) =>
            String(m.id) === prev && (sectionId === 'all' || String(m.section_id) === sectionId),
        )
          ? prev
          : '',
      );
    } catch {
      setFilterRuns([]);
      setFilterModules([]);
      setFilterSections([]);
      setFilterObjectives([]);
      setFilterCoverage([]);
    }
  }

  async function handleFilterRunChange(runId: string) {
    setFilterCourseRunId(runId);
    setFilterModuleId('');
    // Sections belong to a run, so a remembered one can't survive the switch.
    setFilterSectionId('all');
    const run = filterRuns.find((r) => String(r.id) === runId);
    if (!run) {
      setFilterModules([]);
      setFilterSections([]);
      setFilterObjectives([]);
      return;
    }
    try {
      const detail = await fetchCourseDetail(run.slug);
      setFilterModules(Array.isArray(detail.modules) ? detail.modules : []);
      setFilterSections(Array.isArray(detail.sections) ? detail.sections : []);
      setFilterObjectives(Array.isArray(detail.objectives) ? detail.objectives : []);
    } catch {
      setFilterModules([]);
      setFilterSections([]);
      setFilterObjectives([]);
    }
  }

  async function handleCourseRunChange(runId: string) {
    setMetaForm((f) => ({
      ...f,
      course_run_id: runId,
      module_id: '',
      objective_references: [],
      // Scope slugs name another run's sections and modules.
      evidence_scope: { sections: [], modules: [] },
    }));
    const selected = safeCourseRuns.find((run) => String(run.id) === runId);
    if (!selected) {
      setCourseDetail(null);
      setCoverage([]);
      return;
    }
    try {
      setCourseDetail(await fetchCourseDetail(selected.slug));
      setCoverage(await fetchCoverage(selected.slug));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  function currentRunSlug(): string | null {
    const run = safeCourseRuns.find((r) => String(r.id) === metaForm.course_run_id);
    return run?.slug ?? null;
  }

  /** Re-read targeting after an exercise is created, edited or deleted.
   *
   *  Saving an exercise is precisely what changes which criteria are targeted, so
   *  a panel that only loaded at mount told an author authoring their second
   *  exercise of the session that the first one's criteria were still gaps —
   *  which is the reading this panel exists to give. Both copies are refreshed:
   *  `filterCoverage` backs the reference panel (the exercise list's run) and
   *  `coverage` backs the open form's objective picker (the form's run). They are
   *  usually the same run, and the fetch is answered from one round trip when so.
   *
   *  Failures are swallowed on purpose — the save itself already succeeded, and a
   *  stale panel is not worth an error banner that implies otherwise. */
  async function refreshCoverage() {
    const filterSlug = filterRuns.find((r) => String(r.id) === filterCourseRunId)?.slug ?? null;
    const formSlug = currentRunSlug();
    // Deduplicated: the two selections are usually the same run, and re-reading
    // it twice would only invite the second answer to overwrite the first.
    const slugs = [...new Set([filterSlug, formSlug].filter((s): s is string => !!s))];
    if (slugs.length === 0) return;
    try {
      const bySlug = new Map(
        await Promise.all(slugs.map(async (s) => [s, await fetchCoverage(s)] as const)),
      );
      if (filterSlug) setFilterCoverage(bySlug.get(filterSlug) ?? []);
      if (formSlug) setCoverage(bySlug.get(formSlug) ?? []);
    } catch {
      // Keep the coverage already on screen: it is one mutation out of date,
      // which beats blanking a panel the author is reading.
    }
  }

  // Un-excludes an objective (manager confirmed), then applies the pending select.
  async function confirmUnexclude() {
    if (!excludeConfirm) return;
    const slug = currentRunSlug();
    if (slug) {
      await authedFetch(`/courses/${slug}/objectives/${excludeConfirm.objective.id}`, {
        method: 'PUT',
        headers: authHeaders(),
        body: JSON.stringify({ practice_excluded: false }),
      });
      setCoverage(await fetchCoverage(slug));
    }
    excludeConfirm.apply();
    setExcludeConfirm(null);
  }

  /** Download one exercise as a package another deployment can import.
   *
   *  The same package the custom-exercise report exports, because it is the same
   *  need: this one is good, take it. A course package cannot serve it — it
   *  always creates a new run on the far side rather than adding to a live one. */
  async function exportExercise(ex: Exercise) {
    try {
      const resp = await authedFetch(
        `/exercises/package?exercise_ids=${ex.id}`,
        { headers: authHeaders() },
      );
      if (!resp || !resp.ok) throw new Error(`Export failed (${resp?.status ?? 'no response'})`);
      downloadBlob(await resp.blob(), `${ex.slug || slugify(ex.title)}-exercise.zip`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function openCreate() {
    setEditingId(null);
    setPromotedFromId(null);
    setSaveError(null);
    setLangOverridden(false);
    setImageOverridden(false);
    setSlugEdited(false);
    setTaForm(emptyTaForm());
    setAidevContract('');
    setAidevSubmissionLimit('3');
    setDecisionPoints([makeDecisionPoint()]);
    setHiddenChecks([makeHiddenCheck()]);
    setOpenTopicUid(undefined);
    setOpenSnippetUid(undefined);
    setPairForm(EMPTY_PAIR_FORM);
    setPredictionItems([makePredictionItem()]);
    // Seed the new exercise with the module the list is filtered to, so building
    // a course module-by-module doesn't require re-picking it every time. The
    // "No module" bucket seeds nothing.
    const prefillModule = filterModuleId && filterModuleId !== 'unassigned' ? filterModuleId : '';
    setMetaForm({
      ...EMPTY_META_FORM,
      course_run_id: prefillModule ? filterCourseRunId : '',
      module_id: prefillModule,
    });
    setHiddenTestsCandidate('');
    setAidevCandidate('');
    setHiddenTestsResult(null);
    setHiddenTestsError(null);
    setAidevChecksResult(null);
    setAidevChecksError(null);
    setTestDraftId(null);
    setTestSessions([]);
    setTestError(null);
    resetDraftState();
    // A fresh "New exercise" is an explicit clean start: drop any 'new' stash.
    dropStashEntry('new');
    setEditBaseUpdatedAt(null);
    setStashOffer(null);
    setShowForm(true);
    void loadCourseData(prefillModule ? Number(filterCourseRunId) : undefined);
  }

  /** Open the form on an existing exercise.
   *
   *  `promote` reuses the whole prefill to *adopt* a mentor-authored exercise
   *  rather than edit it: the form opens in create mode, so nothing exists until
   *  the manager's ordinary Save passes ordinary validation. An abandoned
   *  promotion is therefore an unsaved form, not a half-formed row — and the
   *  gaps a mentor exercise may have (no slug, no course run) are filled in here,
   *  in the authoring form, rather than rejected with nowhere to go.
   */
  function openEdit(ex: Exercise, { promote = false }: { promote?: boolean } = {}) {
    setEditingId(promote ? null : ex.id);
    setPromotedFromId(promote ? ex.id : null);
    setOpenTopicUid(undefined);
    setOpenSnippetUid(undefined);
    // An existing exercise's stored language is authoritative — never copy-down over it.
    setLangOverridden(true);
    // An existing exercise keeps its stored slug — never auto-derive over it. A
    // promoted copy has none to keep (mentor exercises carry no slug) and needs a
    // fresh one anyway, since (course_run_id, slug) is unique per run.
    setSlugEdited(!promote);
    // The stored solution wins over the starter code: it is the thing the tests
    // were last proved against, where the starter code is only a starting point.
    setHiddenTestsCandidate(ex.reference_solution ?? ex.starter_code ?? '');
    setAidevCandidate(ex.reference_solution ?? '');
    setHiddenTestsResult(null);
    setHiddenTestsError(null);
    setAidevChecksResult(null);
    setAidevChecksError(null);
    setTestDraftId(null);
    setTestError(null);
    resetDraftState();
    // The stash is NOT cleared on open — reopening an exercise with unsaved work
    // offers to restore it rather than silently discarding it. Load the server
    // copy below; the write effect stays suspended while the offer is pending.
    // All three are about the row being edited, and a promotion is editing no
    // row: there is no stored version to detect a concurrent edit against, no
    // stash of its own, and the source's test sessions belong to the source.
    setEditBaseUpdatedAt(promote ? null : ex.updated_at);
    const existingStash = promote ? null : readStashEntry(formStashKey(ex.id));
    setStashOffer(existingStash ? { key: formStashKey(ex.id), savedAt: existingStash.savedAt } : null);
    if (!promote) void loadTestSessions(ex.id);
    // ai_assisted_dev fields live outside pairForm, so load them explicitly.
    // Uids are carried through so the debrief and reveal references an existing
    // session already holds stay valid across an edit.
    setAidevContract(ex.invocation_contract ?? '');
    setAidevSubmissionLimit(String(ex.submission_limit ?? 3));
    setDecisionPoints(
      ex.decision_points?.length
        ? ex.decision_points.map((d) => ({
            uid: makeSnippetUid(), point_uid: d.point_uid, text: d.text, hint: d.hint ?? '',
          }))
        : [makeDecisionPoint()],
    );
    setHiddenChecks(
      ex.hidden_checks?.length
        ? ex.hidden_checks.map((c) => ({ uid: makeSnippetUid(), check_uid: c.check_uid, label: c.label, code: c.code }))
        : [makeHiddenCheck()],
    );
    if (activeTab === 'ta_office_hours') {
      setTaForm({
        title: ex.title,
        ta_topics: ex.ta_topics?.length
          ? ex.ta_topics.map((t) => ({
              uid: t.uid,
              question: t.question,
              objective_references: t.objective_references ?? [],
              expected_answers: t.expected_answers?.length ? t.expected_answers : [''],
            }))
          : [makeTaTopic()],
        manager_prompt: ex.manager_prompt ?? '',
        allow_student_reset: ex.allow_student_reset ?? true,
      });
    } else {
      setPairForm({
        title: ex.title,
        description: ex.description ?? '',
        manager_prompt: ex.manager_prompt ?? '',
        ...parseBrokenCodePrompt(activeTab === 'broken_code' ? ex.manager_prompt : null),
        mode: ex.mode ?? 'driver',
        focus: ex.focus ?? 'medium',
        starter_code: ex.starter_code ?? '',
        starter_code_language: ex.starter_code_language ?? 'python',
        before_script: ex.before_script ?? '',
        run_mem_limit_mb: ex.run_mem_limit_mb != null ? String(ex.run_mem_limit_mb) : '',
        runner_image_id: ex.runner_image_id != null ? String(ex.runner_image_id) : '',
        run_timeout_s: ex.run_timeout_s != null ? String(ex.run_timeout_s) : '',
        allow_student_reset: ex.allow_student_reset ?? true,
      });
      setPredictionItems(
        ex.prediction_items?.length
          ? ex.prediction_items.map((it) => ({
              uid: makeSnippetUid(),
              item_uid: it.item_uid,
              language: it.language || 'python',
              code: it.code || '',
              question: it.question || '',
              before_script: it.before_script || '',
            }))
          : [makePredictionItem()]
      );
    }
    setMetaForm({
      slug: promote ? '' : (ex.slug ?? ''),
      course_run_id: ex.course_run_id ? String(ex.course_run_id) : '',
      module_id: ex.module_id ? String(ex.module_id) : '',
      // A promotion always lands as a draft, whatever the source's status: the
      // manager is adopting someone else's exercise and should see it in the
      // form before a cohort does.
      status: promote ? 'draft' : (ex.status ?? 'draft'),
      available_from: toInputDateTime(ex.available_from),
      available_until: toInputDateTime(ex.available_until),
      archived_at: toInputDateTime(ex.archived_at),
      objective_references: (ex.objective_references ?? []).map((ref) => ({
        objective_slug: ref.objective_slug,
        criterion_uids: ref.criterion_uids ?? [],
      })),
      evidence_scope: {
        sections: ex.evidence_scope?.sections ?? [],
        modules: ex.evidence_scope?.modules ?? [],
      },
      completion_criterion_uids: ex.completion_criterion_uids ?? [],
      completion_criteria: ex.completion_criteria ?? '',
      hidden_tests: ex.hidden_tests ?? '',
    });
    setShowForm(true);
    void loadCourseData(ex.course_run_id);
  }

  // Update the active tab's title, and — while creating a brand-new exercise
  // whose slug the manager hasn't touched — keep the slug auto-derived from it.
  function handleTitleChange(value: string) {
    if (activeTab === 'ta_office_hours') {
      setTaForm((f) => ({ ...f, title: value }));
    } else {
      setPairForm((f) => ({ ...f, title: value }));
    }
    if (editingId === null && !slugEdited) {
      setMetaForm((f) => ({ ...f, slug: slugify(value) }));
    }
  }

  async function openChangelog() {
    setChangelogOpen(true);
    if (editingId === null) return;
    const resp = await authedFetch(`/exercises/${editingId}/changelog`, {
      headers: authHeaders(),
    });
    if (!resp?.ok) return;
    const body = await resp.json() as Partial<ManagerChangelog>;
    setChangelog({
      timezone: body.timezone ?? 'UTC',
      entries: Array.isArray(body.entries) ? body.entries : [],
    });
  }

  /**
   * Withdraw a note that should not have been shown.
   *
   * Blanks it in place rather than deleting the entry: students were shown that
   * note, and a changelog that can lose a row stops being a record of what they
   * were told. The escape hatch exists because the note most worth writing is
   * often about an answer key, and one that quotes it cannot be undone by
   * writing another entry.
   */
  async function redactChangelogEntry(entryId: number) {
    if (editingId === null) return;
    const resp = await authedFetch(
      `/exercises/${editingId}/changelog/${entryId}/redact`,
      { method: 'POST', headers: authHeaders() },
    );
    if (resp?.ok) await openChangelog();
  }

  async function handleSave() {
    setSaveError(null);
    if (activeTab === 'ai_assisted_dev') {
      const problem = validateAiAssistedDev(aidevContract, decisionPoints, hiddenChecks);
      if (problem) {
        setSaveError(problem);
        return;
      }
    }
    if (editingId !== null) {
      // Ask the server what this save would do to the sessions running in the
      // exercise. It runs the same validation and conversions the save does, so
      // the answer cannot promise something the save then does differently.
      const resp = await authedFetch(`/exercises/${editingId}/edit-impact`, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify(buildExercisePayload()),
      });
      if (resp && !resp.ok) {
        const body = await resp.json().catch(() => null);
        const prompt = untargetedConfirmationMessage(resp.status, body);
        if (prompt !== null) {
          setUntargetedPrompt(prompt);
          return;
        }
      }
      if (resp?.ok) {
        const impact = await resp.json() as EditImpact;
        // Nobody has ever worked on it, so there is nobody to warn and no
        // history worth keeping — pre-release iteration saves silently.
        if (impact.students_touched && impact.severity !== 'silent') {
          setEditImpact(impact);
          setResetSessions(impact.severity === 'breaking' && impact.affected_session_count > 0);
          // A concealed-content edit is the one the two-note split exists for:
          // the field the manager most wants to describe is the one they most
          // must not quote, so the student note starts empty and opt-in.
          setStudentNote('');
          setInternalNote('');
          return;
        }
      }
    }
    await doSave();
  }

  function buildExercisePayload(): Record<string, unknown> {
    const schedule = {
      slug: metaForm.slug || null,
      course_run_id: metaForm.course_run_id ? Number(metaForm.course_run_id) : null,
      module_id: metaForm.module_id ? Number(metaForm.module_id) : null,
      status: metaForm.status,
      available_from: metaForm.available_from || null,
      available_until: metaForm.available_until || null,
      archived_at: metaForm.archived_at || null,
      objective_references: metaForm.objective_references.map((ref) => ({
        objective_slug: ref.objective_slug,
        // The exercise targets the objective's mastery criteria by uid
        // (empty = the whole rubric).
        criterion_uids: ref.criterion_uids,
      })),
      evidence_scope: metaForm.evidence_scope,
      completion_criterion_uids: metaForm.completion_criterion_uids,
      completion_criteria: metaForm.completion_criteria || null,
      ...(untargetedConfirmedRef.current ? { confirm_untargeted: true } : {}),
    };
    if (activeTab === 'predict_run') {
      return {
        kind: activeTab,
        title: pairForm.title,
        description: pairForm.description || null,
        manager_prompt: pairForm.manager_prompt || null,
        allow_student_reset: pairForm.allow_student_reset,
        prediction_items: predictionItems
          .filter((it) => it.code.trim() !== '')
          .map((it) => ({
            ...(it.item_uid ? { item_uid: it.item_uid } : {}),
            language: it.language,
            code: it.code,
            question: it.question || '',
            before_script: it.before_script.trim() ? it.before_script : null,
          })),
        ...schedule,
      };
    }
    return activeTab === 'ta_office_hours'
      ? {
          kind: activeTab,
          title: taForm.title,
          description: null,
          ta_topics: taForm.ta_topics.map((topic) => ({
            uid: topic.uid,
            question: topic.question.trim(),
            objective_references: topic.objective_references.map((ref) => ({
              objective_slug: ref.objective_slug,
              criterion_uids: ref.criterion_uids,
            })),
            expected_answers: topic.expected_answers
              .map((answer) => answer.trim())
              .filter((answer) => answer),
          })),
          manager_prompt: taForm.manager_prompt || null,
          allow_student_reset: taForm.allow_student_reset,
          ...schedule,
        }
      : {
          kind: activeTab,
          title: pairForm.title,
          description: pairForm.description || null,
          manager_prompt: activeTab === 'broken_code'
            ? composeBrokenCodePrompt(pairForm.intended_behavior, pairForm.the_bug, pairForm.the_fix, pairForm.manager_prompt)
            : (pairForm.manager_prompt || null),
          ...(activeTab === 'pair_coding' ? { mode: pairForm.mode, focus: pairForm.focus } : {}),
          starter_code: pairForm.starter_code || null,
          starter_code_language: pairForm.starter_code_language,
          before_script: pairForm.before_script || null,
          run_mem_limit_mb: pairForm.run_mem_limit_mb ? Number(pairForm.run_mem_limit_mb) : null,
          runner_image_id: pairForm.runner_image_id ? Number(pairForm.runner_image_id) : null,
          run_timeout_s: pairForm.run_timeout_s ? Number(pairForm.run_timeout_s) : null,
          allow_student_reset: pairForm.allow_student_reset,
          ...schedule,
          // Broken-code uses the three-field answer key, not completion criteria.
          ...(activeTab === 'broken_code' ? { completion_criteria: null } : {}),
          hidden_tests: metaForm.hidden_tests || null,
          // The worked solution the form's own test runs use. Stored so
          // reopening the exercise to add a test doesn't mean pasting it back
          // in; the aidev branch below swaps in that kind's candidate, since
          // only one of the two fields is on screen for a given kind.
          reference_solution: hiddenTestsCandidate || null,
          ...(activeTab === 'ai_assisted_dev'
            ? {
                mode: 'cli',
                // Pinned, not authored — see AIDEV_LANGUAGE and the three
                // completion fields below. Sent explicitly (rather than left to
                // the backend's own pin) so re-saving an exercise created before
                // these rules clears whatever it stored.
                starter_code_language: AIDEV_LANGUAGE,
                hidden_tests: null,
                completion_criteria: null,
                completion_criterion_uids: [],
                invocation_contract: aidevContract.trim() || null,
                submission_limit: Number(aidevSubmissionLimit) || 0,
                reference_solution: aidevCandidate || null,
                decision_points: decisionPoints
                  .filter((d) => d.text.trim() !== '')
                  .map((d) => ({
                    ...(d.point_uid ? { point_uid: d.point_uid } : {}),
                    text: d.text,
                    hint: d.hint,
                  })),
                hidden_checks: hiddenChecks
                  .filter((c) => c.code.trim() !== '')
                  .map((c) => ({ ...(c.check_uid ? { check_uid: c.check_uid } : {}), label: c.label, code: c.code })),
              }
            : {}),
        };
  }

  async function doSave() {
    const shared = buildExercisePayload();
    // The changelog rides on the save rather than being posted separately, so
    // the entry and the edit it describes can never diverge.
    if (editingId !== null && editImpact !== null) {
      shared.reset_sessions = resetSessions;
      if (studentNote.trim()) shared.changelog_student_note = studentNote.trim();
      if (internalNote.trim()) shared.changelog_internal_note = internalNote.trim();
    }
    // A brand-new exercise that was test-driven before its first save links its
    // pre-save test sessions to the new row, so they remain visible on re-edit.
    if (editingId === null && testDraftId !== null) {
      shared.adopt_test_draft_id = testDraftId;
    }
    // Only ever on the create path: promotion produces a new exercise, and the
    // link is what marks the mentor's original as adopted and hides this copy
    // from the one student who already has it.
    if (editingId === null && promotedFromId !== null) {
      shared.promoted_from_exercise_id = promotedFromId;
    }
    const url = editingId === null ? '/exercises' : `/exercises/${editingId}`;
    const method = editingId === null ? 'POST' : 'PUT';
    const resp = await authedFetch(url, { method, headers: authHeaders(), body: JSON.stringify(shared) });
    if (!resp) {
      setSaveError('Save failed');
      return;
    }
    if (!resp.ok) {
      // The backend names the exact problem (a check that never invokes the
      // tool, a duplicate title, a field over its length). Discarding it for a
      // status code left the manager to find it by inspection.
      const body = await resp.json().catch(() => null);
      const prompt = untargetedConfirmationMessage(resp.status, body);
      if (prompt !== null) {
        setEditImpact(null);
        setUntargetedPrompt(prompt);
        return;
      }
      setSaveError(errorDetail(body, `Save failed (${resp.status})`));
      return;
    }
    untargetedConfirmedRef.current = false;
    // Before closeForm(), which clears the form's course-run selection that
    // tells refreshCoverage which run the picker was pointing at.
    void refreshCoverage();
    closeForm();
    setEditImpact(null);
    try {
      setExercises(await fetchExercises(activeTab));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  // Cancel: close the form and throw away the draft row behind it. Only a
  // never-saved exercise has one to discard — an edit's draft belongs to the
  // saved exercise and is reused by its next test run. Fire-and-forget, because
  // the sweep at startup collects anything a failed request leaves behind.
  function cancelForm() {
    if (editingId === null && testDraftId !== null) {
      void authedFetch(`/exercises/${testDraftId}`, { method: 'DELETE', headers: authHeaders() });
    }
    closeForm();
  }

  // Reset all open-form state and drop this form's stash. Reached on a
  // successful save and on an explicit Cancel — both mean the unsaved work is
  // resolved, so the stash (and its active-form marker) should go.
  function closeForm() {
    dropStashEntry(formStashKey(editingId));
    untargetedConfirmedRef.current = false;
    setUntargetedPrompt(null);
    setShowForm(false);
    setSaveError(null);
    setTestDraftId(null);
    setTestSessions([]);
    setTestError(null);
    setStashOffer(null);
    setEditBaseUpdatedAt(null);
    setPromotedFromId(null);
    resetDraftState();
  }

  // Apply a previously stashed (unsaved) edit into the open form, replacing the
  // freshly-loaded server copy. Snapshotting resumes once the offer is cleared.
  function restoreStash() {
    if (!stashOffer) return;
    const entry = readStashEntry(stashOffer.key);
    setStashOffer(null);
    if (!entry) return;
    const s = entry.snapshot;
    setActiveTab(s.activeTab);
    setEditingId(s.editingId);
    setTestDraftId(s.testDraftId);
    setTaForm(s.taForm);
    setPairForm(s.pairForm);
    setMetaForm({ ...EMPTY_META_FORM, ...s.metaForm });
    setPredictionItems(s.predictionItems ? withClientUids(s.predictionItems) : [makePredictionItem()]);
    setDraftSelection(s.draftSelection ?? {});
    setDraftSubject(s.draftSubject ?? '');
    // The ai_assisted_dev half of the form. Restored here as well as in the
    // mount-time initializers, because the two paths are separate: this one
    // replaces a server copy `openEdit` has already loaded.
    setAidevContract(s.aidevContract ?? '');
    setAidevSubmissionLimit(s.aidevSubmissionLimit ?? '3');
    setDecisionPoints(
      s.decisionPoints?.length ? withClientUids(s.decisionPoints) : [makeDecisionPoint()],
    );
    setHiddenChecks(
      s.hiddenChecks?.length ? withClientUids(s.hiddenChecks) : [makeHiddenCheck()],
    );
    setHiddenTestsCandidate(s.hiddenTestsCandidate ?? '');
    setAidevCandidate(s.aidevCandidate ?? '');
    // Verdicts from before the restore describe a form that is no longer on
    // screen; the manager reruns against what they just got back.
    setHiddenTestsResult(null);
    setHiddenTestsError(null);
    setAidevChecksResult(null);
    setAidevChecksError(null);
    setEditBaseUpdatedAt(entry.baseUpdatedAt);
  }

  // Discard the offered stash and keep the freshly-loaded server copy.
  function discardStash() {
    if (!stashOffer) return;
    dropStashEntry(stashOffer.key);
    setStashOffer(null);
  }

  // Clear the "Draft with AI" modal inputs and request state. Called whenever the
  // form is opened fresh or closed, so a created/discarded exercise leaves no
  // stale draft selection behind (it also stops riding in the form snapshot).
  function resetDraftState() {
    setShowDraftModal(false);
    setDraftSelection({});
    setDraftSubject('');
    setDraftError(null);
    setDrafting(false);
  }

  // --- "Draft with AI" modal selection handlers (parallel to the form's own
  // criteria picker, but scoped to the modal's own selection state) ----------
  function toggleDraftObjective(objective: { slug: string }, checked: boolean) {
    setDraftSelection((sel) => {
      const next = { ...sel };
      if (checked) next[objective.slug] = next[objective.slug] ?? [];
      else delete next[objective.slug];
      return next;
    });
  }

  function toggleDraftCriterion(objectiveSlug: string, criterionUid: string, checked: boolean) {
    setDraftSelection((sel) => {
      const current = sel[objectiveSlug] ?? [];
      const uids = checked
        ? [...current, criterionUid]
        : current.filter((uid) => uid !== criterionUid);
      return { ...sel, [objectiveSlug]: uids };
    });
  }

  async function runDraft() {
    setDrafting(true);
    setDraftError(null);
    try {
      const criterion_uids: Record<string, string[]> = {};
      for (const [slug, uids] of Object.entries(draftSelection)) {
        if (uids.length) criterion_uids[slug] = uids;
      }
      const resp = await authedFetch('/exercises/draft', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          kind: activeTab,
          course_run_id: metaForm.course_run_id ? Number(metaForm.course_run_id) : null,
          objective_slugs: Object.keys(draftSelection),
          criterion_uids,
          subject: draftSubject.trim() || null,
        }),
      });
      if (!resp.ok) {
        setDraftError(`Drafting failed (${resp.status})`);
        return;
      }
      applyDraft(await resp.json());
      setShowDraftModal(false);
    } catch (e: unknown) {
      setDraftError((e as Error).message);
    } finally {
      setDrafting(false);
    }
  }

  // Map a drafted exercise into the active tab's form state, plus the shared
  // objective references taken straight from the modal's selection.
  function applyDraft(draft: Record<string, unknown>) {
    const refs: ObjectiveReferenceDraft[] = Object.entries(draftSelection).map(
      ([slug, uids]) => ({ objective_slug: slug, criterion_uids: uids }),
    );
    const s = (v: unknown): string => (typeof v === 'string' ? v : '');
    const sa = (v: unknown): string[] =>
      Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : [];
    if (activeTab === 'ta_office_hours') {
      const topics = Array.isArray(draft.ta_topics) ? draft.ta_topics : [];
      setTaForm((f) => ({
        ...f,
        title: s(draft.title) || f.title,
        manager_prompt: s(draft.manager_prompt),
        ta_topics: topics.length
          ? topics.map((t) => {
              const topic = t as { question?: unknown; objective_slugs?: unknown; expected_answers?: unknown };
              const slugs = sa(topic.objective_slugs);
              const answers = sa(topic.expected_answers);
              return {
                ...makeTaTopic(),
                question: s(topic.question),
                // Carry the modal's per-objective criterion picks into each topic
                // the drafter tied to that objective.
                objective_references: slugs.map((slug) => ({
                  objective_slug: slug,
                  criterion_uids: draftSelection[slug] ?? [],
                })),
                expected_answers: answers.length ? answers : [''],
              };
            })
          : f.ta_topics,
      }));
    } else if (activeTab === 'predict_run') {
      const rawItems = Array.isArray(draft.prediction_items) ? draft.prediction_items : [];
      setPairForm((f) => ({
        ...f,
        title: s(draft.title) || f.title,
        description: s(draft.description),
        manager_prompt: s(draft.manager_prompt),
      }));
      setPredictionItems(
        rawItems.length
          ? rawItems.map((it) => {
              const item = it as { language?: unknown; code?: unknown; question?: unknown; before_script?: unknown };
              const lang = s(item.language);
              return {
                uid: makeSnippetUid(),
                language: lang === 'bash' ? 'bash' : 'python',
                code: s(item.code),
                question: s(item.question),
                before_script: s(item.before_script),
              };
            })
          : [makePredictionItem()]
      );
      // A drafted set is a new list of snippets: read it as an overview first.
      setOpenSnippetUid(undefined);
      setMetaForm((f) => ({
        ...f,
        objective_references: refs,
        completion_criterion_uids: sa(draft.completion_criterion_uids),
        completion_criteria: s(draft.completion_criteria),
      }));
    } else if (activeTab === 'pair_coding') {
      setPairForm((f) => ({
        ...f,
        title: s(draft.title) || f.title,
        description: s(draft.description),
        mode: s(draft.mode) || f.mode,
        focus: s(draft.focus) || f.focus,
        starter_code: s(draft.starter_code),
        starter_code_language: s(draft.starter_code_language) || f.starter_code_language,
        manager_prompt: s(draft.manager_prompt),
      }));
      setMetaForm((f) => ({
        ...f,
        objective_references: refs,
        completion_criterion_uids: sa(draft.completion_criterion_uids),
        completion_criteria: s(draft.completion_criteria),
        hidden_tests: s(draft.hidden_tests),
      }));
    } else {
      // broken_code
      setPairForm((f) => ({
        ...f,
        title: s(draft.title) || f.title,
        description: s(draft.description),
        starter_code: s(draft.starter_code),
        intended_behavior: s(draft.intended_behavior),
        the_bug: s(draft.the_bug),
        the_fix: s(draft.the_fix),
        manager_prompt: s(draft.manager_prompt),
      }));
      setMetaForm((f) => ({
        ...f,
        objective_references: refs,
        completion_criterion_uids: sa(draft.completion_criterion_uids),
        hidden_tests: s(draft.hidden_tests),
      }));
    }
  }

  /**
   * An exercise id that data files can attach to right now.
   *
   * An already-saved exercise is its own answer. A brand-new one has no row yet,
   * so this writes the same test-draft the "Test exercise" button uses — the one
   * mechanism MIRA already has for "this configuration, before it is saved" —
   * and remembers it in `testDraftId`, which `doSave` already passes as
   * `adopt_test_draft_id`. Returns null if the draft could not be written, so
   * the caller reports a failure rather than uploading into the void.
   */
  async function ensureDraftExerciseId(): Promise<number | null> {
    if (editingId !== null) return editingId;
    if (testDraftId !== null) return testDraftId;
    try {
      const draftId = await createTestDraft(buildExercisePayload(), {
        sourceExerciseId: null,
        draftExerciseId: null,
      });
      setTestDraftId(draftId);
      return draftId;
    } catch {
      return null;
    }
  }

  async function launchTest() {
    setShowTestConfirm(false);
    setTestError(null);
    try {
      const draftId = await createTestDraft(buildExercisePayload(), {
        sourceExerciseId: editingId,
        draftExerciseId: testDraftId,
      });
      setTestDraftId(draftId);
      // Stash the form now (as the active form) so it is restored when the
      // manager returns from the test session.
      putStashEntry(formStashKey(editingId), {
        snapshot: { activeTab, editingId, testDraftId: draftId, taForm, pairForm, metaForm, draftSelection, draftSubject, predictionItems },
        savedAt: new Date().toISOString(),
        baseUpdatedAt: editBaseUpdatedAt,
      });
      if (activeTab === 'ta_office_hours') {
        // One topic per test session: route through the persona picker.
        navigate('persona-select', {
          exercise: {
            id: draftId,
            kind: 'ta_office_hours',
            title: taForm.title,
            ta_topics: taForm.ta_topics,
            persona_names: null,
            updated_at: '',
            testDraftId: draftId,
          },
        });
        return;
      }
      const session = await createTestSession(draftId);
      if (activeTab === 'broken_code') {
        navigate('broken-code', {
          exerciseId: draftId, convId: session.conv_id,
          exercise: { id: draftId, kind: 'broken_code', title: pairForm.title, description: pairForm.description, updated_at: '', testDraftId: draftId },
        });
      } else if (activeTab === 'predict_run') {
        navigate('predict-run', {
          exerciseId: draftId, convId: session.conv_id,
          exercise: { id: draftId, kind: 'predict_run', title: pairForm.title, description: pairForm.description, updated_at: '', testDraftId: draftId },
        });
      } else if (activeTab === 'ai_assisted_dev') {
        // The server makes an `aidev-` conversation from the draft's kind, so
        // without this branch the test session ran the AI-assisted-dev persona
        // inside the pair-coding UI — no submit, no reveal, no interface panel.
        navigate('ai-assisted-dev', {
          exerciseId: draftId, convId: session.conv_id,
          exercise: { id: draftId, kind: 'ai_assisted_dev', title: pairForm.title, description: pairForm.description, updated_at: '', testDraftId: draftId },
        });
      } else {
        navigate('pair-coding', {
          exerciseId: draftId, mode: pairForm.mode, convId: session.conv_id,
          exercise: { id: draftId, kind: 'pair_coding', title: pairForm.title, description: pairForm.description, updated_at: '', testDraftId: draftId },
        });
      }
    } catch (e: unknown) {
      setTestError((e as Error).message);
    }
  }

  async function removeTestSession(convId: string) {
    if (!(await deleteTestSession(convId))) {
      setTestError('Could not delete test session.');
      return;
    }
    setTestSessions((prev) => prev.filter((s) => s.conv_id !== convId));
  }

  async function handleDeleteConfirm() {
    if (!deleteTarget) return;
    const resp = await authedFetch(`/exercises/${deleteTarget.id}`, { method: 'DELETE', headers: authHeaders() });
    if (!resp.ok) {
      setError(`Delete failed (${resp.status})`);
      setDeleteTarget(null);
      return;
    }
    setDeleteTarget(null);
    // A deletion frees its criteria exactly as a save claims them, so the panel
    // has to be told about both or it reports gaps that are no longer gaps.
    void refreshCoverage();
    try {
      setExercises(await fetchExercises(activeTab));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  function toggleObjective(objective: { slug: string }, checked: boolean) {
    setMetaForm((f) => {
      if (!checked) {
        return {
          ...f,
          objective_references: f.objective_references.filter((ref) => ref.objective_slug !== objective.slug),
        };
      }
      if (f.objective_references.some((ref) => ref.objective_slug === objective.slug)) return f;
      // Linked with no criteria selected = target the whole rubric.
      return {
        ...f,
        objective_references: [
          ...f.objective_references,
          { objective_slug: objective.slug, criterion_uids: [] },
        ],
      };
    });
  }

  // Toggle a single mastery criterion for an objective. Checking one auto-links
  // the objective; the selection is otherwise the subset of targeted criteria.
  function toggleObjectiveCriterion(objectiveSlug: string, criterionUid: string, checked: boolean) {
    setMetaForm((f) => {
      const existing = f.objective_references.find((ref) => ref.objective_slug === objectiveSlug);
      if (!existing) {
        if (!checked) return f;
        return {
          ...f,
          objective_references: [
            ...f.objective_references,
            { objective_slug: objectiveSlug, criterion_uids: [criterionUid] },
          ],
        };
      }
      return {
        ...f,
        objective_references: f.objective_references.map((ref) =>
          ref.objective_slug === objectiveSlug
            ? {
                ...ref,
                criterion_uids: checked
                  ? [...ref.criterion_uids, criterionUid]
                  : ref.criterion_uids.filter((uid) => uid !== criterionUid),
              }
            : ref,
        ),
      };
    });
  }

  // The distinct mastery criteria this exercise targets (a whole-rubric link
  // targets all of the objective's criteria). Drives the completion-criteria
  // picker and the subset invariant on completion_criterion_uids.
  const targetedCriteria = useMemo<{ uid: string; label: string; objectiveLabel: string }[]>(() => {
    const bySlug = new Map(pickableObjectives.map((o) => [o.slug, o]));
    const out: { uid: string; label: string; objectiveLabel: string }[] = [];
    for (const ref of metaForm.objective_references) {
      const obj = bySlug.get(ref.objective_slug);
      if (!obj) continue;
      const crits = obj.criteria ?? [];
      const selected = ref.criterion_uids.length
        ? crits.filter((c) => ref.criterion_uids.includes(c.criterion_uid))
        : crits;
      for (const c of selected) {
        out.push({ uid: c.criterion_uid, label: c.label, objectiveLabel: obj.label });
      }
    }
    return out;
  }, [metaForm.objective_references, pickableObjectives]);

  // Keep completion_criterion_uids a subset of the targeted criteria: drop any
  // uid no longer targeted (e.g. after un-ticking a criterion). Skipped until
  // coverage has loaded so an edit-open selection isn't wiped before its
  // objectives arrive. Adjusting state during render (guarded so it converges)
  // is React's recommended alternative to a setState-in-effect for this prune.
  if (pickableObjectives.length > 0) {
    const targeted = new Set(targetedCriteria.map((c) => c.uid));
    if (metaForm.completion_criterion_uids.some((uid) => !targeted.has(uid))) {
      setMetaForm((f) => ({
        ...f,
        completion_criterion_uids: f.completion_criterion_uids.filter((uid) => targeted.has(uid)),
      }));
    }
  }

  function toggleCompletionCriterion(uid: string, checked: boolean) {
    setMetaForm((f) => ({
      ...f,
      completion_criterion_uids: checked
        ? [...f.completion_criterion_uids, uid]
        : f.completion_criterion_uids.filter((u) => u !== uid),
    }));
  }

  // ---- Criteria-mode (pair/broken) picker selection -------------------------
  // slug -> selected criterion_uids; key presence marks the objective as linked.
  const criteriaSelection = useMemo<Record<string, string[]>>(() => {
    const sel: Record<string, string[]> = {};
    for (const ref of metaForm.objective_references) sel[ref.objective_slug] = ref.criterion_uids;
    return sel;
  }, [metaForm.objective_references]);

  // Advisory verb × kind/mode misfit warnings for the selected target criteria.
  const verbWarnings = useMemo(
    () => verbFitWarnings(
      activeTab,
      activeTab === 'pair_coding' ? pairForm.mode : null,
      metaForm.objective_references,
      pickableObjectives,
    ),
    [activeTab, pairForm.mode, metaForm.objective_references, pickableObjectives],
  );

  // ---- Per-topic objective/criteria picker (mastery scope) ------------------
  // slug -> selected criterion_uids for one topic; key presence marks it linked.
  function taCriteriaSelection(topic: TaTopic): Record<string, string[]> {
    const sel: Record<string, string[]> = {};
    for (const ref of topic.objective_references ?? []) sel[ref.objective_slug] = ref.criterion_uids;
    return sel;
  }

  function mutateTopicRefs(
    i: number,
    fn: (refs: ObjectiveReferenceDraft[]) => ObjectiveReferenceDraft[],
  ) {
    setTaForm((f) => {
      const ta_topics = [...f.ta_topics];
      ta_topics[i] = { ...ta_topics[i], objective_references: fn(ta_topics[i].objective_references) };
      return { ...f, ta_topics };
    });
  }

  function taToggleObjective(i: number, objectiveSlug: string, checked: boolean) {
    mutateTopicRefs(i, (refs) => {
      if (!checked) return refs.filter((ref) => ref.objective_slug !== objectiveSlug);
      if (refs.some((ref) => ref.objective_slug === objectiveSlug)) return refs;
      // Linked with no criteria selected = target the whole rubric.
      return [...refs, { objective_slug: objectiveSlug, criterion_uids: [] }];
    });
  }

  function taToggleCriterion(i: number, objectiveSlug: string, criterionUid: string, checked: boolean) {
    mutateTopicRefs(i, (refs) => {
      const existing = refs.find((ref) => ref.objective_slug === objectiveSlug);
      if (!existing) {
        return checked ? [...refs, { objective_slug: objectiveSlug, criterion_uids: [criterionUid] }] : refs;
      }
      return refs.map((ref) =>
        ref.objective_slug === objectiveSlug
          ? {
              ...ref,
              criterion_uids: checked
                ? [...ref.criterion_uids, criterionUid]
                : ref.criterion_uids.filter((uid) => uid !== criterionUid),
            }
          : ref,
      );
    });
  }

  // ---- Per-topic expected answers (AI control + completion, not mastery) -----
  function mutateTopicAnswers(i: number, fn: (answers: string[]) => string[]) {
    setTaForm((f) => {
      const ta_topics = [...f.ta_topics];
      ta_topics[i] = { ...ta_topics[i], expected_answers: fn(ta_topics[i].expected_answers) };
      return { ...f, ta_topics };
    });
  }

  function taChangeAnswer(i: number, index: number, text: string) {
    mutateTopicAnswers(i, (answers) => answers.map((a, j) => (j === index ? text : a)));
  }

  function taAddAnswer(i: number) {
    mutateTopicAnswers(i, (answers) => [...answers, '']);
  }

  function taRemoveAnswer(i: number, index: number) {
    mutateTopicAnswers(i, (answers) => answers.filter((_, j) => j !== index));
  }

  // ---- Topic collapse (one open at a time) -----------------------------------
  function isTopicOpen(uid: string) {
    if (openTopicUid === undefined) return taForm.ta_topics.length === 1 && taForm.ta_topics[0].uid === uid;
    return openTopicUid === uid;
  }

  function toggleTopic(uid: string) {
    setOpenTopicUid(isTopicOpen(uid) ? null : uid);
  }

  function taAddTopic() {
    const topic = makeTaTopic();
    setTaForm((f) => ({ ...f, ta_topics: [...f.ta_topics, topic] }));
    // A topic you just asked for opens ready to type in; the previous one folds
    // away under its summary.
    setOpenTopicUid(topic.uid);
  }

  function taRemoveTopic(i: number) {
    setTaForm((f) => ({ ...f, ta_topics: f.ta_topics.filter((_, j) => j !== i) }));
    if (isTopicOpen(taForm.ta_topics[i].uid)) setOpenTopicUid(undefined);
  }

  // ---- Snippet collapse (one open at a time, as for TA topics above) ---------
  function isSnippetOpen(uid: string) {
    if (openSnippetUid === undefined) return predictionItems.length === 1 && predictionItems[0].uid === uid;
    return openSnippetUid === uid;
  }

  function toggleSnippet(uid: string) {
    setOpenSnippetUid(isSnippetOpen(uid) ? null : uid);
  }

  function addSnippet() {
    const item = makePredictionItem(resolvedDefaultLanguage);
    setPredictionItems((items) => [...items, item]);
    // The snippet you just asked for opens ready to type in; the previous one
    // folds away under its headline.
    setOpenSnippetUid(item.uid);
  }

  function moveSnippet(i: number, delta: number) {
    setPredictionItems((items) => {
      const next = [...items];
      [next[i], next[i + delta]] = [next[i + delta], next[i]];
      return next;
    });
  }

  function removeSnippet(i: number) {
    const item = predictionItems[i];
    setPredictionItems((items) => items.filter((_, j) => j !== i));
    if (isSnippetOpen(item.uid)) setOpenSnippetUid(undefined);
    // Drop the removed snippet's test-run output with it.
    setSnippetResults((r) => { const next = { ...r }; delete next[item.uid]; return next; });
    setSnippetErrors((e) => { const next = { ...e }; delete next[item.uid]; return next; });
  }

  async function runHiddenTestsDebug() {
    setHiddenTestsRunning(true);
    setHiddenTestsError(null);
    setHiddenTestsResult(null);
    try {
      // Ad-hoc endpoint: needs no saved exercise and runs the editor's current
      // (unsaved) hidden-test text, so it works while creating or editing.
      const resp = await authedFetch('/exercises/debug/hidden-tests', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          hidden_tests: metaForm.hidden_tests,
          candidate_solution: hiddenTestsCandidate,
          language: pairForm.starter_code_language,
          // Send the editor's current (possibly unsaved) setup script so the
          // diagnostic runs the same before-script -> student path a real
          // session does. Omit when blank.
          before_script: pairForm.before_script || null,
          // When editing a saved exercise, send its id so the diagnostic mounts
          // that exercise's uploaded data files (unavailable while still
          // creating, so a setup script that reads them can be verified only
          // after the exercise is saved and the files uploaded).
          ...(editingId !== null ? { exercise_id: editingId } : {}),
        }),
      });
      if (!resp.ok) {
        let detail = `Run failed (${resp.status})`;
        try {
          const body = await resp.json() as { detail?: string };
          if (body?.detail) detail = String(body.detail);
        } catch { /* keep default */ }
        setHiddenTestsError(detail);
        return;
      }
      setHiddenTestsResult(await resp.json() as HiddenTestsDebugResult);
    } catch (e: unknown) {
      setHiddenTestsError((e as Error).message);
    } finally {
      setHiddenTestsRunning(false);
    }
  }

  /**
   * Run the authored checks against a candidate tool.
   *
   * The manager supplies the candidate because the persona's own tool does not
   * exist until a student session has produced one. Until this existed, a check
   * could only be validated by playing the exercise to a submission — and a
   * submission reports "n of m failed" by design, so it is the one thing that
   * cannot say which check is wrong.
   */
  async function runAidevChecksDebug() {
    setAidevChecksRunning(true);
    setAidevChecksError(null);
    setAidevChecksResult(null);
    try {
      const resp = await authedFetch('/exercises/debug/aidev-checks', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          invocation_contract: aidevContract.trim(),
          candidate_solution: aidevCandidate,
          hidden_checks: hiddenChecks
            .filter((c) => c.code.trim())
            .map((c) => ({ ...(c.check_uid ? { check_uid: c.check_uid } : {}), label: c.label, code: c.code })),
          before_script: pairForm.before_script || null,
          // The saved exercise, or the draft holding files staged before the
          // first save — either way, the run gets the data files the checks
          // were written against.
          ...((editingId ?? testDraftId) !== null ? { exercise_id: editingId ?? testDraftId } : {}),
        }),
      });
      if (!resp.ok) {
        const body = await resp.json().catch(() => null);
        setAidevChecksError(errorDetail(body, `Run failed (${resp.status})`));
        return;
      }
      setAidevChecksResult(await resp.json() as AidevChecksDebugResult);
    } catch (e: unknown) {
      setAidevChecksError((e as Error).message);
    } finally {
      setAidevChecksRunning(false);
    }
  }

  async function runSnippetDebug(item: PredictionItemDraft) {
    if (!item.code.trim()) return;
    const uid = item.uid;
    setSnippetRunningUid(uid);
    setSnippetErrors((e) => { const next = { ...e }; delete next[uid]; return next; });
    setSnippetResults((r) => { const next = { ...r }; delete next[uid]; return next; });
    try {
      // Ad-hoc endpoint: runs the editor's current (unsaved) snippet + setup
      // script, so it works while creating or editing. Omit before_script when blank.
      const resp = await authedFetch('/exercises/debug/predict-run-snippet', {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify({
          code: item.code,
          language: item.language,
          before_script: item.before_script.trim() ? item.before_script : null,
          // When editing a saved exercise, send its id so the diagnostic mounts
          // that exercise's uploaded data files (unavailable while still creating).
          ...(editingId !== null ? { exercise_id: editingId } : {}),
        }),
      });
      if (!resp.ok) {
        let detail = `Run failed (${resp.status})`;
        try {
          const body = await resp.json() as { detail?: string };
          if (body?.detail) detail = String(body.detail);
        } catch { /* keep default */ }
        setSnippetErrors((e) => ({ ...e, [uid]: detail }));
        return;
      }
      const result = await resp.json() as SnippetDebugResult;
      setSnippetResults((r) => ({ ...r, [uid]: result }));
    } catch (e: unknown) {
      setSnippetErrors((err) => ({ ...err, [uid]: (e as Error).message }));
    } finally {
      setSnippetRunningUid(null);
    }
  }

  async function loadAvailabilityDebug() {
    if (!debugExerciseId) return;
    const qs = debugAt ? `?at=${encodeURIComponent(debugAt)}` : '';
    const resp = await authedFetch(`/exercises/${debugExerciseId}/debug/availability${qs}`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Availability debug failed (${resp.status})`);
      return;
    }
    setAvailabilityDebug(await resp.json() as Record<string, unknown>);
  }

  if (loading) return <div>Loading…</div>;

  // Save / Test / Cancel appear both beside the form heading and at the foot of
  // the form, so a long form never has to be scrolled to act on it. Shared
  // elements keep the two rows from drifting apart.
  const saveButton = <button className="btn-primary" type="submit">Save</button>;
  const testButton = (
    <button
      className="btn-secondary"
      type="button"
      onClick={() => { setTestError(null); setShowTestConfirm(true); }}
    >
      Test exercise
    </button>
  );
  const cancelButton = (
    <button className="btn-secondary" type="button" onClick={cancelForm}>Cancel</button>
  );
  // Only on an exercise that exists: a changelog is a record of edits, and an
  // unsaved form has none.
  const changelogButton = editingId !== null && (
    <button
      className="btn-secondary"
      type="button"
      onClick={() => { void openChangelog(); }}
    >
      Changelog
    </button>
  );
  // Repeated with each button row. Whatever blocked the save has to be readable
  // from wherever the manager clicked Save — the page-level error paragraph sits
  // above the tab bar, which on a long form is well off-screen.
  const saveErrorAlert = saveError && (
    <p className="alert alert--error" role="alert">{saveError}</p>
  );

  return (
    <div className="exercise-config-view">
      <header>
        <h1>Exercise Configuration</h1>
      </header>
      <div className="exercise-config-view__body">
      <main>
        {error && <p className="error-message">{error}</p>}

        <div className="tab-bar">
          {TABS.map((tab) => (
            <button
              key={tab.kind}
              className={`tab-btn ${activeTab === tab.kind ? 'tab-btn--active' : ''}`}
              onClick={() => { setSaveError(null); setActiveTab(tab.kind); }}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="toolbar">
          <button className="btn-primary" onClick={openCreate}>New exercise</button>
        </div>

        {filterHasModules && (
          <div className="exercise-filter">
            {filterRuns.length > 1 && (
              <label>
                Filter by course
                <select value={filterCourseRunId} onChange={(e) => handleFilterRunChange(e.target.value)}>
                  {filterRuns.map((run) => (
                    <option key={run.id} value={run.id}>{run.title}</option>
                  ))}
                </select>
              </label>
            )}
            {filterSections.length > 1 && (
              <label>
                Filter by section
                <select
                  value={filterSectionId}
                  onChange={(e) => handleFilterSectionChange(e.target.value)}
                >
                  <option value="all">All sections</option>
                  {filterSections.map((section) => (
                    <option key={section.id} value={section.id}>{section.title}</option>
                  ))}
                </select>
              </label>
            )}
            <label>
              Filter by module
              <select value={filterModuleId} onChange={(e) => setFilterModuleId(e.target.value)}>
                <option value="">— Select a module —</option>
                {visibleFilterModules.map((module) => (
                  <option key={module.id} value={module.id}>{module.title}</option>
                ))}
                <option value="unassigned">No module</option>
              </select>
            </label>
          </div>
        )}

        {showForm && (
          <form className="exercise-form" onSubmit={(e) => { e.preventDefault(); handleSave(); }}>
            <div className="exercise-form__header">
              <h2>{editingId === null ? 'New exercise' : 'Edit exercise'}</h2>
              <div className="form-actions form-actions--header" data-testid="form-header-actions">
                {saveButton}
                {changelogButton}
                {testButton}
                {cancelButton}
              </div>
            </div>
            {saveErrorAlert}

            {stashOffer && (
              <div className="alert alert--warning" role="alert" data-testid="stash-restore">
                <span>
                  You have unsaved changes to this exercise from {formatStashTime(stashOffer.savedAt)}.
                  The saved version is shown below.
                </span>
                <div className="form-actions">
                  <button type="button" className="btn-primary btn-sm" onClick={restoreStash}>Restore unsaved changes</button>
                  <button type="button" className="btn-secondary btn-sm" onClick={discardStash}>Discard</button>
                </div>
              </div>
            )}

            <label>
              Title
              {activeTab === 'ta_office_hours' ? (
                <input value={taForm.title} onChange={(e) => handleTitleChange(e.target.value)} required />
              ) : (
                <input value={pairForm.title} onChange={(e) => handleTitleChange(e.target.value)} required />
              )}
            </label>

            <section className="form-section" aria-label="Schedule and objectives">
              <div className="form-grid">
                <label>
                  Slug
                  <input
                    value={metaForm.slug}
                    onChange={(e) => { setSlugEdited(true); setMetaForm((f) => ({ ...f, slug: e.target.value })); }}
                    placeholder="week-03-tuples-practice"
                  />
                </label>
                <label>
                  Status
                  <select value={metaForm.status} onChange={(e) => setMetaForm((f) => ({ ...f, status: e.target.value }))}>
                    <option value="draft">Draft</option>
                    <option value="scheduled">Scheduled</option>
                    <option value="available">Available</option>
                    <option value="archived">Archived</option>
                  </select>
                </label>
                <label>
                  Course run
                  <select value={metaForm.course_run_id} onChange={(e) => handleCourseRunChange(e.target.value)}>
                    <option value="">None</option>
                    {safeCourseRuns.map((run) => (
                      <option key={run.id} value={run.id}>{run.title}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Module
                  <select value={metaForm.module_id} onChange={(e) => setMetaForm((f) => ({ ...f, module_id: e.target.value }))}>
                    <option value="">None</option>
                    {safeModules.map((module) => (
                      <option key={module.id} value={module.id}>{module.title}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Available from
                  <input type="datetime-local" value={metaForm.available_from} onChange={(e) => setMetaForm((f) => ({ ...f, available_from: e.target.value }))} />
                </label>
                <label>
                  Available until
                  <input type="datetime-local" value={metaForm.available_until} onChange={(e) => setMetaForm((f) => ({ ...f, available_until: e.target.value }))} />
                </label>
              </div>
              {metaForm.status === 'archived' && (
                <label>
                  Archived at
                  <input type="datetime-local" value={metaForm.archived_at} onChange={(e) => setMetaForm((f) => ({ ...f, archived_at: e.target.value }))} />
                </label>
              )}
              {activeTab !== 'ta_office_hours' && (
                <>
                  {/* Absent for ai_assisted_dev: this text is given to the
                      persona as the session's completion condition, and that
                      persona is deliberately never told what it is building.
                      A box whose contents go nowhere can only mislead. */}
                  {activeTab !== 'broken_code' && activeTab !== 'ai_assisted_dev' && (
                    <label>
                      <span className="label-header">
                        Task framing for the persona
                        <HelpIcon text="WHAT the student must accomplish — the condition that means this exercise is done. Given privately to the AI persona as the session's completion condition, and used by the grader to judge whether the student completed the exercise (unless you tick Completion criteria below, which then decides completion instead). It never affects mastery scoring: mastery is always judged against the objective's mastery criteria. For HOW the persona should behave — tone, patience, pitfalls — use Manager prompt instead. Leave blank to let the description and exercise kind frame the task." />
                      </span>
                      <textarea value={metaForm.completion_criteria} onChange={(e) => setMetaForm((f) => ({ ...f, completion_criteria: e.target.value }))} />
                    </label>
                  )}
                  <div className="objectives-field">
                    <span className="topics-field__label">
                      Approved objectives
                      <HelpIcon text="Check an objective to target its whole rubric, or expand it and check specific mastery criteria to target only those. Mastery is always judged against these criteria." />
                    </span>
                    <ObjectivePicker
                      objectives={pickableObjectives}
                      modules={safeModules}
                      selectedModuleId={selectedModuleId}
                      selection={criteriaSelection}
                      onToggle={(obj, checked) => toggleObjective(obj, checked)}
                      onToggleCriterion={(obj, uid, checked) =>
                        toggleObjectiveCriterion(obj.slug, uid, checked)
                      }
                      onSelectExcluded={(obj) =>
                        setExcludeConfirm({ objective: obj, apply: () => toggleObjective(obj, true) })
                      }
                    />
                    {verbWarnings.map((w, i) => (
                      <p key={i} className="alert alert--warning" role="alert">{w}</p>
                    ))}
                  </div>
                  {/* Not offered for ai_assisted_dev. A tick here does not add a
                      requirement — it *replaces* the deterministic verdict with
                      an LLM-judged one, and this kind's checks are the only
                      honest signal it has (the student is never told which check
                      failed, so there is no narrative to judge). Objectives above
                      still target mastery; only "what counts as done" is fixed. */}
                  {targetedCriteria.length > 0 && activeTab !== 'ai_assisted_dev' && (
                    <div className="objectives-field">
                      <span className="topics-field__label">
                        Completion criteria
                        <HelpIcon text="Tick the mastery criteria whose demonstration defines completion. The exercise is complete once every ticked criterion reaches at least partial. Leave all unticked to fall back to the free-text task framing above." />
                      </span>
                      <p className="exercise-card__meta">
                        Every ticked criterion must reach at least <em>partial</em> — more ticks = higher bar.
                      </p>
                      {targetedCriteria.map((c) => (
                        <label key={c.uid} className="checkbox-label">
                          <input
                            type="checkbox"
                            checked={metaForm.completion_criterion_uids.includes(c.uid)}
                            onChange={(e) => toggleCompletionCriterion(c.uid, e.target.checked)}
                          />
                          <span>{c.label}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </>
              )}
              {metaForm.course_run_id && courseDetail && (
                <EvidenceScopePicker
                  sections={Array.isArray(courseDetail.sections) ? courseDetail.sections : []}
                  modules={safeModules}
                  value={metaForm.evidence_scope}
                  targeting={exerciseTargetsAnything}
                  ownSectionTitle={ownSectionTitle}
                  onChange={(evidence_scope) => setMetaForm((f) => ({ ...f, evidence_scope }))}
                />
              )}
            </section>

            {activeTab === 'ta_office_hours' ? (
              <>
                <div className="topics-field">
                  <span className="topics-field__label">
                    Office-hours topics
                    <HelpIcon text="Each topic becomes a separate AI student session. Pick the objectives/criteria the question targets (used for mastery scoring), then list the expected answers that tell the AI when to stop and mark the topic complete." />
                  </span>
                  {pickableObjectives.length === 0 && (
                    <p className="exercise-card__meta">Select a course run with approved objectives before saving TA topics.</p>
                  )}
                  {taForm.ta_topics.map((topic, i) => {
                  const open = isTopicOpen(topic.uid);
                  const summary = summarizeTaTopic(topic);
                  return (
                    <div
                      key={topic.uid}
                      className={`topics-field__row topics-field__row--stacked topic-card${open ? '' : ' topic-card--collapsed'}`}
                    >
                      <div className={`topic-card__header${open ? ' topic-card__header--open' : ''}`}>
                        <button
                          type="button"
                          className="topic-card__toggle"
                          aria-expanded={open}
                          onClick={() => toggleTopic(topic.uid)}
                        >
                          <span className="topic-card__chevron" aria-hidden="true">{open ? '▾' : '▸'}</span>
                          <span className="topic-card__index">{i + 1}</span>
                          <span
                            className={`topic-card__headline${summary.headline ? '' : ' topic-card__headline--empty'}`}
                            data-testid="topic-headline"
                          >
                            {summary.headline || 'Untitled topic'}
                          </span>
                        </button>
                        <span className="topic-card__counts">
                          <span>{summary.objectiveCount} objective{summary.objectiveCount === 1 ? '' : 's'}</span>
                          <span>{summary.answerCount} expected answer{summary.answerCount === 1 ? '' : 's'}</span>
                          {summary.missing.length > 0 && (
                            <span className="topic-card__warning">⚠ needs {summary.missing.join(', ')}</span>
                          )}
                        </span>
                        <div className="topics-field__row-controls">
                          <button
                            type="button"
                            aria-label="Move topic up"
                            disabled={i === 0}
                            onClick={() => setTaForm((f) => {
                              const ta_topics = [...f.ta_topics];
                              [ta_topics[i - 1], ta_topics[i]] = [ta_topics[i], ta_topics[i - 1]];
                              return { ...f, ta_topics };
                            })}
                          >↑</button>
                          <button
                            type="button"
                            aria-label="Move topic down"
                            disabled={i === taForm.ta_topics.length - 1}
                            onClick={() => setTaForm((f) => {
                              const ta_topics = [...f.ta_topics];
                              [ta_topics[i], ta_topics[i + 1]] = [ta_topics[i + 1], ta_topics[i]];
                              return { ...f, ta_topics };
                            })}
                          >↓</button>
                          <button
                            type="button"
                            aria-label="Remove topic"
                            disabled={taForm.ta_topics.length === 1}
                            onClick={() => taRemoveTopic(i)}
                          >Remove</button>
                        </div>
                      </div>
                      {open && (
                      <>
                      <label>
                        Question
                        <textarea
                          value={topic.question}
                          placeholder="What would you ask the TA?"
                          onChange={(e) => setTaForm((f) => {
                            const ta_topics = [...f.ta_topics];
                            ta_topics[i] = { ...ta_topics[i], question: e.target.value };
                            return { ...f, ta_topics };
                          })}
                        />
                      </label>
                      <div className="objectives-field">
                        <span className="topics-field__label">
                          Objectives &amp; criteria
                          <HelpIcon text="The objectives (and, if you expand them, specific mastery criteria) this question is scored against. Check an objective to target its whole rubric, or expand it to pick criteria. This is the sole basis for mastery — expected answers below never affect it." />
                        </span>
                        <ObjectivePicker
                          objectives={pickableObjectives}
                          modules={safeModules}
                          selectedModuleId={selectedModuleId}
                          selection={taCriteriaSelection(topic)}
                          onToggle={(obj, checked) => taToggleObjective(i, obj.slug, checked)}
                          onToggleCriterion={(obj, uid, checked) => taToggleCriterion(i, obj.slug, uid, checked)}
                          onSelectExcluded={(obj) =>
                            setExcludeConfirm({ objective: obj, apply: () => taToggleObjective(i, obj.slug, true) })
                          }
                        />
                      </div>
                      <div className="objectives-field">
                        <span className="topics-field__label">
                          Expected answers
                          <HelpIcon text="Free-text points the student must cover for the AI to consider the question answered. These control the AI's stopping point and the completion flag only — they are never scored for mastery, so phrase them as the natural scope of a good answer." />
                        </span>
                        {(topic.expected_answers ?? []).map((answer, index) => (
                          <div key={index} className="objective-row__entry">
                            <textarea
                              aria-label={`Expected answer ${index + 1}`}
                              value={answer}
                              placeholder="e.g. Lists are mutable; tuples are immutable"
                              onChange={(e) => taChangeAnswer(i, index, e.target.value)}
                            />
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              disabled={(topic.expected_answers ?? []).length === 1}
                              onClick={() => taRemoveAnswer(i, index)}
                            >
                              Remove
                            </button>
                          </div>
                        ))}
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={() => taAddAnswer(i)}
                        >
                          + add expected answer
                        </button>
                      </div>
                      </>
                      )}
                    </div>
                  );
                  })}
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={taAddTopic}
                  >Add Topic</button>
                </div>
                <label>
                  <span className="label-header">Manager prompt <HelpIcon text="HOW the AI student persona should behave for the whole session — tone, patience level, pitfalls to watch for, scope guardrails. Private to the AI and never shown to the student; it applies regardless of how far the student has got. Do NOT put completion or success criteria here (WHAT counts as done); use Task framing for the persona and Approved objectives for those." /></span>
                  <textarea value={taForm.manager_prompt} onChange={(e) => setTaForm((f) => ({ ...f, manager_prompt: e.target.value }))} />
                </label>
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={taForm.allow_student_reset}
                    onChange={(e) => setTaForm((f) => ({ ...f, allow_student_reset: e.target.checked }))}
                  />
                  Allow students to reset their session
                  <HelpIcon text="When enabled, students can clear their chat history and start fresh with the same exercise. Disable to prevent resets." />
                </label>
              </>
            ) : (
              <>
                <label>
                  <span className="label-header">Description <HelpIcon text="Shown to the student behind the exercise's About button. Markdown is supported — headings, bullet lists, `code`, fenced code blocks, tables and links all render." /></span>
                  <textarea value={pairForm.description} onChange={(e) => setPairForm((f) => ({ ...f, description: e.target.value }))} />
                </label>
                {activeTab === 'predict_run' && (
                  <>
                    <div className="topics-field">
                      <span className="topics-field__label">
                        Prediction snippets
                        <HelpIcon text="Ordered code snippets the student predicts and then runs. 3–6 short, self-contained, deterministic snippets work best. No expected output is stored — the runner is the answer key." />
                      </span>
                      {predictionItems.map((item, i) => {
                      const open = isSnippetOpen(item.uid);
                      const summary = summarizePredictionSnippet(item);
                      return (
                        <div
                          key={item.uid}
                          className={`topics-field__row topics-field__row--stacked topic-card${open ? '' : ' topic-card--collapsed'}`}
                        >
                          <div className={`topic-card__header${open ? ' topic-card__header--open' : ''}`}>
                            <button
                              type="button"
                              className="topic-card__toggle"
                              aria-expanded={open}
                              onClick={() => toggleSnippet(item.uid)}
                            >
                              <span className="topic-card__chevron" aria-hidden="true">{open ? '▾' : '▸'}</span>
                              <span className="topic-card__index">{i + 1}</span>
                              <span
                                className={`topic-card__headline topic-card__headline--${summary.headlineKind}`}
                                data-testid="snippet-headline"
                              >
                                {summary.headline || 'Empty snippet'}
                              </span>
                            </button>
                            <span className="topic-card__counts">
                              <span>{item.language}</span>
                              {summary.missing.length > 0 && (
                                <span className="topic-card__warning">⚠ needs {summary.missing.join(', ')}</span>
                              )}
                            </span>
                            <div className="topics-field__row-controls">
                              <button
                                type="button"
                                aria-label="Move snippet up"
                                disabled={i === 0}
                                onClick={() => moveSnippet(i, -1)}
                              >↑</button>
                              <button
                                type="button"
                                aria-label="Move snippet down"
                                disabled={i === predictionItems.length - 1}
                                onClick={() => moveSnippet(i, 1)}
                              >↓</button>
                              <button
                                type="button"
                                aria-label="Remove snippet"
                                disabled={predictionItems.length === 1}
                                onClick={() => removeSnippet(i)}
                              >Remove</button>
                            </div>
                          </div>
                          {open && (
                          <>
                          <label>
                            Language
                            <select
                              value={item.language}
                              onChange={(e) => { setLangOverridden(true); setPredictionItems((items) => items.map((it, j) => j === i ? { ...it, language: e.target.value } : it)); }}
                            >
                              <option value="python">Python</option>
                              <option value="bash">Bash</option>
                            </select>
                          </label>
                          <label>
                            Code
                            <CodeField
                              language={item.language as Language}
                              value={item.code}
                              ariaLabel={`Snippet ${i + 1} code`}
                              placeholder="A short, deterministic, self-contained snippet"
                              onChange={(code) => setPredictionItems((items) => items.map((it, j) => j === i ? { ...it, code } : it))}
                            />
                          </label>
                          <label>
                            <span className="label-header">Prompt (optional) <HelpIcon text="Rarely needed — leave it blank and the student is asked &quot;What will this output/do when run?&quot;, which is the right question whenever the prediction is simply the printed output. Fill it in only to widen what the prediction must cover: which stream each line of a bash snippet went to, say, or &quot;How many lines does this print, and why?&quot;. Never describe code here — the Code field above is the only thing that runs and the only thing the student sees, so a command mentioned only in this box is never executed and the reveal will contradict what you asked for. To have a variation predicted, add it as another snippet. No need to restate the protocol either: the student's panel already says to predict before running." /></span>
                            <input
                              type="text"
                              value={item.question}
                              placeholder="What will this output/do when run?"
                              onChange={(e) => setPredictionItems((items) => items.map((it, j) => j === i ? { ...it, question: e.target.value } : it))}
                            />
                          </label>
                          <label>
                            <span className="label-header">Sandbox setup script (optional) <HelpIcon text="Runs with bash inside the sandbox before this snippet's code, and only for this snippet — each snippet gets its own independent setup. Use it to contrive the environment the snippet is interpreted against: create files and directories, unpack archives, or export environment variables. It runs in the same container and working directory as the snippet, so any files it creates are there for the snippet to read. It is never shown to students, and its output is hidden. If it exits with an error, the student sees a generic 'setup failed' message and the snippet does not run." /></span>
                            <CodeField
                              language="bash"
                              value={item.before_script}
                              ariaLabel={`Snippet ${i + 1} sandbox setup script`}
                              placeholder="e.g. echo seed > in.txt"
                              onChange={(script) => setPredictionItems((items) => items.map((it, j) => j === i ? { ...it, before_script: script } : it))}
                            />
                          </label>
                          <div className="hidden-tests-debug">
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => runSnippetDebug(item)}
                              disabled={snippetRunningUid !== null || !item.code.trim()}
                            >{snippetRunningUid === item.uid ? 'Running…' : 'Test run this snippet'}</button>
                            <HelpIcon text="Manager-only. Runs this snippet's setup script and code together in the sandbox, exactly as a student's run would, and shows the raw output — so you can confirm the setup contrives the environment you intend before saving." />
                            {editingId === null && (
                              <p className="snippet-debug__hint">
                                Save and upload data files first to test a snippet that reads them — uploads attach to a saved exercise, so they aren't available on this test run yet.
                              </p>
                            )}
                            {snippetErrors[item.uid] && <p className="error-message">{snippetErrors[item.uid]}</p>}
                            {snippetResults[item.uid] && (
                              <dl className="debug-details" aria-label={`Snippet ${i + 1} test run result`}>
                                {snippetResults[item.uid].setup_failed && (
                                  <div><dt>Setup</dt><dd>Setup script failed — the snippet did not run.</dd></div>
                                )}
                                <div><dt>Exit code</dt><dd>{snippetResults[item.uid].exit_code}</dd></div>
                                <div><dt>Stdout</dt><dd><pre>{snippetResults[item.uid].stdout || '(empty)'}</pre></dd></div>
                                <div><dt>Stderr</dt><dd><pre>{snippetResults[item.uid].stderr || '(empty)'}</pre></dd></div>
                                {snippetResults[item.uid].resources && (
                                  <RunResourceReport resources={snippetResults[item.uid].resources!} />
                                )}
                              </dl>
                            )}
                          </div>
                          </>
                          )}
                        </div>
                      );
                      })}
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        onClick={addSnippet}
                      >Add Snippet</button>
                    </div>
                    <label>
                      <span className="label-header">Manager prompt <HelpIcon text="Optional guidance for the prediction coach — the specific misconceptions to probe on a miss. The persona already enforces predict-before-run and never reveals outcomes; don't restate that." /></span>
                      <textarea value={pairForm.manager_prompt} onChange={(e) => setPairForm((f) => ({ ...f, manager_prompt: e.target.value }))} />
                    </label>
                  </>
                )}
                {/* Two independent columns (pair coding + broken code). To move a
                    field between columns, cut its <label>…</label> (or block) and
                    paste it into the other `.form-col` below — order within a column
                    is just source order, and no test asserts column membership, so
                    reordering is safe. Title / Description / Approved objectives sit
                    above this block and stay full-width by design. */}
                {activeTab !== 'predict_run' && (
                <div className="form-columns">
                {/* ================= LEFT COLUMN ================= */}
                <div className="form-col">
                {activeTab === 'ai_assisted_dev' && (
                  <>
                    <label>
                      <span className="label-header">
                        Invocation contract
                        <HelpIcon text="The exact command the AI must build, e.g. 'seqstat <file> [--min-length N]'. The AI is given this as a fixed constraint and the student sees it too. It is what lets you write checks before the tool exists, and it keeps all the ambiguity in behaviour rather than in flag names." />
                      </span>
                      <input
                        type="text"
                        value={aidevContract}
                        placeholder="seqstat <file> [--min-length N]"
                        onChange={(e) => setAidevContract(e.target.value)}
                      />
                    </label>
                    <label>
                      <span className="label-header">
                        Submission limit
                        <HelpIcon text="How many times the student may submit for checking. Running their own script against the tool is always unlimited. Set to 0 for unlimited submissions." />
                      </span>
                      <input
                        type="number"
                        min={0}
                        max={99}
                        value={aidevSubmissionLimit}
                        onChange={(e) => setAidevSubmissionLimit(e.target.value)}
                      />
                    </label>
                  </>
                )}
                {activeTab === 'pair_coding' && (
                  <>
                    {/* No Mode picker: navigator is soft-deprecated. It proved too
                        passive — the student types very little and the AI does the
                        work — so every new pair exercise is a driver one. The mode
                        still travels on `pairForm`, and an exercise already saved as
                        navigator keeps its mode and keeps running, which is why this
                        is a withdrawn control rather than a removed feature. */}
                    <label>
                      <span className="label-header">Interaction focus <HelpIcon text="Set the focus level the AI will use." /></span>
                      <select value={pairForm.focus} onChange={(e) => setPairForm((f) => ({ ...f, focus: e.target.value }))}>
                        <option value="low" title="Line-by-line detail and concrete guidance — best for careful reasoning through implementation details.">Low — line-by-line detail</option>
                        <option value="medium" title="Balanced approach and best practices.">Medium — approach &amp; best practices</option>
                        <option value="high" title="Big-picture design questions and minimal hand-holding — best when the concept, not the implementation, is the focus.">High — big picture &amp; design</option>
                      </select>
                    </label>
                  </>
                )}
                <label>
                  <span className="label-header">
                    Language
                    {activeTab === 'ai_assisted_dev'
                      ? ' (bash only)'
                      : (!langOverridden && editingId === null ? ` (default from ${selectedModuleId ? 'module' : 'course'}: ${resolvedDefaultLanguage})` : '')}
                    {activeTab === 'ai_assisted_dev' && (
                      <HelpIcon text="Fixed for this kind. What runs here is the student's probe script, and the probe editor is bash. A Python library mode — where the AI's tool is imported rather than invoked — may make this a real choice later." />
                    )}
                  </span>
                  <select
                    value={activeTab === 'ai_assisted_dev' ? AIDEV_LANGUAGE : pairForm.starter_code_language}
                    disabled={activeTab === 'ai_assisted_dev'}
                    onChange={(e) => { setLangOverridden(true); setPairForm((f) => ({ ...f, starter_code_language: e.target.value })); }}
                  >
                    <option value="python">Python</option>
                    <option value="bash">Bash</option>
                  </select>
                </label>
                <label>
                  <span className="label-header">Sandbox setup script <HelpIcon text="Optional. Runs with bash inside the sandbox before the student's code on every run — including when you or the student run hidden tests. Use it to prepare the environment: create files and directories, unpack archives, or seed input data the exercise expects. It runs in the same container and same working directory as the student's code, so any files it creates are there for the student's code (and the hidden tests) to read, and any environment variables it exports are visible to the student's code. It is never shown to students, and its output is hidden when it succeeds. If it exits with an error, the student sees a generic 'setup failed' message and their code does not run. Use 'Run hidden tests' to confirm your setup works end to end." /></span>
                  <CodeField
                    language="bash"
                    value={pairForm.before_script}
                    ariaLabel="Sandbox setup script"
                    onChange={(script) => setPairForm((f) => ({ ...f, before_script: script }))}
                    placeholder="e.g. mkdir -p data && echo seed > data/in.txt"
                  />
                </label>
                <label>
                  {/* For ai_assisted_dev this is the student's opening *probe
                      script*, not code the AI ever sees: the session sends it as
                      the first code_update when no snapshot exists yet. */}
                  <span className="label-header">{
                    activeTab === 'broken_code' ? 'Broken code (required)'
                    : activeTab === 'ai_assisted_dev' ? 'Starter probe script'
                    : 'Starter code'
                  } <HelpIcon text={activeTab === 'broken_code'
                    ? 'The program containing the planted bug. Students must diagnose it (intent, fault, fix) before they can edit and run it.'
                    : activeTab === 'ai_assisted_dev'
                    ? "The bash script the student's probe editor opens with. Optional — leave blank for an empty editor. Use it to seed a scaffold (creating a sample input file, say), not to suggest what to test: working out which cases to probe is the exercise."
                    : 'Optional initial code shown in the editor. Include only if it is necessary for exercise completion or valuable for teaching.'} /></span>
                  <CodeField
                    language={(activeTab === 'ai_assisted_dev' ? AIDEV_LANGUAGE : pairForm.starter_code_language) as Language}
                    value={pairForm.starter_code}
                    ariaLabel={
                      activeTab === 'broken_code' ? 'Broken code'
                      : activeTab === 'ai_assisted_dev' ? 'Starter probe script'
                      : 'Starter code'
                    }
                    onChange={(code) => setPairForm((f) => ({ ...f, starter_code: code }))}
                    placeholder={
                      activeTab === 'broken_code' ? 'The buggy program students will diagnose'
                      : activeTab === 'ai_assisted_dev' ? 'Optional bash scaffold the student starts probing from'
                      : 'Initial code shown to students'
                    }
                  />
                </label>
                {/* Nothing runs hidden tests for ai_assisted_dev: that persona
                    is given no tools at all (a run_hidden_tests equivalent would
                    hand it the specification it is deliberately denied), and
                    completion comes from the Completion checks above. */}
                {activeTab !== 'ai_assisted_dev' && (
                <label>
                  <span className="label-header">Hidden tests <HelpIcon text="Private functional checks for pair coding. Concatenated with the student's current code into a single script and run in the same language as the starter code (no separate test file). Reference student-defined names directly (e.g. `assert solve(5) == 25`). Plain `assert` statements are the simplest form; unittest works only if you call unittest.main() yourself. Students never see these." /></span>
                  <CodeField
                    language={pairForm.starter_code_language as Language}
                    value={metaForm.hidden_tests}
                    ariaLabel="Hidden tests"
                    onChange={(tests) => setMetaForm((f) => ({ ...f, hidden_tests: tests }))}
                    placeholder="Private tests, not starter code"
                  />
                </label>
                )}
                {activeTab !== 'ai_assisted_dev' && metaForm.hidden_tests && (
                  <div className="hidden-tests-debug">
                    <span className="label-header">
                      Try hidden tests against a candidate solution
                      <HelpIcon text="Manager-only. Runs the hidden tests currently in the field above against the solution you paste below, exactly as a session would, using the selected language. Stdout/stderr are returned raw so you can iterate on tests — no need to save first. The solution is saved with the exercise and restored when you reopen it, so a later test can be tried against it as-is; it is never shown to the student or any AI persona." />
                    </span>
                    <CodeField
                      language={pairForm.starter_code_language as Language}
                      value={hiddenTestsCandidate}
                      ariaLabel="Candidate solution"
                      onChange={setHiddenTestsCandidate}
                      placeholder="Paste a candidate solution to run against the hidden tests"
                    />
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      onClick={runHiddenTestsDebug}
                      disabled={hiddenTestsRunning || !hiddenTestsCandidate.trim()}
                    >{hiddenTestsRunning ? 'Running…' : 'Run hidden tests'}</button>
                    {hiddenTestsError && <p className="error-message">{hiddenTestsError}</p>}
                    {hiddenTestsResult && (
                      <dl className="debug-details" aria-label="Hidden tests result">
                        <div><dt>Status</dt><dd>{hiddenTestsResult.status}</dd></div>
                        <div><dt>Exit code</dt><dd>{hiddenTestsResult.exit_code}</dd></div>
                        <div><dt>Language</dt><dd>{hiddenTestsResult.language}</dd></div>
                        <div><dt>Stdout</dt><dd><pre>{hiddenTestsResult.stdout || '(empty)'}</pre></dd></div>
                        <div><dt>Stderr</dt><dd><pre>{hiddenTestsResult.stderr || '(empty)'}</pre></dd></div>
                        {hiddenTestsResult.resources && (
                          <RunResourceReport resources={hiddenTestsResult.resources} />
                        )}
                      </dl>
                    )}
                  </div>
                )}
                </div>
                {/* ================= RIGHT COLUMN ================= */}
                <div className="form-col">
                {activeTab === 'broken_code' ? (
                  <>
                    <label>
                      <span className="label-header">Intended behavior <HelpIcon text="The coach's private answer key (part 1 of 3): what the code is supposed to do. Used to judge the student's diagnosis; never revealed to them." /></span>
                      <textarea value={pairForm.intended_behavior} onChange={(e) => setPairForm((f) => ({ ...f, intended_behavior: e.target.value }))} placeholder="What the code is meant to do when correct" />
                    </label>
                    <label>
                      <span className="label-header">The bug <HelpIcon text="The coach's private answer key (part 2 of 3): the specific planted fault. Never revealed to the student." /></span>
                      <textarea value={pairForm.the_bug} onChange={(e) => setPairForm((f) => ({ ...f, the_bug: e.target.value }))} placeholder="The specific defect students must diagnose" />
                    </label>
                    <label>
                      <span className="label-header">The fix <HelpIcon text="The coach's private answer key (part 3 of 3): the change that resolves the bug. Never revealed to the student." /></span>
                      <textarea value={pairForm.the_fix} onChange={(e) => setPairForm((f) => ({ ...f, the_fix: e.target.value }))} placeholder="The correct change that resolves the bug" />
                    </label>
                    <label>
                      <span className="label-header">Manager prompt <HelpIcon text="Optional behavioural guidance for the debugging coach — how hard to nudge vs. wait, misconceptions to expect, pitfalls to watch for. Separate from the answer key above and never revealed to the student. Do NOT restate the diagnose-before-fixing protocol; the persona already enforces it." /></span>
                      <textarea value={pairForm.manager_prompt} onChange={(e) => setPairForm((f) => ({ ...f, manager_prompt: e.target.value }))} placeholder="Optional coaching guidance for the AI (not the answer key)" />
                    </label>
                  </>
                ) : (
                <label>
                  <span className="label-header">Manager prompt <HelpIcon text="HOW the AI pair coder should behave for the whole session — what to watch for in the student's approach, when to prompt vs. wait, how to handle specific errors, disallowed shortcuts. Private to the AI and never shown to the student. Do NOT put completion or success criteria here (WHAT counts as done); use Task framing for the persona and Approved objectives for those." /></span>
                  <textarea value={pairForm.manager_prompt} onChange={(e) => setPairForm((f) => ({ ...f, manager_prompt: e.target.value }))} />
                </label>
                )}
                <div className="resource-overrides">
                  <label>
                    <span className="label-header">Sandbox image <HelpIcon text="Which environment this exercise's code runs in. Leave on the default unless the exercise needs packages the default image lacks. Only built, verified images appear here — manage them under System → Runner Images." /></span>
                    <select
                      aria-label="Sandbox image"
                      value={pairForm.runner_image_id}
                      onChange={(e) => {
                        setImageOverridden(true);
                        setPairForm((f) => ({ ...f, runner_image_id: e.target.value }));
                      }}
                    >
                      <option value="">Default image</option>
                      {runnerImages
                        .filter((image) => !image.is_builtin)
                        .map((image) => (
                          <option key={image.id} value={image.id}>
                            {image.title}
                            {image.packages.length > 0 ? ` — ${image.packages.join(', ')}` : ''}
                          </option>
                        ))}
                    </select>
                  </label>
                  <label>
                    <span className="label-header">Memory limit (MB) <HelpIcon text="Optional. Raises the sandbox memory cap for this exercise (default 64 MB). Needed when student code loads large data files into memory. Leave blank to use the default." /></span>
                    <input
                      type="number" min={64} max={4096}
                      value={pairForm.run_mem_limit_mb}
                      onChange={(e) => setPairForm((f) => ({ ...f, run_mem_limit_mb: e.target.value }))}
                      placeholder="default (64)"
                    />
                  </label>
                  <label>
                    <span className="label-header">Timeout (s) <HelpIcon text="Optional. Raises the per-run execution timeout for this exercise (default 12 s). Leave blank to use the default." /></span>
                    <input
                      type="number" min={1} max={120}
                      value={pairForm.run_timeout_s}
                      onChange={(e) => setPairForm((f) => ({ ...f, run_timeout_s: e.target.value }))}
                      placeholder="default (12)"
                    />
                  </label>
                </div>
                {activeTab === 'pair_coding' && pairForm.mode === 'navigator' && metaForm.hidden_tests.trim() && (
                  <p className="alert alert--warning" role="alert">
                    In navigator mode the AI writes the code, so hidden tests only grade the AI's own
                    work — even a clean pass says nothing about the student. Consider removing them;
                    navigator evidence is what the student articulates, not whether the code passes.
                  </p>
                )}
                {/* Offered while creating too: the first upload mints a
                    test-draft row to hold the files, and the save adopts them.
                    Authoring a data-driven exercise otherwise meant saving a
                    stub, reopening it, and only then attaching the files the
                    setup script and checks were written against. */}
                <ExerciseDataFilesSection
                  exerciseId={editingId ?? testDraftId}
                  resolveExerciseId={ensureDraftExerciseId}
                  onFilesChanged={() => setSandboxReloadToken((n) => n + 1)}
                />
                {(editingId ?? testDraftId) !== null && (
                  <SandboxFilesSection
                    exerciseId={(editingId ?? testDraftId)!}
                    reloadToken={sandboxReloadToken}
                  />
                )}
                </div>
                </div>
                )}
                {/* Full width, outside the two columns. A check is a bash
                    script, the candidate tool is a whole program, and a
                    decision point is a sentence-long question — all three were
                    being authored in half a column, the decision points in an
                    input that showed about five words. Nothing else on this
                    form is written at that scale. */}
                {activeTab === 'ai_assisted_dev' && (
                <div className="form-col form-col--full">
                    <div className="topics-field">
                      <span className="topics-field__label">
                        Decision points
                        <HelpIcon text="The questions your description deliberately leaves open — blank lines, empty files, lowercase input, a missing file. The AI resolves each one in the cheapest way the student's instructions allow, so these are what make the exercise work. Write them about observable behaviour, never about which message the tool prints. A submission tells the student how many of these their instructions still haven't settled; the hint is what they can buy for one of them." />
                      </span>
                      {decisionPoints.map((point, i) => (
                        <div key={point.uid} className="topics-field__row topics-field__row--stacked">
                          <div className="topics-field__row">
                            <span className="topics-field__index">{i + 1}</span>
                            <input
                              type="text"
                              value={point.text}
                              placeholder="What happens when a line is blank?"
                              aria-label={`Decision point ${i + 1}`}
                              onChange={(e) => setDecisionPoints((ps) =>
                                ps.map((x) => (x.uid === point.uid ? { ...x, text: e.target.value } : x)))}
                            />
                            <button
                              type="button"
                              className="btn-icon"
                              aria-label={`Remove decision point ${i + 1}`}
                              onClick={() => setDecisionPoints((ps) =>
                                ps.length > 1 ? ps.filter((x) => x.uid !== point.uid) : ps)}
                            >×</button>
                          </div>
                          {/* The hint is student-facing mid-session, so it must
                              gesture at the area without naming the behaviour —
                              which is exactly what the point above it does. */}
                          <input
                            type="text"
                            className="topics-field__hint"
                            value={point.hint}
                            placeholder="Hint (optional): points at the area without naming the behaviour"
                            aria-label={`Decision point ${i + 1} hint`}
                            onChange={(e) => setDecisionPoints((ps) =>
                              ps.map((x) => (x.uid === point.uid ? { ...x, hint: e.target.value } : x)))}
                          />
                        </div>
                      ))}
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => setDecisionPoints((ps) => [...ps, makeDecisionPoint()])}
                      >Add decision point</button>
                    </div>
                  <div className="topics-field">
                    <span className="topics-field__label">
                      Completion checks
                      <HelpIcon text="Bash checks run against the AI's tool when the student submits. Each must invoke the tool named in the invocation contract. A check passes when its LAST COMMAND exits 0 — end it with test, [ ], diff or grep -q rather than an echo, which always passes. You rarely need an explicit 'exit 1': an assertion that fails, or a tool that crashes, already exits non-zero. All checks run in one container in order and share a working directory, so files one check creates are visible to the next. Output (stdout and stderr) is captured, not shown: it reaches the student only if they spend a reveal on that check after it fails. The label is shown in that same reveal, so name the behaviour ('empty file') without giving away the expected value." />
                    </span>
                    <p className="exercise-card__meta">
                      Completion is decided solely by the checks: the exercise is done when
                      one submission passes every one of them.
                    </p>
                    {hiddenChecks.map((check, i) => (
                      <div key={check.uid} className="topics-field__row topics-field__row--stacked">
                        <div className="topics-field__row">
                          <span className="topics-field__index">{i + 1}</span>
                          <input
                            type="text"
                            value={check.label}
                            placeholder="empty file"
                            aria-label={`Check ${i + 1} label`}
                            onChange={(e) => setHiddenChecks((cs) =>
                              cs.map((x) => (x.uid === check.uid ? { ...x, label: e.target.value } : x)))}
                          />
                          <button
                            type="button"
                            className="btn-icon"
                            aria-label={`Remove check ${i + 1}`}
                            onClick={() => setHiddenChecks((cs) =>
                              cs.length > 1 ? cs.filter((x) => x.uid !== check.uid) : cs)}
                          >×</button>
                        </div>
                        <CodeField
                          language="bash"
                          value={check.code}
                          ariaLabel={`Check ${i + 1} code`}
                          placeholder={'printf "" > empty.fa\ntest "$(seqstat empty.fa)" = "0"'}
                          onChange={(code) => setHiddenChecks((cs) =>
                            cs.map((x) => (x.uid === check.uid ? { ...x, code } : x)))}
                        />
                      </div>
                    ))}
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => setHiddenChecks((cs) => [...cs, makeHiddenCheck()])}
                    >Add check</button>
                  </div>
                  <div className="hidden-tests-debug">
                    <span className="label-header">
                      Try the checks against a candidate tool
                      <HelpIcon text="Manager-only. Write the tool you expect the AI to produce, and MIRA installs it exactly as a session would — compiled to bytecode, source deleted, invokable under the contract's command name — then runs the checks above against it and reports each one. Your data files and setup script are mounted too. This is the only way to find out which check is wrong: a real submission reports 'n of m failed' on purpose. The tool is saved with the exercise and restored when you reopen it, so a check added later can be tried against it as-is; it is never shown to the student or the persona." />
                    </span>
                    <CodeField
                      language="python"
                      value={aidevCandidate}
                      ariaLabel="Candidate tool"
                      onChange={setAidevCandidate}
                      placeholder="A stand-in for what the AI will build, e.g. a Python script reading sys.argv"
                    />
                    <button
                      type="button"
                      className="btn-secondary btn-sm"
                      onClick={runAidevChecksDebug}
                      disabled={aidevChecksRunning || !aidevCandidate.trim() || !aidevContract.trim()}
                    >{aidevChecksRunning ? 'Running…' : 'Run checks'}</button>
                    {aidevChecksError && <p className="error-message">{aidevChecksError}</p>}
                    {aidevChecksResult && (
                      <div className="aidev-check-results">
                        {aidevChecksResult.setup_failed && (
                          <p className="alert alert--warning" role="alert">
                            The setup script failed, so no tool was installed — every check
                            below failed for that reason, not its own. What it printed is
                            under Stderr.
                          </p>
                        )}
                        <p className="exercise-card__meta">
                          {aidevChecksResult.passed_count} of {aidevChecksResult.total_count} checks passed
                        </p>
                        <dl className="debug-details" aria-label="Check results">
                          {aidevChecksResult.results.map((r) => (
                            <div key={r.check_uid}>
                              <dt className={r.passed ? 'is-pass' : 'is-fail'}>
                                {r.passed ? '✓' : '✗'} {r.label || r.check_uid}
                              </dt>
                              <dd><pre>{r.message || '(no output)'}</pre></dd>
                            </div>
                          ))}
                        </dl>
                        {/* The whole run, as the hidden-tests panel reports it.
                            A check's own message stops at its markers, so this
                            is where a failed setup script (stderr) and a check
                            script that died before its first marker show up —
                            the two failures that otherwise read as "every check
                            failed" with no stated reason. */}
                        <dl className="debug-details" aria-label="Check run output">
                          <div><dt>Exit code</dt><dd>{aidevChecksResult.exit_code}</dd></div>
                          <div><dt>Stdout</dt><dd><pre>{aidevChecksResult.stdout || '(empty)'}</pre></dd></div>
                          <div><dt>Stderr</dt><dd><pre>{aidevChecksResult.stderr || '(empty)'}</pre></dd></div>
                        </dl>
                        {aidevChecksResult.resources && (
                          <RunResourceReport resources={aidevChecksResult.resources} />
                        )}
                      </div>
                    )}
                  </div>
                </div>
                )}
                <label className="checkbox-label">
                  <input
                    type="checkbox"
                    checked={pairForm.allow_student_reset}
                    onChange={(e) => setPairForm((f) => ({ ...f, allow_student_reset: e.target.checked }))}
                  />
                  Allow students to reset their session
                  <HelpIcon text="When enabled, students can clear their chat history and start fresh with the same exercise. Disable to prevent resets." />
                </label>
              </>
            )}

            <div className="form-actions">
              {saveButton}
              {/* The AI drafter has no schema for ai_assisted_dev (its decision
                  points and checks have to be authored deliberately), so the
                  button is hidden rather than offered and rejected. */}
              {editingId === null && activeTab !== 'ai_assisted_dev' && (
                <button
                  className="btn-secondary"
                  type="button"
                  onClick={() => { setDraftError(null); setShowDraftModal(true); }}
                >
                  Draft with AI
                </button>
              )}
              {testButton}
              {cancelButton}
            </div>
            {saveErrorAlert}
            {testError && <p className="alert alert--error">{testError}</p>}

            <section className="test-sessions">
              <h4>Test sessions</h4>
              {testSessions.length === 0 ? (
                <p className="test-sessions__empty">
                  No test sessions yet. Use “Test exercise” to try this configuration without
                  publishing it to students.
                </p>
              ) : (
                <ul className="test-sessions__list">
                  {testSessions.map((s) => (
                    <li key={s.conv_id} className="test-sessions__item">
                      <button
                        type="button"
                        className="test-sessions__name"
                        onClick={() => setTranscriptConv(s.conv_id)}
                      >
                        {s.name}
                      </button>
                      <button
                        type="button"
                        className="test-sessions__delete"
                        aria-label={`Delete ${s.name}`}
                        onClick={() => { void removeTestSession(s.conv_id); }}
                      >
                        ×
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </form>
        )}

        {showDraftModal && activeTab !== 'ai_assisted_dev' && (
          <DraftExerciseModal
            kind={activeTab}
            objectives={pickableObjectives}
            modules={safeModules}
            selectedModuleId={selectedModuleId}
            selection={draftSelection}
            subject={draftSubject}
            drafting={drafting}
            error={draftError}
            hasCourseRun={Boolean(metaForm.course_run_id)}
            onToggle={(obj, checked) => toggleDraftObjective(obj, checked)}
            onToggleCriterion={(obj, uid, checked) => toggleDraftCriterion(obj.slug, uid, checked)}
            onSelectExcluded={(obj) => toggleDraftObjective(obj, true)}
            onChangeSubject={setDraftSubject}
            onCancel={() => setShowDraftModal(false)}
            onDraft={() => { void runDraft(); }}
          />
        )}

        {showTestConfirm && (
          <div className="modal-overlay" onClick={() => setShowTestConfirm(false)}>
            <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
              <p>
                Launch a test session using the configuration currently in this form? Your form is
                saved and will be exactly as you left it when you return. The session is private to
                you and is not shown to students.
              </p>
              <div className="modal-actions">
                <button className="btn-secondary" onClick={() => setShowTestConfirm(false)}>Cancel</button>
                <button className="btn-primary" onClick={() => { void launchTest(); }}>Start test session</button>
              </div>
            </div>
          </div>
        )}

        {transcriptConv && (
          <EvidenceModal
            convId={transcriptConv}
            userId={getUsername() ?? ''}
            initialTab="transcript"
            onClose={() => setTranscriptConv(null)}
          />
        )}

        {untargetedPrompt !== null && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true" aria-label="This exercise targets no objectives">
              <div className="modal-header">
                <h3>This exercise targets no objectives</h3>
              </div>
              <p>{untargetedPrompt}</p>
              <p className="exercise-card__meta">
                That is the right choice for an exercise no single criterion describes. If you meant
                to target something, cancel and pick the objectives first.
              </p>
              <div className="modal-actions">
                <button className="btn-secondary" onClick={() => setUntargetedPrompt(null)}>Cancel</button>
                <button
                  className="btn-primary"
                  onClick={() => {
                    untargetedConfirmedRef.current = true;
                    setUntargetedPrompt(null);
                    void handleSave();
                  }}
                >
                  Save anyway
                </button>
              </div>
            </div>
          </div>
        )}

        {editImpact !== null && (
          <div className="modal-overlay">
            <div className="modal modal--edit-impact" role="dialog" aria-modal="true" aria-label="Saving a live exercise">
              <div className="modal-header">
                <h3>This exercise is in use</h3>
              </div>
              <p className="edit-impact__summary">
                {editImpact.affected_session_count > 0
                  ? `${editImpact.affected_session_count} student session${editImpact.affected_session_count === 1 ? ' is' : 's are'} open in the part of this exercise you changed.`
                  : 'Students have worked on this exercise, so they will see that it changed.'}
              </p>

              {/* What actually changed and why it matters, worst first — the
                  manager decides on the specifics, not on a severity word. */}
              <ul className="edit-impact__fields">
                {editImpact.fields.map((f) => (
                  <li key={`${f.field}:${f.topic_uid ?? ''}`} className={`edit-impact__field edit-impact__field--${f.severity}`}>
                    <strong>{f.label}</strong>
                    <span className="edit-impact__severity"> — {f.severity}</span>
                    <div className="edit-impact__reason">{f.reason}</div>
                  </li>
                ))}
              </ul>

              {editImpact.affected_session_count > 0 && (
                <label className="edit-impact__reset">
                  <input
                    type="checkbox"
                    checked={resetSessions}
                    onChange={(e) => setResetSessions(e.target.checked)}
                  />
                  {' '}End those sessions and start students over
                  <span className="edit-impact__hint">
                    {editImpact.severity === 'breaking'
                      ? ' Recommended: this change leaves an open session inconsistent with the exercise.'
                      : ' Not usually needed: a session can carry on and will pick up your changes.'}
                  </span>
                </label>
              )}

              <label className="form-field">
                <span>
                  Note to students{resetSessions ? ' (required)' : ' (optional)'}
                  <HelpIcon text={
                    'Shown to students on the exercise card, as markdown. Say what changed and — '
                    + 'especially when you are ending their sessions — whether they should start over. '
                    + 'Never quote a question, an answer key or a hidden test here: students can read this.'
                  } />
                </span>
                <textarea
                  rows={3}
                  value={studentNote}
                  onChange={(e) => setStudentNote(e.target.value)}
                  placeholder={
                    editImpact.conceals_content
                      ? 'This change touched content students never see — a note may not be needed.'
                      : 'e.g. Fixed a typo in the brief. No need to start over.'
                  }
                />
              </label>

              <label className="form-field">
                <span>
                  Internal note (optional)
                  <HelpIcon text={
                    'Manager-only, and never sent to a student. The right home for why you made the '
                    + 'change — including the parts you must not tell them, like a rubric that was '
                    + 'too narrow.'
                  } />
                </span>
                <textarea
                  rows={2}
                  value={internalNote}
                  onChange={(e) => setInternalNote(e.target.value)}
                  placeholder="e.g. A student's answer should have counted — broadened the criterion."
                />
              </label>

              {resetSessions && !studentNote.trim() && (
                <p className="edit-impact__blocked">
                  A note is required when you end students' sessions — they will
                  return to a blank conversation and this is all they get to read.
                </p>
              )}

              <div className="modal-actions">
                <button className="btn-secondary" onClick={() => setEditImpact(null)}>Cancel</button>
                <button
                  className="btn-primary"
                  disabled={resetSessions && !studentNote.trim()}
                  onClick={() => { void doSave(); }}
                >
                  {resetSessions ? 'Save and reset sessions' : 'Save, keeping sessions'}
                </button>
              </div>
            </div>
          </div>
        )}
        {changelogOpen && (
          <ChangelogModal
            title={(activeTab === 'ta_office_hours' ? taForm.title : pairForm.title) || 'this exercise'}
            entries={changelog.entries}
            timeZone={changelog.timezone}
            manager
            onRedact={(entryId) => { void redactChangelogEntry(entryId); }}
            onClose={() => setChangelogOpen(false)}
          />
        )}

        {deleteTarget && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true">
              <p>Delete "<strong>{deleteTarget.title}</strong>"? This cannot be undone.</p>
              <div className="modal-actions">
                <button className="btn-danger" onClick={handleDeleteConfirm}>Delete</button>
                <button className="btn-secondary" onClick={() => setDeleteTarget(null)}>Cancel</button>
              </div>
            </div>
          </div>
        )}

        {excludeConfirm && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true">
              <p>
                "<strong>{excludeConfirm.objective.label}</strong>" is currently excluded from
                practice. Selecting it will un-exclude it from practice for this course.
              </p>
              <div className="modal-actions">
                <button className="btn-primary" onClick={() => { void confirmUnexclude(); }}>
                  Un-exclude &amp; select
                </button>
                <button className="btn-secondary" onClick={() => setExcludeConfirm(null)}>Cancel</button>
              </div>
            </div>
          </div>
        )}

        {filterHasModules && !filterModuleChosen && !showForm ? (
          <p className="exercise-filter__hint">Select a module to see its exercises.</p>
        ) : visibleExercises.length === 0 && !showForm ? (
          <p>No exercises yet.</p>
        ) : (
          <ul className="exercise-list">
            {visibleExercises.map((ex) => (
              <li key={ex.id} className={`exercise-card ${ex.status === 'available' ? 'exercise-card--active' : ''}`}>
                <div className="exercise-card__header">
                  <h3>{ex.title}</h3>
                  <span className="badge">{ex.status ?? 'draft'}</span>
                </div>
                {ex.objective_references?.length > 0 && (
                  <p className="exercise-card__meta">
                    Objectives:{' '}
                    {ex.objective_references
                      .map((ref) => objectiveLabelBySlug.get(ref.objective_slug) ?? ref.objective_slug)
                      .join(', ')}
                  </p>
                )}
                <div className="exercise-card__actions">
                  <button className="btn-secondary" onClick={() => openEdit(ex)}>Edit</button>
                  <button className="btn-secondary" onClick={() => startTestFromCard(ex)}>Test</button>
                  <button
                    className="btn-secondary"
                    onClick={() => void exportExercise(ex)}
                    aria-label={`Export ${ex.title}`}
                  >
                    Export
                  </button>
                  <button className="btn-danger" onClick={() => setDeleteTarget(ex)}>Delete</button>
                </div>
              </li>
            ))}
          </ul>
        )}

        {exercises.length > 0 && (
          <section className="availability-debug-panel">
            <h2>Availability Debug</h2>
            <div className="form-grid">
              <label>
                Exercise
                <select value={debugExerciseId} onChange={(e) => setDebugExerciseId(e.target.value)}>
                  <option value="">Select exercise</option>
                  {exercises.map((ex) => (
                    <option key={ex.id} value={ex.id}>#{ex.id} - {ex.title}</option>
                  ))}
                </select>
              </label>
              <label>
                Datetime
                <input type="datetime-local" value={debugAt} onChange={(e) => setDebugAt(e.target.value)} />
              </label>
            </div>
            <button className="btn-secondary btn-sm" type="button" onClick={loadAvailabilityDebug}>Check availability</button>
            {availabilityDebug && (
              <dl className="debug-details">
                <div><dt>Status</dt><dd>{String(availabilityDebug.visible ? 'visible' : 'hidden')}</dd></div>
                <div><dt>Reason</dt><dd>{String(availabilityDebug.reason)}</dd></div>
                <div><dt>Objectives</dt><dd>{JSON.stringify(availabilityDebug.objective_references ?? [])}</dd></div>
                <div><dt>Completion criteria</dt><dd>{String(availabilityDebug.completion_criteria ?? '')}</dd></div>
                <div><dt>Hidden tests</dt><dd>{String(availabilityDebug.hidden_tests_present ? 'present' : 'none')}</dd></div>
              </dl>
            )}
          </section>
        )}
      </main>
      {/* Deliberately outside <main> and rendered in every state, including with a
          form open: the exact wording of a criterion is as useful while writing the
          exercise prompt as it is while deciding which exercise to write. */}
      <ObjectivesReferencePanel
        moduleTitle={panelModuleTitle}
        objectives={panelObjectives}
        activeKind={activeTab}
        activeKindLabel={TABS.find((t) => t.kind === activeTab)?.label ?? activeTab}
        // Mode only exists while a pair-coding form is open; without it the
        // navigator rule would flag criteria a driver exercise handles fine.
        activeMode={showForm && activeTab === 'pair_coding' ? pairForm.mode : null}
        open={panelOpen}
        onToggleOpen={() => setPanelOpen((v) => !v)}
        width={panelWidth}
        onResize={(delta) => setPanelWidth(clampPanelWidth(panelWidthStartRef.current - delta))}
        onResizeStart={() => { panelWidthStartRef.current = panelWidth; }}
      />
      </div>
    </div>
  );
}
