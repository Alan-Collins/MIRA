import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { HelpIcon } from '../components/HelpIcon';


type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  manager_prompt: string | null;
  topics: string | null;
  ta_topics: TaTopic[];
  persona_names: string | null;
  mode: string | null;
  focus: string | null;
  starter_code: string | null;
  starter_code_language: string | null;
  is_active: boolean;
  allow_student_reset: boolean;
  created_at: string;
  updated_at: string;
  slug: string | null;
  course_run_id: number | null;
  module_id: number | null;
  status: string;
  available_from: string | null;
  available_until: string | null;
  archived_at: string | null;
  objective_references: ObjectiveReference[];
  completion_criteria: string | null;
  hidden_tests?: string | null;
  hidden_test_language?: string | null;
};

type CourseRun = {
  id: number;
  slug: string;
  title: string;
};

type CourseModule = {
  id: number;
  course_run_id: number;
  slug: string;
  title: string;
};

type CourseObjective = {
  id: number;
  course_run_id: number;
  module_id: number | null;
  slug: string;
  label: string;
  description: string | null;
  success_criteria: string | null;
};

type CourseDetail = {
  run: CourseRun;
  modules: CourseModule[];
  objectives: CourseObjective[];
};

type ObjectiveReference = {
  objective_slug: string;
  success_criteria: string[];
};

type TaExpectedComponent = {
  objective_slug: string;
  component: string;
};

type TaTopic = {
  uid: string;
  question: string;
  expected_components: TaExpectedComponent[];
};

type MetaFormState = {
  slug: string;
  course_run_id: string;
  module_id: string;
  status: string;
  available_from: string;
  available_until: string;
  archived_at: string;
  objective_references: ObjectiveReference[];
  completion_criteria: string;
  hidden_tests: string;
  hidden_test_language: string;
};

type TabKind = 'ta_office_hours' | 'pair_coding';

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
  mode: string;
  focus: string;
  starter_code: string;
  starter_code_language: string;
  allow_student_reset: boolean;
};

function makeTaTopic(): TaTopic {
  return {
    uid: `topic-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    question: '',
    expected_components: [{ objective_slug: '', component: '' }],
  };
}

function emptyTaForm(): TaFormState {
  return { title: '', ta_topics: [makeTaTopic()], manager_prompt: '', allow_student_reset: true };
}
const EMPTY_PAIR_FORM: PairFormState = {
  title: '', description: '', manager_prompt: '',
  mode: 'driver', focus: 'medium', starter_code: '', starter_code_language: 'python', allow_student_reset: true,
};
const EMPTY_META_FORM: MetaFormState = {
  slug: '',
  course_run_id: '',
  module_id: '',
  status: 'draft',
  available_from: '',
  available_until: '',
  archived_at: '',
  objective_references: [],
  completion_criteria: '',
  hidden_tests: '',
  hidden_test_language: 'python',
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

async function fetchExercises(kind: TabKind): Promise<Exercise[]> {
  const resp = await fetch(`/exercises?kind=${kind}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load exercises (${resp.status})`);
  return resp.json();
}

async function fetchCourseRuns(): Promise<CourseRun[]> {
  const resp = await fetch('/courses', { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load course runs (${resp.status})`);
  const data = await resp.json();
  return Array.isArray(data) ? data : [];
}

async function fetchCourseDetail(slug: string): Promise<CourseDetail> {
  const resp = await fetch(`/courses/${slug}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load course detail (${resp.status})`);
  return resp.json();
}

function toInputDateTime(value: string | null | undefined): string {
  if (!value) return '';
  return value.slice(0, 16);
}

export function ExerciseConfigView() {
  const [activeTab, setActiveTab] = useState<TabKind>('ta_office_hours');
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [taForm, setTaForm] = useState<TaFormState>(() => emptyTaForm());
  const [pairForm, setPairForm] = useState<PairFormState>(EMPTY_PAIR_FORM);
  const [metaForm, setMetaForm] = useState<MetaFormState>(EMPTY_META_FORM);
  const [courseRuns, setCourseRuns] = useState<CourseRun[]>([]);
  const [courseDetail, setCourseDetail] = useState<CourseDetail | null>(null);
  const [availabilityDebug, setAvailabilityDebug] = useState<Record<string, unknown> | null>(null);
  const [debugExerciseId, setDebugExerciseId] = useState<string>('');
  const [debugAt, setDebugAt] = useState('');
  const [deleteTarget, setDeleteTarget] = useState<Exercise | null>(null);
  const [editWarningCount, setEditWarningCount] = useState<number | null>(null);
  const safeCourseRuns = Array.isArray(courseRuns) ? courseRuns : [];
  const safeModules = Array.isArray(courseDetail?.modules) ? courseDetail.modules : [];
  const safeObjectives = Array.isArray(courseDetail?.objectives) ? courseDetail.objectives : [];

  useEffect(() => {
    setLoading(true);
    setShowForm(false);
    setError(null);
    fetchExercises(activeTab)
      .then((data) => { setExercises(data); setLoading(false); })
      .catch((e: Error) => { setError(e.message); setLoading(false); });
  }, [activeTab]);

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
        setMetaForm((f) => ({
          ...f,
          course_run_id: f.course_run_id || String(selected.id),
        }));
      }
    } catch {
      setCourseRuns([]);
      setCourseDetail(null);
    }
  }

  async function handleCourseRunChange(runId: string) {
    setMetaForm((f) => ({ ...f, course_run_id: runId, module_id: '', objective_references: [] }));
    const selected = safeCourseRuns.find((run) => String(run.id) === runId);
    if (!selected) {
      setCourseDetail(null);
      return;
    }
    try {
      setCourseDetail(await fetchCourseDetail(selected.slug));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  function openCreate() {
    setEditingId(null);
    setTaForm(emptyTaForm());
    setPairForm(EMPTY_PAIR_FORM);
    setMetaForm(EMPTY_META_FORM);
    setShowForm(true);
    void loadCourseData();
  }

  function openEdit(ex: Exercise) {
    setEditingId(ex.id);
    if (activeTab === 'ta_office_hours') {
      setTaForm({
        title: ex.title,
        ta_topics: ex.ta_topics?.length ? ex.ta_topics : [makeTaTopic()],
        manager_prompt: ex.manager_prompt ?? '',
        allow_student_reset: ex.allow_student_reset ?? true,
      });
    } else {
      setPairForm({
        title: ex.title,
        description: ex.description ?? '',
        manager_prompt: ex.manager_prompt ?? '',
        mode: ex.mode ?? 'driver',
        focus: ex.focus ?? 'medium',
        starter_code: ex.starter_code ?? '',
        starter_code_language: ex.starter_code_language ?? 'python',
        allow_student_reset: ex.allow_student_reset ?? true,
      });
    }
    setMetaForm({
      slug: ex.slug ?? '',
      course_run_id: ex.course_run_id ? String(ex.course_run_id) : '',
      module_id: ex.module_id ? String(ex.module_id) : '',
      status: ex.status ?? 'draft',
      available_from: toInputDateTime(ex.available_from),
      available_until: toInputDateTime(ex.available_until),
      archived_at: toInputDateTime(ex.archived_at),
      objective_references: ex.objective_references ?? [],
      completion_criteria: ex.completion_criteria ?? '',
      hidden_tests: ex.hidden_tests ?? '',
      hidden_test_language: ex.hidden_test_language ?? ex.starter_code_language ?? 'python',
    });
    setShowForm(true);
    void loadCourseData(ex.course_run_id);
  }

  async function handleSave() {
    if (editingId !== null) {
      // Check active session count before saving an edit
      const countResp = await fetch(`/exercises/${editingId}/session-count`, { headers: authHeaders() });
      if (countResp.ok) {
        const { active_count } = await countResp.json() as { active_count: number };
        if (active_count > 0) {
          setEditWarningCount(active_count);
          return;
        }
      }
    }
    await doSave();
  }

  async function doSave() {
    const schedule = {
      slug: metaForm.slug || null,
      course_run_id: metaForm.course_run_id ? Number(metaForm.course_run_id) : null,
      module_id: metaForm.module_id ? Number(metaForm.module_id) : null,
      status: metaForm.status,
      available_from: metaForm.available_from || null,
      available_until: metaForm.available_until || null,
      archived_at: metaForm.archived_at || null,
      objective_references: metaForm.objective_references,
      completion_criteria: metaForm.completion_criteria || null,
    };
    const shared = activeTab === 'ta_office_hours'
      ? {
          kind: activeTab,
          title: taForm.title,
          description: null,
          ta_topics: taForm.ta_topics.map((topic) => ({
            ...topic,
            question: topic.question.trim(),
            expected_components: topic.expected_components
              .map((component) => ({
                objective_slug: component.objective_slug.trim(),
                component: component.component.trim(),
              }))
              .filter((component) => component.objective_slug && component.component),
          })),
          manager_prompt: taForm.manager_prompt || null,
          allow_student_reset: taForm.allow_student_reset,
          ...schedule,
        }
      : {
          kind: activeTab,
          title: pairForm.title,
          description: pairForm.description || null,
          manager_prompt: pairForm.manager_prompt || null,
          mode: pairForm.mode,
          focus: pairForm.focus,
          starter_code: pairForm.starter_code || null,
          starter_code_language: pairForm.starter_code_language,
          allow_student_reset: pairForm.allow_student_reset,
          ...schedule,
          hidden_tests: metaForm.hidden_tests || null,
          hidden_test_language: metaForm.hidden_tests ? metaForm.hidden_test_language : null,
        };

    const url = editingId === null ? '/exercises' : `/exercises/${editingId}`;
    const method = editingId === null ? 'POST' : 'PUT';
    const resp = await fetch(url, { method, headers: authHeaders(), body: JSON.stringify(shared) });
    if (!resp) {
      setError('Save failed');
      return;
    }
    if (!resp.ok) {
      setError(`Save failed (${resp.status})`);
      return;
    }
    setShowForm(false);
    setEditWarningCount(null);
    try {
      setExercises(await fetchExercises(activeTab));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  async function handleDeleteConfirm() {
    if (!deleteTarget) return;
    const resp = await fetch(`/exercises/${deleteTarget.id}`, { method: 'DELETE', headers: authHeaders() });
    if (!resp.ok) {
      setError(`Delete failed (${resp.status})`);
      setDeleteTarget(null);
      return;
    }
    setDeleteTarget(null);
    try {
      setExercises(await fetchExercises(activeTab));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  async function handleActivate(ex: Exercise) {
    const resp = await fetch(`/exercises/${ex.id}/activate`, { method: 'POST', headers: authHeaders() });
    if (!resp.ok) {
      setError(`Activate failed (${resp.status})`);
      return;
    }
    try {
      setExercises(await fetchExercises(activeTab));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  async function handleDeactivate(ex: Exercise) {
    if (!window.confirm(`Deactivate "${ex.title}"? Students won't be able to start new sessions.`)) return;
    const resp = await fetch(`/exercises/${ex.id}/deactivate`, { method: 'POST', headers: authHeaders() });
    if (!resp.ok) {
      setError(`Deactivate failed (${resp.status})`);
      return;
    }
    try {
      setExercises(await fetchExercises(activeTab));
    } catch (e: unknown) {
      setError((e as Error).message);
    }
  }

  function toggleObjective(objective: CourseObjective, checked: boolean) {
    setMetaForm((f) => {
      if (!checked) {
        return {
          ...f,
          objective_references: f.objective_references.filter((ref) => ref.objective_slug !== objective.slug),
        };
      }
      if (f.objective_references.some((ref) => ref.objective_slug === objective.slug)) return f;
      const suggested = objective.success_criteria
        ? objective.success_criteria.split('\n').map((item) => item.trim()).filter(Boolean)
        : [];
      return {
        ...f,
        objective_references: [
          ...f.objective_references,
          { objective_slug: objective.slug, success_criteria: suggested },
        ],
      };
    });
  }

  function updateObjectiveCriteria(objectiveSlug: string, text: string) {
    setMetaForm((f) => ({
      ...f,
      objective_references: f.objective_references.map((ref) => (
        ref.objective_slug === objectiveSlug
          ? { ...ref, success_criteria: text.split('\n').map((item) => item.trim()).filter(Boolean) }
          : ref
      )),
    }));
  }

  async function loadAvailabilityDebug() {
    if (!debugExerciseId) return;
    const qs = debugAt ? `?at=${encodeURIComponent(debugAt)}` : '';
    const resp = await fetch(`/exercises/${debugExerciseId}/debug/availability${qs}`, {
      headers: authHeaders(),
    });
    if (!resp.ok) {
      setError(`Availability debug failed (${resp.status})`);
      return;
    }
    setAvailabilityDebug(await resp.json() as Record<string, unknown>);
  }

  if (loading) return <div>Loading…</div>;

  return (
    <div className="exercise-config-view">
      <header>
        <h1>Exercise Configuration</h1>
        <div>
          <button className="btn-secondary" onClick={() => navigate('manager-home')}>Back</button>
        </div>
      </header>
      <main>
        {error && <p className="error-message">{error}</p>}

        <div className="tab-bar">
          <button
            className={`tab-btn ${activeTab === 'ta_office_hours' ? 'tab-btn--active' : ''}`}
            onClick={() => setActiveTab('ta_office_hours')}
          >
            TA Office Hours
          </button>
          <button
            className={`tab-btn ${activeTab === 'pair_coding' ? 'tab-btn--active' : ''}`}
            onClick={() => setActiveTab('pair_coding')}
          >
            Pair Coding
          </button>
        </div>

        <div className="toolbar">
          <button className="btn-primary" onClick={openCreate}>New exercise</button>
        </div>

        {showForm && (
          <form className="exercise-form" onSubmit={(e) => { e.preventDefault(); handleSave(); }}>
            <h2>{editingId === null ? 'New exercise' : 'Edit exercise'}</h2>

            <section className="form-section" aria-label="Schedule and objectives">
              <div className="form-grid">
                <label>
                  Slug
                  <input value={metaForm.slug} onChange={(e) => setMetaForm((f) => ({ ...f, slug: e.target.value }))} placeholder="week-03-tuples-practice" />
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
              {activeTab === 'pair_coding' && (
                <>
                  <label>
                    Completion criteria
                    <textarea value={metaForm.completion_criteria} onChange={(e) => setMetaForm((f) => ({ ...f, completion_criteria: e.target.value }))} />
                  </label>
                  <div className="objectives-field">
                    <span className="topics-field__label">Approved objectives</span>
                    {safeObjectives.length ? safeObjectives.map((objective) => {
                      const ref = metaForm.objective_references.find((item) => item.objective_slug === objective.slug);
                      return (
                        <div key={objective.slug} className="objective-link-row">
                          <label className="checkbox-label">
                            <input
                              type="checkbox"
                              checked={Boolean(ref)}
                              onChange={(e) => toggleObjective(objective, e.target.checked)}
                            />
                            {objective.label}
                          </label>
                          {ref && (
                            <label>
                              Success criteria for {objective.label}
                              <textarea
                                value={ref.success_criteria.join('\n')}
                                onChange={(e) => updateObjectiveCriteria(objective.slug, e.target.value)}
                              />
                            </label>
                          )}
                        </div>
                      );
                    }) : <p className="exercise-card__meta">No approved objectives loaded.</p>}
                  </div>
                </>
              )}
            </section>

            {activeTab === 'ta_office_hours' ? (
              <>
                <label>
                  Title
                  <input value={taForm.title} onChange={(e) => setTaForm((f) => ({ ...f, title: e.target.value }))} required />
                </label>
                <div className="topics-field">
                  <span className="topics-field__label">
                    Office-hours topics
                    <HelpIcon text="Each topic becomes a separate AI student. Expected answer components are hidden from students and must link to approved objectives." />
                  </span>
                  {safeObjectives.length === 0 && (
                    <p className="exercise-card__meta">Select a course run with approved objectives before saving TA topics.</p>
                  )}
                  {taForm.ta_topics.map((topic, i) => (
                    <div key={topic.uid} className="topics-field__row topics-field__row--stacked">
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
                        <span className="topics-field__label">Expected answer components</span>
                        {topic.expected_components.map((component, componentIndex) => (
                          <div key={`${topic.uid}-${componentIndex}`} className="objective-link-row">
                            <label>
                              Objective
                              <select
                                value={component.objective_slug}
                                onChange={(e) => setTaForm((f) => {
                                  const ta_topics = [...f.ta_topics];
                                  const expected_components = [...ta_topics[i].expected_components];
                                  expected_components[componentIndex] = {
                                    ...expected_components[componentIndex],
                                    objective_slug: e.target.value,
                                  };
                                  ta_topics[i] = { ...ta_topics[i], expected_components };
                                  return { ...f, ta_topics };
                                })}
                              >
                                <option value="">Select objective</option>
                                {safeObjectives.map((objective) => (
                                  <option key={objective.slug} value={objective.slug}>{objective.label}</option>
                                ))}
                              </select>
                            </label>
                            <label>
                              Component
                              <textarea
                                value={component.component}
                                placeholder="Required point the TA should address"
                                onChange={(e) => setTaForm((f) => {
                                  const ta_topics = [...f.ta_topics];
                                  const expected_components = [...ta_topics[i].expected_components];
                                  expected_components[componentIndex] = {
                                    ...expected_components[componentIndex],
                                    component: e.target.value,
                                  };
                                  ta_topics[i] = { ...ta_topics[i], expected_components };
                                  return { ...f, ta_topics };
                                })}
                              />
                            </label>
                            <button
                              type="button"
                              className="btn-secondary btn-sm"
                              disabled={topic.expected_components.length === 1}
                              onClick={() => setTaForm((f) => {
                                const ta_topics = [...f.ta_topics];
                                ta_topics[i] = {
                                  ...ta_topics[i],
                                  expected_components: ta_topics[i].expected_components.filter((_, j) => j !== componentIndex),
                                };
                                return { ...f, ta_topics };
                              })}
                            >Remove component</button>
                          </div>
                        ))}
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          onClick={() => setTaForm((f) => {
                            const ta_topics = [...f.ta_topics];
                            ta_topics[i] = {
                              ...ta_topics[i],
                              expected_components: [
                                ...ta_topics[i].expected_components,
                                { objective_slug: '', component: '' },
                              ],
                            };
                            return { ...f, ta_topics };
                          })}
                        >Add component</button>
                      </div>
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
                          onClick={() => setTaForm((f) => ({
                            ...f,
                            ta_topics: f.ta_topics.filter((_, j) => j !== i),
                          }))}
                        >Remove</button>
                      </div>
                    </div>
                  ))}
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={() => setTaForm((f) => ({ ...f, ta_topics: [...f.ta_topics, makeTaTopic()] }))}
                  >Add Topic</button>
                </div>
                <label>
                  <span className="label-header">Manager prompt <HelpIcon text="Optional guidance for the AI persona. Define what a complete answer looks like. Exercise-specific instructions only — your core persona instructions always take precedence." /></span>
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
                  Title
                  <input value={pairForm.title} onChange={(e) => setPairForm((f) => ({ ...f, title: e.target.value }))} required />
                </label>
                <label>
                  Description
                  <textarea value={pairForm.description} onChange={(e) => setPairForm((f) => ({ ...f, description: e.target.value }))} />
                </label>
                <label>
                  <span className="label-header">Mode <HelpIcon text="Driver: AI guides and the student writes code. Navigator: AI writes code and the student guides it." /></span>
                  <select value={pairForm.mode} onChange={(e) => setPairForm((f) => ({ ...f, mode: e.target.value }))}>
                    <option value="driver">Driver (User writes code)</option>
                    <option value="navigator">Navigator (User guides)</option>
                  </select>
                </label>
                <label>
                  <span className="label-header">Interaction focus <HelpIcon text="Set the focus level the AI will use." /></span>
                  <select value={pairForm.focus} onChange={(e) => setPairForm((f) => ({ ...f, focus: e.target.value }))}>
                    <option value="low" title="Line-by-line detail and concrete guidance — best for careful reasoning through implementation details.">Low — line-by-line detail</option>
                    <option value="medium" title="Balanced approach and best practices.">Medium — approach &amp; best practices</option>
                    <option value="high" title="Big-picture design questions and minimal hand-holding — best when the concept, not the implementation, is the focus.">High — big picture &amp; design</option>
                  </select>
                </label>
                <label>
                  <span className="label-header">Starter code <HelpIcon text="Optional initial code shown in the editor. Include only if it is necessary for exercise completion or valuable for teaching." /></span>
                  <textarea value={pairForm.starter_code} onChange={(e) => setPairForm((f) => ({ ...f, starter_code: e.target.value }))} placeholder="Initial code shown to students" />
                </label>
                <label>
                  Language
                  <select value={pairForm.starter_code_language} onChange={(e) => setPairForm((f) => ({ ...f, starter_code_language: e.target.value }))}>
                    <option value="python">Python</option>
                    <option value="bash">Bash</option>
                  </select>
                </label>
                <label>
                  <span className="label-header">Manager prompt <HelpIcon text="Optional guidance for the AI pair coder. Define what a complete solution looks like. Exercise-specific instructions only." /></span>
                  <textarea value={pairForm.manager_prompt} onChange={(e) => setPairForm((f) => ({ ...f, manager_prompt: e.target.value }))} />
                </label>
                <label>
                  <span className="label-header">Hidden tests <HelpIcon text="Private functional checks for pair coding. Students never see these, and they are stored separately from starter code." /></span>
                  <textarea value={metaForm.hidden_tests} onChange={(e) => setMetaForm((f) => ({ ...f, hidden_tests: e.target.value }))} placeholder="Private tests, not starter code" />
                </label>
                <label>
                  Hidden test language
                  <select value={metaForm.hidden_test_language} onChange={(e) => setMetaForm((f) => ({ ...f, hidden_test_language: e.target.value }))}>
                    <option value="python">Python</option>
                    <option value="bash">Bash</option>
                  </select>
                </label>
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
              <button className="btn-primary" type="submit">Save</button>
              <button className="btn-secondary" type="button" onClick={() => setShowForm(false)}>Cancel</button>
            </div>
          </form>
        )}

        {editWarningCount !== null && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true">
              <p>
                <strong>{editWarningCount} student(s)</strong> have active sessions for this exercise.
                Saving your changes will archive their current sessions and they will start a new session
                next time they open the exercise. Do you want to continue?
              </p>
              <div className="modal-actions">
                <button className="btn-primary" onClick={doSave}>Save and Reset Sessions</button>
                <button className="btn-secondary" onClick={() => setEditWarningCount(null)}>Cancel</button>
              </div>
            </div>
          </div>
        )}

        {deleteTarget && (
          <div className="modal-overlay">
            <div className="modal" role="dialog" aria-modal="true">
              <p>Delete "<strong>{deleteTarget.title}</strong>"? This cannot be undone.</p>
              {deleteTarget.is_active && (
                <p className="warning-message">
                  This is the currently active exercise. Deleting it will leave no active exercise for students.
                </p>
              )}
              <div className="modal-actions">
                <button className="btn-danger" onClick={handleDeleteConfirm}>Delete</button>
                <button className="btn-secondary" onClick={() => setDeleteTarget(null)}>Cancel</button>
              </div>
            </div>
          </div>
        )}

        {exercises.length === 0 && !showForm ? (
          <p>No exercises yet.</p>
        ) : (
          <ul className="exercise-list">
            {exercises.map((ex) => (
              <li key={ex.id} className={`exercise-card ${ex.is_active ? 'exercise-card--active' : ''}`}>
                <div className="exercise-card__header">
                  <h3>{ex.title}</h3>
                  {ex.is_active && <span className="badge badge--active">Active</span>}
                  <span className="badge">{ex.status ?? 'draft'}</span>
                </div>
                {ex.description && <p>{ex.description}</p>}
                {(ex.available_from || ex.available_until) && (
                  <p className="exercise-card__meta">
                    Availability: {ex.available_from ?? 'now'} to {ex.available_until ?? 'open'}
                  </p>
                )}
                {ex.completion_criteria && (
                  <p className="exercise-card__meta">Completion: {ex.completion_criteria}</p>
                )}
                {ex.objective_references?.length > 0 && (
                  <p className="exercise-card__meta">
                    Objectives: {ex.objective_references.map((ref) => ref.objective_slug).join(', ')}
                  </p>
                )}
                {activeTab === 'pair_coding' && ex.hidden_tests && (
                  <p className="exercise-card__meta">Hidden tests: private checks saved</p>
                )}
                {activeTab === 'ta_office_hours' && ex.persona_names && (
                  <p className="exercise-card__meta">Personas: {ex.persona_names.split('\n').filter(Boolean).join(', ')}</p>
                )}
                {activeTab === 'pair_coding' && ex.mode && (
                  <p className="exercise-card__meta">Mode: {ex.mode} · Focus: {ex.focus ?? 'medium'}</p>
                )}
                <div className="exercise-card__actions">
                  {!ex.is_active && (
                    <button className="btn-primary" onClick={() => handleActivate(ex)}>Activate</button>
                  )}
                  {ex.is_active && (
                    <button className="btn-secondary" onClick={() => handleDeactivate(ex)}>Deactivate</button>
                  )}
                  <button className="btn-secondary" onClick={() => openEdit(ex)}>Edit</button>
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
    </div>
  );
}
