import { useEffect, useState } from 'react';
import { clearToken, getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { ManagerBanner } from '../components/ManagerBanner';

type ActiveExercise = { title: string } | null;

const IMPERSONATING_KEY = 'aibil:impersonating';

export function UserHomeView() {
  const [taExercise, setTaExercise] = useState<ActiveExercise | undefined>(undefined);
  const [pairExercise, setPairExercise] = useState<ActiveExercise | undefined>(undefined);
  const [impersonating] = useState(() => sessionStorage.getItem(IMPERSONATING_KEY) === 'true');

  function handleReturnToManager() {
    sessionStorage.removeItem(IMPERSONATING_KEY);
    navigate('manager-home');
  }

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    fetch('/exercises/active?kind=ta_office_hours', {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((data) => setTaExercise(data ?? null))
      .catch(() => setTaExercise(null));
    fetch('/exercises/active?kind=pair_coding', {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((data) => setPairExercise(data ?? null))
      .catch(() => setPairExercise(null));
  }, []);

  function handleLogout() {
    clearToken();
    navigate('login');
  }

  const taLoading = taExercise === undefined;
  const taActive = taExercise !== null && taExercise !== undefined;
  const pairLoading = pairExercise === undefined;
  const pairActive = pairExercise !== null && pairExercise !== undefined;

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
            className={`card ${taActive ? 'card--active' : 'card--inactive'}`}
            onClick={() => taActive && navigate('ta-office-hours')}
            role={taActive ? 'button' : undefined}
            aria-disabled={!taActive}
          >
            <h3>TA Office Hours</h3>
            {taLoading && <p className="card__subtitle">Loading…</p>}
            {!taLoading && taExercise ? <p className="card__subtitle">{taExercise.title}</p> : null}
            <p>Practice explaining concepts to an AI student in an office hours role playing exercise.</p>
            {!taLoading && !taActive && <span className="badge">Not currently active.</span>}
          </div>

          <div
            className={`card ${pairActive ? 'card--active' : 'card--inactive'}`}
            onClick={() => pairActive && navigate('pair-coding')}
            role={pairActive ? 'button' : undefined}
            aria-disabled={!pairActive}
          >
            <h3>Pair Coding</h3>
            {pairLoading && <p className="card__subtitle">Loading…</p>}
            {!pairLoading && pairExercise ? <p className="card__subtitle">{pairExercise.title}</p> : null}
            <p>Work through coding problems with an AI pair programmer.</p>
            {!pairLoading && !pairActive && <span className="badge">Not currently active.</span>}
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
