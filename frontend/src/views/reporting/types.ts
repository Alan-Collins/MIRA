// Shared types for the manager Reporting & Statistics view and its extracted panels.

import type { Exercise } from '../../lib/exerciseTypes';

export type KindStat = { kind: string; session_count: number; message_count: number };
export type UserStat = {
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
export type ManagerActivityStat = {
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
  effective_input_tokens: number;
  estimated_spend_usd: number;
};
export type ModelTokenStat = {
  model: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_creation_tokens: number;
};
export type SessionDetail = { conv_id: string; kind: string; created_at: string; message_count: number };
export type UserDetailResponse = {
  user_id: string;
  total_sessions: number;
  total_messages: number;
  first_active: string | null;
  last_active: string | null;
  sessions: SessionDetail[];
};
export type HourlyStat = { hour: number; unique_users: number };
/** One day from `GET /manager/stats/activity-trend`. Mirrors `ActivityTrendPoint`
 *  in `manager/stats_routes.py`; zero-filled across the window, so every day in
 *  the range is present whether or not anyone was there. */
export type ActivityTrendPoint = {
  date: string;
  active_users: number;
  sessions_engaged: number;
  messages: number;
};
export type UserRecord = {
  id: number;
  username: string;
  role: string;
  /** Set from `GET /manager/users`; what the reporting tables display. */
  preferred_name?: string | null;
};
export type DetailTab = 'overview' | 'sessions' | 'tokens' | 'trend';
/** One mentor-authored exercise in the manager's report.
 *
 *  `exercise` is the whole authoring payload — the same shape the exercise form
 *  edits — because a manager judging whether to adopt an exercise needs to read
 *  the half that decides whether it is any good (hidden tests, completion
 *  criteria, per-topic answers), and because Promote prefills the form from it. */
export type CustomExerciseItem = {
  exercise_id: number;
  created_at: string;
  kind: string;
  mode: string | null;
  user_id: string;
  username: string | null;
  interacted: boolean;
  details: string | null;
  exercise: Exercise;
  /** Targeted objective slug → label, resolved through the exercise's own run. */
  objective_labels: Record<string, string>;
  runner_image_title: string | null;
  /** False when the exercise has no course run, so it can bank no evidence at all. */
  scoreable: boolean;
  /** The course exercise a manager already promoted this one into, if any. */
  promoted_to_exercise_id: number | null;
};
/** One objective's mentor-authored demand, beside the course's own coverage.
 *
 *  The two counts are the point: mentor demand says where students went looking
 *  for extra practice, course coverage says what was already there for them.
 *  `student_count` separates one person's difficulty from a cohort signal. */
export type MentorAuthoringRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  course_run_id: number | null;
  module_id: number | null;
  mentor_exercise_count: number;
  course_exercise_count: number;
  student_count: number;
  /** Exercise kind → how many mentor exercises of that kind target the objective. */
  by_kind: Record<string, number>;
};

/** Mentor practice that targets no objective, bucketed by module.
 *
 *  The purest demand signal the mentor produces: a student asked for practice
 *  the course has no objective for. A per-objective row has nowhere to put it,
 *  so it is reported beside that table, with the titles that say what was asked. */
export type MentorUntargetedRow = {
  course_run_id: number | null;
  module_id: number | null;
  module_title: string | null;
  mentor_exercise_count: number;
  student_count: number;
  by_kind: Record<string, number>;
  titles: string[];
};

/** One student behind one count on an aggregate row.
 *
 *  `detail` is the secondary line the roster reads by — a mastery status for a
 *  state roster, the interpretation for a misconception. `evidence_link` is
 *  that student's own session, and is null when no session backs the state. */
export type RosterEntry = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  detail: string | null;
  evidence_link: string | null;
};

/** Rosters keyed by the column they belong to (`mastered`, `open`, `runs`, …). */
export type Rosters = Record<string, RosterEntry[]>;

/** Criterion progress on an objective: its roll-up status and how many of the
 *  objective's criteria are mastered. Never overridden by a misconception —
 *  those are counted beside it. */
export type CriterionProgress = { status: string; mastered: number; total: number };

export type ObjectiveStatusRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  /** The stored status, kept for the debug view only. */
  current_status: string;
  progress: CriterionProgress;
  open_misconception_count: number;
  /** Every status the page filter can find this row under. */
  statuses: string[];
  regressed: boolean;
  trend: string;
  evidence_link: string | null;
};
/** Mastered + partial + struggling + not observed = student_count; the
 *  misconception count overlaps them. */
export type ObjectiveDistributionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  student_count: number;
  mastered_count: number;
  partial_count: number;
  struggling_count: number;
  not_observed_count: number;
  misconception_count: number;
  rosters?: Rosters;
};
export type ObjectiveMisconceptionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  event_count: number;
  open_count: number;
  resolved_count: number;
  student_count: number;
  rosters?: Rosters;
};
/** Misconceptions the extractor attached to no in-scope objective, rolled up.
 *  Null when there are none. Carries no per-student breakdown, so the page
 *  filters cannot narrow it — see `ObjectiveReportsPanel`. */
export type UnparentedMisconceptions = {
  event_count: number;
  open_count: number;
  resolved_count: number;
  student_count: number;
  rosters?: Rosters;
};
/** Regressions, ranked by objective. One student losing a concept is between
 *  them and the mentor; a cluster on one objective is the manager's problem. */
export type RegressionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  regressed_count: number;
  rosters?: Rosters;
};
/** One belief, as the extractor worded it, with everyone who holds it.
 *  Grouped on a normalised form of the sentence: case, spacing and trailing
 *  punctuation differ between extractions of the same statement, and merging on
 *  meaning would need a model — so two phrasings of one belief show as two
 *  rows, adjacent under their objective. */
export type MisconceptionStatement = {
  objective_id: number | null;
  objective_slug: string | null;
  objective_label: string | null;
  interpretation: string;
  occurrence_count: number;
  open_count: number;
  student_count: number;
  first_seen: string | null;
  last_seen: string | null;
  rosters?: Rosters;
};
export type ObjectiveAnalytics = {
  status_by_student: ObjectiveStatusRow[];
  mastery_distribution: ObjectiveDistributionRow[];
  misconception_frequency: ObjectiveMisconceptionRow[];
  misconception_statements: MisconceptionStatement[];
  unparented_misconceptions?: UnparentedMisconceptions | null;
  regressions: RegressionRow[];
};
/** One objective behind a flag: struggling, an open misconception, or a regression. */
export type NeedsAttentionObjective = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  progress: CriterionProgress;
  open_misconception_count: number;
  trend: string;
  pending_unassisted: boolean;
  evidence_link: string | null;
};
export type NeedsAttentionRow = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  struggling_count: number;
  open_misconception_count: number;
  regression_count: number;
  /** Held at partial pending an unassisted demonstration. */
  capped_count: number;
  /** Exercises the student started and has neither marked done nor completed. */
  not_finished_count: number;
  popup_count: number;
  standalone_count: number;
  last_active: string | null;
  inactive: boolean;
  /** Mastered criteria across the course (or module) against all of them. */
  progress: { mastered: number; total: number };
  /** Opened sessions, yet nothing assessed. */
  never_assessed: boolean;
  flagged: boolean;
  objectives: NeedsAttentionObjective[];
};
export type NeedsAttention = { students: NeedsAttentionRow[] };

/** The sections of the Reporting page, as the sidebar and Overview name them. */
export type ReportSectionId =
  | 'overview'
  | 'objective-mastery'
  | 'objective-reports'
  | 'assisted-mastery'
  | 'authoring-insights'
  | 'needs-attention'
  | 'exercise-history'
  | 'engagement'
  | 'system-health'
  | 'spend-usage'
  | 'custom-exercises'
  | 'mentor-authoring';

/** The figures Overview leads with, each derived from the section that owns it. */
export type OverviewHeadline = {
  students_needing_attention: number;
  never_assessed_students: number;
  open_misconceptions: number;
  objectives_with_regressions: number;
  exercises_mostly_none_demonstrated: number;
  hidden_tests_passed_without_demonstration: number;
};

export type AnalyticsOverview = {
  totals: {
    session_count: number;
    student_count: number;
    exercise_count: number;
  };
  headline?: OverviewHeadline;
  objectives?: ObjectiveAnalytics;
};

// Criterion Bottlenecks: the per-exercise outcome keyed by criterion.
export type CriterionBottleneck = {
  criterion_id: number;
  criterion_label: string;
  objective_slug: string | null;
  objective_label: string | null;
  exercise_count: number;
  student_count: number;
  mastered_count: number;
  partial_count: number;
  none_count: number;
  misconception_count: number;
  none_rate: number;
  rosters?: Rosters;
};
// A3: coverage gaps.
export type CoverageGap = {
  criterion_id: number;
  criterion_label: string;
  objective_slug: string | null;
  objective_label: string | null;
  reason: 'untargeted' | 'never_observed';
};
export type AuthoringInsights = {
  criterion_bottlenecks: CriterionBottleneck[];
  coverage_gaps: CoverageGap[];
};
// A8: by-exercise transcript list with at-a-glance mastery labels.
export type ManagerExerciseHistoryItem = {
  conv_id: string;
  kind: string;
  title: string | null;
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  exercise_id: number;
  exercise_title: string | null;
  created_at: string;
  last_message_at: string | null;
  archived: boolean;
  targeted_criteria_count: number;
  /** Best status reached on each targeted criterion in this session. */
  mastery_counts: { mastered: number; partial: number; struggling: number; not_observed: number };
  mastery_rollup: 'all' | 'some' | 'none' | 'no_criteria';
  misconception_count: number;
};
export type ManagerExerciseHistoryResponse = {
  exercise_id: number;
  exercise_title: string | null;
  targeted_criteria_count: number;
  items: ManagerExerciseHistoryItem[];
};
export type ObjectiveDebugPayload = {
  objective?: Record<string, unknown>;
  state?: Record<string, unknown> | null;
  evidence_events?: Array<Record<string, unknown>>;
  hidden_test_runs?: Array<Record<string, unknown>>;
  assignment_gate_explanations?: Array<Record<string, unknown>>;
};

// A module option for the analytics module filter dropdown.
export type ModuleOption = {
  id: number;
  title: string;
  position?: number;
  starts_at: string | null;
  ends_at: string | null;
};

// ── Assisted mastery ────────────────────────────────────────────────────────
// Mastery a student only reached with a mentor's help. `assistance_context`
// distinguishes an in-session popup from a separate mentor chat; the cap that
// produced these rows treats them identically, so the report must not.
export type CappedMasteryRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  current_status: string;
  trend: string;
  assistance_context: string | null;
  updated_at: string | null;
  evidence_link: string | null;
};
export type AssistedObjectiveRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  /** Students who showed mastery of the objective at all. */
  mastery_student_count: number;
  /** Of those, students who only ever showed it with a mentor's help. */
  assisted_student_count: number;
  popup_count: number;
  standalone_count: number;
  assisted_share: number;
  capped_student_count: number;
  rosters?: Rosters;
};
export type AssistedStudentRow = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  assisted_event_count: number;
  popup_count: number;
  standalone_count: number;
  capped_objective_count: number;
  mastered_objective_count: number;
};
export type AssistedMastery = {
  capped: CappedMasteryRow[];
  by_objective: AssistedObjectiveRow[];
  by_student: AssistedStudentRow[];
};

// ── Engagement ──────────────────────────────────────────────────────────────
/** One targeted criterion on an exercise row: each assessed student's best
 *  status on it (the four sum to assessed), plus who surfaced a misconception. */
export type FunnelCriterion = {
  criterion_id: number;
  criterion_label: string;
  counts: { mastered: number; partial: number; struggling: number; not_observed: number; misconception: number };
  rosters: Rosters;
};
export type FunnelRow = {
  exercise_id: number;
  exercise_title: string | null;
  exercise_slug: string | null;
  kind: string;
  module_id: number | null;
  visible: boolean;
  visibility_reason: string;
  eligible_count: number;
  started_count: number;
  /** Students who use MIRA, can see it, and have not opened it. */
  not_started_count: number;
  in_progress_count: number;
  /** The student's own flag, rolled up over topics for office hours. */
  marked_done_count: number;
  /** False where the exercise defines nothing an assessment could meet. */
  completion_applicable: boolean;
  /** The assessed verdict — the same computation as the student's card. */
  completed_count: number;
  restarted_count: number;
  not_finished_count: number;
  assessed_count: number;
  /** False when the exercise targets no criteria. */
  demonstration_applicable: boolean;
  demonstrated_all_count: number;
  demonstrated_some_count: number;
  demonstrated_none_count: number;
  /** Overlaps the three demonstrated columns. */
  misconception_count: number;
  mentor_help_count: number;
  tests_passed_count: number;
  passed_without_demonstration_count: number;
  session_count: number;
  median_minutes: number | null;
  median_turns: number | null;
  popup_session_count: number;
  popup_user_count: number;
  criteria: FunnelCriterion[];
  rosters?: Rosters;
};
export type Engagement = {
  at: string;
  funnel: FunnelRow[];
};

// ── System health ───────────────────────────────────────────────────────────
export type PipelineHealthRow = {
  pipeline_name: string;
  total: number;
  failed: number;
  failure_rate: number;
  timed_count: number;
  median_ms: number | null;
  max_ms: number | null;
};
export type PipelineFailureRow = { error: string; count: number };
export type RetryBurdenRow = {
  attempts: number;
  pipeline_status: string | null;
  session_count: number;
};
export type SystemHealth = {
  pipelines: PipelineHealthRow[];
  failures: PipelineFailureRow[];
  retry_burden: RetryBurdenRow[];
};

// ── Reply delays ────────────────────────────────────────────────────────────
export type ReplyDelayBin = { label: string; upper_seconds: number | null; count: number };
export type ReplyDelayKind = {
  kind: string;
  total: number;
  within_cache_window: number;
  bins: { label: string; count: number }[];
};
export type ReplyDelays = {
  total: number;
  within_cache_window: number;
  within_cache_window_pct: number | null;
  cache_window_seconds: number;
  bins: ReplyDelayBin[];
  by_kind: ReplyDelayKind[];
};

// ── Responsiveness counters ─────────────────────────────────────────────────
// Pre-bucketed: `mean_ms` and `max_ms` are exact, the bins give the shape, and
// there is deliberately no percentile — the raw values were never stored.
export type LatencyBin = { label: string; upper_ms: number | null; count: number };
export type LatencyRow = {
  metric: string;
  date: string;
  dimension: string;
  count: number;
  total_ms: number;
  max_ms: number;
  mean_ms: number | null;
  bins: LatencyBin[];
};
export type LatencyEventRow = {
  metric: string;
  date: string;
  dimension: string;
  count: number;
};
export type Responsiveness = {
  measurements: LatencyRow[];
  events: LatencyEventRow[];
};
