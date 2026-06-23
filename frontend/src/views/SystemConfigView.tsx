import { useEffect, useState } from 'react';
import { getToken, getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { HelpIcon } from '../components/HelpIcon';

type ConfigMap = Record<string, string>;

type UserRecord = {
  id: number;
  username: string;
  role: string;
  created_at: string;
};

const PERSONALITY_OPTIONS = [
  { value: 'warm', label: 'Warm — Dr. Avery (collegial, encouraging)' },
  { value: 'formal', label: 'Formal — Professor Whitfield (precise, professional)' },
  { value: 'socratic', label: 'Socratic — Dr. Mercer (challenging, question-led)' },
  { value: 'mentor', label: 'Mentor — Dr. Solis (rigorous, personally invested)' },
];

function formatKey(key: string): string {
  return key.replace(/_/g, ' ').replace(/^\w/, c => c.toUpperCase());
}

const OPTOUT_KEY = 'student_objective_optout_enabled';
const MANAGER_PIPELINES_KEY = 'manager_pipelines_enabled';

const FIELD_TOOLTIPS: Record<string, string> = {
  mentor_personality: 'Controls the tone and style of the AI mentor. Warm is collegial and encouraging; Formal is precise and professional; Socratic is challenging and question-led; Mentor is rigorous and personally invested.',
};

// Infrastructure keys that should not be editable from the manager UI.
const HIDDEN_KEYS = new Set([
  'max_tokens',
  'ws_min_message_interval',
  'student_model',
  'mentor_model',
  'pair_coder_model',
  'broken_code_model',
  'summarizer_model',
  'objective_extraction_model',
  'material_indexing_model',
  'mentor_tool_use_cap',
  // Managed by the dedicated Student Banner section below.
  'student_banner_text',
  'student_banner_updated_at',
  // Rendered as a dedicated toggle, not the generic number field.
  OPTOUT_KEY,
  MANAGER_PIPELINES_KEY,
]);

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

export function SystemConfigView() {
  const [, setConfig] = useState<ConfigMap>({});
  const [draft, setDraft] = useState<ConfigMap>({});
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saveOk, setSaveOk] = useState(false);
  const [roleError, setRoleError] = useState<string | null>(null);
  const [bannerDraft, setBannerDraft] = useState('');
  const [bannerSaving, setBannerSaving] = useState(false);
  const [bannerStatus, setBannerStatus] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      fetch('/manager/config', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/users', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([cfgResp, usersResp]) => {
        setConfig(cfgResp.config ?? {});
        setDraft(cfgResp.config ?? {});
        setBannerDraft(cfgResp.config?.student_banner_text ?? '');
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

  async function handleBannerSave() {
    setBannerSaving(true);
    setBannerStatus(null);
    const resp = await fetch('/manager/banner', {
      method: 'PUT',
      headers: authHeaders(),
      body: JSON.stringify({ text: bannerDraft }),
    });
    if (!resp.ok) {
      setBannerStatus(`Save failed (${resp.status})`);
      setBannerSaving(false);
      return;
    }
    const data = await resp.json();
    setBannerDraft(data.text ?? '');
    setBannerStatus(data.text ? 'Banner published to students.' : 'Banner cleared.');
    setBannerSaving(false);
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
          <h2>Settings</h2>

          {Object.entries(draft).filter(([key]) => !HIDDEN_KEYS.has(key)).map(([key, value]) => (
            <div key={key} className="config-field">
              <label htmlFor={`cfg-${key}`}>
                {formatKey(key)}
                {FIELD_TOOLTIPS[key] && <HelpIcon text={FIELD_TOOLTIPS[key]} />}
              </label>

              {key === 'mentor_personality' ? (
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

          <div className="config-field config-field--toggle">
            <label htmlFor={`cfg-${OPTOUT_KEY}`}>
              Allow students to opt out of objectives
              <HelpIcon text="When enabled, students can dismiss objectives they don't want to review in My Skills — per objective or per module — and the mentor stops recommending them. When disabled, those controls are hidden and any existing opt-outs are ignored (objectives reappear). Students must then practise or test out instead." />
            </label>
            <input
              id={`cfg-${OPTOUT_KEY}`}
              type="checkbox"
              checked={(draft[OPTOUT_KEY] ?? 'false') === 'true'}
              onChange={(e) => setDraftValue(OPTOUT_KEY, e.target.checked ? 'true' : 'false')}
            />
          </div>

          <div className="config-field config-field--toggle">
            <label htmlFor={`cfg-${MANAGER_PIPELINES_KEY}`}>
              Manager insight pipelines
              <HelpIcon text="When enabled, each finished session runs the manager-focused analytics pipeline (manager session insights, concern flags, and the per-student manager profile) — roughly a third of MIRA's API cost. When disabled, those manager analytics are skipped; student-facing learning evidence, mastery tracking, and session summaries still run. Turning this on is not retroactive: it only affects sessions whose pipeline runs after you save." />
            </label>
            <input
              id={`cfg-${MANAGER_PIPELINES_KEY}`}
              type="checkbox"
              checked={(draft[MANAGER_PIPELINES_KEY] ?? 'false') === 'true'}
              onChange={(e) => setDraftValue(MANAGER_PIPELINES_KEY, e.target.checked ? 'true' : 'false')}
            />
          </div>

          <div className="config-actions">
            {saveError && <p className="alert alert--error">{saveError}</p>}
            {saveOk && <p className="alert alert--success">Saved.</p>}
            <button className="btn-primary" onClick={handleSave} disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
          </div>
        </section>

        <section className="config-section">
          <h2>Student Banner</h2>
          <p className="text-muted">
            Shown as a warning banner on every student's home page until they dismiss it.
            Editing the text re-shows it for all students, even those who dismissed a previous
            version. Leave blank and save to remove the banner.
          </p>
          <div className="config-field">
            <label htmlFor="student-banner">Banner text</label>
            <textarea
              id="student-banner"
              rows={3}
              value={bannerDraft}
              onChange={(e) => setBannerDraft(e.target.value)}
              placeholder="e.g. Scheduled maintenance Friday 5–6pm ET."
            />
          </div>
          <div className="config-actions">
            {bannerStatus && <p className="alert alert--info">{bannerStatus}</p>}
            <button className="btn-primary" onClick={handleBannerSave} disabled={bannerSaving}>
              {bannerSaving ? 'Saving…' : 'Save banner'}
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
                    {u.role === 'manager' && u.username !== getUsername() && (
                      <button
                        className="btn-secondary btn-sm"
                        onClick={() => handleRoleChange(u, 'user')}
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
