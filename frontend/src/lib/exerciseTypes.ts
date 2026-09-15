/** The exercise payload as the API returns it (`ExerciseResponse`).
 *
 * Extracted from `ExerciseConfigView` so the Reporting view can hand a
 * mentor-authored exercise straight to the authoring form to promote it. Both
 * sides must agree on the shape or the prefill drops fields silently, which is
 * exactly the failure promotion exists to avoid.
 *
 * These are *API* shapes. The editor's own draft types (which carry client-only
 * identity such as `PredictionItemDraft.uid`) stay local to the config view.
 */

export type ObjectiveReference = {
  objective_slug: string;
  criterion_uids: string[];
};

export type TaTopicPayload = {
  uid: string;
  question: string;
  /** Per-topic mastery scope (objectives/criteria the session is scored against). */
  objective_references: ObjectiveReference[];
  /** Free-text answers the persona must hear before it stops probing. Never mastery. */
  expected_answers: string[];
};

export type PredictionItemPayload = {
  /** The persisted identity; absent on an item that has never been saved. */
  item_uid?: string;
  language: string;
  code: string;
  question?: string;
  before_script?: string;
};

export type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  manager_prompt: string | null;
  topics: string | null;
  ta_topics: TaTopicPayload[];
  persona_names: string | null;
  mode: string | null;
  focus: string | null;
  starter_code: string | null;
  starter_code_language: string | null;
  before_script?: string | null;
  allow_student_reset: boolean;
  created_at: string;
  updated_at: string;
  slug: string | null;
  course_run_id: number | null;
  module_id: number | null;
  status: string;
  available_from: string | null;
  available_until: string | null;
  archived_at: string | null;
  objective_references: ObjectiveReference[];
  /** Sections/modules (by slug) scored only when a session shows them. Absent
   *  from responses written before the field existed. */
  evidence_scope?: { sections: string[]; modules: string[] };
  completion_criterion_uids?: string[];
  completion_criteria: string | null;
  hidden_tests?: string | null;
  /** The manager's worked solution, kept so the form's own test runs survive a
   *  reopen: the ai_assisted_dev candidate tool, or the candidate the hidden
   *  tests run against. Manager-only — never in a student response. */
  reference_solution?: string | null;
  prediction_items?: PredictionItemPayload[];
  run_mem_limit_mb?: number | null;
  runner_image_id?: number | null;
  run_timeout_s?: number | null;
  /** ai_assisted_dev only. */
  invocation_contract?: string | null;
  decision_points?: { point_uid?: string; text: string; hint?: string }[];
  hidden_checks?: { check_uid?: string; label: string; code: string }[];
  submission_limit?: number;
};
