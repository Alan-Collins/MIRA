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

export type ObjectiveStatusRow = {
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
export type ObjectiveDistributionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  student_count: number;
  mastered_count: number;
  partial_count?: number;
  misconception_count: number;
  struggling_count?: number;
  insufficient_evidence_count?: number;
  not_observed_count?: number;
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
export type HiddenTestResultRow = {
  exercise_id: number;
  exercise_title: string | null;
  run_count: number;
  passed_count: number;
  passed_without_mastery_count: number;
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
  hidden_test_results: HiddenTestResultRow[];
  regressions: RegressionRow[];
  students_needing_follow_up: ObjectiveStatusRow[];
};
/** One at-risk objective on a triage row. */
export type NeedsAttentionObjective = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  current_status: string;
  trend: string;
  pending_unassisted: boolean;
  evidence_link: string | null;
};
export type NeedsAttentionRow = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  at_risk_count: number;
  open_misconception_count: number;
  regression_count: number;
  capped_count: number;
  mastered_count: number;
  popup_count: number;
  standalone_count: number;
  abandoned_count: number;
  assessed_objective_count: number;
  /** No state anywhere — the failure mode every other table drops. */
  never_assessed: boolean;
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
  exercises_completed_without_mastery: number;
  hidden_tests_passed_without_mastery: number;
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

// Per-criterion student-count breakdown (A1/A8 mastery labels).
export type CriterionCounts = {
  mastered: number;
  partial: number;
  struggling: number;
  misconception: number;
  insufficient_evidence: number;
  not_observed: number;
};
// A1: per-exercise targeted-criterion scoring.
export type ExerciseCriterionRow = {
  criterion_id: number;
  criterion_label: string;
  objective_slug: string | null;
  counts: CriterionCounts;
};
export type ExerciseCriterionScore = {
  exercise_id: number;
  exercise_title: string | null;
  exercise_slug: string | null;
  attempted_count: number;
  criteria: ExerciseCriterionRow[];
};
// A2: cohort criterion bottleneck ranking.
export type CriterionBottleneck = {
  criterion_id: number;
  criterion_label: string;
  objective_slug: string | null;
  objective_label: string | null;
  student_count: number;
  stalled_count: number;
  mastered_count: number;
  stall_rate: number;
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
  per_exercise_criteria: ExerciseCriterionScore[];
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
  mastery_counts: CriterionCounts;
  mastery_rollup: 'all_mastered' | 'partial' | 'not_observed' | 'no_criteria';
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
  mastery_event_count: number;
  assisted_event_count: number;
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
  in_progress_count: number;
  /** The student's own `user_exercise_state` flag — not `completed_count`,
   *  which is the extraction pipeline's verdict on the transcript. */
  marked_done_count: number;
  never_started_count: number;
  never_ran_count: number;
  session_count: number;
  median_minutes: number | null;
  median_turns: number | null;
  retried_count: number;
  unfinished_count: number;
  completed_count: number;
  mastered_student_count: number;
  completed_without_mastery_count: number;
  popup_session_count: number;
  popup_user_count: number;
  objectives: Array<{ objective_id: number; objective_slug: string; objective_label: string | null }>;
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
