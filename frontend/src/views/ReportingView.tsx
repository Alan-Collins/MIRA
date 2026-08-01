import React, { useEffect, useMemo, useState } from 'react';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import { SpendBreakdown, type SpendBreakdownResponse } from '../components/manager/SpendBreakdown';
import { BatchStatus, type BatchStatsResponse } from '../components/manager/BatchStatus';
import { SpendTrendChart, type SpendTrendPoint } from '../components/manager/SpendTrendChart';
import { ModuleFilter } from '../components/manager/ModuleFilter';
import { MasteryGrid, type MasteryGrid as MasteryGridData } from '../components/manager/MasteryGrid';
import { parseEvidenceLinkHref, type EvidenceLinkTarget } from '../lib/evidenceLinks';
import { activeModuleId } from '../lib/activeModule';
import { HourlyActiveBar } from '../components/charts/HourlyActiveBar';
import type {
  AnalyticsOverview,
  AuthoringInsights,
  CustomExerciseItem,
  DetailTab,
  HourlyStat,
  KindStat,
  ManagerActivityStat,
  ManagerExerciseHistoryResponse,
  ModelTokenStat,
  ModuleOption,
  ObjectiveDebugPayload,
  ObjectiveStatusRow,
  UserDetailResponse,
  UserRecord,
  UserStat,
} from './reporting/types';
import {
  authHeaders,
  displayObjectiveName,
  displayUserName,
  formatDate,
  renderEvidenceAnchor,
} from './reporting/shared';
import { shiftHourBucketsToTimeZone, tzAbbrev } from '../lib/datetime';

type CourseRunSummary = {
  slug: string;
  published: boolean;
  starts_at: string | null;
  timezone?: string | null;
};

const DEFAULT_STATS_TZ = 'UTC';

type SectionId =
  | 'overview'
  | 'objective-mastery'
  | 'objective-reports'
  | 'authoring-insights'
  | 'exercise-history'
  | 'spend-usage'
  | 'custom-exercises';

const SECTIONS: { id: SectionId; label: string }[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'objective-mastery', label: 'Objective mastery' },
  { id: 'objective-reports', label: 'Objective reports' },
  { id: 'authoring-insights', label: 'Authoring insights' },
  { id: 'exercise-history', label: 'Exercise history' },
  { id: 'spend-usage', label: 'Spend & usage' },
  { id: 'custom-exercises', label: 'Custom exercises' },
];

const ROLLUP_LABEL: Record<string, string> = {
  all_mastered: 'All mastered',
  partial: 'Partial',
  not_observed: 'Not observed',
  no_criteria: 'No criteria',
};

async function fetchCourseTimeZone(): Promise<string> {
  try {
    const resp = await fetch('/courses', { headers: authHeaders() });
    if (!resp.ok) return DEFAULT_STATS_TZ;
    const runs: CourseRunSummary[] = await resp.json();
    if (!Array.isArray(runs) || runs.length === 0) return DEFAULT_STATS_TZ;
    const published = runs.filter((r) => r.published);
    const pool = published.length > 0 ? published : runs;
    const run = [...pool].sort((a, b) => (b.starts_at ?? '').localeCompare(a.starts_at ?? ''))[0];
    return run.timezone || DEFAULT_STATS_TZ;
  } catch {
    return DEFAULT_STATS_TZ;
  }
}

async function fetchModules(): Promise<ModuleOption[]> {
  try {
    const runsResp = await fetch('/courses', { headers: authHeaders() });
    if (!runsResp.ok) return [];
    const runs: CourseRunSummary[] = await runsResp.json();
    if (!Array.isArray(runs) || runs.length === 0) return [];
    const published = runs.filter((r) => r.published);
    const pool = published.length > 0 ? published : runs;
    const run = [...pool].sort((a, b) => (b.starts_at ?? '').localeCompare(a.starts_at ?? ''))[0];
    const modsResp = await fetch(`/courses/${run.slug}/modules`, { headers: authHeaders() });
    if (!modsResp.ok) return [];
    const mods = await modsResp.json();
    return Array.isArray(mods) ? (mods as ModuleOption[]) : [];
  } catch {
    return [];
  }
}

export function ReportingView() {
  const [activeSection, setActiveSection] = useState<SectionId>('overview');
  const [error, setError] = useState<string | null>(null);

  // Page-level controls.
  const [modules, setModules] = useState<ModuleOption[]>([]);
  // `undefined` = not yet initialized (waiting for modules); 'all' = no filter; number = a module.
  const [selectedModuleId, setSelectedModuleId] = useState<number | 'all' | undefined>(undefined);
  const [courseTimeZone, setCourseTimeZone] = useState<string>(DEFAULT_STATS_TZ);
  const [users, setUsers] = useState<UserRecord[]>([]);

  // Module-scoped section data (refetched when the filter changes).
  const moduleKey = selectedModuleId === undefined ? '' : String(selectedModuleId);
  const [analyticsOverview, setAnalyticsOverview] = useState<AnalyticsOverview | null>(null);
  const [overviewKey, setOverviewKey] = useState<string | null>(null);
  const [authoring, setAuthoring] = useState<AuthoringInsights | null>(null);
  const [authoringKey, setAuthoringKey] = useState<string | null>(null);

  const [masteryGrid, setMasteryGrid] = useState<MasteryGridData | null>(null);
  const [objectiveDebug, setObjectiveDebug] = useState<ObjectiveDebugPayload | null>(null);
  const [objectiveDebugKey, setObjectiveDebugKey] = useState<string | null>(null);

  // Exercise history (A8).
  const [historyExerciseId, setHistoryExerciseId] = useState<number | null>(null);
  const [exerciseHistory, setExerciseHistory] = useState<ManagerExerciseHistoryResponse | null>(null);
  const [exerciseHistoryLoading, setExerciseHistoryLoading] = useState(false);

  // Spend & usage.
  const [byKind, setByKind] = useState<KindStat[]>([]);
  const [byUser, setByUser] = useState<UserStat[]>([]);
  const [managerActivities, setManagerActivities] = useState<ManagerActivityStat | null>(null);
  const [spendLoaded, setSpendLoaded] = useState(false);
  const [spendBreakdown, setSpendBreakdown] = useState<SpendBreakdownResponse | null>(null);
  const [batchStats, setBatchStats] = useState<BatchStatsResponse | null>(null);
  const [classSpendTrend, setClassSpendTrend] = useState<SpendTrendPoint[] | null>(null);
  const [trendDays, setTrendDays] = useState<number>(30);
  const [hourlyActive, setHourlyActive] = useState<HourlyStat[]>([]);
  const [topN, setTopN] = useState<number | 'all'>('all');
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [detail, setDetail] = useState<UserDetailResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailTab, setDetailTab] = useState<DetailTab>('sessions');
  const [tokenDetail, setTokenDetail] = useState<ModelTokenStat[] | null>(null);
  const [studentSpendTrend, setStudentSpendTrend] = useState<SpendTrendPoint[] | null>(null);
  const [studentTrendLoading, setStudentTrendLoading] = useState(false);

  // Custom exercises.
  const [customExercises, setCustomExercises] = useState<CustomExerciseItem[] | null>(null);
  const [selectedExercise, setSelectedExercise] = useState<CustomExerciseItem | null>(null);

  const [evidenceTarget, setEvidenceTarget] = useState<EvidenceLinkTarget | null>(null);

  const sortedByUser = useMemo(
    () => [...byUser].sort((a, b) => b.estimated_spend_usd - a.estimated_spend_usd),
    [byUser],
  );
  const visibleByUser = topN === 'all' ? sortedByUser : sortedByUser.slice(0, topN);

  // Mount: load page-level metadata only.
  useEffect(() => {
    Promise.all([fetchModules(), fetchCourseTimeZone(), fetch('/manager/users', { headers: authHeaders() }).then((r) => r.json())])
      .then(([moduleData, timeZone, usersData]) => {
        setModules(moduleData);
        setCourseTimeZone(timeZone);
        setUsers(Array.isArray(usersData) ? usersData : []);
        setSelectedModuleId(activeModuleId(moduleData) ?? 'all');
      })
      .catch(() => {
        setSelectedModuleId('all');
        setError('Failed to load reporting metadata');
      });
  }, []);

  // Overview (totals + objective reports), module-scoped. Fetched only when a
  // section that needs it is active and the data is stale for the current filter.
  const needsOverview = activeSection === 'overview' || activeSection === 'objective-reports';
  useEffect(() => {
    if (selectedModuleId === undefined || !needsOverview) return;
    if (overviewKey === moduleKey) return;
    let cancelled = false;
    const query = selectedModuleId === 'all' ? '' : `?module_id=${selectedModuleId}`;
    fetch(`/manager/analytics/overview${query}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: AnalyticsOverview) => {
        if (cancelled) return;
        setAnalyticsOverview(data);
        setOverviewKey(moduleKey);
      })
      .catch(() => !cancelled && setError('Failed to load analytics overview'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, selectedModuleId, needsOverview, moduleKey, overviewKey]);

  // Mastery grid (module-grouped on the server, so unscoped).
  useEffect(() => {
    if (activeSection !== 'objective-mastery' || masteryGrid !== null) return;
    let cancelled = false;
    fetch('/manager/analytics/mastery-grid', { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: MasteryGridData) => !cancelled && setMasteryGrid(data))
      .catch(() => !cancelled && setError('Failed to load mastery grid'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, masteryGrid]);

  // Authoring insights (A1-A3), module-scoped. Also backs the exercise picker.
  const needsAuthoring = activeSection === 'authoring-insights' || activeSection === 'exercise-history';
  useEffect(() => {
    if (selectedModuleId === undefined || !needsAuthoring) return;
    if (authoringKey === moduleKey) return;
    let cancelled = false;
    const query = selectedModuleId === 'all' ? '' : `?module_id=${selectedModuleId}`;
    fetch(`/manager/analytics/authoring-insights${query}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: AuthoringInsights) => {
        if (cancelled) return;
        setAuthoring(data);
        setAuthoringKey(moduleKey);
      })
      .catch(() => !cancelled && setError('Failed to load authoring insights'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, selectedModuleId, needsAuthoring, moduleKey, authoringKey]);

  // Spend & usage batch (loaded once when the section opens).
  useEffect(() => {
    if (activeSection !== 'spend-usage' || spendLoaded) return;
    let cancelled = false;
    Promise.all([
      fetch('/manager/stats/summary', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/hourly-active', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/spend-breakdown', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/batch', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([summary, hourlyData, breakdownData, batchData]) => {
        if (cancelled) return;
        setBatchStats(batchData ?? null);
        setByKind(summary.by_kind ?? []);
        setByUser(summary.by_user ?? []);
        setManagerActivities(summary.manager_activities ?? null);
        setHourlyActive(Array.isArray(hourlyData) ? hourlyData : []);
        setSpendBreakdown(breakdownData ?? null);
        setSpendLoaded(true);
      })
      .catch(() => !cancelled && setError('Failed to load spend & usage'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, spendLoaded]);

  // Class spend trend (depends on the day-window selector).
  useEffect(() => {
    if (activeSection !== 'spend-usage') return;
    let cancelled = false;
    fetch(`/manager/stats/spend-trend?days=${trendDays}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: SpendTrendPoint[]) => !cancelled && setClassSpendTrend(Array.isArray(data) ? data : []))
      .catch(() => !cancelled && setClassSpendTrend([]));
    return () => {
      cancelled = true;
    };
  }, [activeSection, trendDays]);

  // Custom exercises.
  useEffect(() => {
    if (activeSection !== 'custom-exercises' || customExercises !== null) return;
    let cancelled = false;
    fetch('/exercises/custom-report', { headers: authHeaders() })
      .then((r) => r.json())
      .then((data) => !cancelled && setCustomExercises(Array.isArray(data) ? data : []))
      .catch(() => !cancelled && setError('Failed to load custom exercises'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, customExercises]);

  async function loadExerciseHistory(exerciseId: number) {
    setHistoryExerciseId(exerciseId);
    setExerciseHistoryLoading(true);
    try {
      const resp = await fetch(
        `/manager/analytics/exercises/${exerciseId}/exercise-history`,
        { headers: authHeaders() },
      );
      setExerciseHistory((await resp.json()) as ManagerExerciseHistoryResponse);
    } catch {
      setError('Failed to load exercise history');
      setExerciseHistory(null);
    } finally {
      setExerciseHistoryLoading(false);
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
      setObjectiveDebug((await resp.json()) as ObjectiveDebugPayload);
    } catch {
      setError('Failed to load objective debug details');
      setObjectiveDebug(null);
    }
  }

  async function handleUserClick(stat: UserStat) {
    if (selectedUserId === stat.user_id) {
      setSelectedUserId(null);
      setDetail(null);
      setDetailTab('sessions');
      return;
    }
    setSelectedUserId(stat.user_id);
    setDetailTab('sessions');
    setTokenDetail(null);
    setStudentSpendTrend(null);
    setDetailLoading(true);
    try {
      const resp = await fetch(`/manager/stats/user/${stat.user_id}`, { headers: authHeaders() });
      setDetail((await resp.json()) as UserDetailResponse);
    } catch {
      setError('Failed to load user detail');
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleTokenTabClick(userId: string) {
    setDetailTab('tokens');
    if (tokenDetail !== null) return;
    const data = await fetch(`/manager/stats/user/${userId}/tokens`, { headers: authHeaders() }).then((r) => r.json());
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

  const objectives = analyticsOverview?.objectives;
  const pickerExercises = authoring?.per_exercise_criteria ?? [];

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
        <div className="reporting-header-controls">
          <ModuleFilter
            idPrefix="reporting"
            modules={modules}
            value={selectedModuleId ?? 'all'}
            onChange={setSelectedModuleId}
          />
        </div>
      </header>

      <div className="settings-layout" onClick={handleEvidenceClick}>
        <nav className="settings-sidebar" aria-label="Reporting sections">
          <ul className="settings-sidebar-nav">
            {SECTIONS.map((section) => (
              <li key={section.id}>
                <button
                  className={`settings-sidebar-item${activeSection === section.id ? ' active' : ''}`}
                  onClick={() => setActiveSection(section.id)}
                >
                  {section.label}
                </button>
              </li>
            ))}
          </ul>
        </nav>

        <main className="settings-main">
          {error && <p className="alert alert--error">{error}</p>}

          {activeSection === 'overview' && (
            <section className="reporting-section">
              <h2>Overview</h2>
              {analyticsOverview ? (
                <>
                  <p>
                    {analyticsOverview.totals.student_count} students across{' '}
                    {analyticsOverview.totals.exercise_count} exercises and{' '}
                    {analyticsOverview.totals.session_count} analyzed sessions.
                  </p>
                  <h3>Objective Mastery Summary</h3>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <th>Objective</th>
                        <th>Students</th>
                        <th>Mastered</th>
                        <th>Misconceptions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(objectives?.mastery_distribution ?? []).map((item) => (
                        <tr key={item.objective_id}>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{item.student_count}</td>
                          <td>{item.mastered_count}</td>
                          <td>{item.misconception_count}</td>
                        </tr>
                      ))}
                      {(objectives?.mastery_distribution ?? []).length === 0 && (
                        <tr>
                          <td colSpan={4}>No objective states derived yet.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </>
              ) : (
                <p>Loading…</p>
              )}
            </section>
          )}

          {activeSection === 'objective-mastery' && (
            <section className="reporting-section">
              <h2>Objective Mastery</h2>
              {masteryGrid ? <MasteryGrid grid={masteryGrid} /> : <p>Loading…</p>}
            </section>
          )}

          {activeSection === 'objective-reports' && (
            <section className="reporting-section">
              <h2>Objective Reports</h2>
              {!analyticsOverview ? (
                <p>Loading…</p>
              ) : (
                <>
                  <h3>Status by Student</h3>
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
                      {(objectives?.status_by_student ?? []).map((item) => (
                        <tr key={`${item.objective_id}-${item.user_id}`}>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{displayUserName(item)}</td>
                          <td>{item.current_status}</td>
                          <td>{item.trend}</td>
                          <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                          <td>
                            <button className="btn-secondary btn-small" onClick={() => void loadObjectiveDebug(item)}>
                              Debug
                            </button>
                          </td>
                        </tr>
                      ))}
                      {(objectives?.status_by_student ?? []).length === 0 && (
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
                      {(objectives?.mastery_distribution ?? []).map((item) => (
                        <tr key={item.objective_id}>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{item.student_count}</td>
                          <td>{item.mastered_count}</td>
                          <td>{item.misconception_count}</td>
                          <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>

                  <h3>Misconception Frequency</h3>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <th>Objective</th>
                        <th>Events</th>
                        <th>Open</th>
                        <th>Resolved</th>
                        <th>Students</th>
                        <th>Evidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(objectives?.misconception_frequency ?? []).map((item) => (
                        <tr key={item.objective_id}>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{item.event_count}</td>
                          <td>{item.open_count}</td>
                          <td>{item.resolved_count}</td>
                          <td>{item.student_count}</td>
                          <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                        </tr>
                      ))}
                      {(objectives?.misconception_frequency ?? []).length === 0 && (
                        <tr>
                          <td colSpan={6}>No misconceptions recorded.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>

                  <h3>Regressions</h3>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <th>Objective</th>
                        <th>Student</th>
                        <th>Status</th>
                        <th>Evidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(objectives?.regression_cases ?? []).map((item) => (
                        <tr key={`${item.objective_id}-${item.user_id}`}>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{displayUserName(item)}</td>
                          <td>{item.current_status}</td>
                          <td>{renderEvidenceAnchor('Evidence', item.evidence_link)}</td>
                        </tr>
                      ))}
                      {(objectives?.regression_cases ?? []).length === 0 && (
                        <tr>
                          <td colSpan={4}>No regressions detected.</td>
                        </tr>
                      )}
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
                      {(objectives?.exercise_completion_vs_mastery ?? []).map((item) => (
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
                      {(objectives?.hidden_test_results ?? []).map((item) => (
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
                      {(objectives?.assignment_gaps ?? []).map((item) => (
                        <tr key={`${item.assignment_slug}-${item.objective_id}`}>
                          <td>{item.assignment_title ?? '—'}</td>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{item.gap_student_count}</td>
                        </tr>
                      ))}
                      {(objectives?.assignment_gaps ?? []).length === 0 && (
                        <tr>
                          <td colSpan={3}>No due-date-gated assignment gaps.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </>
              )}
            </section>
          )}

          {activeSection === 'authoring-insights' && (
            <section className="reporting-section">
              <h2>Authoring Insights</h2>
              {!authoring ? (
                <p>Loading…</p>
              ) : (
                <>
                  <h3>Criterion Bottlenecks</h3>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <th>Criterion</th>
                        <th>Objective</th>
                        <th>Students</th>
                        <th>Stalled</th>
                        <th>Mastered</th>
                        <th>Stall rate</th>
                      </tr>
                    </thead>
                    <tbody>
                      {authoring.criterion_bottlenecks.map((item) => (
                        <tr key={item.criterion_id}>
                          <td>{item.criterion_label}</td>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{item.student_count}</td>
                          <td>{item.stalled_count}</td>
                          <td>{item.mastered_count}</td>
                          <td>{Math.round(item.stall_rate * 100)}%</td>
                        </tr>
                      ))}
                      {authoring.criterion_bottlenecks.length === 0 && (
                        <tr>
                          <td colSpan={6}>No criterion states yet.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>

                  <h3>Per-Exercise Criterion Scoring</h3>
                  {authoring.per_exercise_criteria.length === 0 && (
                    <p>No exercises target mastery criteria yet.</p>
                  )}
                  {authoring.per_exercise_criteria.map((ex) => (
                    <div key={ex.exercise_id} className="reporting-subsection">
                      <h4>
                        {ex.exercise_title ?? `Exercise ${ex.exercise_id}`}{' '}
                        <span className="text-muted">({ex.attempted_count} attempted)</span>
                      </h4>
                      <table className="reporting-table">
                        <thead>
                          <tr>
                            <th>Criterion</th>
                            <th>Mastered</th>
                            <th>Partial</th>
                            <th>Struggling</th>
                            <th>Misconception</th>
                            <th>Insufficient</th>
                            <th>Not observed</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ex.criteria.map((c) => (
                            <tr key={c.criterion_id}>
                              <td>{c.criterion_label}</td>
                              <td>{c.counts.mastered}</td>
                              <td>{c.counts.partial}</td>
                              <td>{c.counts.struggling}</td>
                              <td>{c.counts.misconception}</td>
                              <td>{c.counts.insufficient_evidence}</td>
                              <td>{c.counts.not_observed}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ))}

                  <h3>Coverage Gaps</h3>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <th>Criterion</th>
                        <th>Objective</th>
                        <th>Gap</th>
                      </tr>
                    </thead>
                    <tbody>
                      {authoring.coverage_gaps.map((item) => (
                        <tr key={item.criterion_id}>
                          <td>{item.criterion_label}</td>
                          <td>{displayObjectiveName(item)}</td>
                          <td>{item.reason === 'untargeted' ? 'No exercise targets it' : 'Never observed'}</td>
                        </tr>
                      ))}
                      {authoring.coverage_gaps.length === 0 && (
                        <tr>
                          <td colSpan={3}>No coverage gaps — every criterion is targeted and observed.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </>
              )}
            </section>
          )}

          {activeSection === 'exercise-history' && (
            <section className="reporting-section">
              <h2>Exercise History</h2>
              <div className="reporting-toolbar">
                <label htmlFor="exercise-history-select">Exercise</label>
                <select
                  id="exercise-history-select"
                  value={historyExerciseId === null ? '' : String(historyExerciseId)}
                  onChange={(e) => e.target.value && void loadExerciseHistory(Number(e.target.value))}
                >
                  <option value="">Select an exercise…</option>
                  {pickerExercises.map((ex) => (
                    <option key={ex.exercise_id} value={ex.exercise_id}>
                      {ex.exercise_title ?? `Exercise ${ex.exercise_id}`}
                    </option>
                  ))}
                </select>
              </div>
              {pickerExercises.length === 0 && <p>No exercises target mastery criteria yet.</p>}
              {exerciseHistoryLoading && <p>Loading…</p>}
              {exerciseHistory && !exerciseHistoryLoading && (
                <>
                  <p className="text-muted">
                    {exerciseHistory.targeted_criteria_count} targeted criteria · {exerciseHistory.items.length}{' '}
                    sessions
                  </p>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <th>Student</th>
                        <th>Started</th>
                        <th>Mastery</th>
                        <th>Detail</th>
                        <th>Transcript</th>
                      </tr>
                    </thead>
                    <tbody>
                      {exerciseHistory.items.map((item) => (
                        <tr key={item.conv_id}>
                          <td>{displayUserName(item)}</td>
                          <td>{formatDate(item.created_at, courseTimeZone)}</td>
                          <td>
                            <span className={`reporting-rollup reporting-rollup--${item.mastery_rollup}`}>
                              {ROLLUP_LABEL[item.mastery_rollup] ?? item.mastery_rollup}
                            </span>
                          </td>
                          <td>
                            {item.mastery_counts.mastered}✓ / {item.mastery_counts.not_observed} not-observed of{' '}
                            {item.targeted_criteria_count}
                          </td>
                          <td>
                            <button
                              className="btn-secondary btn-small"
                              onClick={() =>
                                setEvidenceTarget({ convId: item.conv_id, userId: item.user_id, tab: 'transcript' })
                              }
                            >
                              View
                            </button>
                          </td>
                        </tr>
                      ))}
                      {exerciseHistory.items.length === 0 && (
                        <tr>
                          <td colSpan={5}>No processed sessions for this exercise yet.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </>
              )}
            </section>
          )}

          {activeSection === 'spend-usage' && (
            <>
              {hourlyActive.some((item) => item.unique_users > 0) && (
                <section className="reporting-section">
                  <h2 className="reporting-section-title">Active Users by Hour ({tzAbbrev(courseTimeZone)})</h2>
                  <HourlyActiveBar data={shiftHourBucketsToTimeZone(hourlyActive, courseTimeZone)} />
                </section>
              )}

              <section className="reporting-section">
                <h2>Spend Breakdown — Semester to Date</h2>
                <SpendBreakdown breakdown={spendBreakdown} />
              </section>

              {batchStats && (
                <section className="reporting-section">
                  <h2>Deferred (Batch) Work</h2>
                  <BatchStatus data={batchStats} />
                </section>
              )}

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
                <h2>Usage by User</h2>
                {managerActivities && (
                  <p className="text-muted">
                    Manager activities (objective extraction and viewing as a student) are excluded from the student
                    rows below:{' '}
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
                          <td>{formatDate(row.last_active, courseTimeZone)}</td>
                          <td>{row.input_tokens.toLocaleString()}</td>
                          <td>{row.output_tokens.toLocaleString()}</td>
                          <td>{row.cache_read_tokens.toLocaleString()}</td>
                          <td>
                            {row.estimated_spend_usd.toLocaleString('en-US', { style: 'currency', currency: 'USD' })}
                          </td>
                        </tr>
                        {selectedUserId === row.user_id && (
                          <tr className="reporting-detail-row">
                            <td colSpan={8}>
                              <div className="detail-tabs">
                                <button
                                  className={`detail-tab${detailTab === 'sessions' ? ' detail-tab--active' : ''}`}
                                  onClick={() => setDetailTab('sessions')}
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
                              {detailTab === 'sessions' &&
                                (detailLoading ? (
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
                                          <td>{formatDate(item.created_at, courseTimeZone)}</td>
                                          <td>{item.message_count}</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                ) : null)}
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
                                  {studentTrendLoading ? <p>Loading…</p> : <SpendTrendChart data={studentSpendTrend} />}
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
                    {byUser.length > 0 &&
                      (() => {
                        const spends = sortedByUser.map((r) => r.estimated_spend_usd);
                        const total = spends.reduce((s, v) => s + v, 0);
                        const mean = total / spends.length;
                        const sorted = [...spends].sort((a, b) => a - b);
                        const median = sorted[Math.floor(sorted.length / 2)];
                        const p90 = sorted[Math.floor(sorted.length * 0.9)];
                        const max = sorted[sorted.length - 1];
                        const fmt = (v: number) => v.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
                        return (
                          <tr className="reporting-row reporting-totals-row">
                            <td colSpan={7}>
                              <strong>Total spend</strong> — Mean {fmt(mean)} · Median {fmt(median)} · p90 {fmt(p90)} ·
                              Max {fmt(max)}
                            </td>
                            <td>
                              <strong>{fmt(total)}</strong>
                            </td>
                          </tr>
                        );
                      })()}
                  </tbody>
                </table>
              </section>
            </>
          )}

          {activeSection === 'custom-exercises' && (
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
                  {(customExercises ?? []).map((row) => (
                    <React.Fragment key={row.exercise_id}>
                      <tr
                        className={`reporting-row reporting-row--clickable ${
                          selectedExercise?.exercise_id === row.exercise_id ? 'reporting-row--selected' : ''
                        }`}
                        onClick={() =>
                          setSelectedExercise(selectedExercise?.exercise_id === row.exercise_id ? null : row)
                        }
                      >
                        <td>{formatDate(row.created_at, courseTimeZone)}</td>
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
                  {customExercises !== null && customExercises.length === 0 && (
                    <tr>
                      <td colSpan={6}>No custom exercises yet.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
