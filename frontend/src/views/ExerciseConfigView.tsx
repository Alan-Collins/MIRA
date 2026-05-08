import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { HelpIcon } from '../components/HelpIcon';

function getFocusTooltip(focus: string): string {
  switch (focus) {
    case 'low':
      return 'Low: line-by-line detail and concrete guidance — best for careful reasoning through implementation details.';
    case 'high':
      return 'High: big-picture design questions and minimal hand-holding — best when the concept, not the implementation, is the focus.';
    default:
      return 'Medium: balanced approach and best practices.';
  }
}

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  manager_prompt: string | null;
  topics: string | null;
  persona_names: string | null;
  mode: string | null;
  focus: string | null;
  starter_code: string | null;
  starter_code_language: string | null;
  is_active: boolean;
  allow_student_reset: boolean;
  created_at: string;
  updated_at: string;
};

type TabKind = 'ta_office_hours' | 'pair_coding';

type TaFormState = {
  title: string;
  topics: string[];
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

const EMPTY_TA_FORM: TaFormState = { title: '', topics: [''], manager_prompt: '', allow_student_reset: true };
const EMPTY_PAIR_FORM: PairFormState = {
  title: '', description: '', manager_prompt: '',
  mode: 'driver', focus: 'medium', starter_code: '', starter_code_language: 'python', allow_student_reset: true,
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

async function fetchExercises(kind: TabKind): Promise<Exercise[]> {
  const resp = await fetch(`/exercises?kind=${kind}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load exercises (${resp.status})`);
  return resp.json();
}

export function ExerciseConfigView() {
  const [activeTab, setActiveTab] = useState<TabKind>('ta_office_hours');
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [taForm, setTaForm] = useState<TaFormState>(EMPTY_TA_FORM);
  const [pairForm, setPairForm] = useState<PairFormState>(EMPTY_PAIR_FORM);
  const [deleteTarget, setDeleteTarget] = useState<Exercise | null>(null);
  const [editWarningCount, setEditWarningCount] = useState<number | null>(null);

  useEffect(() => {
    setLoading(true);
    setShowForm(false);
    setError(null);
    fetchExercises(activeTab)
      .then((data) => { setExercises(data); setLoading(false); })
      .catch((e: Error) => { setError(e.message); setLoading(false); });
  }, [activeTab]);

  function openCreate() {
    setEditingId(null);
    setTaForm(EMPTY_TA_FORM);
    setPairForm(EMPTY_PAIR_FORM);
    setShowForm(true);
  }

  function openEdit(ex: Exercise) {
    setEditingId(ex.id);
    if (activeTab === 'ta_office_hours') {
      setTaForm({
        title: ex.title,
        topics: ex.topics ? ex.topics.split('\n---\n').map((t) => t.trim()).filter(Boolean) : [''],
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
    setShowForm(true);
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
    const shared = activeTab === 'ta_office_hours'
      ? { kind: activeTab, title: taForm.title, description: null, topics: taForm.topics.filter(Boolean).join('\n---\n') || null, manager_prompt: taForm.manager_prompt || null, allow_student_reset: taForm.allow_student_reset }
      : { kind: activeTab, title: pairForm.title, description: pairForm.description || null, manager_prompt: pairForm.manager_prompt || null, mode: pairForm.mode, focus: pairForm.focus, starter_code: pairForm.starter_code || null, starter_code_language: pairForm.starter_code_language, allow_student_reset: pairForm.allow_student_reset };

    const url = editingId === null ? '/exercises' : `/exercises/${editingId}`;
    const method = editingId === null ? 'POST' : 'PUT';
    const resp = await fetch(url, { method, headers: authHeaders(), body: JSON.stringify(shared) });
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

            {activeTab === 'ta_office_hours' ? (
              <>
                <label>
                  Title
                  <input value={taForm.title} onChange={(e) => setTaForm((f) => ({ ...f, title: e.target.value }))} required />
                </label>
                <div className="topics-field">
                  <span className="topics-field__label">
                    Topics
                    <HelpIcon text="Each topic is assigned to a separate AI persona. Add one topic per row. Use the delimiter ↕ arrows to reorder." />
                  </span>
                  {taForm.topics.map((topic, i) => (
                    <div key={i} className="topics-field__row">
                      <textarea
                        value={topic}
                        placeholder="Topic description"
                        onChange={(e) => setTaForm((f) => {
                          const topics = [...f.topics];
                          topics[i] = e.target.value;
                          return { ...f, topics };
                        })}
                      />
                      <div className="topics-field__row-controls">
                        <button
                          type="button"
                          aria-label="Move topic up"
                          disabled={i === 0}
                          onClick={() => setTaForm((f) => {
                            const topics = [...f.topics];
                            [topics[i - 1], topics[i]] = [topics[i], topics[i - 1]];
                            return { ...f, topics };
                          })}
                        >↑</button>
                        <button
                          type="button"
                          aria-label="Move topic down"
                          disabled={i === taForm.topics.length - 1}
                          onClick={() => setTaForm((f) => {
                            const topics = [...f.topics];
                            [topics[i], topics[i + 1]] = [topics[i + 1], topics[i]];
                            return { ...f, topics };
                          })}
                        >↓</button>
                        <button
                          type="button"
                          aria-label="Remove topic"
                          disabled={taForm.topics.length === 1}
                          onClick={() => setTaForm((f) => ({
                            ...f,
                            topics: f.topics.filter((_, j) => j !== i),
                          }))}
                        >Remove</button>
                      </div>
                    </div>
                  ))}
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    onClick={() => setTaForm((f) => ({ ...f, topics: [...f.topics, ''] }))}
                  >Add Topic</button>
                </div>
                <label>
                  Manager prompt
                  <HelpIcon text="Optional guidance for the AI persona. Define what a complete answer looks like. Exercise-specific instructions only — your core persona instructions always take precedence." />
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
                  Mode
                  <HelpIcon text="Driver: AI guides and the student writes code. Navigator: AI writes code and the student guides it." />
                  <select value={pairForm.mode} onChange={(e) => setPairForm((f) => ({ ...f, mode: e.target.value }))}>
                    <option value="driver">Driver (User writes code)</option>
                    <option value="navigator">Navigator (User guides)</option>
                  </select>
                </label>
                <label>
                  Interaction focus
                  <HelpIcon text={getFocusTooltip(pairForm.focus)} />
                  <select value={pairForm.focus} onChange={(e) => setPairForm((f) => ({ ...f, focus: e.target.value }))}>
                    <option value="low">Low — line-by-line detail</option>
                    <option value="medium">Medium — approach &amp; best practices</option>
                    <option value="high">High — big picture &amp; design</option>
                  </select>
                </label>
                <label>
                  Starter code
                  <HelpIcon text="Optional initial code shown in the editor. Include only if it is necessary for exercise completion or valuable for teaching." />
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
                  Manager prompt
                  <HelpIcon text="Optional guidance for the AI pair coder. Define what a complete solution looks like. Exercise-specific instructions only." />
                  <textarea value={pairForm.manager_prompt} onChange={(e) => setPairForm((f) => ({ ...f, manager_prompt: e.target.value }))} />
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
                </div>
                {ex.description && <p>{ex.description}</p>}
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
      </main>
    </div>
  );
}
