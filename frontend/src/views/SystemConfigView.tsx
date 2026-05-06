import { useEffect, useState } from 'react';
import { getToken, getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';

type ConfigMap = Record<string, string>;

type UserRecord = {
  id: number;
  username: string;
  role: string;
  created_at: string;
};

const MODEL_OPTIONS = [
  { value: 'claude-haiku-4-5', label: 'Claude Haiku 4.5' },
  { value: 'claude-sonnet-4-6', label: 'Claude Sonnet 4.6' },
  { value: 'claude-opus-4-7', label: 'Claude Opus 4.7' },
];

const PERSONALITY_OPTIONS = [
  { value: 'warm', label: 'Warm — Dr. Avery (collegial, encouraging)' },
  { value: 'formal', label: 'Formal — Professor Whitfield (precise, professional)' },
  { value: 'socratic', label: 'Socratic — Dr. Mercer (challenging, question-led)' },
  { value: 'mentor', label: 'Mentor — Dr. Solis (rigorous, personally invested)' },
];

const MODEL_KEYS = new Set(['student_model', 'mentor_model', 'pair_coder_model']);

// Infrastructure keys that should not be editable from the manager UI.
const HIDDEN_KEYS = new Set(['max_tokens', 'ws_min_message_interval']);

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

export function SystemConfigView() {
  const [config, setConfig] = useState<ConfigMap>({});
  const [draft, setDraft] = useState<ConfigMap>({});
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveOk, setSaveOk] = useState(false);
  const [roleError, setRoleError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      fetch('/manager/config', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/users', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([cfgResp, usersResp]) => {
        setConfig(cfgResp.config ?? {});
        setDraft(cfgResp.config ?? {});
        setUsers(usersResp);
        setLoading(false);
      })
      .catch((e: Error) => {
        setError(e.message);
        setLoading(false);
      });
  }, []);

  function setDraftValue(key: string, value: string) {
    setDraft((d) => ({ ...d, [key]: value }));
  }

  async function handleSave() {
    setSaving(true);
    setSaveError(null);
    setSaveOk(false);
    const resp = await fetch('/manager/config', {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ updates: draft }),
    });
    if (!resp.ok) {
      setSaveError(`Save failed (${resp.status})`);
      setSaving(false);
      return;
    }
    const data = await resp.json();
    setConfig(data.config ?? {});
    setDraft(data.config ?? {});
    setSaveOk(true);
    setSaving(false);
  }

  async function handleRoleChange(user: UserRecord, newRole: string) {
    setRoleError(null);
    const resp = await fetch(`/manager/users/${user.id}`, {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ role: newRole }),
    });
    if (!resp.ok) {
      setRoleError(`Role update failed (${resp.status})`);
      return;
    }
    setUsers((prev) =>
      prev.map((u) => (u.id === user.id ? { ...u, role: newRole } : u))
    );
  }

  if (loading) return <div className="loading">Loading…</div>;

  return (
    <div className="system-config-view">
      <header>
        <h1>System Configuration</h1>
        <button className="btn-secondary" onClick={() => navigate('manager-home')}>
          Back
        </button>
      </header>

      <main>
        {error && <p className="alert alert--error">{error}</p>}

        <section className="config-section">
          <h2>Model Settings</h2>

          {Object.entries(draft).filter(([key]) => !HIDDEN_KEYS.has(key)).map(([key, value]) => (
            <div key={key} className="config-field">
              <label htmlFor={`cfg-${key}`}>{key}</label>

              {MODEL_KEYS.has(key) ? (
                <select
                  id={`cfg-${key}`}
                  value={value}
                  onChange={(e) => setDraftValue(key, e.target.value)}
                >
                  {MODEL_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              ) : key === 'mentor_personality' ? (
                <select
                  id={`cfg-${key}`}
                  value={value}
                  onChange={(e) => setDraftValue(key, e.target.value)}
                >
                  {PERSONALITY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              ) : key === 'allow_registration' ? (
                <label className="checkbox-label">
                  <input
                    id={`cfg-${key}`}
                    type="checkbox"
                    checked={value === 'true'}
                    onChange={(e) => setDraftValue(key, e.target.checked ? 'true' : 'false')}
                    aria-label="Allow registration"
                  />
                  Allow registration
                </label>
              ) : (
                <input
                  id={`cfg-${key}`}
                  type="number"
                  value={value}
                  onChange={(e) => setDraftValue(key, e.target.value)}
                  min={1}
                />
              )}
            </div>
          ))}

          <div className="config-actions">
            {saveError && <p className="alert alert--error">{saveError}</p>}
            {saveOk && <p className="alert alert--success">Saved.</p>}
            <button className="btn-primary" onClick={handleSave} disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
          </div>
        </section>

        <section className="config-section">
          <h2>User Management</h2>
          {roleError && <p className="alert alert--error">{roleError}</p>}
          <table className="user-table">
            <thead>
              <tr>
                <th>Username</th>
                <th>Role</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td>{u.username}</td>
                  <td>
                    <span className={`badge badge--${u.role}`}>{u.role}</span>
                  </td>
                  <td>
                    {u.role === 'user' && (
                      <button
                        className="btn-secondary btn-sm"
                        onClick={() => handleRoleChange(u, 'manager')}
                      >
                        Promote
                      </button>
                    )}
                    {u.role === 'manager' && (
                      <button
                        className="btn-secondary btn-sm"
                        onClick={() => handleRoleChange(u, 'user')}
                        disabled={u.username === getUsername()}
                        title={u.username === getUsername() ? 'You cannot demote yourself' : undefined}
                      >
                        Demote
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}
