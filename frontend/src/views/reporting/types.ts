// Shared types for the manager Reporting & Statistics view and its extracted panels.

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
export type CustomExerciseItem = {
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
  evidence_link: string | null;
};
export type ObjectiveMisconceptionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  event_count: number;
  open_count: number;
  resolved_count: number;
  student_count: number;
  evidence_link: string | null;
};
export type CompletionMasteryRow = {
  exercise_id: number;
  exercise_title: string | null;
  completed_count: number;
  mastered_student_count: number;
  completed_without_mastery_count: number;
  popup_session_count?: number;
  popup_user_count?: number;
  evidence_link: string | null;
};
export type HiddenTestResultRow = {
  exercise_id: number;
  exercise_title: string | null;
  run_count: number;
  passed_count: number;
  passed_without_mastery_count: number;
};
export type AssignmentGapRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  assignment_slug: string;
  assignment_title: string | null;
  gap_student_count: number;
};
export type ObjectiveAnalytics = {
  status_by_student: ObjectiveStatusRow[];
  mastery_distribution: ObjectiveDistributionRow[];
  misconception_frequency: ObjectiveMisconceptionRow[];
  exercise_completion_vs_mastery: CompletionMasteryRow[];
  hidden_test_results: HiddenTestResultRow[];
  regression_cases: ObjectiveStatusRow[];
  assignment_gaps: AssignmentGapRow[];
  students_needing_follow_up: ObjectiveStatusRow[];
};
export type AnalyticsOverview = {
  totals: {
    session_count: number;
    student_count: number;
    exercise_count: number;
  };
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
