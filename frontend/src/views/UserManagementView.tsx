import { useCallback, useEffect, useState } from 'react';
import { getToken, authedFetch } from '../lib/auth';

type UserRecord = {
  id: number;
  username: string;
  role: string;
  preferred_name: string | null;
  created_at: string;
};

type BatchResult = {
  username: string;
  status: 'created' | 'skipped' | 'invalid';
  password: string | null;
  preferred_name: string | null;
  detail: string | null;
};

type BatchEntry = { username: string; preferred_name: string | null };

/** Parse a pasted roster: one username per line, optionally `username, Preferred Name`. */
export function parseRoster(text: string): BatchEntry[] {
  return text
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .map((line) => {
      const comma = line.indexOf(',');
      if (comma === -1) return { username: line, preferred_name: null };
      const name = line.slice(comma + 1).trim();
      return { username: line.slice(0, comma).trim(), preferred_name: name || null };
    });
}

function credentialsCsv(results: BatchResult[]): string {
  const escape = (v: string) => (/[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
  const rows = results
    .filter((r) => r.status === 'created' && r.password)
    .map((r) => [r.username, r.preferred_name ?? '', r.password ?? ''].map(escape).join(','));
  return ['username,preferred_name,password', ...rows].join('\n');
}

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

async function fetchUsers(): Promise<UserRecord[]> {
  const resp = await authedFetch('/manager/users', { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load users (${resp.status})`);
  return resp.json();
}

export function UserManagementView() {
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // delete state
  const [deleteTarget, setDeleteTarget] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  // preferred name edit state: userId → draft value
  const [editingNameId, setEditingNameId] = useState<number | null>(null);
  const [nameDraft, setNameDraft] = useState('');
  const [nameError, setNameError] = useState<string | null>(null);
  const [nameSaving, setNameSaving] = useState(false);

  // create form state
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<'user' | 'manager'>('user');
  const [createError, setCreateError] = useState<string | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);

  // batch create state
  const [roster, setRoster] = useState('');
  const [batchRole, setBatchRole] = useState<'user' | 'manager'>('user');
  const [batchResults, setBatchResults] = useState<BatchResult[] | null>(null);
  const [batchError, setBatchError] = useState<string | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);

  // password reset state
  const [resetTarget, setResetTarget] = useState<UserRecord | null>(null);
  const [resetResult, setResetResult] = useState<{ username: string; password: string } | null>(null);
  const [resetError, setResetError] = useState<string | null>(null);
  const [resetBusy, setResetBusy] = useState(false);

  const loadUsers = useCallback(async () => {
    try {
      setUsers(await fetchUsers());
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void (async () => {
      await loadUsers();
    })();
  }, [loadUsers]);

  async function handleDeleteConfirm() {
    if (!deleteTarget) return;
    const target = deleteTarget;
    setDeleteTarget(null);
    setDeleteError(null);

    const resp = await authedFetch(`/users/${target}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!resp.ok) {
      const data = await resp.json();
      setDeleteError(data.detail ?? 'Delete failed');
      return;
    }
    setLoading(true);
    void loadUsers();
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setValidationError(null);
    setCreateError(null);

    if (username.length < 3) {
      setValidationError('Username must be at least 3 characters');
      return;
    }
    if (password.length < 12) {
      setValidationError('Password must be at least 12 characters');
      return;
    }

    const resp = await authedFetch('/users', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ username, password, role }),
    });
    if (!resp.ok) {
      const data = await resp.json();
      const detail = data.detail;
      const msg = Array.isArray(detail)
        ? (detail[0]?.msg ?? 'Create failed').replace(/^Value error,\s*/i, '')
        : (detail ?? 'Create failed');
      setCreateError(msg);
      return;
    }
    setUsername('');
    setPassword('');
    setRole('user');
    setLoading(true);
    void loadUsers();
  }

  async function handleBatchCreate(e: React.FormEvent) {
    e.preventDefault();
    setBatchError(null);

    const entries = parseRoster(roster);
    if (entries.length === 0) {
      setBatchError('Enter at least one username.');
      return;
    }

    setBatchBusy(true);
    const resp = await authedFetch('/users/batch', {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ entries, role: batchRole }),
    });
    setBatchBusy(false);
    if (!resp.ok) {
      const data = await resp.json();
      const detail = data.detail;
      const msg = Array.isArray(detail)
        ? (detail[0]?.msg ?? 'Batch create failed').replace(/^Value error,\s*/i, '')
        : (detail ?? 'Batch create failed');
      setBatchError(msg);
      return;
    }
    const data: { results: BatchResult[] } = await resp.json();
    setBatchResults(data.results);
    setRoster('');
    void loadUsers();
  }

  function downloadCsv() {
    if (!batchResults) return;
    const blob = new Blob([credentialsCsv(batchResults)], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'mira-credentials.csv';
    link.click();
    URL.revokeObjectURL(url);
  }

  async function handleResetConfirm() {
    if (!resetTarget) return;
    const target = resetTarget;
    setResetTarget(null);
    setResetError(null);
    setResetResult(null);

    setResetBusy(true);
    const resp = await authedFetch(`/manager/users/${target.id}/reset-password`, {
      method: 'POST',
      headers: authHeaders(),
    });
    setResetBusy(false);
    if (!resp.ok) {
      const data = await resp.json();
      setResetError(data.detail ?? 'Password reset failed');
      return;
    }
    setResetResult(await resp.json());
  }

  function startEditName(user: UserRecord) {
    setEditingNameId(user.id);
    setNameDraft(user.preferred_name ?? '');
    setNameError(null);
  }

  function cancelEditName() {
    setEditingNameId(null);
    setNameError(null);
  }

  async function savePreferredName(userId: number) {
    setNameSaving(true);
    setNameError(null);
    const resp = await authedFetch(`/manager/users/${userId}`, {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ preferred_name: nameDraft }),
    });
    setNameSaving(false);
    if (!resp.ok) {
      setNameError('Failed to save name');
      return;
    }
    const updated: UserRecord = await resp.json();
    setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)));
    setEditingNameId(null);
  }

  function formatDate(iso: string) {
    return new Date(iso).toLocaleDateString();
  }

  return (
    <div className="user-mgmt-view">
      <header>
        <h1>User Management</h1>
      </header>

      <main>
        {/* User list */}
        <section className="user-mgmt-section">
          <h2>Accounts</h2>
          {loading && <p className="muted">Loading…</p>}
          {error && <p className="alert alert--error">{error}</p>}
          {deleteError && <p className="alert alert--error">{deleteError}</p>}
          {nameError && <p className="alert alert--error">{nameError}</p>}
          {resetError && <p className="alert alert--error">{resetError}</p>}
          {resetResult && (
            <div className="alert alert--success credential-callout" role="status">
              <p>
                New password for <strong>{resetResult.username}</strong>:{' '}
                <code className="credential">{resetResult.password}</code>
              </p>
              <p className="muted">
                Shown only once — MIRA stores just a hash. Pass it to the student, then
                dismiss. If it is lost, reset again.
              </p>
              <button className="btn-secondary btn-sm" onClick={() => setResetResult(null)}>
                Dismiss
              </button>
            </div>
          )}
          {!loading && !error && (
            <table className="user-table" data-testid="accounts-table">
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Role</th>
                  <th>Preferred Name</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.username}>
                    <td>{u.username}</td>
                    <td>
                      <span className={`badge badge--${u.role}`}>{u.role}</span>
                    </td>
                    <td>
                      {editingNameId === u.id ? (
                        <div className="inline-name-edit">
                          <input
                            type="text"
                            value={nameDraft}
                            onChange={(e) => setNameDraft(e.target.value)}
                            placeholder="e.g. Alex"
                            // Matches MAX_PREFERRED_NAME in the backend, which
                            // 422s above it.
                            maxLength={60}
                            aria-label="Preferred name"
                          />
                          <button
                            className="btn-primary btn-sm"
                            onClick={() => savePreferredName(u.id)}
                            disabled={nameSaving}
                          >
                            {nameSaving ? '…' : 'Save'}
                          </button>
                          <button className="btn-secondary btn-sm" onClick={cancelEditName}>
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <span
                          className="preferred-name-display"
                          role="button"
                          tabIndex={0}
                          onClick={() => startEditName(u)}
                          onKeyDown={(e) => e.key === 'Enter' && startEditName(u)}
                          title="Click to edit"
                        >
                          {u.preferred_name ?? <span className="muted">(none)</span>}
                        </span>
                      )}
                    </td>
                    <td>{formatDate(u.created_at)}</td>
                    <td>
                      <div className="row-actions">
                        <button
                          className="btn-secondary btn-sm"
                          onClick={() => { setResetTarget(u); setResetError(null); }}
                          disabled={resetBusy}
                        >
                          Reset password
                        </button>
                        <button
                          className="btn-danger btn-sm"
                          onClick={() => { setDeleteTarget(u.username); setDeleteError(null); }}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        {/* Create user form */}
        <section className="user-mgmt-section">
          <h2>Create Account</h2>
          <form className="user-create-form" onSubmit={handleCreate}>
            <div className="form-field">
              <label htmlFor="new-username">Username</label>
              <input
                id="new-username"
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                autoComplete="off"
              />
            </div>
            <div className="form-field">
              <label htmlFor="new-password">Password</label>
              <input
                id="new-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="new-password"
              />
            </div>
            <div className="form-field">
              <label htmlFor="new-role">Role</label>
              <select
                id="new-role"
                value={role}
                onChange={(e) => setRole(e.target.value as 'user' | 'manager')}
              >
                <option value="user">Student</option>
                <option value="manager">Manager</option>
              </select>
            </div>
            {validationError && <p className="alert alert--error">{validationError}</p>}
            {createError && <p className="alert alert--error">{createError}</p>}
            <button type="submit" className="btn-primary">Create Account</button>
          </form>
        </section>

        {/* Batch create from a pasted roster */}
        <section className="user-mgmt-section">
          <h2>Create Accounts in Bulk</h2>
          <form className="batch-create-form" onSubmit={handleBatchCreate}>
            <div className="form-field">
              {/* Deliberately not worded "…username per line": the single-account
                  form above already owns the "Username" label, and two matching
                  labels make the field ambiguous to screen readers and tests alike. */}
              <label htmlFor="batch-roster">Class roster (one per line)</label>
              <textarea
                id="batch-roster"
                rows={8}
                value={roster}
                onChange={(e) => setRoster(e.target.value)}
                spellCheck={false}
                aria-describedby="batch-roster-hint"
                placeholder={'jsmith\nadoe, Alex\nrpatel'}
              />
              <p id="batch-roster-hint" className="muted">
                A password is generated for each account. Add a comma and a display name
                to set what the AI personas call the student — e.g. <code>adoe, Alex</code>.
                Usernames that already exist are skipped, so you can fix a bad line and
                paste the whole list again.
              </p>
            </div>
            <div className="form-field">
              <label htmlFor="batch-role">Role</label>
              <select
                id="batch-role"
                value={batchRole}
                onChange={(e) => setBatchRole(e.target.value as 'user' | 'manager')}
              >
                <option value="user">Student</option>
                <option value="manager">Manager</option>
              </select>
            </div>
            {batchError && <p className="alert alert--error">{batchError}</p>}
            {/* Not "Create Accounts" — too close to the single-account form's
                "Create Account" to tell apart by name alone. */}
            <button type="submit" className="btn-primary" disabled={batchBusy}>
              {batchBusy ? 'Creating…' : 'Create All Accounts'}
            </button>
          </form>

          {batchResults && (
            <div className="batch-results" data-testid="batch-results">
              <div className="alert alert--warning">
                These passwords are shown only once — MIRA stores just a hash, so they
                cannot be looked up later. Copy them or download the CSV now; if one is
                lost, use <strong>Reset password</strong> on that account.
              </div>
              <div className="batch-results-actions">
                <button className="btn-secondary btn-sm" onClick={downloadCsv}>
                  Download CSV
                </button>
                <button className="btn-secondary btn-sm" onClick={() => setBatchResults(null)}>
                  Dismiss
                </button>
              </div>
              <table className="user-table">
                <thead>
                  <tr>
                    <th>Username</th>
                    <th>Result</th>
                    <th>Password</th>
                  </tr>
                </thead>
                <tbody>
                  {batchResults.map((r, i) => (
                    <tr key={`${r.username}-${i}`}>
                      <td>{r.username}</td>
                      <td>
                        <span className={`badge badge--${r.status}`}>{r.status}</span>
                        {r.detail && <span className="muted"> {r.detail}</span>}
                      </td>
                      <td>
                        {r.password ? (
                          <code className="credential">{r.password}</code>
                        ) : (
                          <span className="muted">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>

      {/* Reset confirmation dialog */}
      {resetTarget && (
        <div className="modal-overlay" role="dialog" aria-modal="true">
          <div className="modal">
            <p>
              Generate a new password for <strong>{resetTarget.username}</strong>? Their
              current password stops working immediately and any open session is signed out.
            </p>
            <div className="modal-actions">
              <button className="btn-primary" onClick={handleResetConfirm}>Confirm</button>
              <button className="btn-secondary" onClick={() => setResetTarget(null)}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Delete confirmation dialog */}
      {deleteTarget && (
        <div className="modal-overlay" role="dialog" aria-modal="true">
          <div className="modal">
            <p>
              Are you sure you want to delete the account for <strong>{deleteTarget}</strong>?
              This cannot be undone.
            </p>
            <div className="modal-actions">
              <button className="btn-danger" onClick={handleDeleteConfirm}>Confirm</button>
              <button className="btn-secondary" onClick={() => { setDeleteTarget(null); setDeleteError(null); }}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
