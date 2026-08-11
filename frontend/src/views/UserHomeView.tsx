import { useEffect, useState } from 'react';
import { authedFetch } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { StudentBanner } from '../components/StudentBanner';

interface StudentStats {
  exercises: { completed: number; total: number };
  objectives: { mastered: number; total: number };
}

interface UsageLimit {
  limit_usd: number;
  spend_usd: number;
  /** Whole-number percentage, rounded half up server-side. Can exceed 100. */
  percent_used: number;
  period: 'day' | 'week' | string;
  period_start: string;
  timezone: string;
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
  const [usage, setUsage] = useState<UsageLimit | null>(null);

  useEffect(() => {
    authedFetch('/me/stats')
      .then((r) => r.json())
      .then((data: StudentStats) => setStats(data))
      .catch(() => {
        // Leave stats null; panels show placeholders.
      });
    authedFetch('/me/usage')
      .then((r) => r.json())
      .then((data: UsageLimit) => setUsage(data))
      .catch(() => {
        // Leave usage null; the widget simply doesn't appear.
      });
  }, []);

  const ex = stats?.exercises;
  const obj = stats?.objectives;
  // No limit set (0 = unlimited) means there is no bar to fill, so the panel
  // stays away rather than showing an empty meter no usage can ever move.
  const limited = usage != null && usage.limit_usd > 0;
  const usagePercent = usage?.percent_used ?? 0;
  const periodLabel = usage?.period === 'week' ? 'Weekly' : 'Daily';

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

          {limited && (
            <div className="panel">
              <div className="panel__label">{periodLabel} usage limit used</div>
              <div className="panel__metric">{`${usagePercent}%`}</div>
              <div
                className="meter"
                role="progressbar"
                aria-label={`${periodLabel} usage limit used`}
                aria-valuenow={usagePercent}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                {/* The number can pass 100% — a turn that starts under the limit
                    can finish over it — but the bar cannot overflow its track. */}
                <div
                  className="meter__fill"
                  style={{ width: `${Math.min(usagePercent, 100)}%` }}
                />
              </div>
              <div className="panel__hint">
                Resets at the start of each {usage?.period === 'week' ? 'week' : 'day'}
              </div>
            </div>
          )}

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
