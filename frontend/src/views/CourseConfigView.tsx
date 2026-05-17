import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { ConfirmDeleteModal } from '../components/ConfirmDeleteModal';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { NotebookParseError, ipynbToMarkdown } from '../lib/notebook';

type CourseRun = {
  id: number;
  run_uid: string;
  template_id: number | null;
  slug: string;
  title: string;
  starts_at: string | null;
  ends_at: string | null;
  timezone: string;
  created_at: string;
  updated_at: string;
};

type CourseModule = {
  id: number;
  module_uid: string;
  course_run_id: number;
  slug: string;
  title: string;
  position: number;
  starts_at: string | null;
  ends_at: string | null;
  created_at: string;
  updated_at: string;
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
};

type CourseObjective = {
  id: number;
  objective_uid: string;
  course_run_id: number;
  module_id: number | null;
  slug: string;
  label: string;
  description: string | null;
  success_criteria: string | null;
  source: string;
  status: string;
  created_at: string;
  updated_at: string;
};

type CriterionPayload = { label: string; description: string | null };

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
  source_material_slugs: string[];
  rationale: string | null;
  status: string;
  approved_objective_id: number | null;
  audit_log_id: number | null;
  created_at: string;
  updated_at: string;
};

type ReconciliationFinding = {
  kind: 'instructor_objective_unsupported' | 'added_by_llm' | 'merged';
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
  description: string | null;
  visible_to_persona: boolean;
  created_at: string;
  updated_at: string;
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
  modules: CourseModule[];
  materials: CourseMaterial[];
  assignments: CourseAssignment[];
  objectives: CourseObjective[];
  objective_candidates?: ObjectiveCandidate[];
};

type DeleteTarget =
  | { kind: 'course run'; slug: string; label: string }
  | { kind: 'module'; id: number; label: string }
  | { kind: 'material'; id: number; label: string }
  | { kind: 'assignment'; id: number; label: string }
  | { kind: 'objective'; id: number; label: string };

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

type PackagePreview = {
  valid: boolean;
  target_slug?: string;
  errors?: Array<{ path: string; message: string }>;
  creates: Array<{ kind: string; slug: string; reason?: string }>;
  conflicts: Array<{ kind: string; slug: string; reason?: string }>;
  skips: Array<{ kind: string; slug: string; reason?: string }>;
  parse_tree?: {
    modules: Array<{ slug: string; selected: boolean }>;
    counts: Record<string, number>;
  };
};

type PackageImportResult = PackagePreview & {
  created?: Array<{ kind: string; slug: string }>;
};

const EMPTY_COURSE = { slug: '', title: '', starts_at: '', ends_at: '', timezone: 'America/New_York' };
const EMPTY_MODULE = { slug: '', title: '', position: 0, starts_at: '', ends_at: '' };
const EMPTY_MATERIAL = {
  module_id: '',
  slug: '',
  title: '',
  content_type: 'markdown' as 'markdown' | 'text',
  body: '',
  status: 'available',
  available_from: '',
  available_until: '',
};
const EMPTY_ASSIGNMENT = {
  module_id: '',
  slug: '',
  title: '',
  prompt_body: '',
  solution_body: '',
  status: 'available',
  release_at: '',
  due_at: '',
  solution_visible_from: '',
  pre_due_help_policy: '',
  post_due_help_policy: '',
};
const EMPTY_OBJECTIVE = {
  module_id: '',
  slug: '',
  label: '',
  description: '',
  success_criteria: '',
};
const EMPTY_PACKAGE_FORM = {
  target_slug: '',
  target_title: '',
  date_shift_days: 0,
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

async function fetchCourses(): Promise<CourseRun[]> {
  const resp = await fetch('/courses', { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load courses (${resp.status})`);
  return resp.json();
}

async function fetchCourse(slug: string): Promise<CourseDetail> {
  const resp = await fetch(`/courses/${slug}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load course (${resp.status})`);
  return resp.json();
}

async function fileToBase64(file: File): Promise<string> {
  if (typeof file.arrayBuffer !== 'function') {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result ?? '');
        resolve(result.includes(',') ? result.split(',')[1] : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
  }
  const buffer = await file.arrayBuffer();
  let binary = '';
  const bytes = new Uint8Array(buffer);
  for (let index = 0; index < bytes.byteLength; index += 1) {
    binary += String.fromCharCode(bytes[index]);
  }
  return btoa(binary);
}

function FieldId({ label, value }: { label: string; value: string | number | null }) {
  return <span className="course-id">{label}: {value ?? 'none'}</span>;
}

const RECONCILIATION_BADGE_TEXT: Record<ReconciliationFinding['kind'], string> = {
  added_by_llm: 'Added by LLM',
  instructor_objective_unsupported: 'Instructor: support weak',
  merged: 'Merged',
};

function ReconciliationBadge({ finding }: { finding: ReconciliationFinding }) {
  return (
    <span
      className={`reconciliation-badge reconciliation-badge--${finding.kind}`}
      title={finding.note}
      aria-label={`Reconciliation finding: ${RECONCILIATION_BADGE_TEXT[finding.kind]}`}
    >
      {RECONCILIATION_BADGE_TEXT[finding.kind]}
    </span>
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
    onChange(criteria.map((c, i) => (i === index ? { ...c, label } : c)));
  }
  function setDescription(index: number, description: string) {
    onChange(criteria.map((c, i) => (i === index ? { ...c, description: description || null } : c)));
  }
  function addRow() {
    if (criteria.length >= 5) return;
    onChange([...criteria, { label: '', description: null }]);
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
      <span className="criterion-editor__header">Mastery criteria (2–5)</span>
      {criteria.map((c, index) => (
        <div key={index} className="criterion-editor__row">
          <label>
            Criterion label
            <input value={c.label} onChange={(e) => setLabel(index, e.target.value)} />
          </label>
          <label>
            Criterion description
            <textarea value={c.description ?? ''} onChange={(e) => setDescription(index, e.target.value)} />
          </label>
          <div className="criterion-editor__row-actions">
            <button type="button" className="btn-secondary btn-sm" aria-label="Move criterion up" disabled={index === 0} onClick={() => move(index, -1)}>↑</button>
            <button type="button" className="btn-secondary btn-sm" aria-label="Move criterion down" disabled={index === criteria.length - 1} onClick={() => move(index, 1)}>↓</button>
            <button type="button" className="btn-secondary btn-sm" aria-label="Remove criterion" disabled={criteria.length <= 2} onClick={() => removeRow(index)}>Remove</button>
          </div>
        </div>
      ))}
      <button type="button" className="btn-secondary btn-sm" onClick={addRow} disabled={criteria.length >= 5}>
        Add criterion
      </button>
    </div>
  );
}

export function CourseConfigView() {
  const [courses, setCourses] = useState<CourseRun[]>([]);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [detail, setDetail] = useState<CourseDetail | null>(null);
  const [courseForm, setCourseForm] = useState(EMPTY_COURSE);
  const [moduleForm, setModuleForm] = useState(EMPTY_MODULE);
  const [materialForm, setMaterialForm] = useState(EMPTY_MATERIAL);
  const [assignmentForm, setAssignmentForm] = useState(EMPTY_ASSIGNMENT);
  const [objectiveForm, setObjectiveForm] = useState(EMPTY_OBJECTIVE);
  const [editingObjective, setEditingObjective] = useState<CourseObjective | null>(null);
  const [editingCriteria, setEditingCriteria] = useState<CriterionPayload[]>([]);
  const [mergeTargets, setMergeTargets] = useState<Record<number, string>>({});
  const [candidateDebug, setCandidateDebug] = useState<CandidateDebug | null>(null);
  const [reconciliationFindings, setReconciliationFindings] = useState<ReconciliationFinding[]>([]);
  const [debugAt, setDebugAt] = useState('2026-05-10T12:00:00+00:00');
  const [debug, setDebug] = useState<DebugVisibility | null>(null);
  const [mentorPreviewUserId, setMentorPreviewUserId] = useState('');
  const [mentorPreviewAssignment, setMentorPreviewAssignment] = useState('');
  const [mentorPreview, setMentorPreview] = useState<MentorToolPreview | null>(null);
  const [packageBase64, setPackageBase64] = useState('');
  const [packageFileName, setPackageFileName] = useState('');
  const [packageForm, setPackageForm] = useState(EMPTY_PACKAGE_FORM);
  const [selectedImportModules, setSelectedImportModules] = useState<Record<string, boolean>>({});
  const [packagePreview, setPackagePreview] = useState<PackagePreview | null>(null);
  const [packageResult, setPackageResult] = useState<PackageImportResult | null>(null);
  const [moduleSummaries, setModuleSummaries] = useState<Record<string, ModuleSummariesResponse>>({});
  const [summaryBrowserModule, setSummaryBrowserModule] = useState<string | null>(null);
  const [summaryFilter, setSummaryFilter] = useState({ objective_slug: '', criterion_id: '', flagged_only: false });
  const [editingSummaryUid, setEditingSummaryUid] = useState<string | null>(null);
  const [editingSummaryBody, setEditingSummaryBody] = useState('');
  const [pendingForceModule, setPendingForceModule] = useState<{ module: CourseModule; existingCount: number } | null>(null);
  const [pendingDelete, setPendingDelete] = useState<DeleteTarget | null>(null);
  const [pendingDeleteCounts, setPendingDeleteCounts] = useState<Record<string, number> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    loadCourses();
  }, []);

  useEffect(() => {
    if (!selectedSlug) {
      setDetail(null);
      return;
    }
    loadDetail(selectedSlug);
  }, [selectedSlug]);

  async function loadCourses(preferredSlug?: string | null) {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchCourses();
      setCourses(data);
      const currentSlug = selectedSlug && data.some((course) => course.slug === selectedSlug)
        ? selectedSlug
        : null;
      const nextSlug = preferredSlug === null
        ? null
        : preferredSlug ?? currentSlug ?? data[0]?.slug ?? null;
      setSelectedSlug(nextSlug);
      if (!nextSlug) setDetail(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }

  async function loadDetail(slug: string) {
    try {
      const fresh = await fetchCourse(slug);
      setDetail(fresh);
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
      const resp = await fetch(`/courses/${slug}/objective-candidates/findings`, {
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

  async function beginEditObjective(objective: CourseObjective) {
    setEditingObjective(objective);
    if (!selectedSlug) {
      setEditingCriteria([{ label: '', description: null }, { label: '', description: null }]);
      return;
    }
    try {
      const resp = await fetch(
        `/courses/${selectedSlug}/objectives/${objective.id}/criteria`,
        { headers: authHeaders() },
      );
      if (resp.ok) {
        const rows = (await resp.json()) as MasteryCriterion[];
        if (rows.length === 0) {
          setEditingCriteria([{ label: '', description: null }, { label: '', description: null }]);
        } else {
          setEditingCriteria(rows.map((r) => ({ label: r.label, description: r.description })));
        }
        return;
      }
    } catch {
      // fall through to empty default
    }
    setEditingCriteria([{ label: '', description: null }, { label: '', description: null }]);
  }

  async function submitCourse(e: FormEvent) {
    e.preventDefault();
    const resp = await fetch('/courses', {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody(courseForm),
    });
    if (!resp.ok) {
      setError(`Create course failed (${resp.status})`);
      return;
    }
    const created: CourseRun = await resp.json();
    setCourseForm(EMPTY_COURSE);
    await loadCourses(created.slug);
  }

  async function submitModule(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/modules`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody(moduleForm),
    });
    if (!resp.ok) {
      setError(`Add module failed (${resp.status})`);
      return;
    }
    setModuleForm(EMPTY_MODULE);
    await loadDetail(selectedSlug);
  }

  async function submitMaterial(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/materials`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({
        ...materialForm,
        module_id: materialForm.module_id ? Number(materialForm.module_id) : '',
      }),
    });
    if (!resp.ok) {
      setError(`Add material failed (${resp.status})`);
      return;
    }
    setMaterialForm(EMPTY_MATERIAL);
    await loadDetail(selectedSlug);
  }

  async function submitAssignment(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/assignments`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({
        ...assignmentForm,
        module_id: assignmentForm.module_id ? Number(assignmentForm.module_id) : '',
      }),
    });
    if (!resp.ok) {
      setError(`Add assignment failed (${resp.status})`);
      return;
    }
    setAssignmentForm(EMPTY_ASSIGNMENT);
    await loadDetail(selectedSlug);
  }

  async function submitObjective(e: FormEvent) {
    e.preventDefault();
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/objectives`, {
      method: 'POST',
      headers: authHeaders(),
      body: jsonBody({
        ...objectiveForm,
        module_id: objectiveForm.module_id ? Number(objectiveForm.module_id) : '',
      }),
    });
    if (!resp.ok) {
      setError(`Add objective failed (${resp.status})`);
      return;
    }
    setObjectiveForm(EMPTY_OBJECTIVE);
    await loadDetail(selectedSlug);
  }

  async function saveObjective() {
    if (!selectedSlug || !editingObjective) return;
    const submittedCriteria = editingCriteria
      .map((c) => ({ label: c.label.trim(), description: c.description }))
      .filter((c) => c.label.length > 0);
    const resp = await fetch(`/courses/${selectedSlug}/objectives/${editingObjective.id}`, {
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
    setEditingObjective(null);
    setEditingCriteria([]);
    await loadDetail(selectedSlug);
  }

  async function triggerExtraction(module: CourseModule) {
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/modules/${module.id}/objective-extraction`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Objective extraction failed (${resp.status})`);
      return;
    }
    await resp.json();
    await loadDetail(selectedSlug);
  }

  function moduleObjectivesReady(module: CourseModule): boolean {
    if (!detail) return false;
    const moduleObjectives = detail.objectives.filter(
      (o) => o.module_id === module.id && o.status === 'approved',
    );
    if (moduleObjectives.length === 0) return false;
    const group = moduleSummaries[module.slug];
    if (!group) return true; // Best-effort if we haven't loaded summaries yet.
    return moduleObjectives.every((o) => {
      const found = group.objectives.find((og) => og.id === o.id);
      // If we haven't loaded summaries for this module yet, allow indexing.
      if (!found) return true;
      return found.criteria.length >= 1;
    });
  }

  async function loadModuleSummaries(module: CourseModule) {
    if (!selectedSlug) return;
    try {
      const resp = await fetch(`/courses/${selectedSlug}/modules/${module.slug}/summaries`, {
        headers: authHeaders(),
      });
      if (!resp.ok) return;
      const data = (await resp.json()) as ModuleSummariesResponse;
      setModuleSummaries((prev) => ({ ...prev, [module.slug]: data }));
    } catch {
      // ignored
    }
  }

  async function triggerIndexing(module: CourseModule, force = false) {
    if (!selectedSlug) return;
    const qs = force ? '?force=true' : '';
    const resp = await fetch(`/courses/${selectedSlug}/modules/${module.slug}/material-indexing${qs}`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (resp.status === 409) {
      const data = await resp.json().catch(() => ({}));
      const detail = (data as { detail?: { existing_summary_count?: number } }).detail;
      setPendingForceModule({ module, existingCount: detail?.existing_summary_count ?? 0 });
      return;
    }
    if (!resp.ok) {
      setError(`Material indexing failed (${resp.status})`);
      return;
    }
    await resp.json();
    setPendingForceModule(null);
    setSummaryBrowserModule(module.slug);
    await loadModuleSummaries(module);
  }

  async function reindexObjective(objectiveSlug: string, moduleSlug: string) {
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/objectives/${objectiveSlug}/reindex`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Reindex objective failed (${resp.status})`);
      return;
    }
    await resp.json();
    const module = detail?.modules.find((m) => m.slug === moduleSlug);
    if (module) await loadModuleSummaries(module);
  }

  async function patchSummary(summaryUid: string, body: Partial<Pick<MaterialSummary, 'summary_body' | 'source_anchor' | 'support_status' | 'status'>>) {
    if (!selectedSlug) return null;
    const resp = await fetch(`/courses/${selectedSlug}/summaries/${summaryUid}`, {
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

  async function saveSummaryEdit() {
    if (!editingSummaryUid || !summaryBrowserModule) return;
    const trimmed = editingSummaryBody.trim();
    if (trimmed.length === 0) {
      setEditingSummaryUid(null);
      return;
    }
    await patchSummary(editingSummaryUid, { summary_body: trimmed });
    setEditingSummaryUid(null);
    setEditingSummaryBody('');
    const module = detail?.modules.find((m) => m.slug === summaryBrowserModule);
    if (module) await loadModuleSummaries(module);
  }

  async function approveSummary(summaryUid: string) {
    if (!summaryBrowserModule) return;
    await patchSummary(summaryUid, { status: 'approved' });
    const module = detail?.modules.find((m) => m.slug === summaryBrowserModule);
    if (module) await loadModuleSummaries(module);
  }

  async function deleteSummary(summaryUid: string) {
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/summaries/${summaryUid}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Delete summary failed (${resp.status})`);
      return;
    }
    if (!summaryBrowserModule) return;
    const module = detail?.modules.find((m) => m.slug === summaryBrowserModule);
    if (module) await loadModuleSummaries(module);
  }

  async function requestDelete(target: DeleteTarget) {
    setPendingDelete(target);
    if (target.kind === 'course run') {
      setPendingDeleteCounts(null);
      const resp = await fetch(`/courses/${target.slug}/delete-impact`, {
        headers: authHeaders(),
      });
      setPendingDeleteCounts(resp.ok ? await resp.json() : {});
      return;
    }
    if (target.kind === 'module' && selectedSlug) {
      setPendingDeleteCounts(null);
      const resp = await fetch(`/courses/${selectedSlug}/modules/${target.id}/delete-impact`, {
        headers: authHeaders(),
      });
      setPendingDeleteCounts(resp.ok ? await resp.json() : {});
      return;
    }
    setPendingDeleteCounts({});
  }

  async function confirmDelete() {
    if (!pendingDelete) return;
    const target = pendingDelete;
    const slug = selectedSlug;
    let url: string;
    if (target.kind === 'course run') {
      url = `/courses/${target.slug}`;
    } else if (!slug) {
      return;
    } else if (target.kind === 'module') {
      url = `/courses/${slug}/modules/${target.id}`;
    } else if (target.kind === 'material') {
      url = `/courses/${slug}/materials/${target.id}`;
    } else if (target.kind === 'assignment') {
      url = `/courses/${slug}/assignments/${target.id}`;
    } else {
      url = `/courses/${slug}/objectives/${target.id}`;
    }

    const resp = await fetch(url, { method: 'DELETE', headers: authHeaders() });
    if (!resp.ok) {
      setError(`Delete failed (${resp.status})`);
      return;
    }

    setPendingDelete(null);
    setPendingDeleteCounts(null);

    if (target.kind === 'course run') {
      if (selectedSlug === target.slug) {
        setSelectedSlug(null);
        setDetail(null);
        await loadCourses(null);
      } else {
        await loadCourses(selectedSlug);
      }
    } else if (slug) {
      await loadDetail(slug);
    }
  }

  async function candidateAction(candidate: ObjectiveCandidate, action: 'approve' | 'reject') {
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/objective-candidates/${candidate.id}/${action}`, {
      method: 'POST',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`${action} candidate failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function mergeCandidate(candidate: ObjectiveCandidate) {
    if (!selectedSlug) return;
    const objectiveId = Number(mergeTargets[candidate.id] || detail?.objectives[0]?.id);
    if (!objectiveId) return;
    const resp = await fetch(`/courses/${selectedSlug}/objective-candidates/${candidate.id}/merge`, {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ objective_id: objectiveId }),
    });
    if (!resp.ok) {
      setError(`Merge candidate failed (${resp.status})`);
      return;
    }
    await loadDetail(selectedSlug);
  }

  async function viewCandidateDebug(candidate: ObjectiveCandidate) {
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/objective-candidates/${candidate.id}/debug`, {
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
    const resp = await fetch(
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
    const resp = await fetch(`/courses/${selectedSlug}/debug/mentor-tools?${params.toString()}`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Mentor tool preview failed (${resp.status})`);
      return;
    }
    setMentorPreview(await resp.json());
  }

  async function exportPackage() {
    if (!selectedSlug) return;
    const resp = await fetch(`/courses/${selectedSlug}/package`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!resp.ok) {
      setError(`Export package failed (${resp.status})`);
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${selectedSlug}-course-package.zip`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function handlePackageFile(file: File | undefined) {
    if (!file) return;
    setPackageFileName(file.name);
    setPackageBase64(await fileToBase64(file));
    setPackagePreview(null);
    setPackageResult(null);
  }

  function packagePayload() {
    const selected_modules = Object.entries(selectedImportModules)
      .filter(([, selected]) => selected)
      .map(([slug]) => slug);
    return {
      package_base64: packageBase64,
      mode: 'fresh_run',
      target_slug: packageForm.target_slug || null,
      target_title: packageForm.target_title || null,
      date_shift_days: Number(packageForm.date_shift_days || 0),
      selected_modules: selected_modules.length > 0 ? selected_modules : null,
    };
  }

  async function previewPackageImport() {
    if (!packageBase64) return;
    const resp = await fetch('/courses/packages/preview', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify(packagePayload()),
    });
    const data = await resp.json();
    if (!resp.ok) {
      setError(`Import preview failed (${resp.status})`);
      return;
    }
    setPackagePreview(data);
    if (data.parse_tree?.modules && Object.keys(selectedImportModules).length === 0) {
      setSelectedImportModules(Object.fromEntries(data.parse_tree.modules.map((m: { slug: string }) => [m.slug, true])));
    }
  }

  async function executePackageImport() {
    if (!packageBase64) return;
    const resp = await fetch('/courses/packages/import', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify(packagePayload()),
    });
    const data = await resp.json();
    if (!resp.ok) {
      setPackageResult({ valid: false, creates: [], conflicts: [], skips: [], errors: Array.isArray(data.detail) ? data.detail : [{ path: 'package', message: `Import failed (${resp.status})` }] });
      return;
    }
    setPackageResult(data);
    await loadCourses(data.target_slug || packageForm.target_slug || undefined);
  }

  async function handleMaterialFile(file: File | undefined) {
    if (!file) return;
    const raw = typeof file.text === 'function'
      ? await file.text()
      : await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result ?? ''));
        reader.onerror = () => reject(reader.error);
        reader.readAsText(file);
      });

    const lowerName = file.name.toLowerCase();
    if (lowerName.endsWith('.ipynb')) {
      try {
        const body = ipynbToMarkdown(raw);
        setMaterialForm((f) => ({ ...f, body, content_type: 'markdown' }));
      } catch (error) {
        const message = error instanceof NotebookParseError ? error.message : String(error);
        setError(`Could not parse notebook: ${message}`);
      }
      return;
    }

    setMaterialForm((f) => ({
      ...f,
      body: raw,
      content_type: lowerName.endsWith('.md') || lowerName.endsWith('.markdown') ? 'markdown' : 'text',
    }));
  }

  const modules = detail?.modules ?? [];
  const candidates = detail?.objective_candidates ?? [];

  return (
    <div className="course-config-view">
      <header>
        <h1>Course Configuration</h1>
        <div>
          <button className="btn-secondary" onClick={() => navigate('instructor-assistant')}>Instructor Assistant</button>
          <button className="btn-secondary" onClick={() => navigate('manager-home')}>Back</button>
        </div>
      </header>
      <main>
        {error && <p className="error-message">{error}</p>}
        {loading && <p>Loading…</p>}

        <section className="course-config-layout">
          <aside className="course-sidebar">
            <form className="course-panel" onSubmit={submitCourse}>
              <h2>Course runs</h2>
              <label>
                Course slug
                <input value={courseForm.slug} onChange={(e) => setCourseForm((f) => ({ ...f, slug: e.target.value }))} required />
              </label>
              <label>
                Course title
                <input value={courseForm.title} onChange={(e) => setCourseForm((f) => ({ ...f, title: e.target.value }))} required />
              </label>
              <label>
                Timezone
                <input value={courseForm.timezone} onChange={(e) => setCourseForm((f) => ({ ...f, timezone: e.target.value }))} />
              </label>
              <button className="btn-primary" type="submit">Create course</button>
            </form>

            <div className="course-list" aria-label="Course runs">
              {courses.map((course) => (
                <div key={course.slug} className="course-list__row">
                  <button
                    type="button"
                    className={course.slug === selectedSlug ? 'course-list__item course-list__item--active' : 'course-list__item'}
                    onClick={() => setSelectedSlug(course.slug)}
                  >
                    <strong>{course.title}</strong>
                    <FieldId label="slug" value={course.slug} />
                    <FieldId label="id" value={course.id} />
                  </button>
                  <button
                    type="button"
                    className="record-delete-btn"
                    aria-label={`Delete course run ${course.title}`}
                    onClick={() => requestDelete({ kind: 'course run', slug: course.slug, label: course.title })}
                  >
                    ×
                  </button>
                </div>
              ))}
              {courses.length === 0 && <p className="empty-state">No course runs yet.</p>}
            </div>
          </aside>

          <div className="course-workspace">
            {detail && (
              <>
                <section className="course-summary">
                  <div>
                    <h2>{detail.run.title}</h2>
                    <FieldId label="slug" value={detail.run.slug} />
                    <FieldId label="run_uid" value={detail.run.run_uid} />
                  </div>
                  <div className="course-summary__counts">
                    <span>{modules.length} modules</span>
                    <span>{detail.materials.length} materials</span>
                    <span>{detail.assignments.length} assignments</span>
                    <span>{detail.objectives.length} objectives</span>
                  </div>
                </section>

                <section className="course-grid">
                  <form className="course-panel" onSubmit={submitModule}>
                    <h2>Modules</h2>
                    <label>Module slug<input value={moduleForm.slug} onChange={(e) => setModuleForm((f) => ({ ...f, slug: e.target.value }))} required /></label>
                    <label>Module title<input value={moduleForm.title} onChange={(e) => setModuleForm((f) => ({ ...f, title: e.target.value }))} required /></label>
                    <label>Position<input type="number" value={moduleForm.position} onChange={(e) => setModuleForm((f) => ({ ...f, position: Number(e.target.value) }))} /></label>
                    <button className="btn-primary" type="submit">Add module</button>
                    <div className="record-list">
                      {modules.map((m) => {
                        const indexed = moduleSummaries[m.slug];
                        const indexedCount = indexed
                          ? indexed.objectives.reduce((sum, o) => sum + o.summaries.length, 0)
                          : null;
                        const ready = moduleObjectivesReady(m);
                        return (
                          <div key={m.id} className="record-row">
                            <strong>{m.title}</strong>
                            <FieldId label="slug" value={m.slug} />
                            <FieldId label="id" value={m.id} />
                            <button type="button" className="btn-secondary btn-sm" onClick={() => triggerExtraction(m)}>
                              Extract objectives for {m.slug}
                            </button>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              disabled={!ready}
                              onClick={() => triggerIndexing(m)}
                              aria-label={`Index materials for ${m.slug}`}
                            >
                              Index materials
                            </button>
                            {indexedCount !== null && indexedCount > 0 && (
                              <span className="indexing-status">{indexedCount} summaries</span>
                            )}
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              onClick={() => {
                                setSummaryBrowserModule(m.slug);
                                loadModuleSummaries(m);
                              }}
                            >
                              Browse summaries
                            </button>
                            <button
                              type="button"
                              className="record-delete-btn"
                              aria-label={`Delete module ${m.title}`}
                              onClick={() => requestDelete({ kind: 'module', id: m.id, label: m.title })}
                            >
                              ×
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  </form>

                  <form className="course-panel" onSubmit={submitMaterial}>
                    <h2>Materials</h2>
                    <label>Material slug<input value={materialForm.slug} onChange={(e) => setMaterialForm((f) => ({ ...f, slug: e.target.value }))} required /></label>
                    <label>Material title<input value={materialForm.title} onChange={(e) => setMaterialForm((f) => ({ ...f, title: e.target.value }))} required /></label>
                    <label>Module<select value={materialForm.module_id} onChange={(e) => setMaterialForm((f) => ({ ...f, module_id: e.target.value }))}><option value="">None</option>{modules.map((m) => <option key={m.id} value={m.id}>{m.slug}</option>)}</select></label>
                    <label>Content type<select value={materialForm.content_type} onChange={(e) => setMaterialForm((f) => ({ ...f, content_type: e.target.value as 'markdown' | 'text' }))}><option value="markdown">Markdown</option><option value="text">Text</option></select></label>
                    <label>Material file<input type="file" accept=".md,.markdown,.txt,.ipynb,text/plain,text/markdown,application/x-ipynb+json" onChange={(e) => handleMaterialFile(e.target.files?.[0])} /></label>
                    <label>Material body<textarea value={materialForm.body} onChange={(e) => setMaterialForm((f) => ({ ...f, body: e.target.value }))} required /></label>
                    <button className="btn-primary" type="submit">Add material</button>
                    <div className="record-list">
                      {detail.materials.map((m) => (
                        <div key={m.id} className="record-row">
                          <strong>{m.title}</strong>
                          <FieldId label="slug" value={m.slug} />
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
                  </form>

                  <form className="course-panel" onSubmit={submitAssignment}>
                    <h2>Assignments</h2>
                    <label>Assignment slug<input value={assignmentForm.slug} onChange={(e) => setAssignmentForm((f) => ({ ...f, slug: e.target.value }))} required /></label>
                    <label>Assignment title<input value={assignmentForm.title} onChange={(e) => setAssignmentForm((f) => ({ ...f, title: e.target.value }))} required /></label>
                    <label>Release at<input value={assignmentForm.release_at} onChange={(e) => setAssignmentForm((f) => ({ ...f, release_at: e.target.value }))} /></label>
                    <label>Due at<input value={assignmentForm.due_at} onChange={(e) => setAssignmentForm((f) => ({ ...f, due_at: e.target.value }))} /></label>
                    <label>Solution visible from<input value={assignmentForm.solution_visible_from} onChange={(e) => setAssignmentForm((f) => ({ ...f, solution_visible_from: e.target.value }))} /></label>
                    <label>Assignment prompt<textarea value={assignmentForm.prompt_body} onChange={(e) => setAssignmentForm((f) => ({ ...f, prompt_body: e.target.value }))} required /></label>
                    <label>Solution body<textarea value={assignmentForm.solution_body} onChange={(e) => setAssignmentForm((f) => ({ ...f, solution_body: e.target.value }))} /></label>
                    <label>Pre-due help policy<input value={assignmentForm.pre_due_help_policy} onChange={(e) => setAssignmentForm((f) => ({ ...f, pre_due_help_policy: e.target.value }))} /></label>
                    <label>Post-due help policy<input value={assignmentForm.post_due_help_policy} onChange={(e) => setAssignmentForm((f) => ({ ...f, post_due_help_policy: e.target.value }))} /></label>
                    <button className="btn-primary" type="submit">Add assignment</button>
                    <div className="record-list">
                      {detail.assignments.map((a) => (
                        <div key={a.id} className="record-row">
                          <strong>{a.title}</strong>
                          <FieldId label="slug" value={a.slug} />
                          <FieldId label="id" value={a.id} />
                          <span>solution: {a.solution_visible_from || 'locked'}</span>
                          <button
                            type="button"
                            className="record-delete-btn"
                            aria-label={`Delete assignment ${a.title}`}
                            onClick={() => requestDelete({ kind: 'assignment', id: a.id, label: a.title })}
                          >
                            ×
                          </button>
                        </div>
                      ))}
                    </div>
                  </form>

                  <form className="course-panel" onSubmit={submitObjective}>
                    <h2>Approved objectives</h2>
                    <label>Objective slug<input value={objectiveForm.slug} onChange={(e) => setObjectiveForm((f) => ({ ...f, slug: e.target.value }))} required /></label>
                    <label>Objective label<input value={objectiveForm.label} onChange={(e) => setObjectiveForm((f) => ({ ...f, label: e.target.value }))} required /></label>
                    <label>Description<textarea value={objectiveForm.description} onChange={(e) => setObjectiveForm((f) => ({ ...f, description: e.target.value }))} /></label>
                    <label>Success criteria<textarea value={objectiveForm.success_criteria} onChange={(e) => setObjectiveForm((f) => ({ ...f, success_criteria: e.target.value }))} /></label>
                    <button className="btn-primary" type="submit">Add objective</button>
                    <div className="record-list">
                      {detail.objectives.map((o) => (
                        editingObjective?.id === o.id ? (
                          <div key={o.id} className="record-row record-row--edit" data-testid="objective-edit-row">
                            <label>Objective label<input value={editingObjective.label} onChange={(e) => setEditingObjective((v) => v && { ...v, label: e.target.value })} /></label>
                            <label>Objective slug<input value={editingObjective.slug} onChange={(e) => setEditingObjective((v) => v && { ...v, slug: e.target.value })} /></label>
                            <CriterionEditor
                              criteria={editingCriteria}
                              onChange={setEditingCriteria}
                            />
                            <button className="btn-primary" type="button" onClick={saveObjective}>Save objective</button>
                          </div>
                        ) : (
                          <div key={o.id} className="record-row">
                            <strong>{o.label}</strong>
                            <FieldId label="slug" value={o.slug} />
                            <FieldId label="id" value={o.id} />
                            <button type="button" className="btn-secondary btn-sm" onClick={() => beginEditObjective(o)}>Edit objective</button>
                            <button
                              type="button"
                              className="record-delete-btn"
                              aria-label={`Delete objective ${o.label}`}
                              onClick={() => requestDelete({ kind: 'objective', id: o.id, label: o.label })}
                            >
                              ×
                            </button>
                          </div>
                        )
                      ))}
                    </div>
                  </form>
                </section>

                <section className="course-panel">
                  <h2>Objective candidates</h2>
                  <div className="record-list">
                    {candidates.length === 0 && <p className="empty-state">No candidates yet.</p>}
                    {candidates.map((candidate) => (
                      <div key={candidate.id} className="record-row objective-candidate-row">
                        <div className="candidate-main">
                          <strong>{candidate.label}</strong>
                          <FieldId label="slug" value={candidate.slug} />
                          <FieldId label="status" value={candidate.status} />
                          {candidate.rationale && <p>{candidate.rationale}</p>}
                          <span>Sources: {candidate.source_material_slugs.join(', ') || 'none'}</span>
                          {reconciliationFindings
                            .filter((f) => f.unified_slug === candidate.slug)
                            .map((finding, index) => (
                              <ReconciliationBadge key={`${candidate.id}-${index}`} finding={finding} />
                            ))}
                        </div>
                        <div className="candidate-actions">
                          <button type="button" className="btn-secondary btn-sm" onClick={() => candidateAction(candidate, 'approve')}>Approve candidate</button>
                          <button type="button" className="btn-secondary btn-sm" onClick={() => candidateAction(candidate, 'reject')}>Reject candidate</button>
                          <label>
                            Merge target
                            <select
                              value={mergeTargets[candidate.id] ?? String(detail.objectives[0]?.id ?? '')}
                              onChange={(e) => setMergeTargets((targets) => ({ ...targets, [candidate.id]: e.target.value }))}
                            >
                              {detail.objectives.map((objective) => (
                                <option key={objective.id} value={objective.id}>{objective.label}</option>
                              ))}
                            </select>
                          </label>
                          <button type="button" className="btn-secondary btn-sm" disabled={detail.objectives.length === 0} onClick={() => mergeCandidate(candidate)}>Merge candidate</button>
                          <button type="button" className="btn-secondary btn-sm" onClick={() => viewCandidateDebug(candidate)}>View audit debug</button>
                        </div>
                        {candidateDebug?.candidate.id === candidate.id && (
                          <div className="candidate-debug">
                            <h3>Audit debug</h3>
                            <span>Status: {candidateDebug.audit_log?.status ?? candidate.status}</span>
                            <span>Validation: {candidateDebug.audit_log?.validation_error ?? 'none'}</span>
                            <pre>{candidateDebug.audit_log?.rendered_prompt ?? 'No rendered prompt'}</pre>
                            <pre>{candidateDebug.audit_log?.raw_output ?? 'No raw output'}</pre>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                  {(() => {
                    const candidateSlugs = new Set(candidates.map((c) => c.slug));
                    const orphans = reconciliationFindings.filter(
                      (f) => !f.unified_slug || !candidateSlugs.has(f.unified_slug),
                    );
                    if (orphans.length === 0) return null;
                    return (
                      <div className="reconciliation-orphans">
                        <h3>Other findings</h3>
                        {orphans.map((finding, index) => (
                          <div key={index} className="record-row">
                            <ReconciliationBadge finding={finding} />
                            {finding.instructor_label && <span>{finding.instructor_label}</span>}
                            <span>{finding.note}</span>
                          </div>
                        ))}
                      </div>
                    );
                  })()}
                </section>

                {pendingForceModule && (
                  <section className="course-panel" role="dialog" aria-label="Force re-index confirmation">
                    <h2>Module already indexed</h2>
                    <p>
                      Re-running indexing for{' '}
                      <strong>{pendingForceModule.module.slug}</strong> will delete{' '}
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

                {summaryBrowserModule && (() => {
                  const group = moduleSummaries[summaryBrowserModule];
                  if (!group) return null;
                  let visibleObjectives = group.objectives;
                  if (summaryFilter.objective_slug) {
                    visibleObjectives = visibleObjectives.filter(
                      (o) => o.slug === summaryFilter.objective_slug,
                    );
                  }
                  return (
                    <section className="course-panel summary-browser" aria-label="Summary browser">
                      <h2>Summary browser — {group.module.slug}</h2>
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
                                        <button type="button" className="btn-primary btn-sm" onClick={saveSummaryEdit}>Save</button>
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
                                          onClick={() => reindexObjective(objectiveGroup.slug, group.module.slug)}
                                          aria-label="Re-run objective indexing"
                                        >
                                          Re-run objective
                                        </button>
                                        <button
                                          type="button"
                                          className="btn-secondary btn-sm"
                                          onClick={() => approveSummary(summary.summary_uid)}
                                          aria-label="Approve summary"
                                          disabled={summary.status === 'approved'}
                                        >
                                          Approve
                                        </button>
                                        <button
                                          type="button"
                                          className="btn-secondary btn-sm"
                                          onClick={() => deleteSummary(summary.summary_uid)}
                                          aria-label="Delete summary"
                                        >
                                          Delete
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
                    </section>
                  );
                })()}

                <section className="course-panel course-debug-panel">
                  <h2>Course packages</h2>
                  <div className="debug-toolbar">
                    <button type="button" className="btn-primary" onClick={exportPackage}>Export package</button>
                    <label>Package file<input type="file" accept=".zip,application/zip" onChange={(e) => handlePackageFile(e.target.files?.[0])} /></label>
                  </div>
                  {packageFileName && <p className="empty-state">Selected package: {packageFileName}</p>}
                  <div className="debug-toolbar">
                    <label>Target slug<input value={packageForm.target_slug} onChange={(e) => setPackageForm((f) => ({ ...f, target_slug: e.target.value }))} /></label>
                    <label>Target title<input value={packageForm.target_title} onChange={(e) => setPackageForm((f) => ({ ...f, target_title: e.target.value }))} /></label>
                    <label>Date shift days<input type="number" value={packageForm.date_shift_days} onChange={(e) => setPackageForm((f) => ({ ...f, date_shift_days: Number(e.target.value) }))} /></label>
                    <button type="button" className="btn-secondary" disabled={!packageBase64} onClick={previewPackageImport}>Preview import</button>
                    <button type="button" className="btn-primary" disabled={!packagePreview?.valid || (packagePreview.conflicts?.length ?? 0) > 0} onClick={executePackageImport}>Execute import</button>
                  </div>
                  {packagePreview?.parse_tree?.modules && (
                    <div className="record-list" aria-label="Import modules">
                      {packagePreview.parse_tree.modules.map((module) => (
                        <label key={module.slug} className="record-row">
                          <input
                            type="checkbox"
                            checked={selectedImportModules[module.slug] ?? module.selected}
                            onChange={(e) => setSelectedImportModules((values) => ({ ...values, [module.slug]: e.target.checked }))}
                          />
                          <strong>{module.slug}</strong>
                        </label>
                      ))}
                    </div>
                  )}
                  {(packagePreview || packageResult) && (
                    <div className="debug-results">
                      <h3>Import preview</h3>
                      <span>Target: {(packageResult || packagePreview)?.target_slug ?? 'auto'}</span>
                      <h3>Creates</h3>
                      {(packageResult || packagePreview)?.creates.map((item) => <div key={`create-${item.kind}-${item.slug}`} className="record-row"><strong>{item.kind}</strong><FieldId label="slug" value={item.slug} /></div>)}
                      <h3>Conflicts</h3>
                      {(packageResult || packagePreview)?.conflicts.map((item) => <div key={`conflict-${item.kind}-${item.slug}`} className="record-row"><strong>{item.kind}</strong><FieldId label="slug" value={item.slug} /><span>{item.reason}</span></div>)}
                      <h3>Skips</h3>
                      {(packageResult || packagePreview)?.skips.map((item) => <div key={`skip-${item.kind}-${item.slug}`} className="record-row"><strong>{item.kind}</strong><FieldId label="slug" value={item.slug} /><span>{item.reason}</span></div>)}
                      {packageResult?.created && (
                        <>
                          <h3>Created</h3>
                          {packageResult.created.map((item) => <div key={`created-${item.kind}-${item.slug}`} className="record-row"><strong>{item.kind}</strong><FieldId label="slug" value={item.slug} /></div>)}
                        </>
                      )}
                      {(packageResult || packagePreview)?.errors?.map((item) => <div key={`${item.path}-${item.message}`} className="record-row"><strong>{item.path}</strong><span>{item.message}</span></div>)}
                    </div>
                  )}
                  <h2>Visibility debug</h2>
                  <div className="debug-toolbar">
                    <label>Selected datetime<input value={debugAt} onChange={(e) => setDebugAt(e.target.value)} /></label>
                    <button type="button" className="btn-primary" onClick={refreshVisibility}>Refresh visibility</button>
                  </div>
                  {debug && (
                    <div className="debug-results">
                      <h3>Materials</h3>
                      {debug.materials.map((item) => <div key={item.record.slug} className="record-row"><strong>{item.record.title}</strong><FieldId label="slug" value={item.record.slug ?? null} /><span>{item.visible ? 'visible' : 'hidden'}</span><span>{item.reason}</span></div>)}
                      <h3>Assignments</h3>
                      {debug.assignments.map((item) => <div key={item.record.slug} className="record-row"><strong>{item.record.title}</strong><FieldId label="slug" value={item.record.slug ?? null} /><span>{item.visible ? 'visible' : 'hidden'}</span><span>{item.reason}</span><span>{item.solution_visible ? 'solution unlocked' : 'solution locked'}</span><span>{item.solution_locked_reason}</span></div>)}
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
                          <strong>{state.objective_label ?? state.objective_slug ?? state.objective_id}</strong>
                          <span>{state.current_status}</span>
                          <span>{state.trend}</span>
                        </div>
                      ))}
                      <h3>Course context</h3>
                      {mentorPreview.course_context.materials.map((material) => (
                        <div key={material.slug} className="record-row"><strong>{material.title}</strong><FieldId label="slug" value={material.slug ?? null} /></div>
                      ))}
                      {mentorPreview.course_context.assignments.map((assignment) => (
                        <div key={assignment.slug} className="record-row"><strong>{assignment.title}</strong><FieldId label="slug" value={assignment.slug ?? null} /><span>{assignment.visible ? 'visible' : 'hidden'}</span><span>{assignment.solution_visible ? 'solution unlocked' : 'solution locked'}</span><span>{assignment.lock_reason}</span></div>
                      ))}
                      {mentorPreview.course_context.withheld_content_summary && (
                        <p className="muted">{mentorPreview.course_context.withheld_content_summary}</p>
                      )}
                      {mentorPreview.assignment_context && (
                        <>
                          <h3>Assignment context</h3>
                          <div className="record-row">
                            <strong>{mentorPreview.assignment_context.title}</strong>
                            <FieldId label="slug" value={mentorPreview.assignment_context.slug} />
                            <span>{mentorPreview.assignment_context.solution_body ? 'solution included' : 'solution withheld'}</span>
                            <span>{mentorPreview.assignment_context.solution_locked_reason}</span>
                          </div>
                          {mentorPreview.assignment_context.withheld_content.map((item) => (
                            <div key={item.field} className="record-row"><strong>{item.field}</strong><span>{item.reason}</span></div>
                          ))}
                        </>
                      )}
                    </div>
                  )}
                </section>
              </>
            )}
          </div>
        </section>
      </main>
      {pendingDelete && (
        <ConfirmDeleteModal
          title={`Delete ${pendingDelete.kind}`}
          itemLabel={<strong>{pendingDelete.label}</strong>}
          childCounts={pendingDeleteCounts}
          onBack={() => {
            setPendingDelete(null);
            setPendingDeleteCounts(null);
          }}
          onConfirm={confirmDelete}
        />
      )}
    </div>
  );
}
