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
  // Absent on a provider plugin that predates the flag; treated as false.
  supports_batch?: boolean;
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
const BATCH_KEY = 'batch_session_summaries';

// The rate card, laid out as a table: one column per rate, one row per billing
// mode. Field ids double as the config-key suffix (`llm_price_<key>`).
const PRICE_COLUMNS = [
  { key: 'input', label: 'Input' },
  { key: 'cache_write', label: 'Cache write' },
  { key: 'cache_read', label: 'Cache read' },
  { key: 'output', label: 'Output' },
] as const;

const PRICE_ROWS = [
  { mode: 'standard', label: 'Standard', prefix: '' },
  { mode: 'batch', label: 'Batch', prefix: 'batch_' },
] as const;

const SPEND_LIMIT_KEY = 'student_spend_limit_usd';
const SPEND_PERIOD_KEY = 'student_spend_limit_period';
const USAGE_TIMEZONE_KEY = 'usage_timezone';

function priceKey(prefix: string, column: string): string {
  return `llm_price_${prefix}${column}`;
}

const PRICE_KEYS = PRICE_ROWS.flatMap((row) =>
  PRICE_COLUMNS.map((col) => priceKey(row.prefix, col.key))
);

const FIELD_TOOLTIPS: Record<string, string> = {
  mentor_personality: 'Controls the tone and style of the AI mentor. Warm is collegial and encouraging; Formal is precise and professional; Socratic is challenging and question-led; Mentor is rigorous and personally invested.',
};

// Infrastructure keys that should not be editable from the manager UI.
const HIDDEN_KEYS = new Set([
  'max_tokens',
  'ws_min_message_interval',
  'ws_min_run_interval',
  'mentor_tool_use_cap',
  // Managed by the dedicated Student Banner section below.
  'student_banner_text',
  'student_banner_updated_at',
  // Rendered as dedicated toggles, not the generic number field — which would
  // show them as `type="number"` inputs labelled with the raw key.
  OPTOUT_KEY,
  BATCH_KEY,
  // Managed by the dedicated LLM Provider section below; otherwise the generic
  // settings loop would render them as type="number" inputs.
  'llm_provider',
  'llm_model_tier',
  'llm_reasoning_effort',
  // Managed by the dedicated Token Pricing & Spend Limit section below.
  ...PRICE_KEYS,
  SPEND_LIMIT_KEY,
  SPEND_PERIOD_KEY,
  USAGE_TIMEZONE_KEY,
  // Superseded by the dollar spend limit. Rows may survive on an existing
  // deployment; nothing reads them, so don't offer them for editing.
  'daily_input_token_cap',
  'daily_output_token_cap',
  'cap_cache_read_weight',
  'cap_cache_creation_weight',
]);

/** The pricing section's own slice of the config map. */
function pickPricingKeys(config: ConfigMap): ConfigMap {
  const keys = [...PRICE_KEYS, SPEND_LIMIT_KEY, SPEND_PERIOD_KEY, USAGE_TIMEZONE_KEY];
  const picked: ConfigMap = {};
  for (const key of keys) picked[key] = config[key] ?? '';
  return picked;
}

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
  // Prices, spend limit and usage timezone share one draft and one Save: they
  // are read together (a limit means nothing without the rates it is priced
  // from), so saving one without the others invites a half-applied rate card.
  const [pricingDraft, setPricingDraft] = useState<ConfigMap>({});
  const [pricingSaving, setPricingSaving] = useState(false);
  const [pricingError, setPricingError] = useState<string | null>(null);
  const [pricingOk, setPricingOk] = useState(false);

  useEffect(() => {
    Promise.all([
      authedFetch('/manager/config', { headers: authHeaders() }).then((r) => r.json()),
      authedFetch('/manager/users', { headers: authHeaders() }).then((r) => r.json()),
      authedFetch('/manager/llm/providers', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([cfgResp, usersResp, providersResp]) => {
        setConfig(cfgResp.config ?? {});
        setDraft(cfgResp.config ?? {});
        setPricingDraft(pickPricingKeys(cfgResp.config ?? {}));
        setBannerDraft(cfgResp.config?.student_banner_text ?? '');
        setUsers(usersResp);
        const list: ProviderInfo[] = providersResp?.providers ?? [];
        setProviders(list);
        const active = list.find((p) => p.active) ?? list[0];
        setProviderDraft(active?.name ?? '');
        setTierNames(providersResp?.model_tier_names ?? []);
        setTierDraft(providersResp?.model_tier ?? '');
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

  function setPricingValue(key: string, value: string) {
    setPricingDraft((d) => ({ ...d, [key]: value }));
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

  async function handlePricingSave() {
    setPricingSaving(true);
    setPricingError(null);
    setPricingOk(false);
    const resp = await authedFetch('/manager/config', {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ updates: pricingDraft }),
    });
    if (!resp.ok) {
      // The server rejects a rate it cannot parse rather than falling back to a
      // default, so its message is the only thing that says which field is bad.
      let detail = `Save failed (${resp.status})`;
      try {
        const data = await resp.json();
        if (data?.detail) detail = data.detail;
      } catch {
        /* keep the status-only message */
      }
      setPricingError(detail);
      setPricingSaving(false);
      return;
    }
    const data = await resp.json();
    setConfig(data.config ?? {});
    setDraft(data.config ?? {});
    setPricingDraft(pickPricingKeys(data.config ?? {}));
    setPricingOk(true);
    setPricingSaving(false);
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

  // Batching is a property of the provider that will actually run the work, so
  // this follows the *saved* active provider, not the unsaved draft above.
  const activeProvider = providers.find((p) => p.active);
  const batchAvailable = Boolean(activeProvider?.supports_batch);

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
              onChange={(e) => setProviderDraft(e.target.value)}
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
          {/* The reasoning-effort control is deliberately not rendered: effort is
              pinned off deployment-wide (REASONING_EFFORT_ENABLED in
              backend/src/mira/llm/base.py), because reasoning did not improve
              MIRA's persona quality and costs tokens and latency. The backend
              still reports levels and per-provider support, so restoring the
              control here plus flipping that flag brings it back. */}
        </section>

        <section className="config-section">
          <h2>
            Token Pricing &amp; Spend Limit
            <HelpIcon text="What MIRA charges a student's usage at, and how much they may spend before it stops answering them. Rates are USD per 1,000,000 tokens and apply to every model, so a price change (or a provider discount) takes effect on the next call with no restart. Batch rates apply to deferred background work only — nothing a student waits on runs through batch." />
          </h2>
          <p className="text-muted">
            USD per 1,000,000 tokens. These rates price every spend estimate and every
            student's limit, so keep them in step with your provider's price list.
          </p>
          <table className="price-table">
            <thead>
              <tr>
                <th scope="col">
                  <span className="visually-hidden">Billing mode</span>
                </th>
                {PRICE_COLUMNS.map((col) => (
                  <th key={col.key} scope="col">{col.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {PRICE_ROWS.map((row) => (
                <tr key={row.mode}>
                  <th scope="row">{row.label}</th>
                  {PRICE_COLUMNS.map((col) => {
                    const key = priceKey(row.prefix, col.key);
                    return (
                      <td key={col.key}>
                        <input
                          id={`cfg-${key}`}
                          type="number"
                          min={0}
                          step="0.01"
                          aria-label={`${row.label} ${col.label.toLowerCase()} price, USD per million tokens`}
                          value={pricingDraft[key] ?? ''}
                          onChange={(e) => setPricingValue(key, e.target.value)}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>

          <div className="config-field">
            <label htmlFor={`cfg-${SPEND_LIMIT_KEY}`}>
              Student limit (USD)
              <HelpIcon text="A student who has spent this much in the current period is refused further messages until it resets. 0 means unlimited." />
            </label>
            <div className="config-field__pair">
              <input
                id={`cfg-${SPEND_LIMIT_KEY}`}
                type="number"
                min={0}
                step="0.01"
                aria-label="Student spend limit in US dollars"
                value={pricingDraft[SPEND_LIMIT_KEY] ?? ''}
                onChange={(e) => setPricingValue(SPEND_LIMIT_KEY, e.target.value)}
              />
              <select
                id={`cfg-${SPEND_PERIOD_KEY}`}
                aria-label="Limit period"
                value={pricingDraft[SPEND_PERIOD_KEY] || 'day'}
                onChange={(e) => setPricingValue(SPEND_PERIOD_KEY, e.target.value)}
              >
                <option value="day">per day</option>
                <option value="week">per week</option>
              </select>
            </div>
          </div>

          <div className="config-field">
            <label htmlFor={`cfg-${USAGE_TIMEZONE_KEY}`}>
              Usage timezone
              <HelpIcon text="Decides when a student's day and week roll over (a week starts Monday 00:00). Leave blank to follow the published course run's own timezone." />
            </label>
            <input
              id={`cfg-${USAGE_TIMEZONE_KEY}`}
              type="text"
              aria-label="Usage timezone"
              placeholder="Course run's timezone"
              value={pricingDraft[USAGE_TIMEZONE_KEY] ?? ''}
              onChange={(e) => setPricingValue(USAGE_TIMEZONE_KEY, e.target.value)}
            />
          </div>

          <div className="config-actions">
            {pricingError && <p className="alert alert--error">{pricingError}</p>}
            {pricingOk && <p className="alert alert--success">Saved.</p>}
            <button
              className="btn-primary"
              onClick={handlePricingSave}
              disabled={pricingSaving}
            >
              {pricingSaving ? 'Saving…' : 'Save pricing & limit'}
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

          <div className="config-field config-field--toggle">
            <label htmlFor={`cfg-${BATCH_KEY}`}>
              Batch session summaries
              <HelpIcon text="Sends the post-session summary through the provider's batch API, which bills at roughly half the standard rate. The provider's completion window is contractually 24 hours, so a student could in principle open the mentor before their debrief exists — in practice a one-session batch returns in minutes. Turn this off if a summary must always be ready the moment a session ends." />
            </label>
            <input
              id={`cfg-${BATCH_KEY}`}
              type="checkbox"
              checked={(draft[BATCH_KEY] ?? 'false') === 'true'}
              disabled={!batchAvailable}
              onChange={(e) => setDraftValue(BATCH_KEY, e.target.checked ? 'true' : 'false')}
            />
          </div>
          {!batchAvailable && (
            <p className="config-field-note text-muted">
              {activeProvider?.display_name ?? 'The active provider'} does not support batch
              processing, so this setting has no effect while it is selected.
            </p>
          )}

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
