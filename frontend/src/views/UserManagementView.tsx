import { useCallback, useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

type UserRecord = {
  id: number;
  username: string;
  role: string;
  preferred_name: string | null;
  created_at: string;
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

async function fetchUsers(): Promise<UserRecord[]> {
  const resp = await fetch('/manager/users', { headers: authHeaders() });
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

    const resp = await fetch(`/users/${target}`, {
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

    const resp = await fetch('/users', {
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
    const resp = await fetch(`/manager/users/${userId}`, {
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
        <button className="btn-secondary" onClick={() => navigate('manager-home')}>
          ← Back to Manager Home
        </button>
      </header>

      <main>
        {/* User list */}
        <section className="user-mgmt-section">
          <h2>Accounts</h2>
          {loading && <p className="muted">Loading…</p>}
          {error && <p className="alert alert--error">{error}</p>}
          {deleteError && <p className="alert alert--error">{deleteError}</p>}
          {nameError && <p className="alert alert--error">{nameError}</p>}
          {!loading && !error && (
            <table className="user-table">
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
                            maxLength={64}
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
                      <button
                        className="btn-danger btn-sm"
                        onClick={() => { setDeleteTarget(u.username); setDeleteError(null); }}
                      >
                        Delete
                      </button>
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
      </main>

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
