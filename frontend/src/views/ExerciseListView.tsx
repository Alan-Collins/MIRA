import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { getOrCreateConvIdForPair } from '../lib/convId';
import { navigate } from '../lib/navigate';
import '../styles/exercise-list.css';

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  topics: string | null;
  ta_topics?: Array<{ uid: string; question: string }>;
  persona_names: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  mode: string | null;
  created_by_user_id?: string | null;
  target_user_id?: string | null;
  [key: string]: unknown;
};

type TopicState = { topic_uid: string; status: 'not_started' | 'in_progress' | 'finished' };

type ListItem = {
  exercise: Exercise;
  state: 'not_started' | 'in_progress' | 'finished';
  topic_states: TopicState[];
  archived_at: string | null;
  manager_archived: boolean;
};

type StudentListResponse = {
  active: ListItem[];
  archived: ListItem[];
};

type Props = {
  kind: 'ta_office_hours' | 'pair_coding';
};

const STATE_LABELS: Record<ListItem['state'], string> = {
  not_started: 'Not Started',
  in_progress: 'In Progress',
  finished: 'Finished',
};

function StateBadge({ state }: { state: ListItem['state'] }) {
  return <span className={`badge badge--${state.replace('_', '-')}`}>{STATE_LABELS[state]}</span>;
}

export function ExerciseListView({ kind }: Props) {
  const [data, setData] = useState<StudentListResponse | null>(null);

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    fetch(`/exercises/student-list?kind=${kind}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then((r) => r.json())
      .then((d: StudentListResponse) => setData(d))
      .catch(() => setData({ active: [], archived: [] }));
  }, [kind]);

  async function handleExerciseClick(item: ListItem) {
    const exercise = { ...item.exercise, topic_states: item.topic_states };
    if (kind === 'ta_office_hours') {
      navigate('persona-select', { exercise });
    } else {
      const mode = (exercise.mode as string | null) ?? 'driver';
      const convId = await getOrCreateConvIdForPair(exercise.id, mode, exercise.updated_at);
      navigate('pair-coding', { exerciseId: exercise.id, mode, convId, exercise });
    }
  }

  const label = kind === 'ta_office_hours' ? 'TA Office Hours' : 'Pair Coding';
  const activeItems = data?.active ?? [];

  return (
    <div className="exercise-list-view">
      <header className="exercise-list-view__header">
        <button className="btn-secondary btn-sm" onClick={() => navigate('user-home')}>
          Back
        </button>
        <h2>{label}</h2>
      </header>
      <main className="exercise-list-view__main">
        {data === null && <p className="text-muted">Loading…</p>}
        {data !== null && activeItems.length === 0 && (
          <p className="text-muted">No exercises are currently active.</p>
        )}
        {activeItems.length > 0 && (
          <div className="card-grid">
            {activeItems.map((item) => (
              <div
                key={item.exercise.id}
                className="card card--active"
                role="button"
                onClick={() => handleExerciseClick(item)}
              >
                <div className="card__title-row">
                  <h3>{item.exercise.title}</h3>
                  <StateBadge state={item.state} />
                  {item.exercise.created_by_user_id && (
                    <span className="exercise-badge--custom">✦ Custom</span>
                  )}
                  {kind === 'pair_coding' && item.exercise.mode === 'driver' && (
                    <span className="exercise-badge--mode">you code</span>
                  )}
                  {kind === 'pair_coding' && item.exercise.mode === 'navigator' && (
                    <span className="exercise-badge--mode">you guide</span>
                  )}
                </div>

              </div>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
