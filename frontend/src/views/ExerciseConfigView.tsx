import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  manager_prompt: string | null;
  topics: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

type FormState = {
  title: string;
  description: string;
  topics: string;
  manager_prompt: string;
};

const EMPTY_FORM: FormState = { title: '', description: '', topics: '', manager_prompt: '' };
const KIND = 'ta_office_hours';

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

async function fetchExercises(): Promise<Exercise[]> {
  const resp = await fetch(`/exercises?kind=${KIND}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load exercises (${resp.status})`);
  return resp.json();
}

export function ExerciseConfigView() {
  const [exercises, setExercises] = useState<Exercise[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [deleteTarget, setDeleteTarget] = useState<Exercise | null>(null);

  useEffect(() => {
    fetchExercises()
      .then((data) => { setExercises(data); setLoading(false); })
      .catch((e: Error) => { setError(e.message); setLoading(false); });
  }, []);

  function openCreate() {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setShowForm(true);
  }

  function openEdit(ex: Exercise) {
    setEditingId(ex.id);
    setForm({
      title: ex.title,
      description: ex.description ?? '',
      topics: ex.topics ?? '',
      manager_prompt: ex.manager_prompt ?? '',
    });
    setShowForm(true);
  }

  async function handleSave() {
    const body = {
      kind: KIND,
      title: form.title,
      description: form.description || null,
      topics: form.topics || null,
      manager_prompt: form.manager_prompt || null,
    };
    const url = editingId === null ? '/exercises' : `/exercises/${editingId}`;
    const method = editingId === null ? 'POST' : 'PUT';
    const resp = await fetch(url, { method, headers: authHeaders(), body: JSON.stringify(body) });
    if (!resp.ok) {
      setError(`Save failed (${resp.status})`);
      return;
    }
    setShowForm(false);
    try {
      setExercises(await fetchExercises());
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
      setExercises(await fetchExercises());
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
      setExercises(await fetchExercises());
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
        <div className="toolbar">
          <button className="btn-primary" onClick={openCreate}>New exercise</button>
        </div>

        {showForm && (
          <form className="exercise-form" onSubmit={(e) => { e.preventDefault(); handleSave(); }}>
            <h2>{editingId === null ? 'New exercise' : 'Edit exercise'}</h2>
            <label>
              Title
              <input
                value={form.title}
                onChange={(e) => setForm((f) => ({ ...f, title: e.target.value }))}
                required
              />
            </label>
            <label>
              Description
              <textarea
                value={form.description}
                onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))}
              />
            </label>
            <label>
              Topics
              <textarea
                value={form.topics}
                onChange={(e) => setForm((f) => ({ ...f, topics: e.target.value }))}
                placeholder="One topic per line"
              />
            </label>
            <label>
              Manager prompt
              <textarea
                value={form.manager_prompt}
                onChange={(e) => setForm((f) => ({ ...f, manager_prompt: e.target.value }))}
              />
            </label>
            <div className="form-actions">
              <button className="btn-primary" type="submit">Save</button>
              <button className="btn-secondary" type="button" onClick={() => setShowForm(false)}>Cancel</button>
            </div>
          </form>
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
                <div className="exercise-card__actions">
                  {!ex.is_active && (
                    <button className="btn-primary" onClick={() => handleActivate(ex)}>Activate</button>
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
