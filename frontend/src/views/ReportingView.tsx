import React, { useEffect, useMemo, useState } from 'react';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import { SpendBreakdown, type SpendBreakdownResponse } from '../components/manager/SpendBreakdown';
import { SpendTrendChart, type SpendTrendPoint } from '../components/manager/SpendTrendChart';
import { getToken } from '../lib/auth';
import { parseEvidenceLinkHref, type EvidenceLinkTarget } from '../lib/evidenceLinks';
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
  effective_input_tokens: number;
  estimated_spend_usd: number;
  cache_hit_rate: number;
};
type ManagerActivityStat = {
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  effective_input_tokens: number;
  estimated_spend_usd: number;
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
type DetailTab = 'overview' | 'sessions' | 'tokens' | 'trend';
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
  focus: string | null;
  starter_code: string | null;
};
type OverviewTopic = {
  topic: string;
  session_count: number;
  user_count: number;
  evidence_excerpt: string | null;
  evidence_link: string | null;
};
type TopicProgress = {
  topic: string;
  session_count: number;
  student_count: number;
  improved_count: number;
  mastered_count: number;
  worsened_count: number;
  improved_proportion: number;
  mastered_proportion: number;
  evidence_link: string | null;
};
type ExerciseEffectiveness = {
  exercise_id: number;
  title: string | null;
  session_count: number;
  completed_count: number;
  abandoned_count: number;
  improved_count: number;
  mastered_count: number;
  popup_session_count?: number;
  popup_user_count?: number;
  completion_rate: number;
  improvement_rate: number;
  mastery_rate: number;
  evidence_link: string | null;
};
type RepeatMentorUser = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  mentor_session_count: number;
  evidence_link: string | null;
};
type HighAbandonmentExercise = {
  exercise_id: number;
  title: string | null;
  abandoned_count: number;
  completed_count: number;
  insufficient_evidence_count: number;
  evidence_link: string | null;
};
type PersistentConfusionCase = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  exercise_id: number;
  exercise_title: string | null;
  topics: string[];
  summary_link: string | null;
};
type ObjectiveStatusRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  current_status: string;
  trend: string;
  evidence_link: string | null;
};
type ObjectiveDistributionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  student_count: number;
  mastered_count: number;
  partial_count?: number;
  misconception_count: number;
  struggling_count?: number;
  evidence_link: string | null;
};
type ObjectiveMisconceptionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  event_count: number;
  student_count: number;
  evidence_link: string | null;
};
type CompletionMasteryRow = {
  exercise_id: number;
  exercise_title: string | null;
  completed_count: number;
  mastered_student_count: number;
  completed_without_mastery_count: number;
  popup_session_count?: number;
  popup_user_count?: number;
  evidence_link: string | null;
};
type HiddenTestResultRow = {
  exercise_id: number;
  exercise_title: string | null;
  run_count: number;
  passed_count: number;
  passed_without_mastery_count: number;
};
type AssignmentGapRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  assignment_slug: string;
  assignment_title: string | null;
  gap_student_count: number;
};
type ObjectiveAnalytics = {
  status_by_student: ObjectiveStatusRow[];
  mastery_distribution: ObjectiveDistributionRow[];
  misconception_frequency: ObjectiveMisconceptionRow[];
  exercise_completion_vs_mastery: CompletionMasteryRow[];
  hidden_test_results: HiddenTestResultRow[];
  regression_cases: ObjectiveStatusRow[];
  assignment_gaps: AssignmentGapRow[];
  students_needing_follow_up: ObjectiveStatusRow[];
};
type AnalyticsOverview = {
  totals: {
    session_count: number;
    student_count: number;
    exercise_count: number;
    concern_count: number;
    active_concern_count?: number;
    reduced_concern_count?: number;
  };
  most_missed_topics: OverviewTopic[];
  topic_progress?: TopicProgress[];
  exercise_effectiveness?: ExerciseEffectiveness[];
  active_concerns_by_category?: Record<string, number>;
  active_concerns_by_severity?: Record<string, number>;
  high_repeat_mentor_users: RepeatMentorUser[];
  high_abandonment_exercises: HighAbandonmentExercise[];
  completed_followed_by_persistent_confusion: PersistentConfusionCase[];
  objectives?: ObjectiveAnalytics;
};
type ConcernItem = {
  id: number;
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  conv_id: string;
  exercise_id: number | null;
  exercise_title: string | null;
  category: string;
  topic?: string | null;
  status?: string;
  severity: string;
  description: string;
  evidence_excerpt: string;
  summary_text: string | null;
  evidence_link: string | null;
  events?: ConcernEvent[];
};
type ConcernEvent = {
  id: number;
  event_type: string;
  severity: string;
  description: string;
  evidence_excerpt: string;
  conv_id: string;
  exercise_id: number | null;
  created_at: string;
  evidence_link: string | null;
};
type ExerciseStudentItem = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  latest_status: string;
  latest_effectiveness: string | null;
  difficulty_topics: string[];
  persistent_confusion: boolean;
  evidence_link: string | null;
};
type ExerciseDetailResponse = {
  exercise_id: number;
  title: string;
  description: string | null;
  popup_session_count?: number;
  popup_user_count?: number;
  outcome_counts: Record<string, number>;
  most_missed_topics: OverviewTopic[];
  topic_progress?: TopicProgress[];
  effectiveness_summary?: ExerciseEffectiveness | null;
  students: ExerciseStudentItem[];
};
type StudentExerciseItem = {
  exercise_id: number;
  title: string | null;
  latest_status: string;
  latest_effectiveness: string | null;
  difficulty_topics: string[];
  persistent_confusion: boolean;
  evidence_link: string | null;
};
type StudentAnalyticsResponse = {
  user_id: string;
  username: string;
  preferred_name: string | null;
  manager_profile: {
    topics?: Array<Record<string, unknown>>;
    support_recommendations?: Array<Record<string, unknown>>;
    active_concern_count?: number;
    reduced_concern_count?: number;
  } | null;
  manager_profile_summary: string | null;
  active_concerns: ConcernItem[];
  reduced_concerns: ConcernItem[];
  recent_sessions: Array<{
    conv_id: string;
    session_kind: string;
    exercise_id: number | null;
    status: string;
    effectiveness: string | null;
    topics: string[];
    evidence_link: string | null;
  }>;
  mentor_session_count: number;
  high_repeat_mentor: boolean;
  most_missed_topics: OverviewTopic[];
  exercises: StudentExerciseItem[];
  completed_followed_by_persistent_confusion: PersistentConfusionCase[];
};
type ObjectiveDebugPayload = {
  objective?: Record<string, unknown>;
  state?: Record<string, unknown> | null;
  evidence_events?: Array<Record<string, unknown>>;
  hidden_test_runs?: Array<Record<string, unknown>>;
  assignment_gate_explanations?: Array<Record<string, unknown>>;
};

function authHeaders(): Record<string, string> {
  return { Authorization: `Bearer ${getToken()}` };
}

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString();
}

function formatEffectiveness(value: string | null): string {
  if (!value) return '—';
  return value.replaceAll('_', ' ');
}

function formatPercent(value: number | undefined): string {
  if (typeof value !== 'number' || Number.isNaN(value)) return '—';
  return `${Math.round(value * 100)}%`;
}

function textValue(value: unknown): string {
  return typeof value === 'string' && value.trim() ? value : '—';
}

function displayUserName(
  user: { username?: string | null; preferred_name?: string | null; user_id?: string | null } | null,
): string {
  if (!user) return 'Unknown student';
  return user.preferred_name || user.username || (user.user_id ? `user ${user.user_id}` : 'Unknown student');
}

function renderEvidenceAnchor(label: string, href: string | null) {
  if (!href) return '—';
  return <a href={href}>{label}</a>;
}

export function ReportingView() {
  const [byKind, setByKind] = useState<KindStat[]>([]);
  const [byUser, setByUser] = useState<UserStat[]>([]);
  const [managerActivities, setManagerActivities] = useState<ManagerActivityStat | null>(null);
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [detail, setDetail] = useState<UserDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailTab, setDetailTab] = useState<DetailTab>('overview');
  const [analyticsOverview, setAnalyticsOverview] = useState<AnalyticsOverview | null>(null);
  const [concerns, setConcerns] = useState<ConcernItem[]>([]);
  const [studentAnalytics, setStudentAnalytics] = useState<StudentAnalyticsResponse | null>(null);
  const [studentAnalyticsLoading, setStudentAnalyticsLoading] = useState(false);
  const [tokenDetail, setTokenDetail] = useState<ModelTokenStat[] | null>(null);
  const [customExercises, setCustomExercises] = useState<CustomExerciseItem[]>([]);
  const [selectedExercise, setSelectedExercise] = useState<CustomExerciseItem | null>(null);
  const [hourlyActive, setHourlyActive] = useState<HourlyStat[]>([]);
  const [selectedAnalyticsExerciseId, setSelectedAnalyticsExerciseId] = useState<number | null>(null);
  const [selectedAnalyticsExercise, setSelectedAnalyticsExercise] =
    useState<ExerciseDetailResponse | null>(null);
  const [analyticsExerciseLoading, setAnalyticsExerciseLoading] = useState(false);
  const [evidenceTarget, setEvidenceTarget] = useState<EvidenceLinkTarget | null>(null);
  const [objectiveDebug, setObjectiveDebug] = useState<ObjectiveDebugPayload | null>(null);
  const [objectiveDebugKey, setObjectiveDebugKey] = useState<string | null>(null);
  const [topN, setTopN] = useState<number | 'all'>('all');
  const [spendBreakdown, setSpendBreakdown] = useState<SpendBreakdownResponse | null>(null);
  const [classSpendTrend, setClassSpendTrend] = useState<SpendTrendPoint[] | null>(null);
  const [trendDays, setTrendDays] = useState<number>(30);
  const [studentSpendTrend, setStudentSpendTrend] = useState<SpendTrendPoint[] | null>(null);
  const [studentTrendLoading, setStudentTrendLoading] = useState(false);

  const sortedByUser = useMemo(
    () => [...byUser].sort((a, b) => b.estimated_spend_usd - a.estimated_spend_usd),
    [byUser],
  );
  const visibleByUser = topN === 'all' ? sortedByUser : sortedByUser.slice(0, topN);

  useEffect(() => {
    Promise.all([
      fetch('/manager/stats/summary', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/users', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/exercises/custom-report', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/hourly-active', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/analytics/overview', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/analytics/concerns', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/spend-breakdown', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([summary, usersData, customData, hourlyData, overviewData, concernsData, breakdownData]) => {
        setByKind(summary.by_kind ?? []);
        setByUser(summary.by_user ?? []);
        setManagerActivities(summary.manager_activities ?? null);
        setUsers(usersData);
        setCustomExercises(Array.isArray(customData) ? customData : []);
        setHourlyActive(Array.isArray(hourlyData) ? hourlyData : []);
        setAnalyticsOverview(overviewData);
        setConcerns(Array.isArray(concernsData.items) ? concernsData.items : []);
        setSpendBreakdown(breakdownData ?? null);
        setLoading(false);
      })
      .catch((e: Error) => {
        setError(e.message);
        setLoading(false);
      });
  }, []);

  // Refetch the class-wide spend trend whenever the window selector changes.
  useEffect(() => {
    let cancelled = false;
    fetch(`/manager/stats/spend-trend?days=${trendDays}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: SpendTrendPoint[]) => {
        if (!cancelled) setClassSpendTrend(Array.isArray(data) ? data : []);
      })
      .catch(() => {
        if (!cancelled) setClassSpendTrend([]);
      });
    return () => {
      cancelled = true;
    };
  }, [trendDays]);

  async function loadAnalyticsExercise(exerciseId: number) {
    setSelectedAnalyticsExerciseId(exerciseId);
    setAnalyticsExerciseLoading(true);
    try {
      const resp = await fetch(`/manager/analytics/exercises/${exerciseId}`, { headers: authHeaders() });
      const data: ExerciseDetailResponse = await resp.json();
      setSelectedAnalyticsExercise(data);
    } catch {
      setError('Failed to load exercise analytics');
      setSelectedAnalyticsExercise(null);
    } finally {
      setAnalyticsExerciseLoading(false);
    }
  }

  async function loadObjectiveDebug(row: ObjectiveStatusRow) {
    const key = `${row.objective_id}-${row.user_id}`;
    setObjectiveDebugKey(key);
    try {
      const resp = await fetch(
        `/manager/analytics/debug/objectives/${row.objective_id}?user_id=${encodeURIComponent(row.user_id)}`,
        { headers: authHeaders() },
      );
      setObjectiveDebug(await resp.json() as ObjectiveDebugPayload);
    } catch {
      setError('Failed to load objective debug details');
      setObjectiveDebug(null);
    }
  }

  async function handleUserClick(stat: UserStat) {
    if (selectedUserId === stat.user_id) {
      setSelectedUserId(null);
      setDetail(null);
      setStudentAnalytics(null);
      setDetailTab('overview');
      return;
    }
    setSelectedUserId(stat.user_id);
    setDetailTab('overview');
    setTokenDetail(null);
    setStudentSpendTrend(null);
    setDetailLoading(true);
    setStudentAnalyticsLoading(true);
    try {
      const [detailResp, analyticsResp] = await Promise.all([
        fetch(`/manager/stats/user/${stat.user_id}`, { headers: authHeaders() }),
        fetch(`/manager/analytics/students/${stat.user_id}`, { headers: authHeaders() }),
      ]);
      const detailData: UserDetailResponse = await detailResp.json();
      const analyticsData: StudentAnalyticsResponse = await analyticsResp.json();
      setDetail(detailData);
      setStudentAnalytics(analyticsData);
    } catch {
      setError('Failed to load user detail');
      setDetail(null);
      setStudentAnalytics(null);
    } finally {
      setDetailLoading(false);
      setStudentAnalyticsLoading(false);
    }
  }

  function handleTabChange(tab: DetailTab) {
    setDetailTab(tab);
  }

  async function handleTokenTabClick(userId: string) {
    setDetailTab('tokens');
    if (tokenDetail !== null) return;
    const data = await fetch(
      `/manager/stats/user/${userId}/tokens`,
      { headers: authHeaders() },
    ).then((r) => r.json());
    setTokenDetail(data);
  }

  async function handleTrendTabClick(userId: string) {
    setDetailTab('trend');
    setStudentTrendLoading(true);
    try {
      const data = await fetch(
        `/manager/stats/spend-trend?days=${trendDays}&user_id=${encodeURIComponent(userId)}`,
        { headers: authHeaders() },
      ).then((r) => r.json());
      setStudentSpendTrend(Array.isArray(data) ? data : []);
    } finally {
      setStudentTrendLoading(false);
    }
  }

function usernameFor(userId: string): string {
  const u = users.find((item) => String(item.id) === userId || item.username === userId);
  return u ? u.username : `user ${userId}`;
}

  function handleEvidenceClick(event: React.MouseEvent<HTMLElement>) {
    const target = event.target;
    if (!(target instanceof Element)) return;
    const anchor = target.closest('a');
    const href = anchor?.getAttribute('href');
    if (!href) return;
    const parsed = parseEvidenceLinkHref(href);
    if (!parsed) return;
    event.preventDefault();
    event.stopPropagation();
    setEvidenceTarget(parsed);
  }

  if (loading) return <div className="loading">Loading…</div>;

  return (
    <div className="reporting-view">
      {evidenceTarget && (
        <EvidenceModal
          convId={evidenceTarget.convId}
          userId={evidenceTarget.userId}
          initialTab={evidenceTarget.tab}
          quote={evidenceTarget.quote}
          onClose={() => setEvidenceTarget(null)}
        />
      )}
      <header>
        <h1>Reporting &amp; Statistics</h1>
        <button className="btn-secondary" onClick={() => navigate('manager-home')}>
          Back
        </button>
      </header>

      <main onClick={handleEvidenceClick}>
        {error && <p className="alert alert--error">{error}</p>}

        {analyticsOverview && (
          <section className="reporting-section">
            <h2>Manager Analytics Overview</h2>
            <p>
              {analyticsOverview.totals.student_count} students across{' '}
              {analyticsOverview.totals.exercise_count} exercises and{' '}
              {analyticsOverview.totals.session_count} analyzed sessions.
            </p>
            <p>{analyticsOverview.totals.concern_count} evidence-backed concern flags are currently open.</p>

            {analyticsOverview.topic_progress && analyticsOverview.topic_progress.length > 0 && (
              <>
                <h3>Topic Progress</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Topic</th>
                      <th>Students</th>
                      <th>Improved</th>
                      <th>Mastered</th>
                      <th>Worsened</th>
                      <th>Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.topic_progress.map((item) => (
                      <tr key={item.topic}>
                        <td>{item.topic}</td>
                        <td>{item.student_count}</td>
                        <td>{item.improved_count} ({formatPercent(item.improved_proportion)})</td>
                        <td>{item.mastered_count} ({formatPercent(item.mastered_proportion)})</td>
                        <td>{item.worsened_count}</td>
                        <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}

            <h3>Most Missed Topics</h3>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Topic</th>
                  <th>Sessions</th>
                  <th>Students</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {analyticsOverview.most_missed_topics.map((item) => (
                  <tr key={item.topic}>
                    <td>{item.topic}</td>
                    <td>{item.session_count}</td>
                    <td>{item.user_count}</td>
                    <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                  </tr>
                ))}
                {analyticsOverview.most_missed_topics.length === 0 && (
                  <tr>
                    <td colSpan={4}>No missed-topic analytics yet.</td>
                  </tr>
                )}
              </tbody>
            </table>

            {analyticsOverview.objectives && (
              <>
                <h3>Objective Analytics</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Objective</th>
                      <th>Student</th>
                      <th>Status</th>
                      <th>Trend</th>
                      <th>Evidence</th>
                      <th>Debug</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.objectives.status_by_student.map((item) => (
                      <tr key={`${item.objective_id}-${item.user_id}`}>
                        <td>{item.objective_slug}</td>
                        <td>{displayUserName(item)}</td>
                        <td>{item.current_status}</td>
                        <td>{item.trend}</td>
                        <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                        <td>
                          <button
                            className="btn-secondary btn-small"
                            onClick={() => void loadObjectiveDebug(item)}
                          >
                            Debug {item.objective_slug} for {displayUserName(item)}
                          </button>
                        </td>
                      </tr>
                    ))}
                    {analyticsOverview.objectives.status_by_student.length === 0 && (
                      <tr>
                        <td colSpan={6}>No objective states derived yet.</td>
                      </tr>
                    )}
                  </tbody>
                </table>

                {objectiveDebug && (
                  <div className="custom-exercise-detail" aria-live="polite">
                    <h4>Objective Debug</h4>
                    {objectiveDebugKey && <p>Selected row: {objectiveDebugKey}</p>}
                    <pre className="profile-text">{JSON.stringify(objectiveDebug, null, 2)}</pre>
                  </div>
                )}

                <h3>Objective Mastery Distribution</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Objective</th>
                      <th>Students</th>
                      <th>Mastered</th>
                      <th>Misconceptions</th>
                      <th>Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.objectives.mastery_distribution.map((item) => (
                      <tr key={item.objective_id}>
                        <td>{item.objective_slug}</td>
                        <td>{item.student_count}</td>
                        <td>{item.mastered_count}</td>
                        <td>{item.misconception_count}</td>
                        <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <h3>Completion vs Mastery</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Exercise</th>
                      <th>Completed</th>
                      <th>Mastered</th>
                      <th>Completed Without Mastery</th>
                      <th>Popup uses</th>
                      <th>Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.objectives.exercise_completion_vs_mastery.map((item) => (
                      <tr key={item.exercise_id}>
                        <td>{item.exercise_title ?? `Exercise ${item.exercise_id}`}</td>
                        <td>{item.completed_count}</td>
                        <td>{item.mastered_student_count}</td>
                        <td>{item.completed_without_mastery_count}</td>
                        <td>{item.popup_session_count ?? 0}</td>
                        <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <h3>Hidden Tests</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Exercise</th>
                      <th>Runs</th>
                      <th>Passed</th>
                      <th>Passed Without Mastery</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.objectives.hidden_test_results.map((item) => (
                      <tr key={item.exercise_id}>
                        <td>{item.exercise_title ?? `Exercise ${item.exercise_id}`}</td>
                        <td>{item.run_count}</td>
                        <td>{item.passed_count}</td>
                        <td>{item.passed_without_mastery_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                <h3>Assignment Gaps</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Assignment</th>
                      <th>Objective</th>
                      <th>Students Needing Follow-up</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.objectives.assignment_gaps.map((item) => (
                      <tr key={`${item.assignment_slug}-${item.objective_id}`}>
                        <td>{item.assignment_title ?? item.assignment_slug}</td>
                        <td>{item.objective_slug}</td>
                        <td>{item.gap_student_count}</td>
                      </tr>
                    ))}
                    {analyticsOverview.objectives.assignment_gaps.length === 0 && (
                      <tr>
                        <td colSpan={3}>No due-date-gated assignment gaps.</td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </>
            )}

            <h3>High Repeat Mentor Usage</h3>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Mentor Sessions</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {analyticsOverview.high_repeat_mentor_users.map((item) => (
                  <tr key={item.user_id}>
                    <td>{displayUserName(item)}</td>
                    <td>{item.mentor_session_count}</td>
                    <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                  </tr>
                ))}
                {analyticsOverview.high_repeat_mentor_users.length === 0 && (
                  <tr>
                    <td colSpan={3}>No high-repeat mentor usage detected.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>
        )}

        <section className="reporting-section">
          <h2>Concern Inbox</h2>
          <table className="reporting-table">
            <thead>
              <tr>
                <th>Student</th>
                <th>Exercise</th>
                <th>Category</th>
                <th>Severity</th>
                <th>Concern</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {concerns.map((item) => (
                <tr key={item.id}>
                  <td>{displayUserName(item)}</td>
                  <td>{item.exercise_title ?? '—'}</td>
                  <td>{item.topic ? `${item.category}: ${item.topic}` : item.category}</td>
                  <td>{item.severity}</td>
                  <td>{item.description}</td>
                  <td>{renderEvidenceAnchor('Transcript', item.evidence_link)}</td>
                </tr>
              ))}
              {concerns.length === 0 && (
                <tr>
                  <td colSpan={6}>No evidence-backed concerns.</td>
                </tr>
              )}
            </tbody>
          </table>
        </section>

        {analyticsOverview && (
          <section className="reporting-section">
            <h2>Exercise Outcomes &amp; Effectiveness</h2>

            {analyticsOverview.exercise_effectiveness && analyticsOverview.exercise_effectiveness.length > 0 && (
              <>
                <h3>Exercise Effectiveness</h3>
                <table className="reporting-table">
                  <thead>
                    <tr>
                      <th>Exercise</th>
                      <th>Sessions</th>
                      <th>Completion</th>
                      <th>Improvement</th>
                      <th>Mastery</th>
                      <th>Popup uses</th>
                      <th>Evidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {analyticsOverview.exercise_effectiveness.map((item) => (
                      <tr
                        key={item.exercise_id}
                        className={`reporting-row reporting-row--clickable ${
                          selectedAnalyticsExerciseId === item.exercise_id ? 'reporting-row--selected' : ''
                        }`}
                        onClick={() => void loadAnalyticsExercise(item.exercise_id)}
                      >
                        <td>{item.title ?? `Exercise ${item.exercise_id}`}</td>
                        <td>{item.session_count}</td>
                        <td>{formatPercent(item.completion_rate)}</td>
                        <td>{formatPercent(item.improvement_rate)}</td>
                        <td>{formatPercent(item.mastery_rate)}</td>
                        <td>{item.popup_session_count ?? 0}</td>
                        <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}

            <h3>High Abandonment Exercises</h3>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Exercise</th>
                  <th>Abandoned</th>
                  <th>Completed</th>
                  <th>Insufficient Evidence</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {analyticsOverview.high_abandonment_exercises.map((item) => (
                  <tr
                    key={item.exercise_id}
                    className={`reporting-row reporting-row--clickable ${
                      selectedAnalyticsExerciseId === item.exercise_id ? 'reporting-row--selected' : ''
                    }`}
                    onClick={() => void loadAnalyticsExercise(item.exercise_id)}
                  >
                    <td>{item.title ?? `Exercise ${item.exercise_id}`}</td>
                    <td>{item.abandoned_count}</td>
                    <td>{item.completed_count}</td>
                    <td>{item.insufficient_evidence_count}</td>
                    <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                  </tr>
                ))}
                {analyticsOverview.high_abandonment_exercises.length === 0 && (
                  <tr>
                    <td colSpan={5}>No abandonment patterns detected.</td>
                  </tr>
                )}
              </tbody>
            </table>

            <h3>Completed Then Still Confused</h3>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Student</th>
                  <th>Exercise</th>
                  <th>Persistent Topics</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {analyticsOverview.completed_followed_by_persistent_confusion.map((item) => (
                  <tr key={`${item.user_id}-${item.exercise_id}`}>
                    <td>{displayUserName(item)}</td>
                    <td>{item.exercise_title ?? `Exercise ${item.exercise_id}`}</td>
                    <td>{item.topics.join(', ') || '—'}</td>
                    <td>
                      {renderEvidenceAnchor('Summary', item.summary_link)}
                    </td>
                  </tr>
                ))}
                {analyticsOverview.completed_followed_by_persistent_confusion.length === 0 && (
                  <tr>
                    <td colSpan={4}>No persistent-confusion cases found.</td>
                  </tr>
                )}
              </tbody>
            </table>

            {selectedAnalyticsExerciseId && (
              <div className="custom-exercise-detail">
                <h3>Exercise Detail</h3>
                {analyticsExerciseLoading ? (
                  <p>Loading exercise analytics…</p>
                ) : selectedAnalyticsExercise ? (
                  <>
                    <h4>{selectedAnalyticsExercise.title}</h4>
                    {selectedAnalyticsExercise.description && <p>{selectedAnalyticsExercise.description}</p>}
                    <p>
                      Completed: {selectedAnalyticsExercise.outcome_counts.completed ?? 0}
                      {' | '}
                      Abandoned: {selectedAnalyticsExercise.outcome_counts.abandoned ?? 0}
                      {' | '}
                      Insufficient evidence: {selectedAnalyticsExercise.outcome_counts.insufficient_evidence ?? 0}
                      {' | '}
                      In progress: {selectedAnalyticsExercise.outcome_counts.in_progress ?? 0}
                      {' | '}
                      Popup uses: {selectedAnalyticsExercise.popup_session_count ?? 0}
                    </p>
                    <table className="reporting-table">
                      <thead>
                        <tr>
                          <th>Student</th>
                          <th>Status</th>
                          <th>Effectiveness</th>
                          <th>Difficulty Topics</th>
                          <th>Persistent Confusion</th>
                          <th>Evidence</th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedAnalyticsExercise.students.map((item) => (
                          <tr key={item.user_id}>
                            <td>{displayUserName(item)}</td>
                            <td>{item.latest_status}</td>
                            <td>{formatEffectiveness(item.latest_effectiveness)}</td>
                            <td>{item.difficulty_topics.join(', ') || '—'}</td>
                            <td>{item.persistent_confusion ? 'Yes' : 'No'}</td>
                            <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                ) : (
                  <p>No exercise analytics available.</p>
                )}
              </div>
            )}
          </section>
        )}

        {hourlyActive.some((item) => item.unique_users > 0) && (
          <section className="reporting-section">
            <h2 className="reporting-section-title">Active Users by Hour (UTC)</h2>
            <HourlyActiveBar data={hourlyActive} />
          </section>
        )}

        <section className="reporting-section">
          <h2>Spend Breakdown — Semester to Date</h2>
          <SpendBreakdown breakdown={spendBreakdown} />
        </section>

        <section className="reporting-section">
          <h2>Class Spend Trend</h2>
          <div className="reporting-toolbar">
            <label htmlFor="trend-days-select">Show last</label>
            <select
              id="trend-days-select"
              value={String(trendDays)}
              onChange={(e) => setTrendDays(Number(e.target.value))}
            >
              <option value="7">7 days</option>
              <option value="30">30 days</option>
              <option value="90">90 days</option>
            </select>
          </div>
          <SpendTrendChart data={classSpendTrend} />
        </section>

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
                    className={`reporting-row reporting-row--clickable ${
                      selectedExercise?.exercise_id === row.exercise_id ? 'reporting-row--selected' : ''
                    }`}
                    onClick={() =>
                      setSelectedExercise(
                        selectedExercise?.exercise_id === row.exercise_id ? null : row,
                      )
                    }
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
                          {row.description && (
                            <p>
                              <strong>Description:</strong> {row.description}
                            </p>
                          )}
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
                          {row.focus && (
                            <p>
                              <strong>Interaction focus:</strong> {row.focus}
                            </p>
                          )}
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
                <tr>
                  <td colSpan={6}>No custom exercises yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </section>

        <section className="reporting-section">
          <h2>Usage by User</h2>
          {managerActivities && (
            <p className="text-muted">
              Manager activities (objective extraction, instructor assistant, analytics
              pipeline, and viewing as a student) are excluded from the student rows below:{' '}
              <strong>
                {managerActivities.estimated_spend_usd.toLocaleString('en-US', {
                  style: 'currency',
                  currency: 'USD',
                })}
              </strong>{' '}
              ({managerActivities.input_tokens.toLocaleString()} input /{' '}
              {managerActivities.output_tokens.toLocaleString()} output tokens).
            </p>
          )}
          <div className="reporting-toolbar">
            <label htmlFor="top-n-select">Show</label>
            <select
              id="top-n-select"
              value={topN === 'all' ? 'all' : String(topN)}
              onChange={(e) => setTopN(e.target.value === 'all' ? 'all' : Number(e.target.value))}
            >
              <option value="10">Top 10</option>
              <option value="25">Top 25</option>
              <option value="50">Top 50</option>
              <option value="all">All</option>
            </select>
          </div>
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
                <th>Spend ($)</th>
              </tr>
            </thead>
            <tbody>
              {visibleByUser.map((row) => (
                <React.Fragment key={row.user_id}>
                  <tr
                    className={`reporting-row reporting-row--clickable ${
                      selectedUserId === row.user_id ? 'reporting-row--selected' : ''
                    }`}
                    onClick={() => void handleUserClick(row)}
                  >
                    <td>{usernameFor(row.user_id)}</td>
                    <td>{row.total_sessions}</td>
                    <td>{row.total_messages}</td>
                    <td>{formatDate(row.last_active)}</td>
                    <td>{row.input_tokens.toLocaleString()}</td>
                    <td>{row.output_tokens.toLocaleString()}</td>
                    <td>{row.cache_read_tokens.toLocaleString()}</td>
                    <td>{row.estimated_spend_usd.toLocaleString('en-US', { style: 'currency', currency: 'USD' })}</td>
                  </tr>
                  {selectedUserId === row.user_id && (
                    <tr className="reporting-detail-row">
                      <td colSpan={8}>
                        <div className="detail-tabs">
                          <button
                            className={`detail-tab${detailTab === 'overview' ? ' detail-tab--active' : ''}`}
                            onClick={() => handleTabChange('overview')}
                          >
                            Analytics
                          </button>
                          <button
                            className={`detail-tab${detailTab === 'sessions' ? ' detail-tab--active' : ''}`}
                            onClick={() => handleTabChange('sessions')}
                          >
                            Sessions
                          </button>
                          <button
                            className={`detail-tab${detailTab === 'tokens' ? ' detail-tab--active' : ''}`}
                            onClick={() => void handleTokenTabClick(row.user_id)}
                          >
                            Tokens
                          </button>
                          <button
                            className={`detail-tab${detailTab === 'trend' ? ' detail-tab--active' : ''}`}
                            onClick={() => void handleTrendTabClick(row.user_id)}
                          >
                            Trend
                          </button>
                        </div>
                        {detailTab === 'overview' && (
                          studentAnalyticsLoading ? (
                            <p>Loading…</p>
                          ) : studentAnalytics ? (
                            <div className="custom-exercise-detail">
                              {studentAnalytics.manager_profile_summary && (
                                <p>{studentAnalytics.manager_profile_summary}</p>
                              )}
                              <p>
                                {displayUserName(studentAnalytics)} has {studentAnalytics.mentor_session_count} mentor
                                sessions. High repeat mentor usage:{' '}
                                {studentAnalytics.high_repeat_mentor ? 'Yes' : 'No'}.
                              </p>
                              {studentAnalytics.manager_profile?.topics &&
                                studentAnalytics.manager_profile.topics.length > 0 && (
                                  <>
                                    <h4>Topic States</h4>
                                    <table className="reporting-table">
                                      <thead>
                                        <tr>
                                          <th>Topic</th>
                                          <th>State</th>
                                          <th>Trend</th>
                                          <th>Latest Evidence</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {studentAnalytics.manager_profile.topics.map((item, index) => (
                                          <tr key={`${textValue(item.topic)}-${index}`}>
                                            <td>{textValue(item.topic)}</td>
                                            <td>{textValue(item.current_state)}</td>
                                            <td>{textValue(item.trend)}</td>
                                            <td>{textValue(item.latest_evidence_excerpt)}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </>
                                )}
                              {studentAnalytics.manager_profile?.support_recommendations &&
                                studentAnalytics.manager_profile.support_recommendations.length > 0 && (
                                  <>
                                    <h4>Support Recommendations</h4>
                                    <table className="reporting-table">
                                      <thead>
                                        <tr>
                                          <th>Topic</th>
                                          <th>Recommendation</th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {studentAnalytics.manager_profile.support_recommendations.map((item, index) => (
                                          <tr key={`${textValue(item.topic)}-${index}`}>
                                            <td>{textValue(item.topic)}</td>
                                            <td>{textValue(item.recommendation)}</td>
                                          </tr>
                                        ))}
                                      </tbody>
                                    </table>
                                  </>
                                )}
                              {(studentAnalytics.active_concerns ?? []).length > 0 && (
                                <>
                                  <h4>Active Concerns</h4>
                                  <table className="reporting-table">
                                    <thead>
                                      <tr>
                                        <th>Category</th>
                                        <th>Severity</th>
                                        <th>Description</th>
                                        <th>Evidence</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {(studentAnalytics.active_concerns ?? []).map((item) => (
                                        <tr key={item.id}>
                                          <td>{item.topic ? `${item.category}: ${item.topic}` : item.category}</td>
                                          <td>{item.severity}</td>
                                          <td>{item.description}</td>
                                          <td>{renderEvidenceAnchor('Transcript', item.evidence_link)}</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </>
                              )}
                              {(studentAnalytics.reduced_concerns ?? []).length > 0 && (
                                <>
                                  <h4>Reduced Concern History</h4>
                                  <table className="reporting-table">
                                    <thead>
                                      <tr>
                                        <th>Category</th>
                                        <th>Severity</th>
                                        <th>Description</th>
                                        <th>Evidence</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {(studentAnalytics.reduced_concerns ?? []).map((item) => (
                                        <tr key={item.id}>
                                          <td>{item.topic ? `${item.category}: ${item.topic}` : item.category}</td>
                                          <td>{item.severity}</td>
                                          <td>{item.description}</td>
                                          <td>{renderEvidenceAnchor('Transcript', item.evidence_link)}</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </>
                              )}
                              <h4>Exercise Analytics</h4>
                              <table className="reporting-table">
                                <thead>
                                  <tr>
                                    <th>Exercise</th>
                                    <th>Status</th>
                                    <th>Effectiveness</th>
                                    <th>Difficulty Topics</th>
                                    <th>Persistent Confusion</th>
                                    <th>Evidence</th>
                                  </tr>
                                </thead>
                                <tbody>
                                  {studentAnalytics.exercises.map((item) => (
                                    <tr key={item.exercise_id}>
                                      <td>{item.title ?? `Exercise ${item.exercise_id}`}</td>
                                      <td>{item.latest_status}</td>
                                      <td>{formatEffectiveness(item.latest_effectiveness)}</td>
                                      <td>{item.difficulty_topics.join(', ') || '—'}</td>
                                      <td>{item.persistent_confusion ? 'Yes' : 'No'}</td>
                                      <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
                                    </tr>
                                  ))}
                                  {studentAnalytics.exercises.length === 0 && (
                                    <tr>
                                      <td colSpan={6}>No exercise analytics for this student yet.</td>
                                    </tr>
                                  )}
                                </tbody>
                              </table>
                              {studentAnalytics.completed_followed_by_persistent_confusion.length > 0 && (
                                <>
                                  <h4>Completed Then Still Confused</h4>
                                  <table className="reporting-table">
                                    <thead>
                                      <tr>
                                        <th>Exercise</th>
                                        <th>Topics</th>
                                        <th>Evidence</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {studentAnalytics.completed_followed_by_persistent_confusion.map((item) => (
                                        <tr key={`${item.user_id}-${item.exercise_id}`}>
                                          <td>{item.exercise_title ?? `Exercise ${item.exercise_id}`}</td>
                                          <td>{item.topics.join(', ') || '—'}</td>
                                          <td>
                                            {renderEvidenceAnchor('Summary', item.summary_link)}
                                          </td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </>
                              )}
                            </div>
                          ) : (
                            <p>No student analytics available.</p>
                          )
                        )}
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
                                {detail.sessions.map((item) => (
                                  <tr key={item.conv_id}>
                                    <td>{item.conv_id}</td>
                                    <td>{item.kind}</td>
                                    <td>{formatDate(item.created_at)}</td>
                                    <td>{item.message_count}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          ) : null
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
                                  {tokenDetail.map((item) => (
                                    <tr key={item.model}>
                                      <td>{item.model || '(unknown)'}</td>
                                      <td>{item.input_tokens.toLocaleString()}</td>
                                      <td>{item.output_tokens.toLocaleString()}</td>
                                      <td>{item.cache_read_tokens.toLocaleString()}</td>
                                      <td>{item.cache_creation_tokens.toLocaleString()}</td>
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            )}
                          </div>
                        )}
                        {detailTab === 'trend' && (
                          <div className="token-detail">
                            {studentTrendLoading ? (
                              <p>Loading…</p>
                            ) : (
                              <SpendTrendChart data={studentSpendTrend} />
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
                  <td colSpan={8}>No user data yet.</td>
                </tr>
              )}
              {byUser.length > 0 && (() => {
                const spends = sortedByUser.map((r) => r.estimated_spend_usd);
                const total = spends.reduce((s, v) => s + v, 0);
                const mean = total / spends.length;
                const sorted = [...spends].sort((a, b) => a - b);
                const median = sorted[Math.floor(sorted.length / 2)];
                const p90 = sorted[Math.floor(sorted.length * 0.9)];
                const max = sorted[sorted.length - 1];
                const fmt = (v: number) =>
                  v.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
                return (
                  <tr className="reporting-row reporting-totals-row">
                    <td colSpan={7}><strong>Total spend</strong> — Mean {fmt(mean)} · Median {fmt(median)} · p90 {fmt(p90)} · Max {fmt(max)}</td>
                    <td><strong>{fmt(total)}</strong></td>
                  </tr>
                );
              })()}
            </tbody>
          </table>
        </section>
      </main>
    </div>
  );
}
