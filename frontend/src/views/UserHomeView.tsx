import { useEffect, useState } from 'react';
import { authedFetch } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { StudentBanner } from '../components/StudentBanner';

interface StudentStats {
  exercises: { completed: number; total: number };
  objectives: { mastered: number; total: number };
}

function pct(completed: number, total: number): number {
  return total > 0 ? Math.round((completed / total) * 100) : 0;
}

/**
 * Student home dashboard: progress + skills summary panels and quick actions.
 * Navigation lives in the app-shell sidebar and its section landing pages, so
 * this view informs rather than duplicating the menu.
 */
export function UserHomeView() {
  const [stats, setStats] = useState<StudentStats | null>(null);

  useEffect(() => {
    authedFetch('/me/stats')
      .then((r) => r.json())
      .then((data: StudentStats) => setStats(data))
      .catch(() => {
        // Leave stats null; panels show placeholders.
      });
  }, []);

  const ex = stats?.exercises;
  const obj = stats?.objectives;

  return (
    <div className="user-home-view">
      <StudentBanner />
      <main>
        <h2>Home</h2>
        <div className="dashboard-grid">
          <div
            className="panel panel--link"
            role="button"
            onClick={() => navigate('practice')}
          >
            <div className="panel__label">Exercises completed</div>
            <div className="panel__metric">
              {ex ? ex.completed : '—'} <small>of {ex ? ex.total : '—'}</small>
            </div>
            <div
              className="meter"
              role="progressbar"
              aria-label="Exercises completed"
              aria-valuenow={ex ? pct(ex.completed, ex.total) : 0}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="meter__fill" style={{ width: `${ex ? pct(ex.completed, ex.total) : 0}%` }} />
            </div>
            <div className="panel__hint">Find more practice →</div>
          </div>

          <div
            className="panel panel--link"
            role="button"
            onClick={() => navigate('objectives')}
          >
            <div className="panel__label">Skills mastered</div>
            <div className="panel__metric">
              {obj ? obj.mastered : '—'} <small>of {obj ? obj.total : '—'}</small>
            </div>
            <div
              className="meter"
              role="progressbar"
              aria-label="Skills mastered"
              aria-valuenow={obj ? pct(obj.mastered, obj.total) : 0}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div className="meter__fill" style={{ width: `${obj ? pct(obj.mastered, obj.total) : 0}%` }} />
            </div>
            <div className="panel__hint">Review My Skills →</div>
          </div>

          <div className="panel">
            <div className="panel__label">Quick actions</div>
            <div className="panel__actions">
              <button className="btn-secondary" onClick={() => navigate('practice')}>
                Practice
              </button>
              <button className="btn-secondary" onClick={() => navigate('mentor-standalone')}>
                Mentor Chat
              </button>
              <button className="btn-secondary" onClick={() => navigate('exercise-history')}>
                History
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
