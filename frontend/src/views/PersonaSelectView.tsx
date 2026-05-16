import { getOrCreateConvIdForPersona } from '../lib/convId';
import { navigate } from '../lib/navigate';
import '../styles/persona-select.css';

type TopicState = { topic_uid: string; status: 'not_started' | 'in_progress' | 'finished' };

type Exercise = {
  id: number;
  kind: string;
  title: string;
  topics: string | null;
  ta_topics?: Array<{ uid: string; question: string }>;
  persona_names: string | null;
  updated_at: string;
  topic_states?: TopicState[];
  [key: string]: unknown;
};

type Props = {
  exercise: Exercise;
};

const STATE_LABELS: Record<TopicState['status'], string> = {
  not_started: 'Not Started',
  in_progress: 'In Progress',
  finished: 'Finished',
};

export function PersonaSelectView({ exercise }: Props) {
  const topics = exercise.ta_topics?.length ? exercise.ta_topics : [];
  const names = exercise.persona_names
    ? exercise.persona_names.split('\n').map((n) => n.trim()).filter(Boolean)
    : [];
  const stateByUid = new Map<string, TopicState['status']>(
    (exercise.topic_states ?? []).map((ts) => [ts.topic_uid, ts.status]),
  );

  async function handlePersonaClick(topicIndex: number) {
    const convId = await getOrCreateConvIdForPersona(exercise.id, topicIndex, exercise.updated_at);
    navigate('ta-office-hours', {
      exerciseId: exercise.id,
      topicIndex,
      convId,
      exercise,
    });
  }

  return (
    <div className="persona-select-view">
      <header className="persona-select-view__header">
        <button
          className="btn-secondary btn-sm"
          onClick={() => navigate('exercise-list', { kind: 'ta_office_hours' })}
        >
          Back
        </button>
        <h2>{exercise.title}</h2>
      </header>
      <main className="persona-select-view__main">
        <div className="card-grid">
          {topics.map((topic, i) => {
            const status = stateByUid.get(topic.uid) ?? 'not_started';
            return (
              <div
                key={topic.uid}
                className="card card--active"
                role="button"
                onClick={() => handlePersonaClick(i)}
              >
                <div className="card__title-row">
                  <p className="persona-card__name">{names[i] ?? `Student ${i + 1}`}</p>
                  <span className={`badge badge--${status.replace('_', '-')}`}>
                    {STATE_LABELS[status]}
                  </span>
                </div>
                <p className="persona-card__description">{topic.question}</p>
                {exercise.description && <p className="persona-card__description">{exercise.description}</p>}
              </div>
            );
          })}
        </div>
      </main>
    </div>
  );
}
