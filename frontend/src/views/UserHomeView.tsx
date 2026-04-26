import { useState } from 'react';
import { clearToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { ManagerBanner } from '../components/ManagerBanner';

const IMPERSONATING_KEY = 'aibil:impersonating';

export function UserHomeView() {
  const [impersonating] = useState(() => sessionStorage.getItem(IMPERSONATING_KEY) === 'true');

  function handleReturnToManager() {
    sessionStorage.removeItem(IMPERSONATING_KEY);
    navigate('manager-home');
  }

  function handleLogout() {
    clearToken();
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
        <h1>AIBiL Learn</h1>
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
            <h3>TA Office Hours</h3>
            <p>Practice explaining concepts to an AI student in an office hours role playing exercise.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'pair_coding' })}
          >
            <h3>Pair Coding</h3>
            <p>Work through coding problems with an AI pair programmer.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('supervisor-standalone')}
          >
            <h3>Supervisor Chat</h3>
            <p>Review your learning progress with an AI supervisor.</p>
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
