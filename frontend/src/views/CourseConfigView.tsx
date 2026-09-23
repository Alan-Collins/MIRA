import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { DragEvent, FormEvent } from 'react';
import { ConfirmDeleteModal } from '../components/ConfirmDeleteModal';
import { DebugJsonModal } from '../components/manager/DebugJsonModal';
import { ModuleReviewPanel } from '../components/manager/ModuleReviewPanel';
import { Tooltip } from '../components/Tooltip';
import { TargetingIndicator } from '../components/TargetingIndicator';
import { criterionState, objectiveTargetingState } from '../lib/criterionTargeting';
import { renderMarkdown } from '../lib/markdown';
import { getToken, authedFetch } from '../lib/auth';
import {
  formatDateRangeCompact,
  formatDateTime,
  isoToLocalInput,
  localInputToIso,
} from '../lib/datetime';
import { sortModulesBySection } from '../lib/moduleOrder';
import { restoreRemovedCriteria } from '../lib/restoreCriteria';
import { objectiveSaveNotice } from './objectiveSaveNotice';
import { navigate } from '../lib/navigate';
import { fetchSelectableImages, type RunnerImageSummary } from '../lib/runnerImages';
import { NotebookParseError, ipynbToMarkdown } from '../lib/notebook';
import { slugify } from '../lib/slugify';
import {
  VERB_OPTIONS,
  inferVerb,
  normalizeVerb,
  syncVerbToLabel,
  verbShortLabel,
  type Verb,
} from '../lib/verbs';
import { VerbBadge } from '../components/VerbBadge';
import {
  AssignmentFields,
  EMPTY_ASSIGNMENT_FORM,
  assignmentFormToPayload,
  assignmentToForm,
  unreadableDates,
  type AssignmentFormState,
} from '../components/manager/AssignmentFields';
import { objectivesToMarkdown } from '../lib/objectiveMarkdown';

type CourseRun = {
  id: number;
  run_uid: string;
  template_id: number | null;
  slug: string;
  title: string;
  starts_at: string | null;
  ends_at: string | null;
  timezone: string;
  published: boolean;
  published_at: string | null;
  created_at: string;
  updated_at: string;
};

type CourseSection = {
  id: number;
  section_uid: string;
  course_run_id: number;
  slug: string;
  title: string;
  position: number;
  created_at: string;
  updated_at: string;
  language: string;
  // Default sandbox image for exercises authored under this section; null = the
  // deployment default. Copied down at save like `language`.
  runner_image_id: number | null;
};

type CourseModule = {
  id: number;
  module_uid: string;
  course_run_id: number;
  section_id: number;
  slug: string;
  title: string;
  position: number;
  starts_at: string | null;
  ends_at: string | null;
  created_at: string;
  updated_at: string;
  language: string | null;
  // null = inherit the section's image.
  runner_image_id: number | null;
};

type CourseMaterial = {
  id: number;
  material_uid: string;
  course_run_id: number;
  module_id: number | null;
  slug: string;
  title: string;
  content_type: 'markdown' | 'text';
  body: string;
  status: string;
  available_from: string | null;
  available_until: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

type AssignmentDigestSection = {
  heading: string;
  treatment: 'verbatim' | 'summarize';
  content: string;
};

type AssignmentDigest = {
  digest_uid: string;
  assignment_id: number;
  target: 'prompt' | 'solution';
  overview: string;
  assessed_objective_slugs: string[];
  sections: AssignmentDigestSection[];
  status: 'draft' | 'approved' | 'flagged';
  audit_log_id: number | null;
  created_at: string;
  updated_at: string;
  // The assignment text changed after this digest was built.
  stale?: boolean;
};

type CourseAssignment = {
  id: number;
  assignment_uid: string;
  course_run_id: number;
  module_id: number | null;
  slug: string;
  title: string;
  prompt_body: string;
  solution_body: string | null;
  status: string;
  release_at: string | null;
  due_at: string | null;
  solution_visible_from: string | null;
  pre_due_help_policy: string;
  post_due_help_policy: string;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  synopsis: string;
  aliases: string[];
};

type CourseObjective = {
  id: number;
  objective_uid: string;
  course_run_id: number;
  module_id: number | null;
  slug: string;
  label: string;
  description: string | null;
  source: string;
  status: string;
  practice_excluded: boolean;
  created_at: string;
  updated_at: string;
};

type CoverageEntry = {
  objective: CourseObjective;
  covered: boolean;
  practice_excluded: boolean;
  // `partly_covered` = an exercise targets the objective but leaves a mastery criterion
  // untargeted, so it can never be fully mastered. Blocks publishing like `needs_attention`.
  status: 'covered' | 'partly_covered' | 'excluded' | 'needs_attention';
  targeting_exercises: Array<{ id: number; title: string; kind: string }>;
  // The objective's mastery criteria, inlined by the coverage payload. The panel
  // itself loads criteria lazily per expanded objective; these are what let the
  // "Copy as Markdown" button render the whole module without a fetch per row.
  criteria?: MasteryCriterion[];
  // Criteria of a covered objective targeted by no active exercise (a mastery
  // blocker surfaced as a non-blocking warning). Absent on payloads without criteria.
  untargeted_criteria?: Array<{ criterion_uid: string; label: string }>;
};

type CourseCoverage = {
  objectives: CoverageEntry[];
  ready: boolean;
  // Number of partly-covered objectives (>=1 untargeted criterion), for the summary line.
  criteria_gap_count?: number;
  published: boolean;
  published_at: string | null;
};

// Mirrors BLOCKING_COVERAGE_STATUSES in `course/routes.py`, which owns the rule the
// backend enforces on publish; the UI only has to agree with it about which rows are
// holding a module back.
function blocksPublish(entry: CoverageEntry): boolean {
  return entry.status === 'needs_attention' || entry.status === 'partly_covered';
}

// Provenance stamped on an objective/criterion that came from a manager seed.
type SeedOrigin = {
  seed_id: string;
  original_label: string | null;
  rewritten: boolean;
  reason: string | null;
};

// `criterion_uid` is present only for a criterion that already exists (the objective
// edit form loads it and sends it straight back). It is the criterion's identity
// everywhere else in MIRA — exercises target criteria by uid — so round-tripping it is
// what lets the backend edit a criterion in place instead of re-minting the whole
// objective's rubric whenever one label changes. Candidate criteria have no uid yet.
type CriterionPayload = {
  criterion_uid?: string;
  label: string;
  verb?: Verb;
  seed_origin?: SeedOrigin | null;
};

type CriterionWarning = { code: string; message: string };

type ObjectiveCandidate = {
  id: number;
  candidate_uid: string;
  course_run_id: number;
  module_id: number | null;
  material_id: number | null;
  slug: string;
  label: string;
  description: string | null;
  criteria: CriterionPayload[];
  // Advisory lint warnings, parallel to `criteria` (one list per criterion).
  // Server-authoritative; refreshed on every candidate fetch/save.
  criterion_warnings?: CriterionWarning[][];
  source_material_slugs: string[];
  rationale: string | null;
  status: string;
  approved_objective_id: number | null;
  audit_log_id: number | null;
  created_at: string;
  updated_at: string;
  seed_origin?: SeedOrigin | null;
};

type ReconciliationFinding = {
  kind: 'instructor_objective_unsupported' | 'added_by_llm' | 'merged' | 'seed_unsupported';
  instructor_label: string | null;
  unified_slug: string | null;
  note: string;
  audit_log_id?: number | null;
};

type MasteryCriterion = {
  id: number;
  criterion_uid: string;
  objective_id: number;
  position: number;
  label: string;
  verb: Verb;
  created_at: string;
  updated_at: string;
};

type MaterialSummarySpan = {
  span_uid: string;
  source_material_slug: string | null;
  start_quote: string;
  end_quote: string;
  span_start: number;
  span_end: number;
  method: string;
  score: number;
  excerpt: string;
};

type MaterialSummary = {
  id: number;
  summary_uid: string;
  objective_id: number;
  criterion_id: number | null;
  summary_body: string;
  source_material_id: number;
  source_material_slug: string | null;
  source_anchor: string | null;
  support_status: 'supported' | 'weak' | 'unsupported';
  status: 'draft' | 'approved' | 'flagged';
  audit_log_id: number | null;
  spans?: MaterialSummarySpan[];
  created_at: string;
  updated_at: string;
};

type ObjectiveSummariesGroup = {
  id: number;
  slug: string;
  label: string;
  status: string;
  criteria: MasteryCriterion[];
  summaries: MaterialSummary[];
};

type ModuleSummariesResponse = {
  module: CourseModule;
  objectives: ObjectiveSummariesGroup[];
};

type CourseDetail = {
  run: CourseRun;
  sections: CourseSection[];
  modules: CourseModule[];
  materials: CourseMaterial[];
  assignments: CourseAssignment[];
  assignment_digests?: Record<string, AssignmentDigest[]>;
  objectives: CourseObjective[];
  objective_candidates?: ObjectiveCandidate[];
  coverage?: CourseCoverage;
};

type DeleteTarget =
  | { kind: 'module'; id: number; label: string }
  | { kind: 'material'; id: number; label: string }
  | { kind: 'assignment'; id: number; label: string }
  | { kind: 'objective'; id: number; label: string }
  // The run itself. It has no id in the URL — every other course route is keyed by
  // slug — so `slug` carries the identity and `id` is unused.
  | { kind: 'course run'; slug: string; label: string };

type DebugItem<T> = {
  record: T;
  visible: boolean;
  reason: string;
  solution_visible?: boolean;
  solution_locked_reason?: string | null;
};

type DebugVisibility = {
  at: string;
  materials: DebugItem<Partial<CourseMaterial>>[];
  assignments: DebugItem<Partial<CourseAssignment>>[];
};

type CandidateDebug = {
  candidate: ObjectiveCandidate;
  audit_log: {
    status: string;
    rendered_prompt: string | null;
    input_json: unknown;
    output_config_json: unknown;
    raw_output: string | null;
    parsed_output_json: unknown;
    validation_error: string | null;
  } | null;
};

type CandidateEditableField = 'label' | 'slug' | 'description' | 'rationale' | 'source_material_slugs';

type CandidatePatch = Partial<Pick<
  ObjectiveCandidate,
  'slug' | 'label' | 'description' | 'rationale' | 'source_material_slugs' | 'criteria'
>>;

type CandidateFieldEdit = {
  candidateId: number;
  field: CandidateEditableField;
} | null;

type CandidateCriterionEdit = {
  candidateId: number;
  index: number;
  isNew: boolean;
} | null;

type MentorToolPreview = {
  at: string;
  initial_learning_brief_preview?: {
    states: Array<{
      objective_id: number;
      objective_label: string | null;
      objective_slug: string | null;
      current_status: string;
      trend: string;
    }>;
  };
  course_context: {
    course_run?: { slug: string; title: string };
    materials: Array<{ slug?: string; title?: string; module_slug?: string | null }>;
    assignments: Array<{ slug?: string; title?: string; due_at?: string | null; release_at?: string | null; visible?: boolean; solution_visible?: boolean; lock_reason?: string | null }>;
    withheld_content_summary?: string;
  };
  assignment_context?: {
    slug: string;
    title: string;
    solution_body: string | null;
    solution_locked_reason: string | null;
    withheld_content: Array<{ field: string; reason: string | null }>;
  };
};

type TabKey =
  | 'materials'
  | 'assignments'
  | 'objectives'
  | 'candidates'
  | 'summaries'
  | 'readiness'
  | 'review';

const TABS: Array<{ key: TabKey; label: string }> = [
  { key: 'materials', label: 'Materials' },
  { key: 'assignments', label: 'Assignments' },
  { key: 'objectives', label: 'Approved objectives' },
  { key: 'candidates', label: 'Candidate objectives' },
  { key: 'summaries', label: 'Summary browser' },
  { key: 'readiness', label: 'Publish readiness' },
  { key: 'review', label: 'AI review' },
];

function detectLocalTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York';
  } catch {
    return 'America/New_York';
  }
}

function supportedTimezones(): string[] {
  // Intl.supportedValuesOf is widely available in evergreen browsers (Chrome 99+,
  // Firefox 93+, Safari 15.4+). Fall back to the local zone if unavailable.
  type IntlExt = typeof Intl & { supportedValuesOf?: (key: string) => string[] };
  const ext = Intl as IntlExt;
  if (typeof ext.supportedValuesOf === 'function') {
    return ext.supportedValuesOf('timeZone');
  }
  return [detectLocalTimezone()];
}

const TIMEZONES = supportedTimezones();
const DEFAULT_TIMEZONE = detectLocalTimezone();
const MATERIAL_FILE_ACCEPT = '.md,.markdown,.txt,.ipynb,text/plain,text/markdown,application/x-ipynb+json';
const MATERIAL_FILE_EXTENSIONS = new Set(['.md', '.markdown', '.txt', '.ipynb']);

const EMPTY_COURSE_FORM = { title: '', timezone: DEFAULT_TIMEZONE };
// language '' = inherit the section's language.
const EMPTY_MODULE_MODAL = { title: '', position: 0, starts_at: '', ends_at: '', section_id: 0, language: '' };
const EMPTY_MATERIAL = {
  title: '',
  content_type: 'markdown' as 'markdown' | 'text',
  body: '',
  status: 'available',
  available_from: '',
  available_until: '',
};
const EMPTY_OBJECTIVE = {
  label: '',
  description: '',
};

const EMPTY_OBJECTIVE_CRITERIA: CriterionPayload[] = [{ label: '' }];

const CANDIDATE_FIELD_LABELS: Record<CandidateEditableField, string> = {
  label: 'Label',
  slug: 'Slug',
  description: 'Description',
  rationale: 'Rationale',
  source_material_slugs: 'Sources',
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

function jsonBody<T extends Record<string, unknown>>(value: T): string {
  const cleaned: Record<string, unknown> = {};
  for (const [key, raw] of Object.entries(value)) {
    cleaned[key] = raw === '' ? null : raw;
  }
  return JSON.stringify(cleaned);
}

async function errorDetail(resp: Response): Promise<string | null> {
  try {
    const body = await resp.json();
    const detail = (body as { detail?: unknown })?.detail;
    return typeof detail === 'string' ? detail : null;
  } catch {
    return null;
  }
}

async function fetchCourses(): Promise<CourseRun[]> {
  const resp = await authedFetch('/courses', { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load courses (${resp.status})`);
  return resp.json();
}

async function fetchCourse(slug: string): Promise<CourseDetail> {
  const resp = await authedFetch(`/courses/${slug}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load course (${resp.status})`);
  return resp.json();
}

function FieldId({ label, value }: { label: string; value: string | number | null }) {
  return <span className="course-id">{label}: {value ?? 'none'}</span>;
}

function AssignmentDigestPanel({
  assignment,
  digests,
  indexing,
  objectiveLabels,
  onIndex,
  onApprove,
  onDelete,
}: {
  assignment: CourseAssignment;
  digests: AssignmentDigest[];
  indexing: boolean;
  // Objective slug -> label. Digests reference objectives by slug (the
  // LLM-facing identifier); managers only ever see the label.
  objectiveLabels: Map<string, string>;
  onIndex: () => void;
  onApprove: (digestUid: string) => void;
  onDelete: (digestUid: string) => void;
}) {
  const hasSolution = Boolean(assignment.solution_body && assignment.solution_body.trim());
  const rows = Array.isArray(digests) ? digests : [];
  return (
    <div className="assignment-digest">
      <div className="assignment-digest__toolbar">
        <button type="button" className="btn-secondary btn-sm" disabled={indexing} onClick={onIndex}>
          {indexing
            ? 'Indexing…'
            : rows.length > 0
              ? 'Re-index for mentor'
              : 'Index for mentor'}
        </button>
        <span className="muted">
          Builds the mentor-facing digest (background summarised, task wording kept verbatim
          {hasSolution ? ', plus the solution' : ''}).
        </span>
      </div>
      {rows.some((d) => d.stale) && (
        <p className="assignment-digest__stale">
          Out of date: built from earlier text. The mentor still uses it until you re-index.
        </p>
      )}
      {rows.length === 0 ? (
        <p className="empty-state">Not yet indexed — the mentor receives the raw assignment body.</p>
      ) : (
        rows.map((digest) => (
          <div key={digest.digest_uid} className="assignment-digest__card">
            <div className="assignment-digest__head">
              <span className={`badge badge--${digest.target === 'prompt' ? 'active' : 'draft'}`}>
                {digest.target}
              </span>
              <span className={`badge badge--${digest.status === 'approved' ? 'finished' : 'in-progress'}`}>
                {digest.status}
              </span>
              {digest.assessed_objective_slugs.length > 0 && (
                <span className="muted">
                  assesses:{' '}
                  {digest.assessed_objective_slugs
                    .map((slug) => objectiveLabels.get(slug) ?? slug)
                    .join(', ')}
                </span>
              )}
              <span className="assignment-digest__actions">
                {digest.status !== 'approved' && (
                  <button type="button" className="btn-secondary btn-sm" onClick={() => onApprove(digest.digest_uid)}>
                    Approve
                  </button>
                )}
                <button type="button" className="btn-danger btn-sm" onClick={() => onDelete(digest.digest_uid)}>
                  Delete
                </button>
              </span>
            </div>
            <p className="assignment-digest__overview">{digest.overview}</p>
            <ul className="assignment-digest__sections">
              {digest.sections.map((section, idx) => (
                <li key={idx} className={`digest-section digest-section--${section.treatment}`}>
                  <div className="digest-section__head">
                    <strong>{section.heading || '(untitled)'}</strong>
                    <span className={`badge badge--${section.treatment === 'verbatim' ? 'finished' : 'draft'}`}>
                      {section.treatment}
                    </span>
                  </div>
                  <p className="digest-section__content">{section.content}</p>
                </li>
              ))}
            </ul>
          </div>
        ))
      )}
    </div>
  );
}

function candidateFieldValue(candidate: ObjectiveCandidate, field: CandidateEditableField): string {
  if (field === 'source_material_slugs') return candidate.source_material_slugs.join('\n');
  return String(candidate[field] ?? '');
}

function parseSourceSlugs(value: string): string[] {
  return value
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function fileExtension(name: string): string {
  const lastDot = name.lastIndexOf('.');
  return lastDot === -1 ? '' : name.slice(lastDot).toLowerCase();
}

function materialTitleFromFilename(name: string): string {
  const basename = name.split(/[\\/]/).pop() ?? name;
  const lastDot = basename.lastIndexOf('.');
  return (lastDot === -1 ? basename : basename.slice(0, lastDot)).trim();
}

function isSupportedMaterialFile(file: File): boolean {
  return MATERIAL_FILE_EXTENSIONS.has(fileExtension(file.name));
}

function hasDraggedFiles(event: DragEvent<HTMLElement>): boolean {
  return Array.from(event.dataTransfer.types).includes('Files');
}

async function readFileText(file: File): Promise<string> {
  if (typeof file.text === 'function') {
    return file.text();
  }
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file);
  });
}

const RECONCILIATION_BADGE_TEXT: Record<ReconciliationFinding['kind'], string> = {
  added_by_llm: 'Added by LLM',
  instructor_objective_unsupported: 'Instructor: support weak',
  merged: 'Merged',
  seed_unsupported: 'Seed: unsupported by material',
};

// Pretty-print the audit output: prefer the parsed object, fall back to parsing the raw
// string (which can be malformed on validation errors), else show it verbatim.
function prettyDebugJson(auditLog: CandidateDebug['audit_log']): string {
  if (auditLog?.parsed_output_json != null) {
    return JSON.stringify(auditLog.parsed_output_json, null, 2);
  }
  const raw = auditLog?.raw_output;
  if (typeof raw === 'string') {
    try {
      return JSON.stringify(JSON.parse(raw), null, 2);
    } catch {
      return raw;
    }
  }
  return 'No output';
}

// Render the structured extraction output as a readable markdown document for the
// audit-debug markdown view. Defensive: parsed_output_json is untyped and may be partial.
function buildExtractionMarkdown(parsed: unknown): string {
  if (!parsed || typeof parsed !== 'object') return '_No structured output._';
  const p = parsed as Record<string, unknown>;
  const lines: string[] = [];

  const objectives = Array.isArray(p.objectives) ? p.objectives : [];
  if (objectives.length > 0) {
    lines.push('# Extracted objectives', '');
    for (const objRaw of objectives) {
      const o = (objRaw ?? {}) as Record<string, unknown>;
      const label = typeof o.label === 'string' ? o.label : '(untitled)';
      const slug = typeof o.slug === 'string' ? o.slug : '';
      lines.push(`## ${label}${slug ? ` \`${slug}\`` : ''}`);
      if (typeof o.description === 'string' && o.description.trim()) {
        lines.push('', o.description.trim());
      }
      if (typeof o.rationale === 'string' && o.rationale.trim()) {
        lines.push('', `**Rationale:** ${o.rationale.trim()}`);
      }
      const criteria = Array.isArray(o.criteria) ? o.criteria : [];
      if (criteria.length > 0) {
        lines.push('');
        for (const cRaw of criteria) {
          const c = (cRaw ?? {}) as Record<string, unknown>;
          const cl = typeof c.label === 'string' ? c.label : '';
          const verb = typeof c.verb === 'string' ? c.verb : undefined;
          lines.push(`- **${verbShortLabel(verb)}** — ${cl}`);
        }
      }
      lines.push('');
    }
  }

  const reconciliation = Array.isArray(p.reconciliation) ? p.reconciliation : [];
  if (reconciliation.length > 0) {
    lines.push('# Reconciliation findings', '');
    for (const fRaw of reconciliation) {
      const f = (fRaw ?? {}) as Record<string, unknown>;
      const kind = typeof f.kind === 'string' ? f.kind : '';
      const badge = RECONCILIATION_BADGE_TEXT[kind as ReconciliationFinding['kind']] ?? kind;
      const head = [`**${badge}**`];
      if (typeof f.instructor_label === 'string' && f.instructor_label) {
        head.push(`_${f.instructor_label}_`);
      }
      if (typeof f.unified_slug === 'string' && f.unified_slug) {
        head.push(`→ \`${f.unified_slug}\``);
      }
      const note = typeof f.note === 'string' ? f.note : '';
      lines.push(`- ${head.join(' ')}${note ? ` — ${note}` : ''}`);
    }
    lines.push('');
  }

  return lines.length > 0 ? lines.join('\n') : '_No structured output._';
}

// The whole reconciliation entry rendered as markdown for the badge's hover tooltip,
// so the manager can see which objective the flag concerns, not just the bare note.
function buildFindingMarkdown(finding: ReconciliationFinding): string {
  const badge = RECONCILIATION_BADGE_TEXT[finding.kind] ?? finding.kind;
  const lines = [`**${badge}**`, ''];
  // Each fact is its own paragraph: a single newline is a soft wrap in standard
  // markdown, so consecutive lines would render as one run-on line.
  if (finding.instructor_label) {
    lines.push(`**Instructor objective:** ${finding.instructor_label}`, '');
  }
  if (finding.unified_slug) {
    lines.push(`**Placed under:** \`${finding.unified_slug}\``, '');
  }
  if (finding.note) lines.push(finding.note);
  return lines.join('\n');
}

function ReconciliationBadge({ finding }: { finding: ReconciliationFinding }) {
  return (
    <Tooltip
      content={
        <span
          className="reconciliation-tooltip"
          dangerouslySetInnerHTML={{ __html: renderMarkdown(buildFindingMarkdown(finding)) }}
        />
      }
    >
      <span
        className={`reconciliation-badge reconciliation-badge--${finding.kind}`}
        aria-label={`Reconciliation finding: ${RECONCILIATION_BADGE_TEXT[finding.kind]}`}
      >
        {RECONCILIATION_BADGE_TEXT[finding.kind]}
      </span>
    </Tooltip>
  );
}

function CriterionEditor({
  criteria,
  onChange,
}: {
  criteria: CriterionPayload[];
  onChange: (next: CriterionPayload[]) => void;
}) {
  function setLabel(index: number, label: string) {
    onChange(
      criteria.map((c, i) =>
        (i === index ? { ...c, label, verb: syncVerbToLabel(c.label, c.verb, label) } : c),
      ),
    );
  }
  function setVerb(index: number, verb: Verb) {
    onChange(criteria.map((c, i) => (i === index ? { ...c, verb } : c)));
  }
  function addRow() {
    if (criteria.length >= 10) return;
    onChange([...criteria, { label: '', verb: 'literal' }]);
  }
  function removeRow(index: number) {
    onChange(criteria.filter((_, i) => i !== index));
  }
  function move(index: number, delta: -1 | 1) {
    const target = index + delta;
    if (target < 0 || target >= criteria.length) return;
    const next = criteria.slice();
    const tmp = next[index];
    next[index] = next[target];
    next[target] = tmp;
    onChange(next);
  }
  return (
    <div className="criterion-editor">
      <span className="criterion-editor__header">Mastery criteria (1–10)</span>
      {criteria.map((c, index) => (
        <div key={index} className="criterion-editor__row">
          <label>
            Criterion
            <input value={c.label} onChange={(e) => setLabel(index, e.target.value)} />
          </label>
          <label className="criterion-editor__verb">
            Verb
            <select value={normalizeVerb(c.verb)} onChange={(e) => setVerb(index, e.target.value as Verb)}>
              {VERB_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </label>
          <div className="criterion-editor__row-actions">
            <button type="button" className="btn-secondary btn-sm" aria-label="Move criterion up" disabled={index === 0} onClick={() => move(index, -1)}>↑</button>
            <button type="button" className="btn-secondary btn-sm" aria-label="Move criterion down" disabled={index === criteria.length - 1} onClick={() => move(index, 1)}>↓</button>
            <button type="button" className="btn-secondary btn-sm" aria-label="Remove criterion" disabled={criteria.length <= 1} onClick={() => removeRow(index)}>Remove</button>
          </div>
        </div>
      ))}
      <button type="button" className="btn-secondary btn-sm" onClick={addRow} disabled={criteria.length >= 10}>
        Add criterion
      </button>
    </div>
  );
}

type SeedObjectiveDraft = { label: string; description: string; criteria: string[] };
type SeedsDraft = { objectives: SeedObjectiveDraft[]; criteria: string[] };
const EMPTY_SEEDS_DRAFT: SeedsDraft = { objectives: [], criteria: [] };

type SeedsResponse = {
  objectives: Array<{ label: string; description: string | null; criteria: Array<{ label: string }> }>;
  criteria: Array<{ label: string }>;
};

function seedsToDraft(data: SeedsResponse): SeedsDraft {
  return {
    objectives: data.objectives.map((o) => ({
      label: o.label,
      description: o.description ?? '',
      criteria: o.criteria.map((c) => c.label),
    })),
    criteria: data.criteria.map((c) => c.label),
  };
}

function draftToSeedsBody(draft: SeedsDraft) {
  return {
    objectives: draft.objectives
      .filter((o) => o.label.trim())
      .map((o) => ({
        label: o.label.trim(),
        description: o.description.trim() || null,
        criteria: o.criteria.map((c) => c.trim()).filter(Boolean),
      })),
    criteria: draft.criteria.map((c) => c.trim()).filter(Boolean),
  };
}

function StringListEditor({
  label,
  items,
  placeholder,
  onChange,
}: {
  label: string;
  items: string[];
  placeholder?: string;
  onChange: (next: string[]) => void;
}) {
  return (
    <div className="seed-list">
      {items.map((item, index) => (
        <div key={index} className="seed-list__row">
          <input
            aria-label={`${label} ${index + 1}`}
            value={item}
            placeholder={placeholder}
            onChange={(e) => onChange(items.map((v, j) => (j === index ? e.target.value : v)))}
          />
          <button
            type="button"
            className="btn-secondary btn-sm"
            aria-label={`Remove ${label} ${index + 1}`}
            onClick={() => onChange(items.filter((_, j) => j !== index))}
          >
            Remove
          </button>
        </div>
      ))}
      <button type="button" className="btn-secondary btn-sm" onClick={() => onChange([...items, ''])}>
        Add {label}
      </button>
    </div>
  );
}

function SeedEditor({
  draft,
  onChange,
  onSave,
  onReload,
  onOpen,
  saving,
  message,
}: {
  draft: SeedsDraft;
  onChange: (next: SeedsDraft) => void;
  onSave: () => void;
  onReload: () => void;
  onOpen: () => void;
  saving: boolean;
  message: string | null;
}) {
  function setObjective(index: number, patch: Partial<SeedObjectiveDraft>) {
    onChange({
      ...draft,
      objectives: draft.objectives.map((o, j) => (j === index ? { ...o, ...patch } : o)),
    });
  }
  return (
    <details
      className="seed-editor"
      onToggle={(e) => {
        if ((e.currentTarget as HTMLDetailsElement).open) onOpen();
      }}
    >
      <summary>Must-cover seeds (optional)</summary>
      <p className="seed-editor__hint">
        Objectives and criteria the extractor <strong>must include</strong>. Leave an objective's
        criteria empty to let the extractor author them; add unparented criteria for it to place.
        The extractor may reword or split a seed to fit the rubric, and flags anything the material
        doesn't teach.
      </p>
      {draft.objectives.map((obj, index) => (
        <div key={index} className="seed-editor__objective">
          <div className="seed-editor__objective-head">
            <label>
              Objective
              <input
                aria-label={`Seed objective ${index + 1} label`}
                value={obj.label}
                onChange={(e) => setObjective(index, { label: e.target.value })}
              />
            </label>
            <button
              type="button"
              className="btn-secondary btn-sm"
              aria-label={`Remove seed objective ${index + 1}`}
              onClick={() =>
                onChange({ ...draft, objectives: draft.objectives.filter((_, j) => j !== index) })
              }
            >
              Remove objective
            </button>
          </div>
          <label>
            Description (optional)
            <input
              aria-label={`Seed objective ${index + 1} description`}
              value={obj.description}
              onChange={(e) => setObjective(index, { description: e.target.value })}
            />
          </label>
          <StringListEditor
            label="criterion"
            items={obj.criteria}
            placeholder="Leave empty for the extractor to author criteria"
            onChange={(criteria) => setObjective(index, { criteria })}
          />
        </div>
      ))}
      <button
        type="button"
        className="btn-secondary btn-sm"
        onClick={() =>
          onChange({
            ...draft,
            objectives: [...draft.objectives, { label: '', description: '', criteria: [] }],
          })
        }
      >
        Add seed objective
      </button>
      <div className="seed-editor__unparented">
        <span className="criterion-editor__header">Unparented criteria</span>
        <StringListEditor
          label="unparented criterion"
          items={draft.criteria}
          onChange={(criteria) => onChange({ ...draft, criteria })}
        />
      </div>
      <div className="seed-editor__actions">
        <button type="button" className="btn-primary btn-sm" disabled={saving} onClick={onSave}>
          {saving ? 'Saving…' : 'Save seeds'}
        </button>
        <button type="button" className="btn-secondary btn-sm" disabled={saving} onClick={onReload}>
          Reload
        </button>
        {message && <span className="seed-editor__message">{message}</span>}
      </div>
    </details>
  );
}

function SeedProvenance({
  origin,
  expanded,
  onToggle,
  onRevert,
}: {
  origin: SeedOrigin;
  expanded: boolean;
  onToggle: () => void;
  onRevert?: () => void;
}) {
  const canRevert = origin.rewritten && !!origin.original_label && !!onRevert;
  return (
    <span className="seed-provenance">
      <button
        type="button"
        className={`seed-chip${origin.rewritten ? ' seed-chip--edited' : ''}`}
        aria-expanded={expanded}
        aria-label={origin.rewritten ? 'Seeded — edited from your wording' : 'Seeded'}
        onClick={onToggle}
      >
        {origin.rewritten ? 'seeded · edited' : 'seeded'}
      </button>
      {expanded && (
        <div className="seed-provenance__detail">
          {origin.rewritten && origin.original_label ? (
            <>
              <p className="seed-provenance__label">Your wording:</p>
              <p className="seed-provenance__orig">{origin.original_label}</p>
              {origin.reason && <p className="seed-provenance__reason">{origin.reason}</p>}
              {canRevert && (
                <button type="button" className="btn-secondary btn-sm" onClick={onRevert}>
                  Revert to my wording
                </button>
              )}
            </>
          ) : (
            <p className="seed-provenance__reason">Used exactly as you wrote it.</p>
          )}
        </div>
      )}
    </span>
  );
}

export function CourseConfigView() {
  const [courses, setCourses] = useState<CourseRun[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [detail, setDetail] = useState<CourseDetail | null>(null);
  const [runnerImages, setRunnerImages] = useState<RunnerImageSummary[]>([]);
  const [coverage, setCoverage] = useState<CourseCoverage | null>(null);
  const [publishError, setPublishError] = useState<string | null>(null);

  const [selectedModuleId, setSelectedModuleId] = useState<number | null>(null);
  // null = show every section's modules; otherwise the Modules pane is scoped to
  // this section (parallels how modules scope materials/objectives).
  const [sectionFilterId, setSectionFilterId] = useState<number | null>(null);
  // Distinct from "no selection" (selectedModuleId === null): true means the
  // synthetic "Unassigned objectives" group is selected in the Modules pane.
  const [unassignedSelected, setUnassignedSelected] = useState(false);
  const [activeTab, setActiveTab] = useState<TabKey>('materials');

  const [showAddCourseModal, setShowAddCourseModal] = useState(false);
  const [courseForm, setCourseForm] = useState(EMPTY_COURSE_FORM);

  const [newSectionTitle, setNewSectionTitle] = useState('');
  const [newSectionLanguage, setNewSectionLanguage] = useState('python');
  const [showAddModuleModal, setShowAddModuleModal] = useState(false);
  const [moduleForm, setModuleForm] = useState(EMPTY_MODULE_MODAL);
  const [editingModule, setEditingModule] = useState<CourseModule | null>(null);
  const [editModuleForm, setEditModuleForm] = useState({ title: '', slug: '', starts_at: '', ends_at: '', language: '' });

  const [showDebugPanel, setShowDebugPanel] = useState(false);

  const [materialForm, setMaterialForm] = useState(EMPTY_MATERIAL);
  const [isMaterialDropActive, setIsMaterialDropActive] = useState(false);
  const [assignmentForm, setAssignmentForm] = useState<AssignmentFormState>(EMPTY_ASSIGNMENT_FORM);
  const [editingAssignment, setEditingAssignment] = useState<CourseAssignment | null>(null);
  const [editAssignmentForm, setEditAssignmentForm] = useState<AssignmentFormState>(EMPTY_ASSIGNMENT_FORM);
  // Set after a save changed text the mentor's index was built from.
  const [reindexPrompt, setReindexPrompt] = useState<CourseAssignment | null>(null);
  const [indexingAssignmentSlugs, setIndexingAssignmentSlugs] = useState<Set<string>>(new Set());
  const [objectiveForm, setObjectiveForm] = useState(EMPTY_OBJECTIVE);
  const [objectiveCriteria, setObjectiveCriteria] = useState<CriterionPayload[]>(EMPTY_OBJECTIVE_CRITERIA);

  const [editingObjective, setEditingObjective] = useState<CourseObjective | null>(null);
  const [editingCriteria, setEditingCriteria] = useState<CriterionPayload[]>([]);
  const [expandedObjectiveId, setExpandedObjectiveId] = useState<number | null>(null);
  const [objectivesCopied, setObjectivesCopied] = useState(false);
  const [expandedCriteria, setExpandedCriteria] = useState<Record<number, MasteryCriterion[]>>({});
  const [loadingCriteriaId, setLoadingCriteriaId] = useState<number | null>(null);

  const [candidateDebug, setCandidateDebug] = useState<CandidateDebug | null>(null);
  const [debugView, setDebugView] = useState<'json' | 'markdown'>('json');
  const [reconciliationFindings, setReconciliationFindings] = useState<ReconciliationFinding[]>([]);
  const [candidateFieldEdit, setCandidateFieldEdit] = useState<CandidateFieldEdit>(null);
  const [candidateFieldDraft, setCandidateFieldDraft] = useState('');
  const [candidateCriterionEdit, setCandidateCriterionEdit] = useState<CandidateCriterionEdit>(null);
  const [candidateCriterionDraft, setCandidateCriterionDraft] =
    useState<CriterionPayload>({ label: '' });
  // Which criterion warning badges are expanded, keyed `${candidateId}:${index}`.
  const [expandedCriterionWarnings, setExpandedCriterionWarnings] = useState<Set<string>>(
    () => new Set(),
  );
  // Which seed-provenance chips are expanded, keyed `${candidateId}:obj` / `${candidateId}:crit:${i}`.
  const [expandedSeedProvenance, setExpandedSeedProvenance] = useState<Set<string>>(() => new Set());
  const [seedsDraft, setSeedsDraft] = useState<SeedsDraft>(EMPTY_SEEDS_DRAFT);
  const [seedsSaving, setSeedsSaving] = useState(false);
  const [seedsMessage, setSeedsMessage] = useState<string | null>(null);

  const [debugAt, setDebugAt] = useState('2026-05-10T12:00:00+00:00');
  const [debug, setDebug] = useState<DebugVisibility | null>(null);
  const [mentorPreviewUserId, setMentorPreviewUserId] = useState('');
  const [mentorPreviewAssignment, setMentorPreviewAssignment] = useState('');
  const [mentorPreview, setMentorPreview] = useState<MentorToolPreview | null>(null);

  const [moduleSummaries, setModuleSummaries] = useState<Record<string, ModuleSummariesResponse>>({});
  const [summaryFilter, setSummaryFilter] = useState({ objective_slug: '', criterion_id: '', flagged_only: false });
  const [editingSummaryUid, setEditingSummaryUid] = useState<string | null>(null);
  const [editingSummaryBody, setEditingSummaryBody] = useState('');
  const [pendingForceModule, setPendingForceModule] = useState<{ module: CourseModule; existingCount: number } | null>(null);
  const [extractingModuleIds, setExtractingModuleIds] = useState<Set<number>>(() => new Set());
  const extractingModuleIdsRef = useRef<Set<number>>(new Set());
  const [pendingExtractionRerun, setPendingExtractionRerun] =
    useState<{ module: CourseModule; existingCount: number } | null>(null);
  const [runningExtractionModule, setRunningExtractionModule] = useState<CourseModule | null>(null);
  const [indexingModuleIds, setIndexingModuleIds] = useState<Set<number>>(() => new Set());
  const indexingModuleIdsRef = useRef<Set<number>>(new Set());
  const [runningIndexingModule, setRunningIndexingModule] = useState<CourseModule | null>(null);

  const [pendingDelete, setPendingDelete] = useState<DeleteTarget | null>(null);
  const [pendingDeleteCounts, setPendingDeleteCounts] = useState<Record<string, number> | null>(null);

  const [pendingCandidateReject, setPendingCandidateReject] = useState<ObjectiveCandidate | null>(null);
  const [pendingBulkCandidateAction, setPendingBulkCandidateAction] = useState<
    { action: 'approve' | 'reject'; candidates: ObjectiveCandidate[] } | null
  >(null);

  const [pendingBulkSummaryAction, setPendingBulkSummaryAction] = useState<
    { action: 'approve' | 'delete'; uids: string[] } | null
  >(null);
  const [summaryDetail, setSummaryDetail] = useState<
    | {
        summary: MaterialSummary;
        objectiveLabel: string;
        objectiveSlug: string;
        criterion: MasteryCriterion | null;
      }
    | null
  >(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  // Set after an objective save that deleted a criterion some exercise was targeting.
  // Not an error — the prune is the correct outcome — but the manager has to be told,
  // because an exercise can come out of it targeting nothing at all.
  const [pruneNotice, setPruneNotice] = useState<string | null>(null);
  // The criteria as they were when the edit form opened. Diffing the submitted rows
  // against these is what identifies a *deletion*, as opposed to a rewording — the
  // form itself cannot tell them apart once a row is gone.
  const [loadedCriteria, setLoadedCriteria] = useState<MasteryCriterion[]>([]);
  const [pendingCriteriaDelete, setPendingCriteriaDelete] = useState<
    MasteryCriterion[] | null
  >(null);
  const [pendingCriteriaImpact, setPendingCriteriaImpact] = useState<
    Record<string, number> | null
  >(null);

  // Selectable sandbox images for the section/module pickers. Declared before
  // loadCourses so this request is deterministically the page's first, and
  // best-effort: a failed fetch leaves the pickers offering only the default
  // rather than blocking the whole course-configuration page.
  useEffect(() => {
    let cancelled = false;
    fetchSelectableImages()
      .then((list) => { if (!cancelled) setRunnerImages(list); })
      .catch(() => { /* pickers fall back to the default image */ });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    loadCourses();
  }, []);

  // Clear the loaded detail when no course is selected. Adjusting state during
  // render is React's recommended alternative to a setState-in-effect reset.
  const [prevSelectedSlug, setPrevSelectedSlug] = useState(selectedSlug);
  if (selectedSlug !== prevSelectedSlug) {
    setPrevSelectedSlug(selectedSlug);
    if (!selectedSlug) {
      setDetail(null);
      setSelectedModuleId(null);
      setUnassignedSelected(false);
    }
  }

  useEffect(() => {
    if (!selectedSlug) return;
    loadDetail(selectedSlug);
    // loadDetail is a stable component-scoped loader; re-run only on slug change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedSlug]);

  // Reset the (lazily loaded) seed draft when the module or tab changes so stale
  // seeds from another module never show. Seeds are fetched when the manager
  // expands the panel. Adjusting state during render avoids a setState effect.
  const seedResetKey = `${selectedModuleId} ${activeTab}`;
  const [prevSeedResetKey, setPrevSeedResetKey] = useState(seedResetKey);
  if (seedResetKey !== prevSeedResetKey) {
    setPrevSeedResetKey(seedResetKey);
    setSeedsDraft(EMPTY_SEEDS_DRAFT);
    setSeedsMessage(null);
  }

  async function loadCourses() {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCourses();
      setCourses(data);
      // Auto-select the first course run; the manager UI is single-tenant for now.
      if (data.length > 0) {
        setSelectedSlug((prev) => prev && data.some((c) => c.slug === prev) ? prev : data[0].slug);
      } else {
        setSelectedSlug(null);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function publishCourse() {
    if (!selectedSlug) return;
    setPublishError(null);
    const resp = await authedFetch(`/courses/${selectedSlug}/publish`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (resp.status === 409) {
      const body = await resp.json();
      const slugs: string[] = (body?.detail?.objectives ?? []).map(
        (o: { label?: string; slug: string }) => o.label || o.slug,
      );
      setPublishError(
        `Cannot publish: ${slugs.length} objective(s) need an exercise or must be excluded — ${slugs.join(', ')}.`,
      );
      return;
    }
    if (!resp.ok) {
      setPublishError(`Publish failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function setObjectiveExcluded(objective: CourseObjective, excluded: boolean) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/objectives/${objective.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({ practice_excluded: excluded }),
    });
    if (!resp.ok) {
      setError(`Update objective failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function loadDetail(slug: string) {
    try {
      const fresh = await fetchCourse(slug);
      setDetail(fresh);
      setCoverage(fresh.coverage ?? null);
      // Keep the currently-selected module if it still exists; otherwise clear.
      setSelectedModuleId((prev) =>
        prev && fresh.modules.some((m) => m.id === prev) ? prev : null,
      );
      // Drop a section scope whose section was deleted.
      setSectionFilterId((prev) =>
        prev && fresh.sections.some((s) => s.id === prev) ? prev : null,
      );
      if ((fresh.objective_candidates ?? []).length > 0) {
        await loadReconciliationFindings(slug);
      } else {
        setReconciliationFindings([]);
      }
    } catch (e) {
      setError((e as Error).message);
      setDetail(null);
    }
  }

  async function loadReconciliationFindings(slug: string) {
    try {
      const resp = await authedFetch(`/courses/${slug}/objective-candidates/findings`, {
        headers: authHeaders(),
      });
      if (!resp || !resp.ok) {
        setReconciliationFindings([]);
        return;
      }
      const data = (await resp.json()) as ReconciliationFinding[];
      setReconciliationFindings(Array.isArray(data) ? data : []);
    } catch {
      setReconciliationFindings([]);
    }
  }

  // The whole module as markdown, for pasting into a design doc, a message to a
  // colleague, or an LLM chat while sketching exercises. Sourced from coverage
  // (which inlines every objective's criteria) so it does not need the per-row
  // criteria fetch that expanding a row triggers; a row already expanded uses its
  // freshly-fetched list in preference.
  async function copyModuleObjectives() {
    if (!selectedModule) return;
    const payload = moduleObjectives.map((o) => {
      const entry = coverageByObjectiveId.get(o.id);
      const covered = entry?.covered ?? false;
      const excluded = entry?.practice_excluded ?? false;
      const untargeted = entry?.untargeted_criteria;
      const criteria = [...(expandedCriteria[o.id] ?? entry?.criteria ?? [])].sort(
        (a, b) => a.position - b.position,
      );
      return {
        label: o.label,
        state: objectiveTargetingState(covered, untargeted, criteria.length, excluded),
        criteria: criteria.map((c) => ({
          label: c.label,
          verb: c.verb,
          state: criterionState(covered, untargeted, c.criterion_uid, excluded),
        })),
      };
    });
    try {
      await navigator.clipboard?.writeText(
        objectivesToMarkdown(selectedModule.title, payload),
      );
      setObjectivesCopied(true);
      setTimeout(() => setObjectivesCopied(false), 1500);
    } catch {
      // Clipboard blocked — say nothing rather than claim a copy that didn't happen.
    }
  }

  async function toggleObjectiveExpand(objective: CourseObjective) {
    if (expandedObjectiveId === objective.id) {
      setExpandedObjectiveId(null);
      return;
    }
    setExpandedObjectiveId(objective.id);
    if (expandedCriteria[objective.id] !== undefined || !selectedSlug) return;
    setLoadingCriteriaId(objective.id);
    try {
      const resp = await authedFetch(
        `/courses/${selectedSlug}/objectives/${objective.id}/criteria`,
        { headers: authHeaders() },
      );
      if (resp.ok) {
        const rows = (await resp.json()) as MasteryCriterion[];
        setExpandedCriteria((prev) => ({ ...prev, [objective.id]: rows }));
      }
    } catch {
      // Leave uncached so a later expand retries.
    } finally {
      setLoadingCriteriaId(null);
    }
  }

  async function beginEditObjective(objective: CourseObjective) {
    setEditingObjective(objective);
    setLoadedCriteria([]);
    if (!selectedSlug) {
      setEditingCriteria([{ label: '' }]);
      return;
    }
    try {
      const resp = await authedFetch(
        `/courses/${selectedSlug}/objectives/${objective.id}/criteria`,
        { headers: authHeaders() },
      );
      if (resp.ok) {
        const rows = (await resp.json()) as MasteryCriterion[];
        setLoadedCriteria(rows);
        if (rows.length === 0) {
          setEditingCriteria([{ label: '' }]);
        } else {
          setEditingCriteria(
            rows.map((r) => ({
              criterion_uid: r.criterion_uid,
              label: r.label,
              verb: normalizeVerb(r.verb),
            })),
          );
        }
        return;
      }
    } catch {
      // fall through
    }
    setEditingCriteria([{ label: '' }]);
  }

  async function submitCourse(e: FormEvent) {
    e.preventDefault();
    const slug = slugify(courseForm.title);
    if (!slug) {
      setError('Title must contain at least one letter or number.');
      return;
    }
    const resp = await authedFetch('/courses', {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({ slug, title: courseForm.title, timezone: courseForm.timezone }),
    });
    if (!resp.ok) {
      setError(`Create course failed (${resp.status}) — title may collide with an existing course.`);
      return;
    }
    const created: CourseRun = await resp.json();
    setCourseForm(EMPTY_COURSE_FORM);
    setShowAddCourseModal(false);
    setSelectedSlug(created.slug);
    await loadCourses();
  }

  async function submitModule(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug) return;
    const slug = slugify(moduleForm.title);
    if (!slug) {
      setError('Module title must contain at least one letter or number.');
      return;
    }
    const sectionId = moduleForm.section_id || detail?.sections?.[0]?.id;
    if (!sectionId) {
      setError('Create a section first — every module must belong to a section.');
      return;
    }
    const tz = detail?.run.timezone ?? DEFAULT_TIMEZONE;
    const resp = await authedFetch(`/courses/${selectedSlug}/modules`, {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({
        section_id: sectionId,
        slug,
        title: moduleForm.title,
        position: moduleForm.position,
        starts_at: localInputToIso(moduleForm.starts_at, tz),
        ends_at: localInputToIso(moduleForm.ends_at, tz),
        language: moduleForm.language || null,
      }),
    });
    if (!resp.ok) {
      setError(`Add module failed (${resp.status}) — title may collide with an existing module.`);
      return;
    }
    const created: CourseModule = await resp.json();
    setModuleForm(EMPTY_MODULE_MODAL);
    setShowAddModuleModal(false);
    await loadDetail(selectedSlug);
    setSelectedModuleId(created.id);
    setUnassignedSelected(false);
  }

  async function createSection(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug) return;
    const title = newSectionTitle.trim();
    const slug = slugify(title);
    if (!slug) {
      setError('Section title must contain at least one letter or number.');
      return;
    }
    const resp = await authedFetch(`/courses/${selectedSlug}/sections`, {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ slug, title, position: detail?.sections?.length ?? 0, language: newSectionLanguage }),
    });
    if (!resp.ok) {
      setError(`Add section failed (${resp.status}) — title may collide with an existing section.`);
      return;
    }
    setNewSectionTitle('');
    setNewSectionLanguage('python');
    await loadDetail(selectedSlug);
  }

  async function changeSectionLanguage(section: CourseSection, language: string) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/sections/${section.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({ language }),
    });
    if (!resp.ok) {
      setError(`Set section language failed (${resp.status}).`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function changeSectionImage(section: CourseSection, imageId: number | null) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/sections/${section.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      // Explicit null, not an omitted key: the section is being set *back* to
      // the deployment default, which an absent field would not express.
      body: JSON.stringify({ runner_image_id: imageId }),
    });
    if (!resp.ok) {
      setError(`Set section image failed (${resp.status}).`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function renameSection(section: CourseSection) {
    const title = window.prompt('Rename section', section.title);
    if (title === null) return;
    const trimmed = title.trim();
    if (!trimmed || !selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/sections/${section.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({ title: trimmed }),
    });
    if (!resp.ok) {
      setError(`Rename section failed (${resp.status}).`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function deleteSection(section: CourseSection) {
    if (!selectedSlug) return;
    const memberCount = detail?.modules.filter((m) => m.section_id === section.id).length ?? 0;
    const warning =
      memberCount > 0
        ? `Delete section "${section.title}"? This also deletes its ${memberCount} module(s) and all their content.`
        : `Delete section "${section.title}"?`;
    if (!window.confirm(warning)) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/sections/${section.id}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Delete section failed (${resp.status}).`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function moveSection(section: CourseSection, dir: 'up' | 'down') {
    if (!selectedSlug || !detail) return;
    const ordered = [...detail.sections].sort((a, b) => a.position - b.position);
    const idx = ordered.findIndex((s) => s.id === section.id);
    const swap = dir === 'up' ? idx - 1 : idx + 1;
    if (idx < 0 || swap < 0 || swap >= ordered.length) return;
    [ordered[idx], ordered[swap]] = [ordered[swap], ordered[idx]];
    const resp = await authedFetch(`/courses/${selectedSlug}/sections/reorder`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({ section_ids: ordered.map((s) => s.id) }),
    });
    if (!resp.ok) {
      setError(`Reorder sections failed (${resp.status}).`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  function openEditModule(module: CourseModule) {
    const tz = detail?.run.timezone ?? DEFAULT_TIMEZONE;
    setEditingModule(module);
    setEditModuleForm({
      title: module.title,
      slug: module.slug,
      starts_at: isoToLocalInput(module.starts_at, tz),
      ends_at: isoToLocalInput(module.ends_at, tz),
      language: module.language ?? '',
    });
  }

  async function submitEditModule(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug || !editingModule) return;
    const slug = slugify(editModuleForm.slug);
    if (!slug) {
      setError('Module slug must contain at least one letter or number.');
      return;
    }
    const tz = detail?.run.timezone ?? DEFAULT_TIMEZONE;
    const resp = await authedFetch(`/courses/${selectedSlug}/modules/${editingModule.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({
        title: editModuleForm.title,
        slug,
        starts_at: localInputToIso(editModuleForm.starts_at, tz),
        ends_at: localInputToIso(editModuleForm.ends_at, tz),
        language: editModuleForm.language || null,
      }),
    });
    if (!resp.ok) {
      const detail = await errorDetail(resp);
      setError(detail ?? `Edit module failed (${resp.status})`);
      return;
    }
    setEditingModule(null);
    await loadDetail(selectedSlug);
  }

  async function swapModulePositions(a: CourseModule, b: CourseModule) {
    if (!selectedSlug) return;
    const updates = [
      { id: a.id, position: b.position },
      { id: b.id, position: a.position },
    ];
    for (const u of updates) {
      const resp = await authedFetch(`/courses/${selectedSlug}/modules/${u.id}`, {
        method: 'PUT',
        headers: authHeaders(),
        body: JSON.stringify({ position: u.position }),
      });
      if (!resp.ok) {
        setError(`Reorder module failed (${resp.status})`);
        return;
      }
    }
    await loadDetail(selectedSlug);
  }

  async function moveModule(module: CourseModule, direction: 'up' | 'down') {
    if (!detail) return;
    // `position` is scoped to the section, so a module only ever trades places
    // with a sibling in the same section — swapping across a boundary would
    // scramble both sections' orders.
    const ordered = sortModulesBySection(
      detail.modules.filter((m) => m.section_id === module.section_id),
      detail.sections,
    );
    const index = ordered.findIndex((m) => m.id === module.id);
    if (index === -1) return;
    const targetIndex = direction === 'up' ? index - 1 : index + 1;
    if (targetIndex < 0 || targetIndex >= ordered.length) return;
    await swapModulePositions(module, ordered[targetIndex]);
  }

  async function submitMaterial(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug || !selectedModuleId) return;
    const slug = slugify(materialForm.title);
    if (!slug) {
      setError('Material title must contain at least one letter or number.');
      return;
    }
    const resp = await authedFetch(`/courses/${selectedSlug}/materials`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({ ...materialForm, slug, module_id: selectedModuleId }),
    });
    if (!resp.ok) {
      setError(`Add material failed (${resp.status}) — title may collide with an existing material.`);
      return;
    }
    setMaterialForm(EMPTY_MATERIAL);
    await loadDetail(selectedSlug);
  }

  async function submitAssignment(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug || !selectedModuleId) return;
    const slug = slugify(assignmentForm.title);
    if (!slug) {
      setError('Assignment title must contain at least one letter or number.');
      return;
    }
    const resp = await authedFetch(`/courses/${selectedSlug}/assignments`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({
        ...assignmentFormToPayload(assignmentForm, detail?.run.timezone ?? DEFAULT_TIMEZONE),
        slug,
        module_id: selectedModuleId,
      }),
    });
    if (!resp.ok) {
      const detail = await errorDetail(resp);
      setError(
        detail
          ? `Add assignment failed (${resp.status}): ${detail}`
          : `Add assignment failed (${resp.status}) — title may collide with an existing assignment.`,
      );
      return;
    }
    setAssignmentForm(EMPTY_ASSIGNMENT_FORM);
    await loadDetail(selectedSlug);
  }

  function openEditAssignment(assignment: CourseAssignment) {
    setEditingAssignment(assignment);
    const promptDigest = (assignmentDigests[assignment.slug] ?? []).find((d) => d.target === 'prompt');
    setEditAssignmentForm(
      assignmentToForm(assignment, detail?.run.timezone ?? DEFAULT_TIMEZONE, promptDigest?.overview ?? ''),
    );
  }

  async function submitEditAssignment(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug || !editingAssignment) return;
    // The slug is the mentor's handle on the assignment, so a retitle keeps it.
    const resp = await authedFetch(`/courses/${selectedSlug}/assignments/${editingAssignment.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: jsonBody(assignmentFormToPayload(editAssignmentForm, detail?.run.timezone ?? DEFAULT_TIMEZONE)),
    });
    if (!resp.ok) {
      const detail = await errorDetail(resp);
      setError(`Save assignment failed (${resp.status})${detail ? `: ${detail}` : '.'}`);
      return;
    }
    const saved = (await resp.json()) as CourseAssignment & { index_stale?: boolean };
    setEditingAssignment(null);
    if (saved.index_stale) setReindexPrompt(editingAssignment);
    await loadDetail(selectedSlug);
  }

  async function indexAssignment(assignment: CourseAssignment) {
    if (!selectedSlug) return;
    setIndexingAssignmentSlugs((prev) => new Set(prev).add(assignment.slug));
    try {
      const resp = await authedFetch(
        `/courses/${selectedSlug}/assignments/${assignment.slug}/index`,
        { method: 'POST', headers: authHeaders() },
      );
      if (!resp.ok) {
        setError(`Index assignment failed (${resp.status})`);
        return;
      }
      await loadDetail(selectedSlug);
    } finally {
      setIndexingAssignmentSlugs((prev) => {
        const next = new Set(prev);
        next.delete(assignment.slug);
        return next;
      });
    }
  }

  async function patchAssignmentDigest(
    digestUid: string,
    body: Partial<Pick<AssignmentDigest, 'status' | 'overview' | 'sections' | 'assessed_objective_slugs'>>,
  ) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/assignment-digests/${digestUid}`, {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      setError(`Update digest failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function deleteAssignmentDigest(digestUid: string) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/assignment-digests/${digestUid}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Delete digest failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function submitObjective(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug || !selectedModuleId) return;
    const slug = slugify(objectiveForm.label);
    if (!slug) {
      setError('Objective label must contain at least one letter or number.');
      return;
    }
    const criteria = objectiveCriteria
      .map((c) => ({ label: c.label.trim(), verb: normalizeVerb(c.verb) }))
      .filter((c) => c.label.length > 0);
    if (criteria.length === 0) {
      setError('An objective needs at least one mastery criterion — it is the rubric the objective is graded against.');
      return;
    }
    const resp = await authedFetch(`/courses/${selectedSlug}/objectives`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({ ...objectiveForm, slug, module_id: selectedModuleId, criteria }),
    });
    if (!resp.ok) {
      setError(`Add objective failed (${resp.status}) — label may collide with an existing objective.`);
      return;
    }
    setObjectiveForm(EMPTY_OBJECTIVE);
    setObjectiveCriteria(EMPTY_OBJECTIVE_CRITERIA);
    await loadDetail(selectedSlug);
  }

  /** Open the confirmation for a set of criteria about to be deleted, and fill in what
   *  it will cost. The dialog opens immediately with the counts pending, so a slow or
   *  failed impact call delays the numbers rather than the question. */
  async function requestCriteriaDeleteConfirmation(
    objectiveId: number,
    dropped: MasteryCriterion[],
  ) {
    setPendingCriteriaDelete(dropped);
    setPendingCriteriaImpact(null);
    if (!selectedSlug) return;
    const query = dropped
      .map((c) => `criterion_uids=${encodeURIComponent(c.criterion_uid)}`)
      .join('&');
    try {
      const resp = await authedFetch(
        `/courses/${selectedSlug}/objectives/${objectiveId}/criteria-delete-impact?${query}`,
        { headers: authHeaders() },
      );
      if (!resp.ok) return;
      const impact = (await resp.json()) as {
        students: number;
        exercises: number;
        unlinked_exercises: number;
        unlinked_exercise_titles: string[];
      };
      // Keyed by the sentence fragment the modal renders after the count, so each line
      // reads as a consequence rather than a bare noun.
      const counts: Record<string, number> = {
        'students’ recorded evidence for it (deleted for good)': impact.students,
        'exercises that target it (their targeting is updated)': impact.exercises,
      };
      if (impact.unlinked_exercises > 0) {
        counts[
          `exercises left targeting nothing on this objective: ${impact.unlinked_exercise_titles.join(', ')}`
        ] = impact.unlinked_exercises;
      }
      setPendingCriteriaImpact(counts);
    } catch {
      // Leave the counts pending — the question still stands without them.
    }
  }

  async function saveObjective({ confirmed = false }: { confirmed?: boolean } = {}) {
    if (!selectedSlug || !editingObjective) return;
    const submittedCriteria = editingCriteria
      .map((c) => ({
        // Omitted entirely for a criterion added in this edit, which is how the
        // backend tells "update this one" from "create a new one".
        ...(c.criterion_uid ? { criterion_uid: c.criterion_uid } : {}),
        label: c.label.trim(),
        verb: normalizeVerb(c.verb),
      }))
      .filter((c) => c.label.length > 0);
    if (submittedCriteria.length === 0) {
      setError('An objective needs at least one mastery criterion — it is the rubric the objective is graded against.');
      return;
    }
    // Saving is where a removed row actually becomes a deletion — and a deletion takes
    // the students' evidence with it and can leave an exercise targeting nothing.
    // Irreversible and invisible from the form, so ask first, with real numbers.
    const dropped = loadedCriteria.filter(
      (c) => !submittedCriteria.some((s) => s.criterion_uid === c.criterion_uid),
    );
    if (dropped.length > 0 && !confirmed) {
      await requestCriteriaDeleteConfirmation(editingObjective.id, dropped);
      return;
    }
    setPendingCriteriaDelete(null);
    setPendingCriteriaImpact(null);
    const resp = await authedFetch(`/courses/${selectedSlug}/objectives/${editingObjective.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({
        module_id: editingObjective.module_id,
        slug: editingObjective.slug,
        label: editingObjective.label,
        description: editingObjective.description,
        source: editingObjective.source,
        status: editingObjective.status,
        criteria: submittedCriteria,
      }),
    });
    if (!resp.ok) {
      setError(`Save objective failed (${resp.status})`);
      return;
    }
    setPruneNotice(objectiveSaveNotice(await resp.json().catch(() => null)));
    const savedId = editingObjective.id;
    setEditingObjective(null);
    setEditingCriteria([]);
    setExpandedCriteria((prev) => {
      const next = { ...prev };
      delete next[savedId];
      return next;
    });
    await loadDetail(selectedSlug);
  }

  function markExtractionStarted(moduleId: number): boolean {
    if (extractingModuleIdsRef.current.has(moduleId)) return false;
    const next = new Set(extractingModuleIdsRef.current);
    next.add(moduleId);
    extractingModuleIdsRef.current = next;
    setExtractingModuleIds(next);
    return true;
  }

  function markExtractionFinished(moduleId: number) {
    const next = new Set(extractingModuleIdsRef.current);
    next.delete(moduleId);
    extractingModuleIdsRef.current = next;
    setExtractingModuleIds(next);
  }

  function requestObjectiveExtraction(module: CourseModule) {
    if (extractingModuleIdsRef.current.has(module.id)) {
      setRunningExtractionModule(module);
      return;
    }
    const existingCount = (detail?.objective_candidates ?? []).filter(
      (candidate) => candidate.module_id === module.id,
    ).length;
    if (existingCount > 0) {
      setPendingExtractionRerun({ module, existingCount });
      return;
    }
    void triggerExtraction(module);
  }

  async function triggerExtraction(module: CourseModule) {
    if (!selectedSlug) return;
    if (!markExtractionStarted(module.id)) {
      setRunningExtractionModule(module);
      return;
    }
    setError(null);
    try {
      const resp = await authedFetch(`/courses/${selectedSlug}/modules/${module.id}/objective-extraction`, {
        method: 'POST',
        headers: authHeaders(),
      });
      if (resp.status === 409) {
        setRunningExtractionModule(module);
        return;
      }
      if (!resp.ok) {
        setError(`Objective extraction failed (${resp.status})`);
        return;
      }
      await resp.json();
      await loadDetail(selectedSlug);
      setActiveTab('candidates');
    } catch (e) {
      setError(`Objective extraction failed: ${(e as Error).message}`);
    } finally {
      markExtractionFinished(module.id);
    }
  }

  function moduleObjectivesReady(module: CourseModule): boolean {
    if (!detail) return false;
    const moduleObjectives = detail.objectives.filter(
      (o) => o.module_id === module.id && o.status === 'approved',
    );
    if (moduleObjectives.length === 0) return false;
    const group = moduleSummaries[module.slug];
    if (!group) return true;
    return moduleObjectives.every((o) => {
      const found = group.objectives.find((og) => og.id === o.id);
      if (!found) return true;
      return found.criteria.length >= 1;
    });
  }

  async function loadModuleSummaries(module: CourseModule) {
    if (!selectedSlug) return;
    try {
      const resp = await authedFetch(`/courses/${selectedSlug}/modules/${module.slug}/summaries`, {
        headers: authHeaders(),
      });
      if (!resp.ok) return;
      const data = (await resp.json()) as ModuleSummariesResponse;
      setModuleSummaries((prev) => ({ ...prev, [module.slug]: data }));
    } catch {
      // ignored
    }
  }

  function markIndexingStarted(moduleId: number): boolean {
    if (indexingModuleIdsRef.current.has(moduleId)) return false;
    const next = new Set(indexingModuleIdsRef.current);
    next.add(moduleId);
    indexingModuleIdsRef.current = next;
    setIndexingModuleIds(next);
    return true;
  }

  function markIndexingFinished(moduleId: number) {
    const next = new Set(indexingModuleIdsRef.current);
    next.delete(moduleId);
    indexingModuleIdsRef.current = next;
    setIndexingModuleIds(next);
  }

  async function triggerIndexing(module: CourseModule, force = false) {
    if (!selectedSlug) return;
    if (indexingModuleIdsRef.current.has(module.id)) {
      setRunningIndexingModule(module);
      return;
    }
    if (!markIndexingStarted(module.id)) {
      setRunningIndexingModule(module);
      return;
    }
    try {
      const qs = force ? '?force=true' : '';
      const resp = await authedFetch(`/courses/${selectedSlug}/modules/${module.slug}/material-indexing${qs}`, {
        method: 'POST',
        headers: authHeaders(),
      });
      if (resp.status === 409) {
        const data = await resp.json().catch(() => ({}));
        const detailResp = (data as { detail?: { already_running?: boolean; force_required?: boolean; existing_summary_count?: number } }).detail;
        if (detailResp?.already_running) {
          setRunningIndexingModule(module);
          return;
        }
        setPendingForceModule({ module, existingCount: detailResp?.existing_summary_count ?? 0 });
        return;
      }
      if (!resp.ok) {
        setError(`Material indexing failed (${resp.status})`);
        return;
      }
      await resp.json();
      setPendingForceModule(null);
      await loadModuleSummaries(module);
    } finally {
      markIndexingFinished(module.id);
    }
  }

  async function reindexObjective(objectiveSlug: string, module: CourseModule) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/objectives/${objectiveSlug}/reindex`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Reindex objective failed (${resp.status})`);
      return;
    }
    await resp.json();
    await loadModuleSummaries(module);
  }

  async function patchSummary(summaryUid: string, body: Partial<Pick<MaterialSummary, 'summary_body' | 'source_anchor' | 'support_status' | 'status'>>) {
    if (!selectedSlug) return null;
    const resp = await authedFetch(`/courses/${selectedSlug}/summaries/${summaryUid}`, {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      setError(`Update summary failed (${resp.status})`);
      return null;
    }
    return (await resp.json()) as MaterialSummary;
  }

  async function saveSummaryEdit(module: CourseModule) {
    if (!editingSummaryUid) return;
    const trimmed = editingSummaryBody.trim();
    if (trimmed.length === 0) {
      setEditingSummaryUid(null);
      return;
    }
    await patchSummary(editingSummaryUid, { summary_body: trimmed });
    setEditingSummaryUid(null);
    setEditingSummaryBody('');
    await loadModuleSummaries(module);
  }

  async function approveSummary(summaryUid: string, module: CourseModule) {
    await patchSummary(summaryUid, { status: 'approved' });
    await loadModuleSummaries(module);
  }

  async function deleteSummary(summaryUid: string, module: CourseModule) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/summaries/${summaryUid}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Delete summary failed (${resp.status})`);
      return;
    }
    await loadModuleSummaries(module);
  }

  async function deleteSpan(summaryUid: string, spanUid: string, module: CourseModule) {
    if (!selectedSlug) return;
    const resp = await authedFetch(
      `/courses/${selectedSlug}/summaries/${summaryUid}/spans/${spanUid}`,
      { method: 'DELETE', headers: authHeaders() },
    );
    if (!resp.ok) {
      setError(`Delete span failed (${resp.status})`);
      return;
    }
    // Drop it from the open detail modal immediately, then refresh the list.
    setSummaryDetail((prev) =>
      prev && prev.summary.summary_uid === summaryUid
        ? {
            ...prev,
            summary: {
              ...prev.summary,
              spans: (prev.summary.spans ?? []).filter((s) => s.span_uid !== spanUid),
            },
          }
        : prev,
    );
    await loadModuleSummaries(module);
  }

  async function bulkApproveSummaries(uids: string[], module: CourseModule) {
    if (!selectedSlug || uids.length === 0) return;
    const results = await Promise.allSettled(
      uids.map((uid) =>
        authedFetch(`/courses/${selectedSlug}/summaries/${uid}`, {
          method: 'PATCH',
          headers: authHeaders(),
          body: JSON.stringify({ status: 'approved' }),
        }),
      ),
    );
    const failures = results.filter((r) => r.status === 'rejected' || (r.status === 'fulfilled' && !r.value.ok));
    if (failures.length > 0) setError(`Approve failed for ${failures.length} of ${uids.length} summaries`);
    await loadModuleSummaries(module);
  }

  async function bulkDeleteSummaries(uids: string[], module: CourseModule) {
    if (!selectedSlug || uids.length === 0) return;
    const results = await Promise.allSettled(
      uids.map((uid) =>
        authedFetch(`/courses/${selectedSlug}/summaries/${uid}`, {
          method: 'DELETE',
          headers: authHeaders(),
        }),
      ),
    );
    const failures = results.filter((r) => r.status === 'rejected' || (r.status === 'fulfilled' && !r.value.ok));
    if (failures.length > 0) setError(`Delete failed for ${failures.length} of ${uids.length} summaries`);
    await loadModuleSummaries(module);
  }

  async function requestDelete(target: DeleteTarget) {
    setPendingDelete(target);
    if (target.kind === 'course run') {
      setPendingDeleteCounts(null);
      const resp = await authedFetch(`/courses/${target.slug}/delete-impact`, {
        headers: authHeaders(),
      });
      setPendingDeleteCounts(resp.ok ? await resp.json() : {});
      return;
    }
    if (target.kind === 'module' && selectedSlug) {
      setPendingDeleteCounts(null);
      const resp = await authedFetch(`/courses/${selectedSlug}/modules/${target.id}/delete-impact`, {
        headers: authHeaders(),
      });
      setPendingDeleteCounts(resp.ok ? await resp.json() : {});
      return;
    }
    setPendingDeleteCounts({});
  }

  async function confirmDelete() {
    if (!pendingDelete || !selectedSlug) return;
    const target = pendingDelete;
    if (target.kind === 'course run') {
      const resp = await authedFetch(`/courses/${target.slug}`, {
        method: 'DELETE',
        headers: authHeaders(),
      });
      if (!resp.ok) {
        setError(`Delete failed (${resp.status})`);
        return;
      }
      setPendingDelete(null);
      setPendingDeleteCounts(null);
      // The selection is gone, not merely stale: clear it before reloading, or the
      // list refresh races a detail fetch for a run that no longer exists.
      setSelectedSlug(null);
      setDetail(null);
      await loadCourses();
      return;
    }
    let url: string;
    if (target.kind === 'module') {
      url = `/courses/${selectedSlug}/modules/${target.id}`;
    } else if (target.kind === 'material') {
      url = `/courses/${selectedSlug}/materials/${target.id}`;
    } else if (target.kind === 'assignment') {
      url = `/courses/${selectedSlug}/assignments/${target.id}`;
    } else {
      url = `/courses/${selectedSlug}/objectives/${target.id}`;
    }
    const resp = await authedFetch(url, { method: 'DELETE', headers: authHeaders() });
    if (!resp.ok) {
      setError(`Delete failed (${resp.status})`);
      return;
    }
    setPendingDelete(null);
    setPendingDeleteCounts(null);
    if (target.kind === 'module' && selectedModuleId === target.id) {
      setSelectedModuleId(null);
    }
    await loadDetail(selectedSlug);
  }

  function applyCandidateUpdate(updated: ObjectiveCandidate) {
    setDetail((current) => {
      if (!current) return current;
      const candidates = (current.objective_candidates ?? []).map((candidate) =>
        candidate.id === updated.id ? updated : candidate,
      );
      return { ...current, objective_candidates: candidates };
    });
    setCandidateDebug((current) =>
      current?.candidate.id === updated.id ? { ...current, candidate: updated } : current,
    );
  }

  async function saveCandidatePatch(candidate: ObjectiveCandidate, patch: CandidatePatch) {
    if (!selectedSlug) return null;
    setError(null);
    const resp = await authedFetch(`/courses/${selectedSlug}/objective-candidates/${candidate.id}`, {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify(patch),
    });
    if (!resp.ok) {
      setError(`Save candidate failed (${resp.status})`);
      return null;
    }
    const updated = (await resp.json()) as ObjectiveCandidate;
    applyCandidateUpdate(updated);
    return updated;
  }

  function beginCandidateFieldEdit(candidate: ObjectiveCandidate, field: CandidateEditableField) {
    if (candidate.status !== 'pending') return;
    setCandidateCriterionEdit(null);
    setCandidateFieldEdit({ candidateId: candidate.id, field });
    setCandidateFieldDraft(candidateFieldValue(candidate, field));
  }

  function cancelCandidateFieldEdit() {
    setCandidateFieldEdit(null);
    setCandidateFieldDraft('');
  }

  async function saveCandidateFieldEdit(candidate: ObjectiveCandidate) {
    if (!candidateFieldEdit || candidateFieldEdit.candidateId !== candidate.id) return;
    const field = candidateFieldEdit.field;
    const trimmed = candidateFieldDraft.trim();
    let patch: CandidatePatch;
    if (field === 'source_material_slugs') {
      patch = { source_material_slugs: parseSourceSlugs(candidateFieldDraft) };
    } else if (field === 'description' || field === 'rationale') {
      patch = { [field]: trimmed || null };
    } else {
      if (!trimmed) {
        setError(`${CANDIDATE_FIELD_LABELS[field]} must not be blank.`);
        return;
      }
      patch = { [field]: trimmed };
    }
    const updated = await saveCandidatePatch(candidate, patch);
    if (updated) cancelCandidateFieldEdit();
  }

  function beginCandidateCriterionEdit(
    candidate: ObjectiveCandidate,
    index: number,
    isNew = false,
  ) {
    if (candidate.status !== 'pending') return;
    const criterion = candidate.criteria[index] ?? { label: '' };
    setCandidateFieldEdit(null);
    setCandidateCriterionEdit({ candidateId: candidate.id, index, isNew });
    setCandidateCriterionDraft({
      label: criterion.label,
      verb: normalizeVerb(criterion.verb ?? (criterion.label ? inferVerb(criterion.label) : undefined)),
    });
  }

  function cancelCandidateCriterionEdit() {
    setCandidateCriterionEdit(null);
    setCandidateCriterionDraft({ label: '' });
  }

  function toggleCriterionWarnings(key: string) {
    setExpandedCriterionWarnings((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function toggleSeedProvenance(key: string) {
    setExpandedSeedProvenance((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  async function loadSeeds(slug: string, moduleId: number) {
    try {
      const resp = await authedFetch(`/courses/${slug}/modules/${moduleId}/objective-seeds`, {
        headers: authHeaders(),
      });
      if (!resp?.ok) return;
      setSeedsMessage(null);
      setSeedsDraft(seedsToDraft((await resp.json()) as SeedsResponse));
    } catch {
      // Advisory panel — a failed seeds load should never break the candidates view.
    }
  }

  async function saveSeeds() {
    if (!selectedSlug || !selectedModuleId) return;
    setSeedsSaving(true);
    setSeedsMessage(null);
    try {
      const resp = await authedFetch(
        `/courses/${selectedSlug}/modules/${selectedModuleId}/objective-seeds`,
        { method: 'PUT', headers: authHeaders(), body: JSON.stringify(draftToSeedsBody(seedsDraft)) },
      );
      if (!resp.ok) {
        setSeedsMessage(`Save failed (${resp.status})`);
        return;
      }
      setSeedsDraft(seedsToDraft((await resp.json()) as SeedsResponse));
      setSeedsMessage('Seeds saved.');
    } finally {
      setSeedsSaving(false);
    }
  }

  async function revertObjectiveToSeed(candidate: ObjectiveCandidate) {
    const original = candidate.seed_origin?.original_label;
    if (candidate.status !== 'pending' || !original) return;
    await saveCandidatePatch(candidate, { label: original });
  }

  async function revertCriterionToSeed(candidate: ObjectiveCandidate, index: number) {
    const original = candidate.criteria[index]?.seed_origin?.original_label;
    if (candidate.status !== 'pending' || !original) return;
    const criteria = candidate.criteria.map((c, j) =>
      j === index ? { ...c, label: original } : c,
    );
    await saveCandidatePatch(candidate, { criteria });
  }

  async function saveCandidateCriterionEdit(candidate: ObjectiveCandidate) {
    if (!candidateCriterionEdit || candidateCriterionEdit.candidateId !== candidate.id) return;
    const label = candidateCriterionDraft.label.trim();
    if (!label) {
      setError('Criterion label must not be blank.');
      return;
    }
    const verb = normalizeVerb(candidateCriterionDraft.verb);
    const criteria = candidate.criteria.slice();
    if (candidateCriterionEdit.index >= criteria.length) {
      criteria.push({ label, verb });
    } else {
      // Preserve any seed provenance on the edited criterion; update label + verb.
      criteria[candidateCriterionEdit.index] = {
        ...criteria[candidateCriterionEdit.index],
        label,
        verb,
      };
    }
    const updated = await saveCandidatePatch(candidate, { criteria });
    if (updated) cancelCandidateCriterionEdit();
  }

  async function deleteCandidateCriterion(candidate: ObjectiveCandidate, index: number) {
    const criteria = candidate.criteria.filter((_, criterionIndex) => criterionIndex !== index);
    const updated = await saveCandidatePatch(candidate, { criteria });
    if (updated && candidateCriterionEdit?.candidateId === candidate.id) {
      cancelCandidateCriterionEdit();
    }
  }

  async function candidateAction(candidate: ObjectiveCandidate, action: 'approve' | 'reject') {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/objective-candidates/${candidate.id}/${action}`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      const detail = await errorDetail(resp);
      setError(detail ?? `${action} candidate failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function bulkCandidateAction(
    candidates: ObjectiveCandidate[],
    action: 'approve' | 'reject',
  ) {
    if (!selectedSlug || candidates.length === 0) return;
    const results = await Promise.allSettled(
      candidates.map((c) =>
        authedFetch(`/courses/${selectedSlug}/objective-candidates/${c.id}/${action}`, {
          method: 'POST',
          headers: authHeaders(),
        }),
      ),
    );
    const failures = results.filter((r) => r.status === 'rejected' || (r.status === 'fulfilled' && !r.value.ok));
    if (failures.length > 0) {
      setError(`${action} failed for ${failures.length} of ${candidates.length} candidates`);
    }
    await loadDetail(selectedSlug);
  }

  async function viewCandidateDebug(candidate: ObjectiveCandidate) {
    if (!selectedSlug) return;
    const resp = await authedFetch(`/courses/${selectedSlug}/objective-candidates/${candidate.id}/debug`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Candidate debug failed (${resp.status})`);
      return;
    }
    setCandidateDebug(await resp.json());
  }

  async function refreshVisibility() {
    if (!selectedSlug) return;
    const resp = await authedFetch(
      `/courses/${selectedSlug}/debug/visibility?at=${encodeURIComponent(debugAt)}`,
      { headers: authHeaders() },
    );
    if (!resp.ok) {
      setError(`Visibility preview failed (${resp.status})`);
      return;
    }
    setDebug(await resp.json());
  }

  async function refreshMentorPreview() {
    if (!selectedSlug) return;
    const params = new URLSearchParams({ at: debugAt });
    if (mentorPreviewUserId.trim()) params.set('user_id', mentorPreviewUserId.trim());
    if (mentorPreviewAssignment.trim()) params.set('assignment_slug', mentorPreviewAssignment.trim());
    const resp = await authedFetch(`/courses/${selectedSlug}/debug/mentor-tools?${params.toString()}`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Mentor tool preview failed (${resp.status})`);
      return;
    }
    setMentorPreview(await resp.json());
  }

  async function handleMaterialFile(file: File | undefined) {
    if (!file) return;
    if (!isSupportedMaterialFile(file)) {
      setError(
        `Unsupported material file type: ${file.name}. Supported files are .md, .markdown, .txt, and .ipynb.`,
      );
      return;
    }

    setError(null);
    const raw = await readFileText(file);
    const extension = fileExtension(file.name);
    const derivedTitle = materialTitleFromFilename(file.name);

    if (extension === '.ipynb') {
      try {
        const body = ipynbToMarkdown(raw);
        setMaterialForm((f) => ({
          ...f,
          title: f.title.trim() ? f.title : derivedTitle,
          body,
          content_type: 'markdown',
        }));
      } catch (caught) {
        const message = caught instanceof NotebookParseError ? caught.message : String(caught);
        setError(`Could not parse notebook: ${message}`);
      }
      return;
    }

    setMaterialForm((f) => ({
      ...f,
      title: f.title.trim() ? f.title : derivedTitle,
      body: raw,
      content_type: extension === '.md' || extension === '.markdown' ? 'markdown' : 'text',
    }));
  }

  function handleMaterialDragEnter(event: DragEvent<HTMLElement>) {
    if (!hasDraggedFiles(event)) return;
    event.preventDefault();
    setIsMaterialDropActive(true);
  }

  function handleMaterialDragOver(event: DragEvent<HTMLElement>) {
    if (!hasDraggedFiles(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'copy';
    setIsMaterialDropActive(true);
  }

  function handleMaterialDragLeave(event: DragEvent<HTMLElement>) {
    const nextTarget = event.relatedTarget;
    if (nextTarget instanceof Node && event.currentTarget.contains(nextTarget)) return;
    setIsMaterialDropActive(false);
  }

  function handleMaterialDrop(event: DragEvent<HTMLElement>) {
    const file = event.dataTransfer.files?.[0];
    if (!file) return;
    event.preventDefault();
    setIsMaterialDropActive(false);
    void handleMaterialFile(file);
  }

  const orderedModules = useMemo(() => {
    if (!detail) return [];
    const modules =
      sectionFilterId == null
        ? detail.modules
        : detail.modules.filter((m) => m.section_id === sectionFilterId);
    return sortModulesBySection(modules, detail.sections);
  }, [detail, sectionFilterId]);

  const filterSection = useMemo(
    () => detail?.sections.find((s) => s.id === sectionFilterId) ?? null,
    [detail, sectionFilterId],
  );

  // A new module lands at the end of *its section* — positions are per-section,
  // so counting the whole run would leave gaps and duplicate ranks.
  const nextPositionInSection = useCallback(
    (sectionId: number | null | undefined) =>
      detail?.modules.filter((m) => m.section_id === sectionId).length ?? 0,
    [detail],
  );

  const selectedModule = useMemo(
    () => orderedModules.find((m) => m.id === selectedModuleId) ?? null,
    [orderedModules, selectedModuleId],
  );

  const moduleMaterials = useMemo(
    () => detail?.materials.filter((m) => m.module_id === selectedModuleId) ?? [],
    [detail, selectedModuleId],
  );
  const moduleAssignments = useMemo(
    () => detail?.assignments.filter((a) => a.module_id === selectedModuleId) ?? [],
    [detail, selectedModuleId],
  );
  const assignmentDigests = detail?.assignment_digests ?? {};
  const moduleObjectives = useMemo(
    () =>
      (detail?.objectives.filter((o) => o.module_id === selectedModuleId) ?? [])
        .slice()
        .sort((a, b) => a.id - b.id),
    [detail, selectedModuleId],
  );
  const moduleCandidates = useMemo(
    () =>
      (detail?.objective_candidates ?? []).filter(
        (c) => c.module_id === selectedModuleId && c.status === 'pending',
      ),
    [detail, selectedModuleId],
  );

  // Findings are course-wide but carry the extraction audit log they came from, and
  // each extraction run is per-module. Scope them to the selected module via the audit
  // logs of that module's candidates (any status — a finding still applies once its
  // candidate has been approved or rejected).
  const moduleFindings = useMemo(() => {
    const auditIds = new Set(
      (detail?.objective_candidates ?? [])
        .filter((c) => c.module_id === selectedModuleId && c.audit_log_id != null)
        .map((c) => c.audit_log_id as number),
    );
    return reconciliationFindings.filter(
      (f) => f.audit_log_id != null && auditIds.has(f.audit_log_id),
    );
  }, [detail, selectedModuleId, reconciliationFindings]);

  // Per-module publish-readiness, derived from course-wide coverage. A module (or
  // the synthetic "Unassigned" group) "needs attention" when any of its approved
  // objectives is neither fully covered by exercises nor excluded from practice.
  const coverageByModule = useMemo(() => {
    const map = new Map<number | null, CoverageEntry[]>();
    for (const entry of coverage?.objectives ?? []) {
      const key = entry.objective.module_id;
      const bucket = map.get(key);
      if (bucket) bucket.push(entry);
      else map.set(key, [entry]);
    }
    return map;
  }, [coverage]);

  // Coverage keyed by objective id, so the Approved objectives panel can color-code
  // each mastery criterion by whether an exercise targets it.
  const coverageByObjectiveId = useMemo(() => {
    const map = new Map<number, CoverageEntry>();
    for (const entry of coverage?.objectives ?? []) map.set(entry.objective.id, entry);
    return map;
  }, [coverage]);

  // Slug -> label for every approved objective in the run. Slugs are how the
  // pipelines reference objectives internally; the UI resolves them to labels.
  const objectiveLabelBySlug = useMemo(() => {
    const map = new Map<string, string>();
    for (const objective of detail?.objectives ?? []) map.set(objective.slug, objective.label);
    return map;
  }, [detail]);

  // Same idea for materials: summaries and spans cite their source by slug.
  const materialTitleBySlug = useMemo(() => {
    const map = new Map<string, string>();
    for (const material of detail?.materials ?? []) map.set(material.slug, material.title);
    return map;
  }, [detail]);

  // A material deleted since the summary was indexed has no title left to show.
  const materialTitle = useCallback(
    (slug: string | null) => (slug && materialTitleBySlug.get(slug)) || '—',
    [materialTitleBySlug],
  );

  const moduleNeedsAttention = useCallback(
    (moduleId: number | null) => (coverageByModule.get(moduleId) ?? []).some(blocksPublish),
    [coverageByModule],
  );

  const unassignedCoverage = coverageByModule.get(null) ?? [];
  const unassignedHasUnresolved = unassignedCoverage.some(blocksPublish);

  // Modules holding the course back, so the disabled Publish button can name them
  // instead of restating the rule.
  const unreadyModuleTitles = orderedModules
    .filter((m) => moduleNeedsAttention(m.id))
    .map((m) => m.title);

  // Objectives shown in the Publish readiness tab follow the current sidebar selection.
  const readinessEntries = unassignedSelected
    ? unassignedCoverage
    : coverageByModule.get(selectedModuleId) ?? [];
  const readinessHasUnresolved = unassignedSelected
    ? unassignedHasUnresolved
    : moduleNeedsAttention(selectedModuleId);

  function renderCandidateField(candidate: ObjectiveCandidate, field: CandidateEditableField) {
    const label = CANDIDATE_FIELD_LABELS[field];
    const value = candidateFieldValue(candidate, field);
    const isEditing = candidateFieldEdit?.candidateId === candidate.id && candidateFieldEdit.field === field;
    const isLongField = field === 'description' || field === 'rationale' || field === 'source_material_slugs';
    const canEdit = candidate.status === 'pending';

    return (
      <div className={`candidate-field candidate-field--${field}`}>
        <div className="candidate-field__body">
          <span className="candidate-field__label">{label}</span>
          {isEditing ? (
            isLongField ? (
              <textarea
                aria-label={`Candidate ${label}`}
                value={candidateFieldDraft}
                onChange={(event) => setCandidateFieldDraft(event.target.value)}
              />
            ) : (
              <input
                aria-label={`Candidate ${label}`}
                value={candidateFieldDraft}
                onChange={(event) => setCandidateFieldDraft(event.target.value)}
              />
            )
          ) : field === 'label' ? (
            <strong>{value || 'Untitled candidate'}</strong>
          ) : value ? (
            <p>{field === 'source_material_slugs' ? value.replace(/\n/g, ', ') : value}</p>
          ) : (
            <p className="candidate-field__empty">None</p>
          )}
        </div>
        {canEdit && (
          <div className="candidate-inline-actions">
            {isEditing ? (
              <>
                <button
                  type="button"
                  className="candidate-icon-btn candidate-icon-btn--confirm"
                  aria-label={`Save candidate ${label}`}
                  onClick={() => saveCandidateFieldEdit(candidate)}
                >
                  ✓
                </button>
                <button
                  type="button"
                  className="candidate-icon-btn candidate-icon-btn--cancel"
                  aria-label={`Cancel candidate ${label}`}
                  onClick={cancelCandidateFieldEdit}
                >
                  ×
                </button>
              </>
            ) : (
              <button
                type="button"
                className="candidate-icon-btn"
                aria-label={`Edit candidate ${label}`}
                onClick={() => beginCandidateFieldEdit(candidate, field)}
              >
                ✎
              </button>
            )}
          </div>
        )}
      </div>
    );
  }

  function renderCriterionEditRow(candidate: ObjectiveCandidate, index: number) {
    const number = index + 1;
    return (
      <div key={`criterion-edit-${index}`} className="candidate-criterion candidate-criterion--editing">
        <div className="candidate-criterion__edit-fields">
          <label>
            Criterion {number} label
            <input
              aria-label={`Criterion ${number} label`}
              value={candidateCriterionDraft.label}
              onChange={(event) =>
                setCandidateCriterionDraft((draft) => {
                  const label = event.target.value;
                  return { ...draft, label, verb: syncVerbToLabel(draft.label, draft.verb, label) };
                })}
            />
          </label>
          <label>
            Criterion {number} verb
            <select
              aria-label={`Criterion ${number} verb`}
              value={normalizeVerb(candidateCriterionDraft.verb)}
              onChange={(event) =>
                setCandidateCriterionDraft((draft) => ({ ...draft, verb: event.target.value as Verb }))}
            >
              {VERB_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>{o.label}</option>
              ))}
            </select>
          </label>
        </div>
        <div className="candidate-inline-actions">
          <button
            type="button"
            className="candidate-icon-btn candidate-icon-btn--confirm"
            aria-label={`Save criterion ${number}`}
            onClick={() => saveCandidateCriterionEdit(candidate)}
          >
            ✓
          </button>
          <button
            type="button"
            className="candidate-icon-btn candidate-icon-btn--cancel"
            aria-label={`Cancel criterion ${number}`}
            onClick={cancelCandidateCriterionEdit}
          >
            ×
          </button>
        </div>
      </div>
    );
  }

  function renderCandidateCriteria(candidate: ObjectiveCandidate) {
    const canEdit = candidate.status === 'pending';
    const isAdding =
      candidateCriterionEdit?.candidateId === candidate.id &&
      candidateCriterionEdit.isNew &&
      candidateCriterionEdit.index === candidate.criteria.length;

    return (
      <div className="candidate-criteria">
        <span className="candidate-field__label">Criteria</span>
        {candidate.criteria.length === 0 && !isAdding && (
          <p className="candidate-field__empty">None</p>
        )}
        {candidate.criteria.map((criterion, index) => {
          const number = index + 1;
          const isEditing =
            candidateCriterionEdit?.candidateId === candidate.id &&
            candidateCriterionEdit.index === index;
          if (isEditing) return renderCriterionEditRow(candidate, index);
          const warnings = candidate.criterion_warnings?.[index] ?? [];
          const warningKey = `${candidate.id}:${index}`;
          const warningsExpanded = expandedCriterionWarnings.has(warningKey);
          return (
            <div key={index} className="candidate-criterion">
              <div className="candidate-criterion__body">
                <div className="candidate-criterion__heading">
                  <strong>{criterion.label}</strong>
                  <VerbBadge verb={criterion.verb} />
                  {warnings.length > 0 && (
                    <button
                      type="button"
                      className="criterion-warning-badge"
                      aria-expanded={warningsExpanded}
                      aria-label={`${warnings.length} criterion suggestion${
                        warnings.length === 1 ? '' : 's'
                      } for criterion ${number}`}
                      onClick={() => toggleCriterionWarnings(warningKey)}
                    >
                      ⚠ {warnings.length}
                    </button>
                  )}
                  {criterion.seed_origin && (
                    <SeedProvenance
                      origin={criterion.seed_origin}
                      expanded={expandedSeedProvenance.has(`${candidate.id}:crit:${index}`)}
                      onToggle={() => toggleSeedProvenance(`${candidate.id}:crit:${index}`)}
                      onRevert={canEdit ? () => revertCriterionToSeed(candidate, index) : undefined}
                    />
                  )}
                </div>
                {warnings.length > 0 && warningsExpanded && (
                  <ul className="criterion-warning-list">
                    {warnings.map((warning, warningIndex) => (
                      <li key={warningIndex} className="criterion-warning-list__item">
                        {warning.message}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              {canEdit && (
                <div className="candidate-inline-actions">
                  <button
                    type="button"
                    className="candidate-icon-btn"
                    aria-label={`Edit criterion ${number}`}
                    onClick={() => beginCandidateCriterionEdit(candidate, index)}
                  >
                    ✎
                  </button>
                  <button
                    type="button"
                    className="candidate-icon-btn candidate-icon-btn--cancel"
                    aria-label={`Delete criterion ${number}`}
                    onClick={() => deleteCandidateCriterion(candidate, index)}
                  >
                    ×
                  </button>
                </div>
              )}
            </div>
          );
        })}
        {isAdding && renderCriterionEditRow(candidate, candidate.criteria.length)}
        {canEdit && !isAdding && (
          <button
            type="button"
            className="candidate-icon-btn candidate-add-criterion"
            aria-label={`Add criterion to ${candidate.label}`}
            onClick={() => beginCandidateCriterionEdit(candidate, candidate.criteria.length, true)}
          >
            +
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="course-config-view">
      <header>
        <h1>Course Configuration</h1>
        <div>
          <button className="btn-secondary" onClick={() => navigate('course-packages')}>Import / Export</button>
        </div>
      </header>
      <main>
        {error && <p className="error-message" role="alert">{error}</p>}
        {pruneNotice && (
          <p className="alert alert--warning" role="status" data-testid="criterion-prune-notice">
            {pruneNotice}
            <button
              type="button"
              className="alert__action-link"
              onClick={() => setPruneNotice(null)}
            >
              Dismiss
            </button>
          </p>
        )}
        {loading && <p>Loading…</p>}

        {!loading && courses.length === 0 && (
          <section className="course-panel">
            <h2>No courses yet</h2>
            <p>Start a fresh course, or restore one from a previously-exported package.</p>
            <div className="empty-state-actions">
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  setCourseForm(EMPTY_COURSE_FORM);
                  setShowAddCourseModal(true);
                }}
              >
                Create a new course
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => navigate('course-packages')}
              >
                Import a course package
              </button>
            </div>
          </section>
        )}

        {detail && (
          <section className="course-summary">
            <div>
              <h2>{detail.run.title}</h2>
              <FieldId label="run_uid" value={detail.run.run_uid} />
            </div>
            <div className="course-summary__counts">
              <span>{orderedModules.length} modules</span>
              <span>{detail.materials.length} materials</span>
              <span>{detail.assignments.length} assignments</span>
              <span>{detail.objectives.length} objectives</span>
              {coverage && (!coverage.ready ? (
                <Tooltip
                  text={
                    unreadyModuleTitles.length > 0
                      ? `Not ready to publish — ${unreadyModuleTitles.join(', ')} ${
                          unreadyModuleTitles.length === 1 ? 'has' : 'have'
                        } objectives with no exercise, or with a mastery criterion no exercise targets. See each module's Publish readiness tab.`
                      : 'Learning objectives must be covered or excluded before a course can be published.'
                  }
                >
                  <button type="button" className="btn-primary btn-sm" disabled>
                    {coverage.published ? 'Re-publish' : 'Publish'}
                  </button>
                </Tooltip>
              ) : (
                <button
                  type="button"
                  className="btn-primary btn-sm"
                  onClick={publishCourse}
                >
                  {coverage.published ? 'Re-publish' : 'Publish'}
                </button>
              ))}
              <button
                type="button"
                className="btn-secondary btn-sm"
                aria-label="Toggle course debug panel"
                onClick={() => setShowDebugPanel((v) => !v)}
              >
                {showDebugPanel ? 'Hide debug' : 'More…'}
              </button>
              <button
                type="button"
                className="btn-danger btn-sm"
                aria-label={`Delete course run ${detail.run.title}`}
                onClick={() =>
                  requestDelete({
                    kind: 'course run',
                    slug: detail.run.slug,
                    label: detail.run.title,
                  })
                }
              >
                Delete course run
              </button>
            </div>
            {coverage && (coverage.criteria_gap_count ?? 0) > 0 && (
              <p className="warning-message" data-testid="criteria-gap-summary">
                {coverage.criteria_gap_count} objective
                {coverage.criteria_gap_count === 1 ? ' has' : 's have'} a mastery criterion
                no exercise targets. Students can never fully master{' '}
                {coverage.criteria_gap_count === 1 ? 'it' : 'them'}, so publishing is blocked
                — add the criterion to an exercise, revise the rubric, or exclude the
                objective from practice. See the Publish readiness tab.
              </p>
            )}
            {publishError && <p className="error-message" role="alert">{publishError}</p>}
          </section>
        )}

        {detail && showDebugPanel && (
          <section className="course-panel course-debug-panel" aria-label="Course-level debug">
            <h2>Visibility debug</h2>
            <div className="debug-toolbar">
              <label>Selected datetime<input value={debugAt} onChange={(e) => setDebugAt(e.target.value)} /></label>
              <button type="button" className="btn-primary" onClick={refreshVisibility}>Refresh visibility</button>
            </div>
            {debug && (
              <div className="debug-results">
                <h3>Materials</h3>
                {debug.materials.map((item) => (
                  <div key={item.record.slug} className="record-row">
                    <strong>{item.record.title}</strong>
                    <span>{item.visible ? 'visible' : 'hidden'}</span>
                    <span>{item.reason}</span>
                  </div>
                ))}
                <h3>Assignments</h3>
                {debug.assignments.map((item) => (
                  <div key={item.record.slug} className="record-row">
                    <strong>{item.record.title}</strong>
                    <span>{item.visible ? 'visible' : 'hidden'}</span>
                    <span>{item.reason}</span>
                    <span>{item.solution_visible ? 'solution unlocked' : 'solution locked'}</span>
                    <span>{item.solution_locked_reason}</span>
                  </div>
                ))}
              </div>
            )}
            <h2>Mentor tool preview</h2>
            <div className="debug-toolbar">
              <label>Student ID<input value={mentorPreviewUserId} onChange={(e) => setMentorPreviewUserId(e.target.value)} placeholder="optional" /></label>
              <label>Assignment to preview<input value={mentorPreviewAssignment} onChange={(e) => setMentorPreviewAssignment(e.target.value)} placeholder="optional slug" /></label>
              <button type="button" className="btn-primary" onClick={refreshMentorPreview}>Preview mentor tools</button>
            </div>
            {mentorPreview && (
              <div className="debug-results">
                <h3>Initial brief</h3>
                {(mentorPreview.initial_learning_brief_preview?.states ?? []).map((state) => (
                  <div key={state.objective_id} className="record-row">
                    <strong>{state.objective_label ?? state.objective_id}</strong>
                    <span>{state.current_status}</span>
                    <span>{state.trend}</span>
                  </div>
                ))}
                <h3>Course context</h3>
                {mentorPreview.course_context.materials.map((material) => (
                  <div key={material.slug} className="record-row">
                    <strong>{material.title}</strong>
                  </div>
                ))}
                {mentorPreview.course_context.assignments.map((assignment) => (
                  <div key={assignment.slug} className="record-row">
                    <strong>{assignment.title}</strong>
                    <span>{assignment.visible ? 'visible' : 'hidden'}</span>
                    <span>{assignment.solution_visible ? 'solution unlocked' : 'solution locked'}</span>
                    <span>{assignment.lock_reason}</span>
                  </div>
                ))}
                {mentorPreview.course_context.withheld_content_summary && (
                  <p className="muted">{mentorPreview.course_context.withheld_content_summary}</p>
                )}
                {mentorPreview.assignment_context && (
                  <>
                    <h3>Assignment context</h3>
                    <div className="record-row">
                      <strong>{mentorPreview.assignment_context.title}</strong>
                      <span>{mentorPreview.assignment_context.solution_body ? 'solution included' : 'solution withheld'}</span>
                      <span>{mentorPreview.assignment_context.solution_locked_reason}</span>
                    </div>
                    {mentorPreview.assignment_context.withheld_content.map((item) => (
                      <div key={item.field} className="record-row">
                        <strong>{item.field}</strong>
                        <span>{item.reason}</span>
                      </div>
                    ))}
                  </>
                )}
              </div>
            )}
          </section>
        )}

        {detail && (
          <section className="course-config-layout">
            <aside className="course-modules-sidebar" aria-label="Module list">
              <h3>Sections</h3>
              <div className="section-list">
                {[...detail.sections]
                  .sort((a, b) => a.position - b.position)
                  .map((section, index, arr) => (
                    <div
                      className={
                        section.id === sectionFilterId ? 'section-row section-row--active' : 'section-row'
                      }
                      key={section.id}
                    >
                      <button
                        type="button"
                        className="section-row__title"
                        aria-pressed={section.id === sectionFilterId}
                        title="Show only this section's modules"
                        onClick={() =>
                          setSectionFilterId((prev) => (prev === section.id ? null : section.id))
                        }
                      >
                        {section.title}
                      </button>
                      <div className="section-row__actions">
                        <select
                          className="section-row__lang"
                          aria-label={`Language for section ${section.title}`}
                          value={section.language}
                          onChange={(e) => changeSectionLanguage(section, e.target.value)}
                        >
                          <option value="python">Python</option>
                          <option value="bash">Bash</option>
                        </select>
                        <select
                          className="section-row__lang"
                          aria-label={`Image for section ${section.title}`}
                          value={section.runner_image_id ?? ''}
                          onChange={(e) =>
                            changeSectionImage(
                              section,
                              e.target.value === '' ? null : Number(e.target.value)
                            )
                          }
                        >
                          <option value="">Default image</option>
                          {runnerImages
                            .filter((image) => !image.is_builtin)
                            .map((image) => (
                              <option key={image.id} value={image.id}>{image.title}</option>
                            ))}
                        </select>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          aria-label={`Move section ${section.title} up`}
                          disabled={index === 0}
                          onClick={() => moveSection(section, 'up')}
                        >
                          ▲
                        </button>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          aria-label={`Move section ${section.title} down`}
                          disabled={index === arr.length - 1}
                          onClick={() => moveSection(section, 'down')}
                        >
                          ▼
                        </button>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          aria-label={`Rename section ${section.title}`}
                          onClick={() => renameSection(section)}
                        >
                          ✎
                        </button>
                        <button
                          type="button"
                          className="record-delete-btn"
                          aria-label={`Delete section ${section.title}`}
                          onClick={() => deleteSection(section)}
                        >
                          ×
                        </button>
                      </div>
                    </div>
                  ))}
                {detail.sections.length === 0 && (
                  <p className="empty-state">No sections yet. Add one before creating modules.</p>
                )}
              </div>
              <form className="section-add" onSubmit={createSection}>
                <input
                  type="text"
                  placeholder="New section title"
                  aria-label="New section title"
                  value={newSectionTitle}
                  onChange={(e) => setNewSectionTitle(e.target.value)}
                />
                <select
                  aria-label="New section language"
                  value={newSectionLanguage}
                  onChange={(e) => setNewSectionLanguage(e.target.value)}
                >
                  <option value="python">Python</option>
                  <option value="bash">Bash</option>
                </select>
                <button type="submit" className="btn-secondary btn-sm">+ Add Section</button>
              </form>
              <div className="module-list-heading">
                <h3>{filterSection ? `Modules — ${filterSection.title}` : 'Modules'}</h3>
                {filterSection && (
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={() => setSectionFilterId(null)}
                  >
                    Show all sections
                  </button>
                )}
              </div>
              <div className="module-list">
                {orderedModules.length === 0 && (
                  <p className="empty-state">
                    {filterSection ? 'No modules in this section yet.' : 'No modules yet.'}
                  </p>
                )}
                {orderedModules.map((module, index) => (
                  <div
                    key={module.id}
                    className={
                      module.id === selectedModuleId && !unassignedSelected
                        ? 'module-row module-row--active'
                        : 'module-row'
                    }
                  >
                    <button
                      type="button"
                      className="module-row__select"
                      onClick={() => { setSelectedModuleId(module.id); setUnassignedSelected(false); }}
                    >
                      <strong>{module.title}</strong>
                      <span
                        className="module-row__dates"
                        title={
                          formatDateRangeCompact(module.starts_at, module.ends_at, detail.run.timezone)
                            ? `Starts: ${formatDateTime(module.starts_at, detail.run.timezone) ?? 'not set'}\nEnds: ${formatDateTime(module.ends_at, detail.run.timezone) ?? 'not set'}`
                            : undefined
                        }
                      >
                        {formatDateRangeCompact(module.starts_at, module.ends_at, detail.run.timezone)
                          ?? 'No start/end dates'}
                      </span>
                      {moduleNeedsAttention(module.id) && (
                        <span
                          className="readiness-indicator"
                          aria-label="Has objectives needing attention"
                          title="This module has objectives that are neither fully covered nor excluded"
                        />
                      )}
                    </button>
                    <div className="module-row__actions">
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        aria-label={`Edit module ${module.title}`}
                        onClick={() => openEditModule(module)}
                      >
                        ✎
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        aria-label={`Move module ${module.title} up`}
                        disabled={orderedModules[index - 1]?.section_id !== module.section_id}
                        onClick={() => moveModule(module, 'up')}
                      >
                        ▲
                      </button>
                      <button
                        type="button"
                        className="record-delete-btn"
                        aria-label={`Delete module ${module.title}`}
                        onClick={() => requestDelete({ kind: 'module', id: module.id, label: module.title })}
                      >
                        ×
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        aria-label={`Move module ${module.title} down`}
                        disabled={orderedModules[index + 1]?.section_id !== module.section_id}
                        onClick={() => moveModule(module, 'down')}
                      >
                        ▼
                      </button>
                    </div>
                  </div>
                ))}
                {unassignedCoverage.length > 0 && (
                  <div
                    className={
                      unassignedSelected ? 'module-row module-row--active' : 'module-row'
                    }
                  >
                    <button
                      type="button"
                      className="module-row__select"
                      onClick={() => {
                        setUnassignedSelected(true);
                        setSelectedModuleId(null);
                        setActiveTab('readiness');
                      }}
                    >
                      <strong>Unassigned objectives</strong>
                      {unassignedHasUnresolved && (
                        <span
                          className="readiness-indicator"
                          aria-label="Has objectives needing attention"
                          title="Objectives with no module that are neither fully covered nor excluded"
                        />
                      )}
                    </button>
                  </div>
                )}
              </div>
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  // Pre-select the scoped section so building a section's
                  // modules doesn't require re-picking it each time.
                  const sectionId = sectionFilterId ?? detail.sections[0]?.id ?? 0;
                  setModuleForm({
                    ...EMPTY_MODULE_MODAL,
                    position: nextPositionInSection(sectionId),
                    section_id: sectionFilterId ?? 0,
                  });
                  setShowAddModuleModal(true);
                }}
              >
                + Add Module
              </button>
            </aside>

            <div className="course-workspace">
              <nav className="course-tabs" aria-label="Section tabs">
                {TABS.map((tab) => (
                  <button
                    key={tab.key}
                    type="button"
                    role="tab"
                    aria-selected={activeTab === tab.key}
                    className={
                      activeTab === tab.key
                        ? 'course-tab course-tab--active'
                        : 'course-tab'
                    }
                    onClick={() => setActiveTab(tab.key)}
                  >
                    {tab.label}
                    {tab.key === 'readiness' && readinessHasUnresolved && (
                      <span
                        className="readiness-indicator"
                        aria-label="Selected module has objectives needing attention"
                        title="The selected module has objectives that are neither fully covered nor excluded"
                      />
                    )}
                  </button>
                ))}
              </nav>


              {activeTab === 'readiness' ? (
                <section className="course-panel publish-readiness" data-testid="publish-readiness">
                  <div className="course-tab-toolbar">
                    <h2>
                      Publish readiness —{' '}
                      {unassignedSelected
                        ? 'Unassigned objectives'
                        : selectedModule
                          ? selectedModule.title
                          : 'select a module'}{' '}
                      {/* Scoped to the selected module, matching the heading beside it.
                          Course-wide readiness belongs to the Publish button up top. */}
                      {readinessHasUnresolved ? (
                        <span
                          className="coverage-status coverage-status--needs_attention"
                          data-testid="module-readiness-badge"
                        >
                          Module not ready
                        </span>
                      ) : (
                        <span
                          className="coverage-status coverage-status--covered"
                          data-testid="module-readiness-badge"
                        >
                          Module ready
                        </span>
                      )}
                    </h2>
                  </div>
                  <p className="course-help">
                    Every approved objective must have an exercise targeting each of its mastery
                    criteria, or be marked excluded from practice, before the course can be
                    published. This view is read-only — fix an objective from the Approved
                    objectives tab, or by targeting it from an exercise.
                  </p>
                  {!selectedModule && !unassignedSelected ? (
                    <p className="empty-state">Select a module to review its publish readiness.</p>
                  ) : (
                    <div className="record-list">
                      {readinessEntries.length === 0 && (
                        <p className="empty-state">No approved objectives in this group.</p>
                      )}
                      {readinessEntries.map((entry) => (
                        <div
                          key={entry.objective.id}
                          className="record-row"
                          data-testid={`coverage-${entry.objective.slug}`}
                        >
                          <strong>{entry.objective.label}</strong>
                          <span
                            className={`coverage-status coverage-status--${entry.status}`}
                            data-testid="coverage-status"
                          >
                            {entry.status === 'covered'
                              ? `Covered — ${entry.targeting_exercises.map((e) => e.title).join(', ')}`
                              : entry.status === 'partly_covered'
                                ? `Partly covered — ${entry.targeting_exercises.map((e) => e.title).join(', ')}`
                                : entry.status === 'excluded'
                                  ? 'Excluded from practice'
                                  : 'No exercises'}
                          </span>
                          {entry.untargeted_criteria && entry.untargeted_criteria.length > 0 && (
                            <p
                              className="warning-message"
                              data-testid="criteria-gap-warning"
                            >
                              No exercise targets:{' '}
                              {entry.untargeted_criteria.map((c) => c.label).join(', ')}.{' '}
                              {entry.untargeted_criteria.length === 1 ? 'It' : 'They'} can never
                              be mastered, so publishing is blocked — add{' '}
                              {entry.untargeted_criteria.length === 1 ? 'it' : 'them'} to an
                              exercise's targets, revise the rubric, or exclude the objective
                              from practice.
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              ) : !selectedModule ? (
                <section className="course-panel">
                  <p className="empty-state">Select or create a module to manage its materials, assignments, and objectives.</p>
                </section>
              ) : activeTab === 'review' ? (
                <ModuleReviewPanel
                  runSlug={selectedSlug ?? ''}
                  module={selectedModule}
                  headers={authHeaders}
                />
              ) : activeTab === 'materials' ? (
                <section
                  className={
                    isMaterialDropActive
                      ? 'course-panel course-materials-panel course-materials-panel--drop-active'
                      : 'course-panel course-materials-panel'
                  }
                  role="region"
                  aria-label="Materials upload area"
                  onDragEnter={handleMaterialDragEnter}
                  onDragOver={handleMaterialDragOver}
                  onDragLeave={handleMaterialDragLeave}
                  onDrop={handleMaterialDrop}
                >
                  <div className="course-tab-toolbar">
                    <h2>Materials — {selectedModule.title}</h2>
                    <button
                      type="button"
                      className={
                        extractingModuleIds.has(selectedModule.id)
                          ? 'btn-primary btn-with-spinner'
                          : 'btn-primary'
                      }
                      onClick={() => requestObjectiveExtraction(selectedModule)}
                      disabled={extractingModuleIds.has(selectedModule.id)}
                      aria-busy={extractingModuleIds.has(selectedModule.id)}
                    >
                      {extractingModuleIds.has(selectedModule.id) ? (
                        <>
                          <span className="button-spinner" aria-hidden="true" />
                          Extracting objectives...
                        </>
                      ) : (
                        'Extract objectives for this module'
                      )}
                    </button>
                  </div>
                  <form onSubmit={submitMaterial}>
                    <label>Material title<input value={materialForm.title} onChange={(e) => setMaterialForm((f) => ({ ...f, title: e.target.value }))} required /></label>
                    <label>Content type<select value={materialForm.content_type} onChange={(e) => setMaterialForm((f) => ({ ...f, content_type: e.target.value as 'markdown' | 'text' }))}><option value="markdown">Markdown</option><option value="text">Text</option></select></label>
                    <label>Material file<input type="file" accept={MATERIAL_FILE_ACCEPT} onChange={(e) => void handleMaterialFile(e.target.files?.[0])} /></label>
                    <label>Material body<textarea value={materialForm.body} onChange={(e) => setMaterialForm((f) => ({ ...f, body: e.target.value }))} required /></label>
                    <button className="btn-primary" type="submit">Add material</button>
                  </form>
                  <div className="record-list">
                    {moduleMaterials.length === 0 && <p className="empty-state">No materials in this module yet.</p>}
                    {moduleMaterials.map((m) => (
                      <div key={m.id} className="record-row">
                        <strong>{m.title}</strong>
                        <FieldId label="id" value={m.id} />
                        <span>{m.content_type}</span>
                        <button
                          type="button"
                          className="record-delete-btn"
                          aria-label={`Delete material ${m.title}`}
                          onClick={() => requestDelete({ kind: 'material', id: m.id, label: m.title })}
                        >
                          ×
                        </button>
                      </div>
                    ))}
                  </div>
                </section>
              ) : activeTab === 'assignments' ? (
                <section className="course-panel">
                  <h2>Assignments — {selectedModule.title}</h2>
                  <form onSubmit={submitAssignment}>
                    <AssignmentFields
                      value={assignmentForm}
                      onChange={setAssignmentForm}
                      timeZone={detail?.run.timezone ?? DEFAULT_TIMEZONE}
                    />
                    <button className="btn-primary" type="submit">Add assignment</button>
                  </form>
                  <div className="record-list">
                    {moduleAssignments.length === 0 && <p className="empty-state">No assignments in this module yet.</p>}
                    {moduleAssignments.map((a) => (
                      <div key={a.id} className="record-row record-row--edit-stacked">
                        <div className="record-row__header">
                          <strong>{a.title}</strong>
                          <FieldId label="id" value={a.id} />
                          <span>solution: {a.solution_visible_from || 'locked'}</span>
                          <button
                            type="button"
                            className="btn-secondary btn-sm"
                            aria-label={`Edit assignment ${a.title}`}
                            onClick={() => openEditAssignment(a)}
                          >
                            ✎
                          </button>
                          <button
                            type="button"
                            className="record-delete-btn"
                            aria-label={`Delete assignment ${a.title}`}
                            onClick={() => requestDelete({ kind: 'assignment', id: a.id, label: a.title })}
                          >
                            ×
                          </button>
                        </div>
                        <AssignmentDigestPanel
                          assignment={a}
                          digests={assignmentDigests[a.slug] ?? []}
                          indexing={indexingAssignmentSlugs.has(a.slug)}
                          objectiveLabels={objectiveLabelBySlug}
                          onIndex={() => indexAssignment(a)}
                          onApprove={(uid) => patchAssignmentDigest(uid, { status: 'approved' })}
                          onDelete={(uid) => deleteAssignmentDigest(uid)}
                        />
                      </div>
                    ))}
                  </div>
                </section>
              ) : activeTab === 'objectives' ? (
                <section className="course-panel">
                  <div className="course-tab-toolbar">
                    <h2>Approved objectives — {selectedModule.title}</h2>
                    <div className="course-tab-toolbar__actions">
                      <Tooltip text="Copy this module's objectives, criteria, verbs and targeting state as Markdown">
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          disabled={moduleObjectives.length === 0}
                          onClick={copyModuleObjectives}
                        >
                          {objectivesCopied ? 'Copied' : 'Copy as Markdown'}
                        </button>
                      </Tooltip>
                    </div>
                  </div>
                  <form onSubmit={submitObjective}>
                    <label>Objective label<input value={objectiveForm.label} onChange={(e) => setObjectiveForm((f) => ({ ...f, label: e.target.value }))} required /></label>
                    <label>Description<textarea value={objectiveForm.description} onChange={(e) => setObjectiveForm((f) => ({ ...f, description: e.target.value }))} /></label>
                    <CriterionEditor criteria={objectiveCriteria} onChange={setObjectiveCriteria} />
                    <button className="btn-primary" type="submit">Add objective</button>
                  </form>
                  <div className="record-list">
                    {moduleObjectives.length === 0 && <p className="empty-state">No objectives in this module yet.</p>}
                    {moduleObjectives.map((o) => (
                      editingObjective?.id === o.id ? (
                        <div key={o.id} className="record-row record-row--edit record-row--edit-stacked" data-testid="objective-edit-row">
                          <label>Objective label<input value={editingObjective.label} onChange={(e) => setEditingObjective((v) => v && { ...v, label: e.target.value })} /></label>
                          <label>Objective slug<input value={editingObjective.slug} onChange={(e) => setEditingObjective((v) => v && { ...v, slug: e.target.value })} /></label>
                          <label>Description<textarea value={editingObjective.description ?? ''} onChange={(e) => setEditingObjective((v) => v && { ...v, description: e.target.value || null })} /></label>
                          <CriterionEditor
                            criteria={editingCriteria}
                            onChange={setEditingCriteria}
                          />
                          <div className="record-row__edit-actions">
                            <button className="btn-primary" type="button" onClick={() => void saveObjective()}>Save objective</button>
                            <button
                              className="btn-secondary"
                              type="button"
                              onClick={() => {
                                setEditingObjective(null);
                                setEditingCriteria([]);
                              }}
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div
                          key={o.id}
                          className="record-row record-row--objective"
                          data-testid={`objective-row-${o.id}`}
                        >
                          <Tooltip text="make changes to the objective">
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => beginEditObjective(o)}
                            >
                              Edit
                            </button>
                          </Tooltip>
                          {/* Exclusion is a property of the objective, so it is edited here
                              beside Edit. The Publish readiness tab only reports issues. */}
                          {coverageByObjectiveId.get(o.id)?.practice_excluded ? (
                            <Tooltip text="plan the objective for exercises again">
                              <button
                                type="button"
                                className="btn-secondary btn-sm"
                                onClick={() => setObjectiveExcluded(o, false)}
                              >
                                Un-exclude
                              </button>
                            </Tooltip>
                          ) : (
                            <Tooltip text="mark the objective as not planned for exercises">
                              <button
                                type="button"
                                className="btn-secondary btn-sm"
                                onClick={() => setObjectiveExcluded(o, true)}
                              >
                                Exclude
                              </button>
                            </Tooltip>
                          )}
                          <button
                            type="button"
                            className="record-row__expand"
                            aria-expanded={expandedObjectiveId === o.id}
                            onClick={() => toggleObjectiveExpand(o)}
                          >
                            <span className="record-row__caret" aria-hidden="true">
                              {expandedObjectiveId === o.id ? '▾' : '▸'}
                            </span>
                            <TargetingIndicator
                              state={objectiveTargetingState(
                                coverageByObjectiveId.get(o.id)?.covered ?? false,
                                coverageByObjectiveId.get(o.id)?.untargeted_criteria,
                                expandedCriteria[o.id]?.length ?? 0,
                                coverageByObjectiveId.get(o.id)?.practice_excluded ?? false,
                              )}
                            >
                              <strong>{o.label}</strong>
                            </TargetingIndicator>
                          </button>
                          <FieldId label="id" value={o.id} />
                          <button
                            type="button"
                            className="record-delete-btn"
                            aria-label={`Delete objective ${o.label}`}
                            onClick={() => requestDelete({ kind: 'objective', id: o.id, label: o.label })}
                          >
                            ×
                          </button>
                          {expandedObjectiveId === o.id && (
                            <div className="objective-criteria-display">
                              {o.description && <p className="objective-criteria-display__desc">{o.description}</p>}
                              {loadingCriteriaId === o.id && !expandedCriteria[o.id] ? (
                                <p className="empty-state">Loading criteria…</p>
                              ) : (expandedCriteria[o.id]?.length ?? 0) === 0 ? (
                                <p className="empty-state">No completion criteria defined yet.</p>
                              ) : (
                                <ol className="objective-criteria-display__list">
                                  {expandedCriteria[o.id]?.map((c) => {
                                    const entry = coverageByObjectiveId.get(o.id);
                                    return (
                                      <li key={c.id}>
                                        <TargetingIndicator
                                          state={criterionState(
                                            entry?.covered ?? false,
                                            entry?.untargeted_criteria,
                                            c.criterion_uid,
                                            entry?.practice_excluded ?? false,
                                          )}
                                        >
                                          <strong>{c.label}</strong>
                                        </TargetingIndicator>
                                        <VerbBadge verb={c.verb} />
                                      </li>
                                    );
                                  })}
                                </ol>
                              )}
                            </div>
                          )}
                        </div>
                      )
                    ))}
                  </div>
                </section>
              ) : activeTab === 'candidates' ? (
                <section className="course-panel">
                  <div className="course-tab-toolbar">
                    <h2>Candidate objectives — {selectedModule.title}</h2>
                    <div className="course-tab-toolbar__actions">
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        disabled={moduleCandidates.length === 0}
                        onClick={() => setPendingBulkCandidateAction({ action: 'approve', candidates: moduleCandidates })}
                      >
                        Approve all
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-sm"
                        disabled={moduleCandidates.length === 0}
                        onClick={() => setPendingBulkCandidateAction({ action: 'reject', candidates: moduleCandidates })}
                      >
                        Reject all
                      </button>
                    </div>
                  </div>
                  <SeedEditor
                    draft={seedsDraft}
                    onChange={setSeedsDraft}
                    onSave={saveSeeds}
                    onReload={() =>
                      selectedSlug && selectedModuleId && loadSeeds(selectedSlug, selectedModuleId)
                    }
                    onOpen={() =>
                      selectedSlug && selectedModuleId && loadSeeds(selectedSlug, selectedModuleId)
                    }
                    saving={seedsSaving}
                    message={seedsMessage}
                  />
                  <div className="record-list">
                    {moduleCandidates.length === 0 && <p className="empty-state">No candidates yet. Extract objectives from the Materials tab.</p>}
                    {moduleCandidates.map((candidate) => (
                      <div key={candidate.id} className="record-row objective-candidate-row">
                        <div className="candidate-main">
                          {renderCandidateField(candidate, 'label')}
                          {candidate.seed_origin && (
                            <SeedProvenance
                              origin={candidate.seed_origin}
                              expanded={expandedSeedProvenance.has(`${candidate.id}:obj`)}
                              onToggle={() => toggleSeedProvenance(`${candidate.id}:obj`)}
                              onRevert={
                                candidate.status === 'pending'
                                  ? () => revertObjectiveToSeed(candidate)
                                  : undefined
                              }
                            />
                          )}
                          {renderCandidateField(candidate, 'slug')}
                          <FieldId label="status" value={candidate.status} />
                          {renderCandidateField(candidate, 'description')}
                          {renderCandidateCriteria(candidate)}
                          {renderCandidateField(candidate, 'rationale')}
                          {renderCandidateField(candidate, 'source_material_slugs')}
                          {moduleFindings
                            .filter((f) => f.unified_slug === candidate.slug)
                            .map((finding, idx) => (
                              <ReconciliationBadge key={`${candidate.id}-${idx}`} finding={finding} />
                            ))}
                        </div>
                        <div className="candidate-actions">
                          <button type="button" className="btn-secondary btn-sm" onClick={() => candidateAction(candidate, 'approve')}>Approve candidate</button>
                          <button type="button" className="btn-secondary btn-sm" onClick={() => setPendingCandidateReject(candidate)}>Reject candidate</button>
                          <button type="button" className="btn-secondary btn-sm" onClick={() => viewCandidateDebug(candidate)}>View audit debug</button>
                        </div>
                        {candidateDebug?.candidate.id === candidate.id && (
                          <DebugJsonModal
                            title="Audit debug"
                            subtitle={`${candidate.slug} · status ${candidateDebug.audit_log?.status ?? candidate.status} · validation ${candidateDebug.audit_log?.validation_error ?? 'none'}`}
                            payload={candidateDebug.audit_log?.parsed_output_json ?? null}
                            copyText={prettyDebugJson(candidateDebug.audit_log)}
                            onClose={() => setCandidateDebug(null)}
                            body={
                              debugView === 'json' ? (
                                <pre className="profile-text debug-json__body">
                                  {prettyDebugJson(candidateDebug.audit_log)}
                                </pre>
                              ) : (
                                <div
                                  className="candidate-debug__markdown"
                                  dangerouslySetInnerHTML={{
                                    __html: renderMarkdown(
                                      buildExtractionMarkdown(candidateDebug.audit_log?.parsed_output_json),
                                    ),
                                  }}
                                />
                              )
                            }
                          >
                            <div className="candidate-debug__toggle" role="group" aria-label="Output view">
                              <button
                                type="button"
                                className={debugView === 'json' ? 'is-active' : ''}
                                onClick={() => setDebugView('json')}
                              >
                                JSON
                              </button>
                              <button
                                type="button"
                                className={debugView === 'markdown' ? 'is-active' : ''}
                                onClick={() => setDebugView('markdown')}
                              >
                                Markdown
                              </button>
                            </div>
                          </DebugJsonModal>
                        )}
                      </div>
                    ))}
                  </div>
                  {(() => {
                    const candidateSlugs = new Set(moduleCandidates.map((c) => c.slug));
                    const orphans = moduleFindings.filter(
                      (f) => !f.unified_slug || !candidateSlugs.has(f.unified_slug),
                    );
                    if (orphans.length === 0) return null;
                    return (
                      <details className="reconciliation-orphans">
                        <summary>
                          <h3>Other findings</h3>
                          <span className="reconciliation-orphans__count">{orphans.length}</span>
                        </summary>
                        {orphans.map((finding, idx) => (
                          <div key={idx} className="record-row">
                            <ReconciliationBadge finding={finding} />
                            {finding.instructor_label && <span>{finding.instructor_label}</span>}
                            <span>{finding.note}</span>
                          </div>
                        ))}
                      </details>
                    );
                  })()}
                </section>
              ) : (
                <SummaryBrowserTab
                  module={selectedModule}
                  group={moduleSummaries[selectedModule.slug] ?? null}
                  summaryFilter={summaryFilter}
                  setSummaryFilter={setSummaryFilter}
                  ready={moduleObjectivesReady(selectedModule)}
                  isIndexing={indexingModuleIds.has(selectedModule.id)}
                  onIndex={() => triggerIndexing(selectedModule)}
                  onLoadSummaries={() => loadModuleSummaries(selectedModule)}
                  editingSummaryUid={editingSummaryUid}
                  editingSummaryBody={editingSummaryBody}
                  setEditingSummaryUid={setEditingSummaryUid}
                  setEditingSummaryBody={setEditingSummaryBody}
                  onSaveEdit={() => saveSummaryEdit(selectedModule)}
                  onReindex={(objectiveSlug) => reindexObjective(objectiveSlug, selectedModule)}
                  onApprove={(uid) => approveSummary(uid, selectedModule)}
                  onDelete={(uid) => deleteSummary(uid, selectedModule)}
                  onBulkApprove={(uids) =>
                    setPendingBulkSummaryAction({ action: 'approve', uids })
                  }
                  onBulkDelete={(uids) =>
                    setPendingBulkSummaryAction({ action: 'delete', uids })
                  }
                  onViewDetails={(summary, group, criterion) =>
                    setSummaryDetail({
                      summary,
                      objectiveLabel: group.label,
                      objectiveSlug: group.slug,
                      criterion,
                    })
                  }
                />
              )}
            </div>
          </section>
        )}

        {pendingExtractionRerun && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true" aria-label="Re-run objective extraction">
              <h2>Re-run objective extraction?</h2>
              <p>
                This module already has {pendingExtractionRerun.existingCount} objective
                candidate{pendingExtractionRerun.existingCount === 1 ? '' : 's'}. Re-running
                extraction will make another LLM request and may create duplicate candidates.
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setPendingExtractionRerun(null)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    const module = pendingExtractionRerun.module;
                    setPendingExtractionRerun(null);
                    void triggerExtraction(module);
                  }}
                >
                  Re-run extraction
                </button>
              </div>
            </div>
          </div>
        )}

        {runningExtractionModule && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true" aria-label="Objective extraction already running">
              <h2>Objective extraction already running</h2>
              <p>
                Objective extraction for {runningExtractionModule.title} is already in progress.
                Wait for it to finish before starting it again.
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setRunningExtractionModule(null)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}

        {runningIndexingModule && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true" aria-label="Material indexing already running">
              <h2>Material indexing already running</h2>
              <p>
                Material indexing for {runningIndexingModule.title} is already in progress.
                Wait for it to finish before starting it again.
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setRunningIndexingModule(null)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}

        {pendingCandidateReject && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true" aria-label="Reject candidate">
              <h2>Reject candidate?</h2>
              <p>
                Reject <strong>{pendingCandidateReject.label}</strong>? This marks the candidate
                as rejected and removes it from this view.
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setPendingCandidateReject(null)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    const target = pendingCandidateReject;
                    setPendingCandidateReject(null);
                    void candidateAction(target, 'reject');
                  }}
                >
                  Reject candidate
                </button>
              </div>
            </div>
          </div>
        )}

        {pendingBulkCandidateAction && (
          <div
            className="modal-overlay"
          >
            <div
              className="modal"
              role="dialog"
              aria-modal="true"
              aria-label={
                pendingBulkCandidateAction.action === 'approve'
                  ? 'Approve all candidates'
                  : 'Reject all candidates'
              }
            >
              <h2>
                {pendingBulkCandidateAction.action === 'approve' ? 'Approve all' : 'Reject all'}{' '}
                {pendingBulkCandidateAction.candidates.length} candidate
                {pendingBulkCandidateAction.candidates.length === 1 ? '' : 's'}?
              </h2>
              <p>
                {pendingBulkCandidateAction.action === 'approve'
                  ? 'Each candidate will be converted into an approved objective. This cannot be undone in bulk.'
                  : 'Each candidate will be marked as rejected and removed from this view.'}
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setPendingBulkCandidateAction(null)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    const pending = pendingBulkCandidateAction;
                    setPendingBulkCandidateAction(null);
                    void bulkCandidateAction(pending.candidates, pending.action);
                  }}
                >
                  {pendingBulkCandidateAction.action === 'approve' ? 'Approve all' : 'Reject all'}
                </button>
              </div>
            </div>
          </div>
        )}

        {pendingBulkSummaryAction && (
          <div className="modal-overlay">
            <div
              className="modal"
              role="dialog"
              aria-modal="true"
              aria-label={
                pendingBulkSummaryAction.action === 'approve'
                  ? 'Approve all summaries'
                  : 'Delete unapproved summaries'
              }
            >
              <h2>
                {pendingBulkSummaryAction.action === 'approve' ? 'Approve all' : 'Delete unapproved'}{' '}
                {pendingBulkSummaryAction.uids.length} summar
                {pendingBulkSummaryAction.uids.length === 1 ? 'y' : 'ies'}?
              </h2>
              <p>
                {pendingBulkSummaryAction.action === 'approve'
                  ? 'Each summary will be marked as approved.'
                  : 'Each non-approved summary will be permanently deleted. This cannot be undone.'}
              </p>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => setPendingBulkSummaryAction(null)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => {
                    const pending = pendingBulkSummaryAction;
                    setPendingBulkSummaryAction(null);
                    if (!selectedModule) return;
                    if (pending.action === 'approve') {
                      void bulkApproveSummaries(pending.uids, selectedModule);
                    } else {
                      void bulkDeleteSummaries(pending.uids, selectedModule);
                    }
                  }}
                >
                  {pendingBulkSummaryAction.action === 'approve' ? 'Approve all' : 'Delete unapproved'}
                </button>
              </div>
            </div>
          </div>
        )}

        {summaryDetail && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true" aria-label="Summary details">
              <h2>Summary details</h2>
              <dl className="summary-detail-grid">
                <dt>Objective</dt>
                <dd>{summaryDetail.objectiveLabel}</dd>
                <dt>Criterion</dt>
                <dd>
                  {summaryDetail.criterion ? (
                    <>
                      <strong>#{summaryDetail.criterion.position}: {summaryDetail.criterion.label}</strong>
                    </>
                  ) : (
                    <em>overall</em>
                  )}
                </dd>
                <dt>Summary UID</dt>
                <dd><code>{summaryDetail.summary.summary_uid}</code></dd>
                <dt>Status</dt>
                <dd>{summaryDetail.summary.status}</dd>
                <dt>Support</dt>
                <dd>{summaryDetail.summary.support_status}</dd>
                <dt>Source material</dt>
                <dd>
                  {materialTitle(summaryDetail.summary.source_material_slug)}
                  {summaryDetail.summary.source_anchor && (
                    <> · anchor <code>{summaryDetail.summary.source_anchor}</code></>
                  )}
                </dd>
                <dt>Summary body</dt>
                <dd className="summary-detail-body">{summaryDetail.summary.summary_body}</dd>
                {summaryDetail.summary.audit_log_id !== null && (
                  <>
                    <dt>Audit log id</dt>
                    <dd>{summaryDetail.summary.audit_log_id}</dd>
                  </>
                )}
                <dt>Created at</dt>
                <dd>{summaryDetail.summary.created_at}</dd>
                <dt>Updated at</dt>
                <dd>{summaryDetail.summary.updated_at}</dd>
              </dl>
              <div className="summary-detail-spans">
                <h3>
                  Indexed material spans
                  {' '}
                  <span className="muted">
                    ({(summaryDetail.summary.spans ?? []).length})
                  </span>
                </h3>
                <p className="muted">
                  Exact passages the mentor receives for this objective via{' '}
                  <code>get_objective_excerpt</code>. Delete a span the indexer anchored to
                  the wrong place; re-index the objective to regenerate.
                </p>
                {(summaryDetail.summary.spans ?? []).length === 0 ? (
                  <p className="empty-state">No spans recorded for this summary.</p>
                ) : (
                  <ul className="span-list">
                    {(summaryDetail.summary.spans ?? []).map((span) => (
                      <li key={span.span_uid} className="span-row">
                        <div className="span-row__meta">
                          {materialTitle(span.source_material_slug)}
                          <span className={`badge badge--${span.method === 'fuzzy' ? 'draft' : 'active'}`}>
                            {span.method} · {span.score.toFixed(2)}
                          </span>
                          {selectedModule && (
                            <button
                              type="button"
                              className="btn-danger btn-sm"
                              onClick={() =>
                                deleteSpan(
                                  summaryDetail.summary.summary_uid,
                                  span.span_uid,
                                  selectedModule,
                                )
                              }
                            >
                              Delete
                            </button>
                          )}
                        </div>
                        <blockquote className="span-row__excerpt">{span.excerpt}</blockquote>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="modal-actions">
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => setSummaryDetail(null)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        )}

        {pendingForceModule && (
          <section className="course-panel" role="dialog" aria-label="Force re-index confirmation">
            <h2>Module already indexed</h2>
            <p>
              Re-running indexing for{' '}
              <strong>{pendingForceModule.module.title}</strong> will delete{' '}
              {pendingForceModule.existingCount} existing summaries (including any manager
              edits) and rewrite them. Per-objective re-index is available on each summary
              row if you only want to refresh one objective.
            </p>
            <div className="debug-toolbar">
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setPendingForceModule(null)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => triggerIndexing(pendingForceModule.module, true)}
              >
                Replace all summaries
              </button>
            </div>
          </section>
        )}
      </main>

      {showAddCourseModal && (
        <div className="modal-overlay" role="dialog" aria-label="Add course">
          <div className="modal">
            <h2>Create a new course</h2>
            <form onSubmit={submitCourse}>
              <label>
                Course title
                <input
                  value={courseForm.title}
                  onChange={(e) => setCourseForm((f) => ({ ...f, title: e.target.value }))}
                  required
                  autoFocus
                />
              </label>
              <label>
                Timezone
                <select
                  value={courseForm.timezone}
                  onChange={(e) => setCourseForm((f) => ({ ...f, timezone: e.target.value }))}
                >
                  {TIMEZONES.map((tz) => (
                    <option key={tz} value={tz}>{tz}</option>
                  ))}
                </select>
              </label>
              <div className="modal-actions">
                <button type="button" className="btn-secondary" onClick={() => setShowAddCourseModal(false)}>Cancel</button>
                <button type="submit" className="btn-primary">Create course</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showAddModuleModal && (
        <div className="modal-overlay" role="dialog" aria-label="Add module">
          <div className="modal">
            <h2>Add module</h2>
            <form onSubmit={submitModule}>
              <label>
                Section
                <select
                  value={moduleForm.section_id || detail?.sections?.[0]?.id || ''}
                  onChange={(e) => {
                    const sectionId = Number(e.target.value);
                    // Positions are per-section, so re-home the default rank.
                    setModuleForm((f) => ({
                      ...f,
                      section_id: sectionId,
                      position: nextPositionInSection(sectionId),
                    }));
                  }}
                  required
                >
                  {(detail?.sections ?? [])
                    .slice()
                    .sort((a, b) => a.position - b.position)
                    .map((s) => (
                      <option key={s.id} value={s.id}>{s.title}</option>
                    ))}
                </select>
              </label>
              <label>
                Language
                <select
                  value={moduleForm.language}
                  onChange={(e) => setModuleForm((f) => ({ ...f, language: e.target.value }))}
                >
                  <option value="">
                    Inherit from section ({(detail?.sections ?? []).find(
                      (s) => s.id === (moduleForm.section_id || detail?.sections?.[0]?.id),
                    )?.language ?? 'python'})
                  </option>
                  <option value="python">Python</option>
                  <option value="bash">Bash</option>
                </select>
              </label>
              <label>
                Module title
                <input
                  value={moduleForm.title}
                  onChange={(e) => setModuleForm((f) => ({ ...f, title: e.target.value }))}
                  required
                  autoFocus
                />
              </label>
              <label>
                Position
                <input
                  type="number"
                  value={moduleForm.position}
                  onChange={(e) => setModuleForm((f) => ({ ...f, position: Number(e.target.value) }))}
                />
              </label>
              <label>
                Starts at
                <input
                  type="datetime-local"
                  value={moduleForm.starts_at}
                  onChange={(e) => setModuleForm((f) => ({ ...f, starts_at: e.target.value }))}
                />
              </label>
              <label>
                Ends at
                <input
                  type="datetime-local"
                  value={moduleForm.ends_at}
                  onChange={(e) => setModuleForm((f) => ({ ...f, ends_at: e.target.value }))}
                />
              </label>
              <p className="slug-preview">
                Times are in the course timezone ({detail?.run.timezone ?? DEFAULT_TIMEZONE}).
              </p>
              <p className="slug-preview">
                These dates apply to every exercise in this module: exercises become available
                after the start date and are archived after the end date. An exercise that sets
                its own availability dates overrides the module window. Module dates do not affect
                assignment release or due dates.
              </p>
              <div className="modal-actions">
                <button type="button" className="btn-secondary" onClick={() => setShowAddModuleModal(false)}>Cancel</button>
                <button type="submit" className="btn-primary">Create module</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {editingAssignment && (
        <div className="modal-overlay" role="dialog" aria-label="Edit assignment">
          <div className="modal modal--form">
            <h2>Edit assignment</h2>
            <form onSubmit={submitEditAssignment}>
              <AssignmentFields
                value={editAssignmentForm}
                onChange={setEditAssignmentForm}
                timeZone={detail?.run.timezone ?? DEFAULT_TIMEZONE}
                unreadable={unreadableDates(editingAssignment)}
              />
              <div className="modal-actions">
                <button type="button" className="btn-secondary" onClick={() => setEditingAssignment(null)}>Cancel</button>
                <button type="submit" className="btn-primary">Save changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {reindexPrompt && (
        <div className="modal-overlay" role="dialog" aria-label="Re-index assignment for the mentor">
          <div className="modal">
            <h2>Re-index for the mentor?</h2>
            <p>
              You changed the text of “{reindexPrompt.title}” after it was indexed. The mentor keeps
              using the earlier index until you re-index. This is only needed for substantial
              changes; a typo fix or a reworded sentence can wait.
            </p>
            <div className="modal-actions">
              <button type="button" className="btn-secondary" onClick={() => setReindexPrompt(null)}>
                Keep current index
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  const target = reindexPrompt;
                  setReindexPrompt(null);
                  void indexAssignment(target);
                }}
              >
                Re-index now
              </button>
            </div>
          </div>
        </div>
      )}

      {editingModule && (
        <div className="modal-overlay" role="dialog" aria-label="Edit module">
          <div className="modal">
            <h2>Edit module</h2>
            <form onSubmit={submitEditModule}>
              <label>
                Module title
                <input
                  value={editModuleForm.title}
                  onChange={(e) => setEditModuleForm((f) => ({ ...f, title: e.target.value }))}
                  required
                  autoFocus
                />
              </label>
              <label>
                URL slug
                <input
                  value={editModuleForm.slug}
                  onChange={(e) => setEditModuleForm((f) => ({ ...f, slug: e.target.value }))}
                  required
                />
              </label>
              {editModuleForm.slug && slugify(editModuleForm.slug) !== editModuleForm.slug && (
                <p className="slug-preview">
                  Will be saved as: <code>{slugify(editModuleForm.slug) || '(invalid slug)'}</code>
                </p>
              )}
              <label>
                Language
                <select
                  value={editModuleForm.language}
                  onChange={(e) => setEditModuleForm((f) => ({ ...f, language: e.target.value }))}
                >
                  <option value="">
                    Inherit from section ({(detail?.sections ?? []).find(
                      (s) => s.id === editingModule.section_id,
                    )?.language ?? 'python'})
                  </option>
                  <option value="python">Python</option>
                  <option value="bash">Bash</option>
                </select>
              </label>
              <label>
                Starts at
                <input
                  type="datetime-local"
                  value={editModuleForm.starts_at}
                  onChange={(e) => setEditModuleForm((f) => ({ ...f, starts_at: e.target.value }))}
                />
              </label>
              <label>
                Ends at
                <input
                  type="datetime-local"
                  value={editModuleForm.ends_at}
                  onChange={(e) => setEditModuleForm((f) => ({ ...f, ends_at: e.target.value }))}
                />
              </label>
              <p className="slug-preview">
                Times are in the course timezone ({detail?.run.timezone ?? DEFAULT_TIMEZONE}). These
                dates apply to every exercise in this module: exercises become available after the
                start date and are archived after the end date. An exercise that sets its own
                availability dates overrides the module window. Clear a field to remove that bound.
              </p>
              <div className="modal-actions">
                <button type="button" className="btn-secondary" onClick={() => setEditingModule(null)}>Cancel</button>
                <button type="submit" className="btn-primary">Save changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {pendingDelete && (
        <ConfirmDeleteModal
          title={`Delete ${pendingDelete.kind}`}
          itemLabel={<strong>{pendingDelete.label}</strong>}
          childCounts={pendingDeleteCounts}
          // A run takes every session, message and piece of learning evidence in it
          // with it, so this one delete asks the manager to name what they are
          // destroying. The other kinds keep the plain confirm.
          confirmPhrase={
            pendingDelete.kind === 'course run' ? pendingDelete.slug : undefined
          }
          onBack={() => {
            setPendingDelete(null);
            setPendingDeleteCounts(null);
          }}
          onConfirm={confirmDelete}
        />
      )}

      {pendingCriteriaDelete && (
        <ConfirmDeleteModal
          title={
            pendingCriteriaDelete.length === 1
              ? 'Delete mastery criterion'
              : `Delete ${pendingCriteriaDelete.length} mastery criteria`
          }
          itemLabel={
            <strong>{pendingCriteriaDelete.map((c) => c.label).join(', ')}</strong>
          }
          childCounts={pendingCriteriaImpact}
          // The only undo there is. Removing a row dropped its criterion_uid, and
          // re-typing the label would mint a different criterion while still deleting
          // this one — so backing out has to restore the original rows itself.
          backLabel={
            pendingCriteriaDelete.length === 1 ? 'Keep criterion' : 'Keep criteria'
          }
          onBack={() => {
            setEditingCriteria((current) =>
              restoreRemovedCriteria(
                current,
                loadedCriteria.map((c) => c.criterion_uid),
                pendingCriteriaDelete.map((c) => ({
                  criterion_uid: c.criterion_uid,
                  label: c.label,
                  verb: normalizeVerb(c.verb),
                })),
              ),
            );
            setPendingCriteriaDelete(null);
            setPendingCriteriaImpact(null);
          }}
          onConfirm={() => void saveObjective({ confirmed: true })}
        />
      )}
    </div>
  );
}

function SummaryBrowserTab({
  module,
  group,
  summaryFilter,
  setSummaryFilter,
  ready,
  isIndexing,
  onIndex,
  onLoadSummaries,
  editingSummaryUid,
  editingSummaryBody,
  setEditingSummaryUid,
  setEditingSummaryBody,
  onSaveEdit,
  onReindex,
  onApprove,
  onDelete,
  onBulkApprove,
  onBulkDelete,
  onViewDetails,
}: {
  module: CourseModule;
  group: ModuleSummariesResponse | null;
  summaryFilter: { objective_slug: string; criterion_id: string; flagged_only: boolean };
  setSummaryFilter: (
    fn: (prev: { objective_slug: string; criterion_id: string; flagged_only: boolean }) =>
      { objective_slug: string; criterion_id: string; flagged_only: boolean },
  ) => void;
  ready: boolean;
  isIndexing: boolean;
  onIndex: () => void;
  onLoadSummaries: () => void;
  editingSummaryUid: string | null;
  editingSummaryBody: string;
  setEditingSummaryUid: (uid: string | null) => void;
  setEditingSummaryBody: (body: string) => void;
  onSaveEdit: () => void;
  onReindex: (objectiveSlug: string) => void;
  onApprove: (summaryUid: string) => void;
  onDelete: (summaryUid: string) => void;
  onBulkApprove: (uids: string[]) => void;
  onBulkDelete: (uids: string[]) => void;
  onViewDetails: (summary: MaterialSummary, group: ObjectiveSummariesGroup, criterion: MasteryCriterion | null) => void;
}) {
  useEffect(() => {
    onLoadSummaries();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [module.slug]);

  let visibleObjectives = group?.objectives ?? [];
  if (summaryFilter.objective_slug) {
    visibleObjectives = visibleObjectives.filter(
      (o) => o.slug === summaryFilter.objective_slug,
    );
  }

  const visibleSummaries: MaterialSummary[] = visibleObjectives.flatMap((og) => {
    let summaries = og.summaries;
    if (summaryFilter.criterion_id) {
      const cid = Number(summaryFilter.criterion_id);
      summaries = summaries.filter((s) => s.criterion_id === cid);
    }
    if (summaryFilter.flagged_only) {
      summaries = summaries.filter((s) => s.status === 'flagged');
    }
    return summaries;
  });
  const visibleUnapproved = visibleSummaries.filter((s) => s.status !== 'approved');

  return (
    <section className="course-panel summary-browser" aria-label="Summary browser">
      <div className="course-tab-toolbar">
        <h2>Summary browser — {module.slug}</h2>
        <div className="course-tab-toolbar__actions">
          <button
            type="button"
            className="btn-secondary btn-sm"
            disabled={visibleUnapproved.length === 0}
            onClick={() => onBulkApprove(visibleUnapproved.map((s) => s.summary_uid))}
          >
            Approve all
          </button>
          <button
            type="button"
            className="btn-secondary btn-sm"
            disabled={visibleUnapproved.length === 0}
            onClick={() => onBulkDelete(visibleUnapproved.map((s) => s.summary_uid))}
          >
            Delete unapproved
          </button>
          <button
            type="button"
            className={isIndexing ? 'btn-primary btn-with-spinner' : 'btn-primary'}
            disabled={!ready || isIndexing}
            onClick={onIndex}
            aria-label={isIndexing ? `Indexing materials for ${module.slug}` : `Index materials for ${module.slug}`}
          >
            {isIndexing && <span className="button-spinner" aria-hidden="true" />}
            {isIndexing ? 'Indexing materials…' : 'Index materials'}
          </button>
        </div>
      </div>
      {!group && <p className="empty-state">No summaries indexed yet for this module.</p>}
      {group && (
        <>
          <div className="debug-toolbar summary-browser__filters">
            <label>
              Objective
              <select
                value={summaryFilter.objective_slug}
                onChange={(e) =>
                  setSummaryFilter((f) => ({ ...f, objective_slug: e.target.value, criterion_id: '' }))
                }
                aria-label="Filter by objective"
              >
                <option value="">(all)</option>
                {group.objectives.map((o) => (
                  <option key={o.id} value={o.slug}>{o.label}</option>
                ))}
              </select>
            </label>
            <label>
              Criterion
              <select
                value={summaryFilter.criterion_id}
                onChange={(e) => setSummaryFilter((f) => ({ ...f, criterion_id: e.target.value }))}
                disabled={!summaryFilter.objective_slug}
                aria-label="Filter by criterion"
              >
                <option value="">(all)</option>
                {(() => {
                  const selectedObj = group.objectives.find((o) => o.slug === summaryFilter.objective_slug);
                  return (selectedObj?.criteria ?? []).map((c) => (
                    <option key={c.id} value={String(c.id)}>
                      {c.position}: {c.label}
                    </option>
                  ));
                })()}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={summaryFilter.flagged_only}
                onChange={(e) => setSummaryFilter((f) => ({ ...f, flagged_only: e.target.checked }))}
                aria-label="Show only flagged"
              />
              Show only flagged
            </label>
          </div>
          {visibleObjectives.map((objectiveGroup) => {
            let summaries = objectiveGroup.summaries;
            if (summaryFilter.criterion_id) {
              const cid = Number(summaryFilter.criterion_id);
              summaries = summaries.filter((s) => s.criterion_id === cid);
            }
            if (summaryFilter.flagged_only) {
              summaries = summaries.filter((s) => s.status === 'flagged');
            }
            if (summaries.length === 0) return null;
            return (
              <div key={objectiveGroup.id} className="summary-objective-group">
                <h3>{objectiveGroup.label}</h3>
                {summaries.map((summary) => {
                  const criterion = objectiveGroup.criteria.find((c) => c.id === summary.criterion_id);
                  const headerLabel = criterion
                    ? `criterion ${criterion.position}: ${criterion.label}`
                    : 'overall';
                  const isEditing = editingSummaryUid === summary.summary_uid;
                  return (
                    <div
                      key={summary.summary_uid}
                      className={`record-row summary-row summary-row--${summary.support_status}`}
                      data-testid="summary-row"
                    >
                      <span className="summary-row__header">{headerLabel}</span>
                      <span>status: <span className={`summary-status summary-status--${summary.status}`}>{summary.status}</span></span>
                      <span>support: <span className={`summary-support summary-support--${summary.support_status}`}>{summary.support_status}</span></span>
                      <span>source: {summary.source_material_slug ?? '—'}{summary.source_anchor ? ` #${summary.source_anchor}` : ''}</span>
                      {isEditing ? (
                        <textarea
                          aria-label="Edit summary body"
                          value={editingSummaryBody}
                          onChange={(e) => setEditingSummaryBody(e.target.value)}
                        />
                      ) : (
                        <span className="summary-row__body">{summary.summary_body}</span>
                      )}
                      <div className="summary-row__actions">
                        {isEditing ? (
                          <>
                            <button type="button" className="btn-primary btn-sm" onClick={onSaveEdit}>Save</button>
                            <button type="button" className="btn-secondary btn-sm" onClick={() => setEditingSummaryUid(null)}>Cancel</button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => {
                                setEditingSummaryUid(summary.summary_uid);
                                setEditingSummaryBody(summary.summary_body);
                              }}
                              aria-label="Edit summary"
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => onReindex(objectiveGroup.slug)}
                              aria-label="Re-run objective indexing"
                            >
                              Re-run objective
                            </button>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => onApprove(summary.summary_uid)}
                              aria-label="Approve summary"
                              disabled={summary.status === 'approved'}
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => onDelete(summary.summary_uid)}
                              aria-label="Delete summary"
                            >
                              Delete
                            </button>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => onViewDetails(summary, objectiveGroup, criterion ?? null)}
                            >
                              View details
                            </button>
                          </>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            );
          })}
        </>
      )}
    </section>
  );
}
