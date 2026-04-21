import { useState } from 'react';
import { getToken, getUserRole } from '../lib/auth';
import { navigate } from '../lib/navigate';

type Category = 'account';

const CATEGORIES: { id: Category; label: string }[] = [
  { id: 'account', label: 'Account' },
];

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
          {activeCategory === 'account' && <ChangePasswordForm />}
        </main>
      </div>
    </div>
  );
}
