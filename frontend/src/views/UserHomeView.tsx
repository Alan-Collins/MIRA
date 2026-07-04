import { useEffect, useState } from 'react';
import { authedFetch, logout } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { ManagerBanner } from '../components/ManagerBanner';
import { StudentBanner } from '../components/StudentBanner';

const IMPERSONATING_KEY = 'mira:impersonating';

export function UserHomeView() {
  const [impersonating] = useState(() => sessionStorage.getItem(IMPERSONATING_KEY) === 'true');
  // Default to 1 during loading so cards don't flash grey before data loads
  const [counts, setCounts] = useState<Record<string, number>>({ ta_office_hours: 1, pair_coding: 1, broken_code: 1, predict_run: 1 });

  useEffect(() => {
    authedFetch('/exercises/counts')
      .then((r) => r.json())
      .then((data: { counts: Record<string, number> }) => setCounts(data.counts ?? {}))
      .catch(() => {
        // On error, leave defaults (treat as if counts=1, don't grey out)
      });
  }, []);

  function handleReturnToManager() {
    sessionStorage.removeItem(IMPERSONATING_KEY);
    navigate('manager-home');
  }

  async function handleLogout() {
    await logout();
    navigate('login');
  }

  function cardClass(kind: string): string {
    const total = counts[kind] ?? 0;
    return total === 0 ? 'card card--disabled' : 'card card--active';
  }

  return (
    <div className="user-home-view">
      <ManagerBanner />
      <StudentBanner />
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
            className={cardClass('ta_office_hours')}
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'ta_office_hours' })}
          >
            <div className="card__title-row">
              <h3>TA Office Hours</h3>
            </div>
            <p>Practice explaining concepts to an AI student in an office hours role playing exercise.</p>
          </div>

          <div
            className={cardClass('pair_coding')}
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'pair_coding' })}
          >
            <div className="card__title-row">
              <h3>Pair Coding</h3>
            </div>
            <p>Work through coding problems with an AI pair programmer.</p>
          </div>

          <div
            className={cardClass('broken_code')}
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'broken_code' })}
          >
            <div className="card__title-row">
              <h3>Broken Code</h3>
            </div>
            <p>Diagnose and fix a planted bug: state what the code should do, what's wrong, and how to fix it.</p>
          </div>

          <div
            className={cardClass('predict_run')}
            role="button"
            onClick={() => navigate('exercise-list', { kind: 'predict_run' })}
          >
            <div className="card__title-row">
              <h3>Predict &amp; Run</h3>
            </div>
            <p>Predict what each code snippet does before you run it, then reconcile any surprises.</p>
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
            onClick={() => navigate('objectives')}
          >
            <h3>My Skills</h3>
            <p>See what you've mastered, find practice, and test out of topics you already know.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('exercise-history')}
          >
            <h3>Exercise History</h3>
            <p>Look back over every exercise you've completed and revisit your past sessions.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('settings')}
          >
            <h3>Settings</h3>
            <p>Manage your account and preferences.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('help')}
          >
            <h3>Help &amp; Guides</h3>
            <p>Learn what MIRA is, how each tool works, and how to get the most out of it.</p>
          </div>
        </div>
      </main>
    </div>
  );
}
