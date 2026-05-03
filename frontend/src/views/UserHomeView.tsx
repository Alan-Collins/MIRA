import { useState } from 'react';
import { logout } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { ManagerBanner } from '../components/ManagerBanner';

const IMPERSONATING_KEY = 'mira:impersonating';
const NEW_EXERCISE_BADGE_KEY = 'mira:new_exercise_badge';

function readBadge(kind: string): number {
  const raw = localStorage.getItem(`${NEW_EXERCISE_BADGE_KEY}:${kind}`);
  const n = raw ? parseInt(raw, 10) : 0;
  return isNaN(n) || n <= 0 ? 0 : n;
}

export function UserHomeView() {
  const [impersonating] = useState(() => sessionStorage.getItem(IMPERSONATING_KEY) === 'true');
  const [taBadge] = useState(() => readBadge('ta_office_hours'));
  const [pcBadge] = useState(() => readBadge('pair_coding'));

  function handleReturnToManager() {
    sessionStorage.removeItem(IMPERSONATING_KEY);
    navigate('manager-home');
  }

  async function handleLogout() {
    await logout();
    navigate('login');
  }

  return (
    <div className="user-home-view">
      <ManagerBanner />
      {impersonating && (
        <div className="impersonation-banner">
          <span>Impersonation mode — you are viewing as a student user.</span>
          <button className="btn-secondary btn-sm" onClick={handleReturnToManager}>
            Return to manager view
          </button>
        </div>
      )}
      <header>
        <h1>MIRA - Mentored Interactive Roleplay Assistant</h1>
        <button className="btn-secondary" onClick={handleLogout}>Log out</button>
      </header>
      <main>
        <h2>Choose a learning tool</h2>
        <div className="card-grid">
          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'ta_office_hours' })}
          >
            <div className="card__title-row">
              <h3>TA Office Hours</h3>
              {taBadge > 0 && <span className="exercise-badge--new">{taBadge}</span>}
            </div>
            <p>Practice explaining concepts to an AI student in an office hours role playing exercise.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'pair_coding' })}
          >
            <div className="card__title-row">
              <h3>Pair Coding</h3>
              {pcBadge > 0 && <span className="exercise-badge--new">{pcBadge}</span>}
            </div>
            <p>Work through coding problems with an AI pair programmer.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('mentor-standalone')}
          >
            <h3>Mentor Chat</h3>
            <p>Review your learning progress with an AI mentor.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('settings')}
          >
            <h3>Settings</h3>
            <p>Manage your account and preferences.</p>
          </div>
        </div>
      </main>
    </div>
  );
}
