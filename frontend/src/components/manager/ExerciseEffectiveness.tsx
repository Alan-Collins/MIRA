import type {
  AnalyticsOverview,
  ExerciseDetailResponse,
  ModuleOption,
} from '../../views/reporting/types';
import {
  displayUserName,
  formatEffectiveness,
  formatPercent,
  renderEvidenceAnchor,
} from '../../views/reporting/shared';
import { ModuleFilter } from './ModuleFilter';

export function ExerciseEffectiveness({
  overview,
  modules,
  selectedModuleId,
  onModuleChange,
  selectedExerciseId,
  selectedExercise,
  exerciseLoading,
  onSelectExercise,
}: {
  overview: AnalyticsOverview;
  modules: ModuleOption[];
  selectedModuleId: number | 'all';
  onModuleChange: (value: number | 'all') => void;
  selectedExerciseId: number | null;
  selectedExercise: ExerciseDetailResponse | null;
  exerciseLoading: boolean;
  onSelectExercise: (exerciseId: number) => void;
}) {
  return (
    <section className="reporting-section">
      <div className="reporting-section-head">
        <h2>Exercise Outcomes &amp; Effectiveness</h2>
        <ModuleFilter
          idPrefix="effectiveness"
          modules={modules}
          value={selectedModuleId}
          onChange={onModuleChange}
        />
      </div>

      {overview.exercise_effectiveness && overview.exercise_effectiveness.length > 0 && (
        <>
          <h3>Exercise Effectiveness</h3>
          <p className="reporting-help">
            Measured within each session (the student's state at the start vs. end), per learning
            objective. <strong>Improvement</strong> = share of students who arrived not-yet-mastering
            a topic (struggling/partial) and improved on it. <strong>Mastery</strong> = share of
            evidence-backed topics left at mastery. “—” means there was no topic to measure (e.g. no
            student had room to improve).
          </p>
          <table className="reporting-table">
            <thead>
              <tr>
                <th>Exercise</th>
                <th>Sessions</th>
                <th>Completion</th>
                <th title="Share of students who arrived not-yet-mastering a topic and improved on it">
                  Improvement
                </th>
                <th title="Share of evidence-backed topics left at mastery">Mastery</th>
                <th>Popup uses</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {overview.exercise_effectiveness.map((item) => (
                <tr
                  key={item.exercise_id}
                  className={`reporting-row reporting-row--clickable ${
                    selectedExerciseId === item.exercise_id ? 'reporting-row--selected' : ''
                  }`}
                  onClick={() => onSelectExercise(item.exercise_id)}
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
          {overview.high_abandonment_exercises.map((item) => (
            <tr
              key={item.exercise_id}
              className={`reporting-row reporting-row--clickable ${
                selectedExerciseId === item.exercise_id ? 'reporting-row--selected' : ''
              }`}
              onClick={() => onSelectExercise(item.exercise_id)}
            >
              <td>{item.title ?? `Exercise ${item.exercise_id}`}</td>
              <td>{item.abandoned_count}</td>
              <td>{item.completed_count}</td>
              <td>{item.insufficient_evidence_count}</td>
              <td>{renderEvidenceAnchor('Session summary', item.evidence_link)}</td>
            </tr>
          ))}
          {overview.high_abandonment_exercises.length === 0 && (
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
          {overview.completed_followed_by_persistent_confusion.map((item) => (
            <tr key={`${item.user_id}-${item.exercise_id}`}>
              <td>{displayUserName(item)}</td>
              <td>{item.exercise_title ?? `Exercise ${item.exercise_id}`}</td>
              <td>{item.topics.join(', ') || '—'}</td>
              <td>{renderEvidenceAnchor('Summary', item.summary_link)}</td>
            </tr>
          ))}
          {overview.completed_followed_by_persistent_confusion.length === 0 && (
            <tr>
              <td colSpan={4}>No persistent-confusion cases found.</td>
            </tr>
          )}
        </tbody>
      </table>

      {selectedExerciseId && (
        <div className="custom-exercise-detail">
          <h3>Exercise Detail</h3>
          {exerciseLoading ? (
            <p>Loading exercise analytics…</p>
          ) : selectedExercise ? (
            <>
              <h4>{selectedExercise.title}</h4>
              {selectedExercise.description && <p>{selectedExercise.description}</p>}
              <p>
                Completed: {selectedExercise.outcome_counts.completed ?? 0}
                {' | '}
                Abandoned: {selectedExercise.outcome_counts.abandoned ?? 0}
                {' | '}
                Insufficient evidence: {selectedExercise.outcome_counts.insufficient_evidence ?? 0}
                {' | '}
                In progress: {selectedExercise.outcome_counts.in_progress ?? 0}
                {' | '}
                Popup uses: {selectedExercise.popup_session_count ?? 0}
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
                  {selectedExercise.students.map((item) => (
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
  );
}
