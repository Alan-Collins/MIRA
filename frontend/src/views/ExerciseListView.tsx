import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import '../styles/exercise-list.css';

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  topics: string | null;
  persona_names: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  [key: string]: unknown;
};

type Props = {
  kind: 'ta_office_hours' | 'pair_coding';
};

export function ExerciseListView({ kind }: Props) {
  const [exercises, setExercises] = useState<Exercise[] | null>(null);

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    fetch(`/exercises/active-list?kind=${kind}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((data: Exercise[]) => setExercises(data))
      .catch(() => setExercises([]));
  }, [kind]);

  function handleExerciseClick(exercise: Exercise) {
    if (kind === 'ta_office_hours') {
      navigate('persona-select', { exercise });
    } else {
      navigate('mode-select', { exercise });
    }
  }

  const label = kind === 'ta_office_hours' ? 'TA Office Hours' : 'Pair Coding';

  return (
    <div className="exercise-list-view">
      <header className="exercise-list-view__header">
        <button className="btn-secondary btn-sm" onClick={() => navigate('user-home')}>
          Back
        </button>
        <h2>{label}</h2>
      </header>
      <main className="exercise-list-view__main">
        {exercises === null && <p className="text-muted">Loading…</p>}
        {exercises !== null && exercises.length === 0 && (
          <p className="text-muted">No exercises are currently active.</p>
        )}
        {exercises !== null && exercises.length > 0 && (
          <div className="card-grid">
            {exercises.map((ex) => (
              <div
                key={ex.id}
                className="card card--active"
                role="button"
                onClick={() => handleExerciseClick(ex)}
              >
                <h3>{ex.title}</h3>
                {ex.description && <p className="card__subtitle">{ex.description}</p>}
              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
