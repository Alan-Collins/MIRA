import { useEffect, useState } from 'react';
import { authedFetch } from '../lib/auth';
import { navigate } from '../lib/navigate';

interface Today {
  active_users: number;
  messages: number;
  exercises_completed: number;
}
interface Live {
  active_conversations: number;
  active_sockets: number;
  by_kind: Record<string, number>;
}
interface Summary {
  by_kind: { kind: string; session_count: number; message_count: number }[];
  by_user: { user_id: string }[];
}

function num(value: number | null | undefined): string {
  return value == null ? '—' : String(value);
}

/**
 * Manager home dashboard: live activity, today's engagement, and class totals.
 * Navigation lives in the app-shell sidebar and its section landing pages.
 */
export function ManagerHomeView() {
  const [today, setToday] = useState<Today | null>(null);
  const [live, setLive] = useState<Live | null>(null);
  const [summary, setSummary] = useState<Summary | null>(null);

  useEffect(() => {
    authedFetch('/manager/stats/today').then((r) => r.json()).then(setToday).catch(() => {});
    authedFetch('/manager/stats/live').then((r) => r.json()).then(setLive).catch(() => {});
    authedFetch('/manager/stats/summary').then((r) => r.json()).then(setSummary).catch(() => {});
  }, []);

  const students = summary ? summary.by_user.length : null;
  const totalSessions = summary
    ? summary.by_kind.reduce((acc, k) => acc + k.session_count, 0)
    : null;
  const totalMessages = summary
    ? summary.by_kind.reduce((acc, k) => acc + k.message_count, 0)
    : null;

  return (
    <div className="manager-home-view">
      <main>
        <h2>Home</h2>
        <div className="dashboard-grid">
          <div
            className="panel panel--link"
            role="button"
            onClick={() => navigate('reporting')}
          >
            <div className="panel__label">In session now</div>
            <div className="panel__metric">{num(live?.active_conversations)}</div>
            <div className="panel__hint">
              {live ? `${live.active_sockets} connected` : 'Live activity'} →
            </div>
          </div>

          <div className="panel">
            <div className="panel__label">Today</div>
            <div className="stat-row">
              <div className="stat">
                <span className="stat__value">{num(today?.active_users)}</span>
                <span className="stat__label">Active students</span>
              </div>
              <div className="stat">
                <span className="stat__value">{num(today?.messages)}</span>
                <span className="stat__label">Messages</span>
              </div>
              <div className="stat">
                <span className="stat__value">{num(today?.exercises_completed)}</span>
                <span className="stat__label">Exercises done</span>
              </div>
            </div>
          </div>

          <div
            className="panel panel--link"
            role="button"
            onClick={() => navigate('reporting')}
          >
            <div className="panel__label">Class totals</div>
            <div className="stat-row">
              <div className="stat">
                <span className="stat__value">{num(students)}</span>
                <span className="stat__label">Students</span>
              </div>
              <div className="stat">
                <span className="stat__value">{num(totalSessions)}</span>
                <span className="stat__label">Sessions</span>
              </div>
              <div className="stat">
                <span className="stat__value">{num(totalMessages)}</span>
                <span className="stat__label">Messages</span>
              </div>
            </div>
            <div className="panel__hint">View reporting →</div>
          </div>

          <div className="panel">
            <div className="panel__label">Quick actions</div>
            <div className="panel__actions">
              <button className="btn-secondary" onClick={() => navigate('content')}>
                Content
              </button>
              <button className="btn-secondary" onClick={() => navigate('people-progress')}>
                People &amp; Progress
              </button>
              <button className="btn-secondary" onClick={() => navigate('reporting')}>
                Reporting
              </button>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
