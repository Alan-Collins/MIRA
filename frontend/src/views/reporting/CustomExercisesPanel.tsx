/**
 * The exercises the mentor built for individual students, as their manager
 * meets them.
 *
 * This is the only surface on which a manager sees an exercise they did not
 * author, and it used to show a fraction of one: title, description, topics,
 * persona guidance and starter code. Everything that decides whether an
 * exercise is any *good* — the objectives it targets, the hidden tests, the
 * completion criteria, a predict-and-run exercise's snippets, a TA topic's
 * expected answers — never left the database. A manager could not review what
 * they were looking at, let alone judge it worth adopting.
 *
 * So the row expands into the whole design, grouped the way the authoring form
 * groups it, with the private half (answer keys, hidden tests) marked as such.
 * That is the same payload the promote flow prefills the form from, which is
 * why it is worth showing in full here: what a manager can read is exactly what
 * they can carry across.
 */

import React, { useState } from 'react';

import { exerciseKindLabel } from '../../lib/exerciseKinds';
import { formatDate } from './shared';
import type { CustomExerciseItem } from './types';

type Props = {
  items: CustomExerciseItem[] | null;
  courseTimeZone: string | undefined | null;
  /** Open this exercise's sessions — the transcripts of the student working it. */
  onViewSessions: (exerciseId: number) => void;
  /** Adopt this exercise for the whole course, via the authoring form. */
  onPromote: (item: CustomExerciseItem) => void;
  /** Download this exercise as a package another deployment can import. */
  onExport: (item: CustomExerciseItem) => void;
};

/** A private, manager-only block of the design (answer key, hidden tests). */
function PrivateField({ label, value }: { label: string; value: string }) {
  return (
    <div className="custom-exercise-field">
      <strong>{label}</strong>
      <pre className="profile-text">{value}</pre>
    </div>
  );
}

function TextField({ label, value }: { label: string; value: string }) {
  return (
    <p className="custom-exercise-field">
      <strong>{label}:</strong> {value}
    </p>
  );
}

function ExerciseDesign({
  item,
  onViewSessions,
  onPromote,
  onExport,
}: {
  item: CustomExerciseItem;
  onViewSessions: (exerciseId: number) => void;
  onPromote: (item: CustomExerciseItem) => void;
  onExport: (item: CustomExerciseItem) => void;
}) {
  const ex = item.exercise;
  const objectives = ex.objective_references ?? [];
  const topics = ex.ta_topics ?? [];
  const snippets = ex.prediction_items ?? [];

  return (
    <div className="custom-exercise-detail">
      <h4>{ex.title}</h4>

      {!item.scoreable && (
        <p className="alert alert--warning">
          Not scoreable — this exercise has no course run, so every criterion
          resolution stops short and the student banks no evidence from it,
          however well they do.
        </p>
      )}

      {ex.description && <TextField label="Description" value={ex.description} />}

      {objectives.length > 0 && (
        <div className="custom-exercise-field">
          <strong>Targets:</strong>{' '}
          {objectives.map((ref, i) => (
            <React.Fragment key={ref.objective_slug}>
              {i > 0 && ', '}
              <span className="badge">
                {item.objective_labels[ref.objective_slug] ?? ref.objective_slug}
              </span>
            </React.Fragment>
          ))}
        </div>
      )}

      {topics.length > 0 && (
        <div className="custom-exercise-field">
          <strong>Topics</strong>
          <ol className="custom-exercise-topics">
            {topics.map((topic) => (
              <li key={topic.uid}>
                <p>{topic.question}</p>
                {topic.expected_answers.length > 0 && (
                  <ul className="custom-exercise-answers">
                    {topic.expected_answers.map((answer) => (
                      <li key={answer}>{answer}</li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}

      {snippets.length > 0 && (
        <div className="custom-exercise-field">
          <strong>Snippets</strong>
          <ol className="custom-exercise-snippets">
            {snippets.map((snippet, i) => (
              <li key={snippet.item_uid ?? i}>
                <span className="badge">{snippet.language}</span>
                <pre className="profile-text">{snippet.code}</pre>
                {snippet.question && <p>{snippet.question}</p>}
                {snippet.before_script && (
                  <PrivateField label="Setup" value={snippet.before_script} />
                )}
              </li>
            ))}
          </ol>
        </div>
      )}

      {ex.focus && <TextField label="Interaction focus" value={ex.focus} />}
      {ex.topics && <PrivateField label="Topics (legacy)" value={ex.topics} />}
      {ex.starter_code && <PrivateField label="Starter code" value={ex.starter_code} />}
      {ex.manager_prompt && (
        <PrivateField label="Persona guidance / answer key" value={ex.manager_prompt} />
      )}
      {ex.completion_criteria && (
        <TextField label="Completion criteria" value={ex.completion_criteria} />
      )}
      {ex.hidden_tests && <PrivateField label="Hidden tests" value={ex.hidden_tests} />}
      {ex.before_script && <PrivateField label="Setup script" value={ex.before_script} />}
      {item.runner_image_title && (
        <TextField label="Sandbox image" value={item.runner_image_title} />
      )}

      <div className="custom-exercise-actions">
        {item.interacted && (
          <button className="btn-secondary" onClick={() => onViewSessions(item.exercise_id)}>
            View sessions
          </button>
        )}
        {item.promoted_to_exercise_id === null ? (
          <button className="btn-primary" onClick={() => onPromote(item)}>
            Promote to course exercise
          </button>
        ) : (
          // Adopting the same exercise twice would put two copies of it in the
          // course, so the action is replaced by what happened to it.
          <span className="badge badge--active">Already promoted</span>
        )}
        {/* Independent of promotion: adopting the exercise here and carrying it
            to another deployment are different things, and doing one does not
            settle the other. */}
        <button className="btn-secondary" onClick={() => onExport(item)}>
          Export
        </button>
      </div>
    </div>
  );
}

export function CustomExercisesPanel({
  items,
  courseTimeZone,
  onViewSessions,
  onPromote,
  onExport,
}: Props) {
  const [selectedId, setSelectedId] = useState<number | null>(null);

  return (
    <section className="reporting-section">
      <h2>Custom Exercises</h2>
      <p className="text-muted">
        Exercises the mentor authored for one student. Expand a row to read the whole
        design, including the private half a student never sees.
      </p>
      <table className="reporting-table">
        <thead>
          <tr>
            <th>Date</th>
            <th>Type</th>
            <th>Student</th>
            <th>Targets</th>
            <th>Interacted</th>
            <th>Details</th>
          </tr>
        </thead>
        <tbody>
          {(items ?? []).map((row) => (
            <React.Fragment key={row.exercise_id}>
              <tr
                className={`reporting-row reporting-row--clickable ${
                  selectedId === row.exercise_id ? 'reporting-row--selected' : ''
                }`}
              >
                <td>{formatDate(row.created_at, courseTimeZone ?? undefined)}</td>
                <td>{exerciseKindLabel(row.kind)}</td>
                <td>{row.username ?? row.user_id}</td>
                <td>
                  {(row.exercise.objective_references ?? []).length === 0
                    ? '—'
                    : (row.exercise.objective_references ?? [])
                        .map(
                          (ref) =>
                            row.objective_labels[ref.objective_slug] ?? ref.objective_slug,
                        )
                        .join(', ')}
                  {!row.scoreable && (
                    <span className="badge badge--warning"> not scoreable</span>
                  )}
                </td>
                <td>{row.interacted ? 'Yes' : 'No'}</td>
                <td>
                  <button
                    className="btn-link"
                    onClick={() =>
                      setSelectedId(selectedId === row.exercise_id ? null : row.exercise_id)
                    }
                  >
                    {row.exercise.title}
                  </button>
                </td>
              </tr>
              {selectedId === row.exercise_id && (
                <tr className="reporting-detail-row">
                  <td colSpan={6}>
                    <ExerciseDesign
                      item={row}
                      onViewSessions={onViewSessions}
                      onPromote={onPromote}
                      onExport={onExport}
                    />
                  </td>
                </tr>
              )}
            </React.Fragment>
          ))}
          {items !== null && items.length === 0 && (
            <tr>
              <td colSpan={6}>No custom exercises yet.</td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}
