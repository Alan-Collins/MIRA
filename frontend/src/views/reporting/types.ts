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
export type UserRecord = { id: number; username: string; role: string };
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
export type OverviewTopic = {
  topic: string;
  session_count: number;
  user_count: number;
  evidence_excerpt: string | null;
  evidence_link: string | null;
};
export type TopicProgress = {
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
export type ExerciseEffectiveness = {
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
  // Null when the metric has no denominator (no room to improve / no evidence).
  improvement_rate: number | null;
  mastery_rate: number | null;
  evidence_link: string | null;
};
export type RepeatMentorUser = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  mentor_session_count: number;
  evidence_link: string | null;
};
export type HighAbandonmentExercise = {
  exercise_id: number;
  title: string | null;
  abandoned_count: number;
  completed_count: number;
  insufficient_evidence_count: number;
  evidence_link: string | null;
};
export type PersistentConfusionCase = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  exercise_id: number;
  exercise_title: string | null;
  topics: string[];
  summary_link: string | null;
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
  evidence_link: string | null;
};
export type ObjectiveMisconceptionRow = {
  objective_id: number;
  objective_slug: string;
  objective_label: string | null;
  event_count: number;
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
export type ConcernEvent = {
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
export type ConcernItem = {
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
  reviewed_at?: string | null;
  severity: string;
  description: string;
  evidence_excerpt: string;
  summary_text: string | null;
  evidence_link: string | null;
  events?: ConcernEvent[];
};
export type ExerciseStudentItem = {
  user_id: string;
  username: string | null;
  preferred_name: string | null;
  latest_status: string;
  latest_effectiveness: string | null;
  difficulty_topics: string[];
  persistent_confusion: boolean;
  evidence_link: string | null;
};
export type ExerciseDetailResponse = {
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
export type StudentExerciseItem = {
  exercise_id: number;
  title: string | null;
  latest_status: string;
  latest_effectiveness: string | null;
  difficulty_topics: string[];
  persistent_confusion: boolean;
  evidence_link: string | null;
};
export type StudentAnalyticsResponse = {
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
