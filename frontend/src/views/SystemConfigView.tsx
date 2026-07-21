import { useEffect, useState } from 'react';
import { getToken, getUsername, authedFetch } from '../lib/auth';
import { HelpIcon } from '../components/HelpIcon';

type ConfigMap = Record<string, string>;

type UserRecord = {
  id: number;
  username: string;
  role: string;
  created_at: string;
};

type ProviderInfo = {
  name: string;
  display_name: string;
  configured: boolean;
  active: boolean;
  tiers: Record<string, string>;
  // Whether this provider actually applies the reasoning-effort setting. Only
  // OpenAI (Responses) does today; the others ignore it server-side.
  supports_reasoning_effort: boolean;
};

// Placeholder value for the locked reasoning selector. Not a real effort level —
// it never reaches the API, since saving is disabled while it is shown.
const EFFORT_UNSUPPORTED = '__unsupported__';

const PERSONALITY_OPTIONS = [
  { value: 'warm', label: 'Warm — Dr. Avery (collegial, encouraging)' },
  { value: 'formal', label: 'Formal — Professor Whitfield (precise, professional)' },
  { value: 'socratic', label: 'Socratic — Dr. Mercer (challenging, question-led)' },
  { value: 'mentor', label: 'Mentor — Dr. Solis (rigorous, personally invested)' },
];

function formatKey(key: string): string {
  return key.replace(/_/g, ' ').replace(/^\w/, c => c.toUpperCase());
}

function formatEffortLevel(level: string): string {
  return level === 'default' ? 'Default (model default)' : formatKey(level);
}

const OPTOUT_KEY = 'student_objective_optout_enabled';

const FIELD_TOOLTIPS: Record<string, string> = {
  mentor_personality: 'Controls the tone and style of the AI mentor. Warm is collegial and encouraging; Formal is precise and professional; Socratic is challenging and question-led; Mentor is rigorous and personally invested.',
};

// Infrastructure keys that should not be editable from the manager UI.
const HIDDEN_KEYS = new Set([
  'max_tokens',
  'ws_min_message_interval',
  'mentor_tool_use_cap',
  // Managed by the dedicated Student Banner section below.
  'student_banner_text',
  'student_banner_updated_at',
  // Rendered as a dedicated toggle, not the generic number field.
  OPTOUT_KEY,
  // Managed by the dedicated LLM Provider section below; otherwise the generic
  // settings loop would render them as type="number" inputs.
  'llm_provider',
  'llm_model_tier',
  'llm_reasoning_effort',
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
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  const [providerDraft, setProviderDraft] = useState('');
  const [providerSaving, setProviderSaving] = useState(false);
  const [providerError, setProviderError] = useState<string | null>(null);
  const [providerOk, setProviderOk] = useState(false);
  const [tierNames, setTierNames] = useState<string[]>([]);
  const [tierDraft, setTierDraft] = useState('');
  const [tierSaving, setTierSaving] = useState(false);
  const [tierError, setTierError] = useState<string | null>(null);
  const [tierOk, setTierOk] = useState(false);
  const [effortLevels, setEffortLevels] = useState<string[]>([]);
  const [effortDraft, setEffortDraft] = useState('');
  const [effortSaving, setEffortSaving] = useState(false);
  const [effortError, setEffortError] = useState<string | null>(null);
  const [effortOk, setEffortOk] = useState(false);

  useEffect(() => {
    Promise.all([
      authedFetch('/manager/config', { headers: authHeaders() }).then((r) => r.json()),
      authedFetch('/manager/users', { headers: authHeaders() }).then((r) => r.json()),
      authedFetch('/manager/llm/providers', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([cfgResp, usersResp, providersResp]) => {
        setConfig(cfgResp.config ?? {});
        setDraft(cfgResp.config ?? {});
        setBannerDraft(cfgResp.config?.student_banner_text ?? '');
        setUsers(usersResp);
        const list: ProviderInfo[] = providersResp?.providers ?? [];
        setProviders(list);
        const active = list.find((p) => p.active) ?? list[0];
        setProviderDraft(active?.name ?? '');
        setTierNames(providersResp?.model_tier_names ?? []);
        setTierDraft(providersResp?.model_tier ?? '');
        setEffortLevels(providersResp?.reasoning_effort_levels ?? []);
        setEffortDraft(providersResp?.reasoning_effort ?? '');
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
    const resp = await authedFetch('/manager/config', {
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

  async function handleProviderSave() {
    setProviderSaving(true);
    setProviderError(null);
    setProviderOk(false);
    const resp = await authedFetch('/manager/config', {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ updates: { llm_provider: providerDraft } }),
    });
    if (!resp.ok) {
      let detail = `Save failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (data?.detail) detail = data.detail;
      } catch {
        /* keep the status-only message */
      }
      setProviderError(detail);
      setProviderSaving(false);
      return;
    }
    setProviders((prev) => prev.map((p) => ({ ...p, active: p.name === providerDraft })));
    setProviderOk(true);
    setProviderSaving(false);
  }

  async function handleTierSave() {
    setTierSaving(true);
    setTierError(null);
    setTierOk(false);
    const resp = await authedFetch('/manager/config', {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ updates: { llm_model_tier: tierDraft } }),
    });
    if (!resp.ok) {
      let detail = `Save failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (data?.detail) detail = data.detail;
      } catch {
        /* keep the status-only message */
      }
      setTierError(detail);
      setTierSaving(false);
      return;
    }
    setTierOk(true);
    setTierSaving(false);
  }

  async function handleEffortSave() {
    setEffortSaving(true);
    setEffortError(null);
    setEffortOk(false);
    const resp = await authedFetch('/manager/config', {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ updates: { llm_reasoning_effort: effortDraft } }),
    });
    if (!resp.ok) {
      let detail = `Save failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (data?.detail) detail = data.detail;
      } catch {
        /* keep the status-only message */
      }
      setEffortError(detail);
      setEffortSaving(false);
      return;
    }
    setEffortOk(true);
    setEffortSaving(false);
  }

  async function handleBannerSave() {
    setBannerSaving(true);
    setBannerStatus(null);
    const resp = await authedFetch('/manager/banner', {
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
    const resp = await authedFetch(`/manager/users/${user.id}`, {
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

  // The model-quality and reasoning controls preview the *drafted* provider, so
  // picking one shows what you would get before you save it.
  const selectedProvider = providers.find((p) => p.name === providerDraft);
  // Reasoning effort is applied by some providers only (OpenAI Responses today).
  // Where it is ignored, lock the control instead of offering an inert setting.
  const effortSupported = selectedProvider?.supports_reasoning_effort ?? false;

  return (
    <div className="system-config-view">
      <header>
        <h1>System Configuration</h1>
      </header>

      <main>
        {error && <p className="alert alert--error">{error}</p>}

        <section className="config-section">
          <h2>
            LLM Provider &amp; Model
            <HelpIcon text="Sets the deployment-wide AI provider and model quality for every persona and pipeline. API keys are configured through server environment variables, not here — a provider without its key shows as disabled. Model quality is a single tier (fast/balanced/best); each tier maps to a concrete model of the active provider." />
          </h2>
          <div className="config-field">
            <label htmlFor="cfg-llm-provider">Active LLM provider</label>
            <select
              id="cfg-llm-provider"
              value={providerDraft}
              onChange={(e) => {
                setProviderDraft(e.target.value);
                // The reasoning control may lock/unlock with the new provider —
                // don't leave its stale "Saved." beside a changed field.
                setEffortOk(false);
                setEffortError(null);
              }}
            >
              {providers.map((p) => (
                <option key={p.name} value={p.name} disabled={!p.configured}>
                  {p.display_name}
                  {p.configured ? '' : ' (no API key configured)'}
                </option>
              ))}
            </select>
          </div>
          <div className="config-actions">
            {providerError && <p className="alert alert--error">{providerError}</p>}
            {providerOk && <p className="alert alert--success">Saved.</p>}
            <button
              className="btn-primary"
              onClick={handleProviderSave}
              disabled={providerSaving || !providerDraft}
            >
              {providerSaving ? 'Saving…' : 'Save provider'}
            </button>
          </div>
          <div className="config-field">
            <label htmlFor="cfg-llm-tier">Model quality</label>
            <select
              id="cfg-llm-tier"
              value={tierDraft}
              onChange={(e) => setTierDraft(e.target.value)}
            >
              {tierNames.map((tier) => {
                const model = selectedProvider?.tiers?.[tier];
                return (
                  <option key={tier} value={tier}>
                    {formatKey(tier)}
                    {model ? ` — ${model}` : ''}
                  </option>
                );
              })}
            </select>
          </div>
          <div className="config-actions">
            {tierError && <p className="alert alert--error">{tierError}</p>}
            {tierOk && <p className="alert alert--success">Saved.</p>}
            <button
              className="btn-primary"
              onClick={handleTierSave}
              disabled={tierSaving || !tierDraft}
            >
              {tierSaving ? 'Saving…' : 'Save model quality'}
            </button>
          </div>
          <div className="config-field">
            <label htmlFor="cfg-llm-effort">
              Reasoning effort
              <HelpIcon text="Deployment-wide reasoning effort for every LLM call. 'Default (model default)' sends no reasoning setting and lets the model decide. Higher effort can improve quality on hard reasoning but costs more tokens and latency. Only APIs with a reasoning control support this — the selector locks for providers that don't, and any saved value is kept for when you switch back." />
            </label>
            <select
              id="cfg-llm-effort"
              value={effortSupported ? effortDraft : EFFORT_UNSUPPORTED}
              onChange={(e) => setEffortDraft(e.target.value)}
              disabled={!effortSupported}
              title={effortSupported ? undefined : 'Not supported by this API type'}
              aria-describedby={effortSupported ? undefined : 'cfg-llm-effort-unsupported'}
            >
              {effortSupported ? (
                effortLevels.map((level) => (
                  <option key={level} value={level}>
                    {formatEffortLevel(level)}
                  </option>
                ))
              ) : (
                <option value={EFFORT_UNSUPPORTED}>Not supported by this provider</option>
              )}
            </select>
            {!effortSupported && (
              <p id="cfg-llm-effort-unsupported" className="config-field__hint">
                Not supported by this API type — {selectedProvider?.display_name ?? 'this provider'}{' '}
                ignores reasoning effort in MIRA.
              </p>
            )}
          </div>
          <div className="config-actions">
            {effortError && <p className="alert alert--error">{effortError}</p>}
            {effortOk && <p className="alert alert--success">Saved.</p>}
            <button
              className="btn-primary"
              onClick={handleEffortSave}
              disabled={effortSaving || !effortDraft || !effortSupported}
            >
              {effortSaving ? 'Saving…' : 'Save reasoning effort'}
            </button>
          </div>
        </section>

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
