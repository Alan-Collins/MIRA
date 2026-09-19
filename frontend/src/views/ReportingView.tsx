import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { EvidenceModal } from '../components/manager/EvidenceModal';
import { EvidenceRosterModal } from '../components/manager/EvidenceRosterModal';
import { SpendBreakdown, type SpendBreakdownResponse } from '../components/manager/SpendBreakdown';
import { BatchStatus, type BatchStatsResponse } from '../components/manager/BatchStatus';
import { SummarisationFailures } from '../components/manager/SummarisationFailures';
import { SpendTrendChart, type SpendTrendPoint } from '../components/manager/SpendTrendChart';
import { ModuleFilter } from '../components/manager/ModuleFilter';
import { ReportFilterBar } from '../components/manager/ReportFilterBar';
import { SortableTh } from '../components/manager/SortableTh';
import { MasteryGrid, type MasteryGrid as MasteryGridData } from '../components/manager/MasteryGrid';
import { MasteryTrendChart, type MasteryTrend } from '../components/manager/MasteryTrendChart';
import { OverviewPanel } from './reporting/OverviewPanel';
import { ObjectiveReportsPanel } from './reporting/ObjectiveReportsPanel';
import { AuthoringInsightsPanel } from './reporting/AuthoringInsightsPanel';
import { AssistedMasteryPanel } from './reporting/AssistedMasteryPanel';
import { EngagementPanel } from './reporting/EngagementPanel';
import { NeedsAttentionPanel } from './reporting/NeedsAttentionPanel';
import { SystemHealthPanel } from './reporting/SystemHealthPanel';
import { CustomExercisesPanel } from './reporting/CustomExercisesPanel';
import { MentorAuthoringPanel } from './reporting/MentorAuthoringPanel';
import { NO_REPORT_FILTERS, type ReportFilters, type SortValue } from './reporting/tableTools';
import { useReportTable } from './reporting/useReportTable';
import { parseEvidenceLinkHref, type EvidenceLinkTarget } from '../lib/evidenceLinks';
import { navigate } from '../lib/navigate';
import { downloadBlob } from '../lib/packageTransfer';
import { activeModuleId } from '../lib/activeModule';
import { HourlyActiveBar } from '../components/charts/HourlyActiveBar';
import { ActivityTrendChart } from '../components/charts/ActivityTrendChart';
import type {
  AnalyticsOverview,
  AssistedMastery,
  AuthoringInsights,
  Engagement,
  CustomExerciseItem,
  MentorAuthoringRow,
  MentorUntargetedRow,
  DetailTab,
  HourlyStat,
  KindStat,
  ManagerActivityStat,
  ManagerExerciseHistoryItem,
  ManagerExerciseHistoryResponse,
  ModelTokenStat,
  ActivityTrendPoint,
  ModuleOption,
  NeedsAttention,
  ObjectiveDebugPayload,
  ObjectiveStatusRow,
  ReportSectionId,
  RosterEntry,
  ReplyDelays,
  Responsiveness,
  SystemHealth,
  UserDetailResponse,
  UserRecord,
  UserStat,
} from './reporting/types';
import { authHeaders, displayObjectiveName, displayUserName, formatDate } from './reporting/shared';
import { shiftHourBucketsToTimeZone, tzAbbrev } from '../lib/datetime';

type CourseRunSummary = {
  slug: string;
  published: boolean;
  starts_at: string | null;
  timezone?: string | null;
};

const DEFAULT_STATS_TZ = 'UTC';

type SectionId = ReportSectionId;

// Grouped rather than one flat list of ten. The groups are also what forced the
// split of Spend & usage: it had accumulated batch turnaround and summarisation
// failures, which are operational questions that only landed there because
// batching happens to be a cost feature.
const SECTION_GROUPS: { label: string; sections: { id: SectionId; label: string }[] }[] = [
  {
    label: 'Learning',
    sections: [
      { id: 'overview', label: 'Overview' },
      { id: 'objective-mastery', label: 'Objective mastery' },
      { id: 'objective-reports', label: 'Objective reports' },
      { id: 'assisted-mastery', label: 'Assisted mastery' },
    ],
  },
  {
    label: 'Students',
    sections: [
      { id: 'needs-attention', label: 'Needs attention' },
      { id: 'exercise-history', label: 'Exercise history' },
      { id: 'engagement', label: 'Engagement' },
    ],
  },
  {
    label: 'Authoring',
    sections: [
      { id: 'authoring-insights', label: 'Authoring insights' },
      { id: 'custom-exercises', label: 'Custom exercises' },
      { id: 'mentor-authoring', label: 'Mentor-authored demand' },
    ],
  },
  {
    label: 'Operations',
    sections: [
      { id: 'system-health', label: 'System health' },
      { id: 'spend-usage', label: 'Spend & usage' },
    ],
  },
];

// Per session: the best status reached on each targeted criterion, all / some /
// none demonstrated. A misconception is badged beside it, never instead of it.
const ROLLUP_LABEL: Record<string, string> = {
  all: 'All demonstrated',
  some: 'Some demonstrated',
  none: 'None demonstrated',
  no_criteria: 'No criteria',
};

// Sections whose rows carry a student and a mastery status, and can therefore
// be narrowed by the page-level student/status filters.
const STUDENT_FILTERABLE: SectionId[] = [
  'objective-reports',
  'needs-attention',
  'exercise-history',
  'assisted-mastery',
  'engagement',
];
// Sections built out of collapsible tables, where "hide empty" has something to hide.
const COLLAPSIBLE_SECTIONS: SectionId[] = [
  'objective-reports',
  'needs-attention',
  'authoring-insights',
  'mentor-authoring',
  'assisted-mastery',
  'engagement',
  'system-health',
];

const historyAccessor = (row: ManagerExerciseHistoryItem, key: string): SortValue => {
  if (key === 'student') return displayUserName(row);
  if (key === 'started') return row.created_at;
  if (key === 'mastery') return row.mastery_rollup;
  return row.mastery_counts.mastered;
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
  // Page-level row filters, applied to every table in the active section.
  const [filters, setFilters] = useState<ReportFilters>(NO_REPORT_FILTERS);
  const [hideEmpty, setHideEmpty] = useState(false);

  // Module-scoped section data (refetched when the filter changes).
  const moduleKey = selectedModuleId === undefined ? '' : String(selectedModuleId);
  const [analyticsOverview, setAnalyticsOverview] = useState<AnalyticsOverview | null>(null);
  const [overviewKey, setOverviewKey] = useState<string | null>(null);
  const [authoring, setAuthoring] = useState<AuthoringInsights | null>(null);
  const [authoringKey, setAuthoringKey] = useState<string | null>(null);

  const [masteryGrid, setMasteryGrid] = useState<MasteryGridData | null>(null);
  const [masteryTrend, setMasteryTrend] = useState<MasteryTrend | null>(null);
  const [masteryTrendKey, setMasteryTrendKey] = useState<string | null>(null);
  const [assisted, setAssisted] = useState<AssistedMastery | null>(null);
  const [assistedKey, setAssistedKey] = useState<string | null>(null);
  const [engagement, setEngagement] = useState<Engagement | null>(null);
  const [engagementKey, setEngagementKey] = useState<string | null>(null);
  const [needsAttention, setNeedsAttention] = useState<NeedsAttention | null>(null);
  const [needsAttentionKey, setNeedsAttentionKey] = useState<string | null>(null);
  const [systemHealth, setSystemHealth] = useState<SystemHealth | null>(null);
  const [replyDelays, setReplyDelays] = useState<ReplyDelays | null>(null);
  const [responsiveness, setResponsiveness] = useState<Responsiveness | null>(null);
  const [healthLoaded, setHealthLoaded] = useState(false);
  const [objectiveDebug, setObjectiveDebug] = useState<ObjectiveDebugPayload | null>(null);
  // Non-null means the debug dialog is open, for this row.
  const [objectiveDebugKey, setObjectiveDebugKey] = useState<string | null>(null);
  const [objectiveDebugLoading, setObjectiveDebugLoading] = useState(false);
  const [objectiveDebugError, setObjectiveDebugError] = useState<string | null>(null);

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
  const [studentTrendError, setStudentTrendError] = useState<string | null>(null);
  const [activityTrend, setActivityTrend] = useState<ActivityTrendPoint[] | null>(null);

  // Custom exercises.
  const [customExercises, setCustomExercises] = useState<CustomExerciseItem[] | null>(null);
  const [mentorAuthoring, setMentorAuthoring] = useState<MentorAuthoringRow[] | null>(null);
  const [mentorUntargeted, setMentorUntargeted] = useState<MentorUntargetedRow[]>([]);

  const [evidenceTarget, setEvidenceTarget] = useState<EvidenceLinkTarget | null>(null);

  // A count cell opens the students behind the number, and choosing one hands
  // the whole set to the evidence pager. `rosterIndex === null` means the list
  // is showing; a number is a position within the *readable* entries, so
  // stepping never lands on a student whose state has no session behind it.
  const [rosterSet, setRosterSet] = useState<
    { title: string; entries: RosterEntry[]; unit: 'student' | 'session' } | null
  >(null);
  const [rosterIndex, setRosterIndex] = useState<number | null>(null);
  const readableRoster = useMemo(
    () => (rosterSet?.entries ?? []).filter((entry) => entry.evidence_link),
    [rosterSet],
  );
  const openRoster = useCallback(
    (title: string, entries: RosterEntry[], unit: 'student' | 'session' = 'student') => {
      setRosterSet({ title, entries, unit });
      setRosterIndex(null);
    },
    [],
  );
  const closeRoster = useCallback(() => {
    setRosterSet(null);
    setRosterIndex(null);
  }, []);
  const rosterEvidence =
    rosterIndex === null
      ? null
      : parseEvidenceLinkHref(readableRoster[rosterIndex]?.evidence_link ?? '');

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

  // Assisted mastery and engagement, both module-scoped like the overview.
  useEffect(() => {
    if (selectedModuleId === undefined || activeSection !== 'assisted-mastery') return;
    if (assistedKey === moduleKey) return;
    let cancelled = false;
    const query = selectedModuleId === 'all' ? '' : `?module_id=${selectedModuleId}`;
    fetch(`/manager/analytics/assisted-mastery${query}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: AssistedMastery) => {
        if (cancelled) return;
        setAssisted(data);
        setAssistedKey(moduleKey);
      })
      .catch(() => !cancelled && setError('Failed to load assisted mastery'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, selectedModuleId, moduleKey, assistedKey]);

  // The trend is module-scoped like the rest of the learning sections, and
  // fetched only when its section is open.
  useEffect(() => {
    if (selectedModuleId === undefined || activeSection !== 'objective-mastery') return;
    if (masteryTrendKey === moduleKey) return;
    let cancelled = false;
    const query = selectedModuleId === 'all' ? '' : `?module_id=${selectedModuleId}`;
    fetch(`/manager/analytics/mastery-trend${query}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: MasteryTrend) => {
        if (cancelled) return;
        setMasteryTrend(data);
        setMasteryTrendKey(moduleKey);
      })
      .catch(() => !cancelled && setError('Failed to load the mastery trend'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, selectedModuleId, moduleKey, masteryTrendKey]);

  useEffect(() => {
    if (selectedModuleId === undefined || activeSection !== 'needs-attention') return;
    if (needsAttentionKey === moduleKey) return;
    let cancelled = false;
    const query = selectedModuleId === 'all' ? '' : `?module_id=${selectedModuleId}`;
    fetch(`/manager/analytics/needs-attention${query}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: NeedsAttention) => {
        if (cancelled) return;
        setNeedsAttention(data);
        setNeedsAttentionKey(moduleKey);
      })
      .catch(() => !cancelled && setError('Failed to load the attention list'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, selectedModuleId, moduleKey, needsAttentionKey]);

  // Engagement also backs the exercise-history picker: its rows say which
  // exercises target criteria.
  const needsEngagement = activeSection === 'engagement' || activeSection === 'exercise-history';
  useEffect(() => {
    if (selectedModuleId === undefined || !needsEngagement) return;
    if (engagementKey === moduleKey) return;
    let cancelled = false;
    const query = selectedModuleId === 'all' ? '' : `?module_id=${selectedModuleId}`;
    fetch(`/manager/analytics/engagement${query}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: Engagement) => {
        if (cancelled) return;
        setEngagement(data);
        setEngagementKey(moduleKey);
      })
      .catch(() => !cancelled && setError('Failed to load engagement'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, selectedModuleId, needsEngagement, moduleKey, engagementKey]);

  // System health is deployment-wide, so it ignores the module filter and is
  // fetched once. Batch stats and hourly activity live here too now, but they
  // are loaded by the spend effect below, which both sections share.
  useEffect(() => {
    if (activeSection !== 'system-health' || healthLoaded) return;
    let cancelled = false;
    Promise.all([
      fetch('/manager/analytics/system-health', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/analytics/reply-delays', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/analytics/responsiveness', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/batch', { headers: authHeaders() }).then((r) => r.json()),
      fetch('/manager/stats/hourly-active', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([health, delays, latency, batch, hourly]) => {
        if (cancelled) return;
        setSystemHealth(health);
        setReplyDelays(delays);
        setResponsiveness(latency);
        setBatchStats(batch);
        setHourlyActive(Array.isArray(hourly) ? hourly : []);
        setHealthLoaded(true);
      })
      .catch(() => !cancelled && setError('Failed to load system health'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, healthLoaded]);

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

  // Authoring insights, module-scoped.
  const needsAuthoring = activeSection === 'authoring-insights';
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
      fetch('/manager/stats/spend-breakdown', { headers: authHeaders() }).then((r) => r.json()),
    ])
      .then(([summary, breakdownData]) => {
        if (cancelled) return;
        setByKind(summary.by_kind ?? []);
        setByUser(summary.by_user ?? []);
        setManagerActivities(summary.manager_activities ?? null);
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

  // Per-day engagement, over the same window as the spend trend so the four
  // charts in this section share an x-axis.
  useEffect(() => {
    if (activeSection !== 'spend-usage') return;
    let cancelled = false;
    fetch(`/manager/stats/activity-trend?days=${trendDays}`, { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: ActivityTrendPoint[]) => !cancelled && setActivityTrend(Array.isArray(data) ? data : []))
      .catch(() => !cancelled && setActivityTrend([]));
    return () => {
      cancelled = true;
    };
  }, [activeSection, trendDays]);

  // Mentor-authored demand per objective.
  useEffect(() => {
    if (activeSection !== 'mentor-authoring' || mentorAuthoring !== null) return;
    let cancelled = false;
    fetch('/manager/analytics/mentor-authoring', { headers: authHeaders() })
      .then((r) => r.json())
      .then((data: { objectives?: MentorAuthoringRow[]; untargeted?: MentorUntargetedRow[] }) => {
        if (cancelled) return;
        setMentorAuthoring(data.objectives ?? []);
        setMentorUntargeted(data.untargeted ?? []);
      })
      .catch(() => !cancelled && setError('Failed to load mentor-authored demand'));
    return () => {
      cancelled = true;
    };
  }, [activeSection, mentorAuthoring]);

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

  /** Download a mentor-authored exercise as a package another deployment can
   *  import. Independent of promoting it here — the two are different moves. */
  async function exportCustomExercise(item: CustomExerciseItem) {
    try {
      const resp = await fetch(
        `/exercises/package?exercise_ids=${item.exercise_id}`,
        { headers: authHeaders() },
      );
      if (!resp.ok) throw new Error(`Export failed (${resp.status})`);
      downloadBlob(await resp.blob(), `mentor-exercise-${item.exercise_id}.zip`);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  /** Adopt a mentor-authored exercise for the course.
   *
   *  Hands the whole design to the authoring form rather than creating anything:
   *  the manager lands in the ordinary form with the mentor's work filled in,
   *  and nothing exists until their Save passes the ordinary validation. An
   *  abandoned promotion is an unsaved form, and the gaps a mentor exercise may
   *  have — no slug, and possibly no course run — are filled in there rather
   *  than refused here with nowhere to go. */
  function promoteCustomExercise(item: CustomExerciseItem) {
    navigate('exercise-config', { promoteFrom: item.exercise });
  }

  /** Jump from a custom exercise to the transcripts of the student working it.
   *
   *  Exercise history already serves any exercise id, mentor-authored ones
   *  included — it was only ever unreachable from here, so this is a link
   *  rather than a new surface. */
  async function openExerciseSessions(exerciseId: number) {
    setActiveSection('exercise-history');
    await loadExerciseHistory(exerciseId);
  }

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
    // Open the dialog first: the fetch is a round trip, and a button that does
    // nothing until it lands is the complaint this whole surface exists to fix.
    setObjectiveDebugKey(`${displayObjectiveName(row)} · ${displayUserName(row)}`);
    setObjectiveDebugLoading(true);
    setObjectiveDebugError(null);
    setObjectiveDebug(null);
    try {
      const resp = await fetch(
        `/manager/analytics/debug/objectives/${row.objective_id}?user_id=${encodeURIComponent(row.user_id)}`,
        { headers: authHeaders() },
      );
      // A 500 from this endpoint carries a plain-text body, so `resp.json()`
      // throws on it. Checking `ok` first turns that into a stated failure
      // rather than an exception the catch below reports as the same thing.
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      setObjectiveDebug((await resp.json()) as ObjectiveDebugPayload);
    } catch {
      setObjectiveDebugError('Failed to load objective debug details');
    } finally {
      setObjectiveDebugLoading(false);
    }
  }

  function closeObjectiveDebug() {
    setObjectiveDebugKey(null);
    setObjectiveDebug(null);
    setObjectiveDebugError(null);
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
    setStudentTrendError(null);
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
    setStudentTrendError(null);
    try {
      // A failed request used to fall through to `[]`, which the chart renders
      // as "No spend data for the selected window" — so a broken endpoint was
      // indistinguishable from a student who spent nothing.
      const resp = await fetch(
        `/manager/stats/spend-trend?days=${trendDays}&user_id=${encodeURIComponent(userId)}`,
        { headers: authHeaders() },
      );
      if (!resp.ok) {
        setStudentSpendTrend(null);
        setStudentTrendError(`Could not load this student's spend trend (${resp.status}).`);
        return;
      }
      const data = await resp.json();
      setStudentSpendTrend(Array.isArray(data) ? data : []);
    } catch {
      setStudentSpendTrend(null);
      setStudentTrendError("Could not load this student's spend trend.");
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
  const pickerExercises = (engagement?.funnel ?? []).filter((row) => row.demonstration_applicable);
  // Memoised so the table's filter/sort memos see a stable array identity.
  const historyItems = useMemo(() => exerciseHistory?.items ?? [], [exerciseHistory]);
  const historyTable = useReportTable(historyItems, filters, historyAccessor);
  const showRowFilters = STUDENT_FILTERABLE.includes(activeSection);
  const showFilterBar = showRowFilters || COLLAPSIBLE_SECTIONS.includes(activeSection);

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
      {rosterSet && rosterIndex === null && (
        <EvidenceRosterModal
          title={rosterSet.title}
          entries={rosterSet.entries}
          unit={rosterSet.unit}
          onSelect={(fullIndex) => {
            const chosen = rosterSet.entries[fullIndex];
            const position = readableRoster.indexOf(chosen);
            setRosterIndex(position >= 0 ? position : 0);
          }}
          onClose={closeRoster}
        />
      )}
      {rosterSet && rosterIndex !== null && rosterEvidence && (
        <EvidenceModal
          convId={rosterEvidence.convId}
          userId={rosterEvidence.userId}
          initialTab={rosterEvidence.tab}
          quote={rosterEvidence.quote}
          onClose={closeRoster}
          pager={{
            position: rosterIndex + 1,
            total: readableRoster.length,
            label: displayUserName(readableRoster[rosterIndex]),
            title: rosterSet.title,
            onPrev: () => setRosterIndex((prev) => Math.max(0, (prev ?? 0) - 1)),
            onNext: () =>
              setRosterIndex((prev) => Math.min(readableRoster.length - 1, (prev ?? 0) + 1)),
            onBackToList: () => setRosterIndex(null),
          }}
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
          {showFilterBar && (
            <ReportFilterBar
              users={users}
              filters={filters}
              onChange={setFilters}
              showStudentAndStatus={showRowFilters}
              hideEmpty={hideEmpty}
              onHideEmptyChange={setHideEmpty}
            />
          )}
        </div>
      </header>

      <div className="settings-layout" onClick={handleEvidenceClick}>
        <nav className="settings-sidebar" aria-label="Reporting sections">
          {SECTION_GROUPS.map((group) => (
            <div className="settings-sidebar-group" key={group.label}>
              <h2 className="settings-sidebar-group-label">{group.label}</h2>
              <ul className="settings-sidebar-nav">
                {group.sections.map((section) => (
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
            </div>
          ))}
        </nav>

        <main className="settings-main">
          {error && <p className="alert alert--error">{error}</p>}

          {activeSection === 'overview' && (
            <section className="reporting-section">
              <h2>Overview</h2>
              {analyticsOverview ? (
                <OverviewPanel overview={analyticsOverview} onGoToSection={setActiveSection} />
              ) : (
                <p>Loading…</p>
              )}
            </section>
          )}

          {activeSection === 'objective-mastery' && (
            <section className="reporting-section">
              <h2>Objective Mastery</h2>
              <MasteryTrendChart trend={masteryTrend} />
              {masteryGrid ? (
                <MasteryGrid
                  grid={masteryGrid}
                  moduleId={selectedModuleId ?? 'all'}
                  onOpenRoster={openRoster}
                />
              ) : (
                <p>Loading…</p>
              )}
            </section>
          )}

          {activeSection === 'objective-reports' && (
            <section className="reporting-section">
              <h2>Objective Reports</h2>
              {!analyticsOverview ? (
                <p>Loading…</p>
              ) : (
                <ObjectiveReportsPanel
                  objectives={objectives}
                  filters={filters}
                  hideEmpty={hideEmpty}
                  objectiveDebug={objectiveDebug}
                  objectiveDebugKey={objectiveDebugKey}
                  objectiveDebugLoading={objectiveDebugLoading}
                  objectiveDebugError={objectiveDebugError}
                  onDebug={(row) => void loadObjectiveDebug(row)}
                  onCloseDebug={closeObjectiveDebug}
                  onOpenRoster={openRoster}
                />
              )}
            </section>
          )}

          {activeSection === 'authoring-insights' && (
            <section className="reporting-section">
              <h2>Authoring Insights</h2>
              {!authoring ? (
                <p>Loading…</p>
              ) : (
                <AuthoringInsightsPanel
                  authoring={authoring}
                  hideEmpty={hideEmpty}
                  onOpenRoster={openRoster}
                />
              )}
            </section>
          )}

          {activeSection === 'needs-attention' && (
            <section className="reporting-section">
              <h2>Needs Attention</h2>
              {!needsAttention ? (
                <p>Loading…</p>
              ) : (
                <NeedsAttentionPanel needsAttention={needsAttention} filters={filters} />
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
              <p className="text-muted">
                This section is by exercise. To search sessions by ID, student, kind, module or
                date,{' '}
                <button className="btn-link" onClick={() => navigate('exercise-history')}>
                  search all sessions in Exercise History
                </button>
                .
              </p>
              {exerciseHistoryLoading && <p>Loading…</p>}
              {exerciseHistory && !exerciseHistoryLoading && (
                <>
                  <p className="text-muted">
                    {exerciseHistory.targeted_criteria_count} targeted criteria · {historyTable.count} of{' '}
                    {historyTable.total} sessions
                  </p>
                  <table className="reporting-table">
                    <thead>
                      <tr>
                        <SortableTh
                          sortKey="student"
                          label="Student"
                          sort={historyTable.sort}
                          onSort={historyTable.onSort}
                        />
                        <SortableTh
                          sortKey="started"
                          label="Started"
                          sort={historyTable.sort}
                          onSort={historyTable.onSort}
                        />
                        <SortableTh
                          sortKey="mastery"
                          label="Mastery"
                          sort={historyTable.sort}
                          onSort={historyTable.onSort}
                        />
                        <SortableTh
                          sortKey="detail"
                          label="Detail"
                          sort={historyTable.sort}
                          onSort={historyTable.onSort}
                          numeric
                        />
                        <th>Transcript</th>
                      </tr>
                    </thead>
                    <tbody>
                      {historyTable.rows.map((item) => (
                        <tr key={item.conv_id}>
                          <td>{displayUserName(item)}</td>
                          <td>{formatDate(item.created_at, courseTimeZone)}</td>
                          <td>
                            <span className={`reporting-rollup reporting-rollup--${item.mastery_rollup}`}>
                              {ROLLUP_LABEL[item.mastery_rollup] ?? item.mastery_rollup}
                            </span>
                          </td>
                          <td>
                            {`${item.mastery_counts.mastered} mastered, ${item.mastery_counts.partial} partial of ${item.targeted_criteria_count}`}
                            {item.misconception_count > 0 && (
                              <span className="status-chip status-chip--misconception report-inline-chip">
                                {`${item.misconception_count} misconception${item.misconception_count === 1 ? '' : 's'}`}
                              </span>
                            )}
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
                      {historyTable.rows.length === 0 && (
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

          {activeSection === 'assisted-mastery' && (
            <section className="reporting-section">
              <h2>Assisted Mastery</h2>
              {!assisted ? (
                <p>Loading…</p>
              ) : (
                <AssistedMasteryPanel
                  assisted={assisted}
                  filters={filters}
                  hideEmpty={hideEmpty}
                  onOpenRoster={openRoster}
                />
              )}
            </section>
          )}

          {activeSection === 'engagement' && (
            <section className="reporting-section">
              <h2>Engagement</h2>
              {!engagement ? (
                <p>Loading…</p>
              ) : (
                <EngagementPanel
                  engagement={engagement}
                  filters={filters}
                  hideEmpty={hideEmpty}
                  onOpenRoster={openRoster}
                />
              )}
            </section>
          )}

          {activeSection === 'system-health' && (
            <>
              <section className="reporting-section">
                <h2>System Health</h2>
                {!healthLoaded ? (
                  <p>Loading…</p>
                ) : (
                  <SystemHealthPanel
                    responsiveness={responsiveness ?? undefined}
                    replyDelays={replyDelays ?? undefined}
                    health={systemHealth ?? undefined}
                    hideEmpty={hideEmpty}
                  />
                )}
              </section>

              {batchStats && (
                <section className="reporting-section">
                  <h2>Deferred (Batch) Work</h2>
                  <BatchStatus data={batchStats} />
                </section>
              )}

              {/* Renders nothing unless a session is actually parked. */}
              <SummarisationFailures />

              {hourlyActive.some((item) => item.unique_users > 0) && (
                <section className="reporting-section">
                  <h2 className="reporting-section-title">
                    Active Users by Hour ({tzAbbrev(courseTimeZone)})
                  </h2>
                  <HourlyActiveBar data={shiftHourBucketsToTimeZone(hourlyActive, courseTimeZone)} />
                </section>
              )}
            </>
          )}

          {activeSection === 'spend-usage' && (
            <>
              <section className="reporting-section">
                <h2>Spend Breakdown — Semester to Date</h2>
                <SpendBreakdown breakdown={spendBreakdown} usageByKind={byKind} />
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
                    <option value="60">60 days</option>
                    <option value="90">90 days</option>
                  </select>
                </div>
                <SpendTrendChart data={classSpendTrend} />
              </section>

              {/* What the spend above was spent on. One chart per series: messages
                  run an order of magnitude above active students, so a shared
                  y-axis flattens the line you are trying to read. */}
              <section className="reporting-section">
                <h2>Active Students per Day — last {trendDays} days</h2>
                <p className="text-muted">
                  Students who sent at least one message that day. Days roll over at local
                  midnight, matching the spend trend above.
                </p>
                <ActivityTrendChart
                  data={activityTrend}
                  dataKey="active_users"
                  label="Active students"
                />
              </section>

              <section className="reporting-section">
                <h2>Sessions Engaged With per Day — last {trendDays} days</h2>
                <p className="text-muted">
                  Distinct sessions a student typed in. A session opened and left is not
                  counted.
                </p>
                <ActivityTrendChart
                  data={activityTrend}
                  dataKey="sessions_engaged"
                  label="Sessions"
                />
              </section>

              <section className="reporting-section">
                <h2>Messages Sent per Day — last {trendDays} days</h2>
                <p className="text-muted">
                  Messages students typed. The AI's replies, the hidden turn that opens a
                  session and the server's own phase markers are not counted.
                </p>
                <ActivityTrendChart
                  data={activityTrend}
                  dataKey="messages"
                  label="Messages"
                />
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
                    ({managerActivities.input_tokens.toLocaleString()} uncached input /{' '}
                    {managerActivities.output_tokens.toLocaleString()} output /{' '}
                    {managerActivities.cache_read_tokens.toLocaleString()} cache read /{' '}
                    {managerActivities.cache_creation_tokens.toLocaleString()} cache write tokens).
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
                      <th title="Sessions this student typed at least one message in">
                        Sessions
                      </th>
                      <th title="Messages the student typed — not the AI's replies, the hidden turn that opens a session, or the server's phase markers">
                        Messages
                      </th>
                      <th title="The last time anything happened in one of their sessions, typed or not">
                        Last Active
                      </th>
                      <th title="Prompt tokens billed at the full input rate — cached tokens are counted in the two cache columns, not here">
                        Input (uncached)
                      </th>
                      <th>Output Tokens</th>
                      <th title="Prompt tokens served from the provider's cache, billed at the cache-read rate">
                        Cache Read
                      </th>
                      <th title="Prompt tokens written to the provider's cache, billed at the cache-write rate">
                        Cache Write
                      </th>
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
                          <td>{row.cache_creation_tokens.toLocaleString()}</td>
                          <td>
                            {row.estimated_spend_usd.toLocaleString('en-US', { style: 'currency', currency: 'USD' })}
                          </td>
                        </tr>
                        {selectedUserId === row.user_id && (
                          <tr className="reporting-detail-row">
                            <td colSpan={9}>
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
                                          <th>Input (uncached)</th>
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
                                  ) : studentTrendError ? (
                                    <p className="alert alert--error">{studentTrendError}</p>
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
                        <td colSpan={9}>No user data yet.</td>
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
                            <td colSpan={8}>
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

          {activeSection === 'mentor-authoring' && (
            <section className="reporting-section">
              <h2>Mentor-authored demand</h2>
              <MentorAuthoringPanel
                rows={mentorAuthoring ?? undefined}
                untargeted={mentorUntargeted}
                filters={filters}
                hideEmpty={hideEmpty}
              />
            </section>
          )}

          {activeSection === 'custom-exercises' && (
            <CustomExercisesPanel
              items={customExercises}
              courseTimeZone={courseTimeZone}
              onViewSessions={openExerciseSessions}
              onPromote={promoteCustomExercise}
              onExport={exportCustomExercise}
            />
          )}
        </main>
      </div>
    </div>
  );
}
