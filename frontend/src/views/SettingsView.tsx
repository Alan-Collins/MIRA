import { useEffect, useState } from 'react';
import { getToken, getUserRole, getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { THEMES, type ThemeId, getSavedTheme, applyTheme } from '../lib/theme';
import { HelpButton } from '../components/HelpButton';

type Category = 'account' | 'appearance' | 'data';

const CATEGORIES: { id: Category; label: string }[] = [
  { id: 'account', label: 'Account' },
  { id: 'appearance', label: 'Appearance' },
  { id: 'data', label: 'Data' },
];

const PERSONALITY_OPTIONS = [
  { value: 'socratic', label: 'Socratic — Dr. Mercer (challenging, question-led)' },
  { value: 'warm', label: 'Warm — Dr. Avery (collegial, encouraging)' },
  { value: 'formal', label: 'Formal — Professor Whitfield (precise, professional)' },
  { value: 'mentor', label: 'Mentor — Dr. Solis (rigorous, personally invested)' },
];

function PreferredNameForm({ initialName }: { initialName: string }) {
  const [name, setName] = useState(initialName);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(false);
    setSaving(true);
    try {
      const token = getToken();
      const resp = await fetch('/auth/me', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ preferred_name: name }),
      });
      if (resp.ok) {
        setSuccess(true);
      } else {
        setError('Failed to save. Please try again.');
      }
    } catch {
      setError('Failed to save. Please try again.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="change-password-form" onSubmit={handleSubmit}>
      <h2 className="settings-section-title">Preferred Name</h2>
      <p className="export-description">
        How your AI mentor will address you. Leave blank to have the mentor ask you directly.
      </p>
      <div className="form-field">
        <label htmlFor="preferred-name">Preferred name</label>
        <input
          id="preferred-name"
          type="text"
          value={name}
          onChange={(e) => { setName(e.target.value); setSuccess(false); }}
          placeholder="e.g. Alex"
          maxLength={64}
        />
      </div>
      {error && <div className="alert alert--error">{error}</div>}
      {success && <div className="alert alert--success">Saved.</div>}
      <div className="form-actions">
        <button className="btn-primary" type="submit" disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  );
}

function MentorPersonalityForm({ initialPersonality }: { initialPersonality: string }) {
  const [personality, setPersonality] = useState(initialPersonality || 'socratic');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(false);
    setSaving(true);
    try {
      const token = getToken();
      const resp = await fetch('/auth/me', {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: JSON.stringify({ mentor_personality: personality }),
      });
      if (resp.ok) {
        setSuccess(true);
      } else {
        setError('Failed to save. Please try again.');
      }
    } catch {
      setError('Failed to save. Please try again.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="change-password-form" onSubmit={handleSubmit}>
      <h2 className="settings-section-title">Mentor Personality</h2>
      <p className="export-description">
        Choose the tone and teaching style your AI mentor uses with you.
      </p>
      <div className="form-field">
        <label htmlFor="mentor-personality">Mentor personality</label>
        <select
          id="mentor-personality"
          value={personality}
          onChange={(e) => { setPersonality(e.target.value); setSuccess(false); }}
        >
          {PERSONALITY_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>{opt.label}</option>
          ))}
        </select>
      </div>
      {error && <div className="alert alert--error">{error}</div>}
      {success && <div className="alert alert--success">Saved.</div>}
      <div className="form-actions">
        <button className="btn-primary" type="submit" disabled={saving}>
          {saving ? 'Saving…' : 'Save personality'}
        </button>
      </div>
    </form>
  );
}

function AccountSection() {
  const [initialName, setInitialName] = useState('');
  const [initialPersonality, setInitialPersonality] = useState('');
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const token = getToken();
    fetch('/auth/me', { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => r.json())
      .then((data) => {
        setInitialName(data.preferred_name ?? '');
        setInitialPersonality(data.mentor_personality ?? '');
        setLoaded(true);
      })
      .catch(() => setLoaded(true));
  }, []);

  return (
    <>
      {loaded && <PreferredNameForm initialName={initialName} />}
      {loaded && <MentorPersonalityForm initialPersonality={initialPersonality} />}
      <ChangePasswordForm />
    </>
  );
}

function ChangePasswordForm() {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(false);

    if (newPassword.length < 8) {
      setError('Password must be at least 8 characters');
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match');
      return;
    }

    setSubmitting(true);
    try {
      const token = getToken();
      const resp = await fetch('/auth/change-password', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });

      if (resp.ok) {
        setSuccess(true);
        setCurrentPassword('');
        setNewPassword('');
        setConfirmPassword('');
      } else if (resp.status === 400) {
        const data = await resp.json();
        setError(data.detail ?? 'Current password is incorrect');
      } else {
        setError('An error occurred. Please try again.');
      }
    } catch {
      setError('An error occurred. Please try again.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="change-password-form" onSubmit={handleSubmit}>
      <h2 className="settings-section-title">Change Password</h2>

      <div className="form-field">
        <label htmlFor="current-password">Current Password</label>
        <input
          id="current-password"
          type="password"
          value={currentPassword}
          onChange={(e) => setCurrentPassword(e.target.value)}
          required
        />
      </div>

      <div className="form-field">
        <label htmlFor="new-password">New Password</label>
        <input
          id="new-password"
          type="password"
          value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
          required
        />
      </div>

      <div className="form-field">
        <label htmlFor="confirm-password">Confirm New Password</label>
        <input
          id="confirm-password"
          type="password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
          required
        />
      </div>

      {error && <div className="alert alert--error">{error}</div>}
      {success && <div className="alert alert--success">Password changed successfully</div>}

      <div className="form-actions">
        <button className="btn-primary" type="submit" disabled={submitting}>
          Change Password
        </button>
      </div>
    </form>
  );
}

function ExportSection() {
  const role = getUserRole();
  const [downloading, setDownloading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function triggerDownload(endpoint: string, filename: string) {
    setError(null);
    setDownloading(filename);
    try {
      const token = getToken();
      const resp = await fetch(endpoint, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) {
        setError('Export failed. Please try again.');
        return;
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError('Export failed. Please try again.');
    } finally {
      setDownloading(null);
    }
  }

  function handleExportMe() {
    const username = getUsername() ?? 'user';
    const today = new Date().toISOString().slice(0, 10);
    triggerDownload('/export/me', `mira_export_${username}_${today}.zip`);
  }

  function handleExportAll() {
    const today = new Date().toISOString().slice(0, 10);
    triggerDownload('/export/all', `mira_export_all_${today}.zip`);
  }

  function handleDownloadResponseDelays() {
    const today = new Date().toISOString().slice(0, 10);
    triggerDownload('/manager/stats/response-delays.csv', `mira_response_delays_${today}.csv`);
  }

  return (
    <div className="export-section">
      <h2 className="settings-section-title">Export Data</h2>
      <p className="export-description">
        Download a ZIP archive of your session transcripts and learning profiles as Markdown files.
      </p>
      {error && <div className="alert alert--error" role="alert">{error}</div>}
      <div className="export-actions">
        <div className="export-action">
          <button
            className="btn-primary"
            onClick={handleExportMe}
            disabled={downloading !== null}
          >
            {downloading ? 'Downloading…' : 'Export My Data'}
          </button>
          <p className="export-action-description">
            Your sessions, transcripts, and learning profiles.
          </p>
        </div>
        {role === 'manager' && (
          <div className="export-action">
            <button
              className="btn-secondary"
              onClick={handleExportAll}
              disabled={downloading !== null}
            >
              {downloading ? 'Downloading…' : 'Export All Users'}
            </button>
            <p className="export-action-description">
              Data for all users in a single ZIP archive.
            </p>
          </div>
        )}
        {role === 'manager' && (
          <div className="export-action">
            <button
              className="btn-secondary"
              onClick={handleDownloadResponseDelays}
              disabled={downloading !== null}
            >
              {downloading ? 'Downloading…' : 'Response Delays (CSV)'}
            </button>
            <p className="export-action-description">
              Seconds between each AI turn and the student's reply, one row per turn — for
              judging reply latency (e.g. prompt-cache tuning).
            </p>
          </div>
        )}
      </div>
    </div>
  );
}

function DataTransparencySection() {
  return (
    <section className="transparency-section" aria-labelledby="transparency-heading">
      <h2 className="settings-section-title" id="transparency-heading">
        What MIRA records about you
      </h2>
      <p className="export-description">
        MIRA keeps a record of your work so your instructors can support your
        learning.
      </p>

      <h3 className="transparency-subheading">What we store</h3>
      <ul className="transparency-list">
        <li>
          <strong>Full transcripts and code</strong> — every message you exchange
          with an AI persona and every piece of code you write (saved when you send
          a message).
        </li>
        <li>
          <strong>Learning-evidence judgments</strong> — automated, per-objective
          assessments of what you appear to have demonstrated, with short excerpts
          and a confidence level.
        </li>
        <li>
          <strong>Token usage</strong> — how much of the AI service your sessions
          use (for fair-use limits).
        </li>
      </ul>

      <h3 className="transparency-subheading">Who can see it</h3>
      <ul className="transparency-list">
        <li>
          Your <strong>instructors</strong>, through their dashboards
          and an instructor-facing assistant that helps them summarize aggregate data.
        </li>
        <li>
          <strong>You</strong>, through your session debrief view and the data
          export below.
        </li>
      </ul>

      <h3 className="transparency-subheading">How long it is kept &amp; your choices</h3>
      <ul className="transparency-list">
        <li>
          <strong>Retention:</strong> your data is kept{' '}
          <strong>until your account is deleted.</strong>
        </li>
        <li>
          <strong>Download everything</strong> — use “Export My Data” below to get
          a copy of your transcripts and learning profiles.
        </li>
        <li>
          <strong>Request deletion</strong> — ask your instructor to delete your
          account. Deletion permanently removes all of the data listed above.
        </li>
      </ul>
    </section>
  );
}

function AppearanceSection() {
  const [activeTheme, setActiveTheme] = useState<ThemeId>(() => getSavedTheme());

  function handleSelect(id: ThemeId) {
    setActiveTheme(id);
    applyTheme(id);
  }

  return (
    <div className="appearance-section">
      <h2 className="settings-section-title">Theme</h2>
      <div className="theme-grid">
        {THEMES.map((theme) => (
          <button
            key={theme.id}
            type="button"
            className={`theme-card${activeTheme === theme.id ? ' theme-card--active' : ''}`}
            onClick={() => handleSelect(theme.id)}
            aria-pressed={activeTheme === theme.id}
          >
            <div className="theme-swatch" style={{ background: theme.swatch.bg }}>
              <span className="theme-swatch__label" style={{ color: theme.swatch.text }}>
                Aa
              </span>
              <div className="theme-swatch__accent-bar" style={{ background: theme.swatch.accent }} />
            </div>
            <div className="theme-card__info">
              <span className="theme-card__name">{theme.name}</span>
              <div className="theme-card__tags">
                <span className={`theme-tag theme-tag--${theme.mode}`}>{theme.mode}</span>
                {theme.tags.map((tag) => (
                  <span key={tag} className="theme-tag">{tag}</span>
                ))}
              </div>
            </div>
            {activeTheme === theme.id && (
              <span className="theme-card__check" aria-hidden="true">✓</span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}

export function SettingsView() {
  const [activeCategory, setActiveCategory] = useState<Category>('account');
  const role = getUserRole();

  function handleBack() {
    navigate(role === 'manager' ? 'manager-home' : 'user-home');
  }

  return (
    <div className="settings-view">
      <header>
        <button className="btn-secondary" onClick={handleBack}>← Back</button>
        <h1>Settings</h1>
        <div style={{ flex: 1 }} />
        <HelpButton topicId="settings-and-data" />
      </header>
      <div className="settings-layout">
        <nav className="settings-sidebar">
          <ul className="settings-sidebar-nav">
            {CATEGORIES.map((cat) => (
              <li
                key={cat.id}
                className={`settings-sidebar-item${activeCategory === cat.id ? ' active' : ''}`}
                onClick={() => setActiveCategory(cat.id)}
              >
                {cat.label}
              </li>
            ))}
          </ul>
        </nav>
        <main className="settings-main">
          {activeCategory === 'account' && <AccountSection />}
          {activeCategory === 'appearance' && <AppearanceSection />}
          {activeCategory === 'data' && (
            <>
              <DataTransparencySection />
              <ExportSection />
            </>
          )}
        </main>
      </div>
    </div>
  );
}
