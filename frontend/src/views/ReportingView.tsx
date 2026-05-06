import React, { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { HourlyActiveBar } from '../components/charts/HourlyActiveBar';

type KindStat = { kind: string; session_count: number; message_count: number };
type UserStat = {
  user_id: string;
  total_sessions: number;
  total_messages: number;
  last_active: string | null;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
};
type ModelTokenStat = {
  model: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
};
type SessionDetail = { conv_id: string; kind: string; created_at: string; message_count: number };
type UserDetailResponse = {
  user_id: string;
  total_sessions: number;
  total_messages: number;
  first_active: string | null;
  last_active: string | null;
  sessions: SessionDetail[];
};
type HourlyStat = { hour: number; unique_users: number };
type UserRecord = { id: number; username: string; role: string };
type DetailTab = 'sessions' | 'profile' | 'tokens';
type CustomExerciseItem = {
  exercise_id: number;
  created_at: string;
  kind: string;
  mode: string | null;
  user_id: string;
  interacted: boolean;
  details: string | null;
  title: string;
  description: string | null;
  manager_prompt: string | null;
  topics: string | null;
  competence: string | null;
  starter_code: string | null;
};

function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${getToken()}` };
}

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString();
}

export function ReportingView() {
  const [byKind, setByKind] = useState<KindStat[]>([]);
  const [byUser, setByUser] = useState<UserStat[]>([]);
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [detail, setDetail] = useState<UserDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailTab, setDetailTab] = useState<DetailTab>('sessions');
  const [profileText, setProfileText] = useState<string | null | undefined>(undefined);
  const [profileLoading, setProfileLoading] = useState(false);
  const [tokenDetail, setTokenDetail] = useState<ModelTokenStat[] | null>(null);
  const [customExercises, setCustomExercises] = useState<CustomExerciseItem[]>([]);
  const [selectedExercise, setSelectedExercise] = useState<CustomExerciseItem | null>(null);
  const [hourlyActive, setHourlyActive] = useState<HourlyStat[]>([]);

  useEffect(() => {
    Promise.all([
      fetch('/manager/stats/summary', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/users', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/exercises/custom-report', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/hourly-active', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([summary, usersData, customData, hourlyData]) => {
        setByKind(summary.by_kind ?? []);
        setByUser(summary.by_user ?? []);
        setUsers(usersData);
        setCustomExercises(Array.isArray(customData) ? customData : []);
        setHourlyActive(Array.isArray(hourlyData) ? hourlyData : []);
        setLoading(false);
      })
      .catch((e: Error) => {
        setError(e.message);
        setLoading(false);
      });
  }, []);

  async function handleUserClick(stat: UserStat) {
    if (selectedUserId === stat.user_id) {
      setSelectedUserId(null);
      setDetail(null);
      setDetailTab('sessions');
      setProfileText(undefined);
      return;
    }
    setSelectedUserId(stat.user_id);
    setDetailTab('sessions');
    setProfileText(undefined);
    setTokenDetail(null);
    setDetailLoading(true);
    try {
      const resp = await fetch(`/manager/stats/user/${stat.user_id}`, { headers: authHeaders() });
      const data: UserDetailResponse = await resp.json();
      setDetail(data);
    } catch {
      setError('Failed to load user detail');
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleTabChange(tab: DetailTab, userId: string) {
    setDetailTab(tab);
    if (tab === 'profile' && profileText === undefined) {
      setProfileLoading(true);
      try {
        const resp = await fetch(`/manager/users/${userId}/profile`, { headers: authHeaders() });
        const data: { profile_text: string | null } = await resp.json();
        setProfileText(data.profile_text);
      } catch {
        setProfileText(null);
      } finally {
        setProfileLoading(false);
      }
    }
  }

  async function handleTokenTabClick(userId: string) {
    setDetailTab('tokens');
    if (tokenDetail !== null) return;
    const data = await fetch(
      `/manager/stats/user/${userId}/tokens`,
      { headers: authHeaders() }
    ).then(r => r.json());
    setTokenDetail(data);
  }

  function usernameFor(userId: string): string {
    const u = users.find((u) => String(u.id) === userId);
    return u ? u.username : `user ${userId}`;
  }

  if (loading) return <div className="loading">Loading…</div>;

  return (
    <div className="reporting-view">
      <header>
        <h1>Reporting &amp; Statistics</h1>
        <button className="btn-secondary" onClick={() => navigate('manager-home')}>
          Back
        </button>
      </header>

      <main>
        {error && <p className="alert alert--error">{error}</p>}

        {hourlyActive.some(d => d.unique_users > 0) && (
          <section className="reporting-section">
            <h2 className="reporting-section-title">Active Users by Hour (UTC)</h2>
            <HourlyActiveBar data={hourlyActive} />
          </section>
        )}

        <section className="reporting-section">
          <h2>Usage by Kind</h2>
          <table className="reporting-table">
            <thead>
              <tr>
                <th>Kind</th>
                <th>Sessions</th>
                <th>Messages</th>
              </tr>
            </thead>
            <tbody>
              {byKind.map((row) => (
                <tr key={row.kind}>
                  <td>{row.kind}</td>
                  <td>{row.session_count}</td>
                  <td>{row.message_count}</td>
                </tr>
              ))}
              {byKind.length === 0 && (
                <tr>
                  <td colSpan={3}>No data yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </section>

        <section className="reporting-section">
          <h2>Custom Exercises</h2>
          <table className="reporting-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Type</th>
                <th>Mode</th>
                <th>User</th>
                <th>Interacted</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {customExercises.map((row) => (
                <React.Fragment key={row.exercise_id}>
                  <tr
                    className={`reporting-row reporting-row--clickable ${selectedExercise?.exercise_id === row.exercise_id ? 'reporting-row--selected' : ''}`}
                    onClick={() => setSelectedExercise(selectedExercise?.exercise_id === row.exercise_id ? null : row)}
                  >
                    <td>{formatDate(row.created_at)}</td>
                    <td>{row.kind === 'ta_office_hours' ? 'TA Office Hours' : 'Pair Coding'}</td>
                    <td>{row.mode ?? '—'}</td>
                    <td>{row.user_id}</td>
                    <td>{row.interacted ? 'Yes' : 'No'}</td>
                    <td>{row.details ?? '—'}</td>
                  </tr>
                  {selectedExercise?.exercise_id === row.exercise_id && (
                    <tr className="reporting-detail-row">
                      <td colSpan={6}>
                        <div className="custom-exercise-detail">
                          <h4>{row.title}</h4>
                          {row.description && <p><strong>Description:</strong> {row.description}</p>}
                          {row.topics && (
                            <div>
                              <strong>Topics:</strong>
                              <pre className="profile-text">{row.topics}</pre>
                            </div>
                          )}
                          {row.manager_prompt && (
                            <div>
                              <strong>Persona guidance:</strong>
                              <pre className="profile-text">{row.manager_prompt}</pre>
                            </div>
                          )}
                          {row.competence && <p><strong>Competence:</strong> {row.competence}</p>}
                          {row.starter_code && (
                            <div>
                              <strong>Starter code:</strong>
                              <pre className="profile-text">{row.starter_code}</pre>
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
              {customExercises.length === 0 && (
                <tr><td colSpan={6}>No custom exercises yet.</td></tr>
              )}
            </tbody>
          </table>
        </section>

        <section className="reporting-section">
          <h2>Usage by User</h2>
          <table className="reporting-table">
            <thead>
              <tr>
                <th>Username</th>
                <th>Sessions</th>
                <th>Messages</th>
                <th>Last Active</th>
                <th>Input Tokens</th>
                <th>Output Tokens</th>
                <th>Cache Read</th>
              </tr>
            </thead>
            <tbody>
              {byUser.map((row) => (
                <React.Fragment key={row.user_id}>
                  <tr
                    className={`reporting-row reporting-row--clickable ${selectedUserId === row.user_id ? 'reporting-row--selected' : ''}`}
                    onClick={() => handleUserClick(row)}
                  >
                    <td>{usernameFor(row.user_id)}</td>
                    <td>{row.total_sessions}</td>
                    <td>{row.total_messages}</td>
                    <td>{formatDate(row.last_active)}</td>
                    <td>{row.input_tokens.toLocaleString()}</td>
                    <td>{row.output_tokens.toLocaleString()}</td>
                    <td>{row.cache_read_tokens.toLocaleString()}</td>
                  </tr>
                  {selectedUserId === row.user_id && (
                    <tr className="reporting-detail-row">
                      <td colSpan={7}>
                        <div className="detail-tabs">
                          <button
                            className={`detail-tab${detailTab === 'sessions' ? ' detail-tab--active' : ''}`}
                            onClick={() => handleTabChange('sessions', row.user_id)}
                          >Sessions</button>
                          <button
                            className={`detail-tab${detailTab === 'profile' ? ' detail-tab--active' : ''}`}
                            onClick={() => handleTabChange('profile', row.user_id)}
                          >Learning Profile</button>
                          <button
                            className={`detail-tab${detailTab === 'tokens' ? ' detail-tab--active' : ''}`}
                            onClick={() => handleTokenTabClick(row.user_id)}
                          >Tokens</button>
                        </div>
                        {detailTab === 'sessions' && (
                          detailLoading ? (
                            <p>Loading…</p>
                          ) : detail ? (
                            <table className="session-table">
                              <thead>
                                <tr>
                                  <th>Conversation ID</th>
                                  <th>Kind</th>
                                  <th>Started</th>
                                  <th>Messages</th>
                                </tr>
                              </thead>
                              <tbody>
                                {detail.sessions.map((s) => (
                                  <tr key={s.conv_id}>
                                    <td>{s.conv_id}</td>
                                    <td>{s.kind}</td>
                                    <td>{formatDate(s.created_at)}</td>
                                    <td>{s.message_count}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          ) : null
                        )}
                        {detailTab === 'profile' && (
                          profileLoading ? (
                            <p>Loading…</p>
                          ) : profileText ? (
                            <pre className="profile-text">{profileText}</pre>
                          ) : (
                            <p>No profile yet.</p>
                          )
                        )}
                        {detailTab === 'tokens' && (
                          <div className="token-detail">
                            {tokenDetail === null ? (
                              <p>Loading…</p>
                            ) : tokenDetail.length === 0 ? (
                              <p>No token usage recorded for this user.</p>
                            ) : (
                              <table className="reporting-table">
                                <thead>
                                  <tr>
                                    <th>Model</th>
                                    <th>Input</th>
                                    <th>Output</th>
                                    <th>Cache Read</th>
                                    <th>Cache Write</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {tokenDetail.map(r => (
                                    <tr key={r.model}>
                                      <td>{r.model || '(unknown)'}</td>
                                      <td>{r.input_tokens.toLocaleString()}</td>
                                      <td>{r.output_tokens.toLocaleString()}</td>
                                      <td>{r.cache_read_tokens.toLocaleString()}</td>
                                      <td>{r.cache_creation_tokens.toLocaleString()}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              ))}
              {byUser.length === 0 && (
                <tr>
                  <td colSpan={7}>No user data yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}
