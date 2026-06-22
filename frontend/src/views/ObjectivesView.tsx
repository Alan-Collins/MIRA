import { useEffect, useState } from 'react';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { createTestoutConvId } from '../lib/convId';
import { TopBar } from '../components/TopBar';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

type TargetingExercise = {
  exercise_id: number;
  title: string;
  kind: string;
  student_completed: boolean;
};

type ObjectiveItem = {
  objective: { slug: string; label: string; description: string | null };
  objective_id: number;
  student_state: string;
  can_test_out: boolean;
  language: string | null;
  targeting_exercises: TargetingExercise[];
};

type ModuleSection = {
  module: { slug: string; title: string } | null;
  objectives: ObjectiveItem[];
};

type ObjectivesResponse = {
  course_run: { slug: string; title: string } | null;
  modules: ModuleSection[];
};

const STATE_LABEL: Record<string, string> = {
  mastered: 'Mastered',
  partial: 'In progress',
  struggling: 'Needs work',
  misconception: 'Needs work',
  untouched: 'Not started',
};

function stateClass(state: string): string {
  if (state === 'mastered') return 'badge--finished';
  if (state === 'partial') return 'badge--in-progress';
  if (state === 'misconception' || state === 'struggling') return 'badge--draft';
  return 'badge--not-started';
}

export function ObjectivesView() {
  const [data, setData] = useState<ObjectivesResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [launching, setLaunching] = useState<number | null>(null);

  useEffect(() => {
    document.title = 'My Skills';
    const token = getToken();
    if (!token) { setLoading(false); return; }
    fetch(`${API_BASE}/me/objectives`, { headers: { Authorization: `Bearer ${token}` } })
      .then((r) => r.json())
      .then((d: ObjectivesResponse) => {
        setData(d);
        // The newest (first) module section starts expanded.
        const initial: Record<string, boolean> = {};
        d.modules?.forEach((s, i) => { initial[s.module?.slug ?? `__general_${i}`] = i === 0; });
        setOpen(initial);
      })
      .catch(() => setError('Could not load your objectives.'))
      .finally(() => setLoading(false));
  }, []);

  async function handleTestOut(item: ObjectiveItem) {
    setLaunching(item.objective_id);
    try {
      const convId = await createTestoutConvId(item.objective_id);
      navigate('testout', { convId, objectiveLabel: item.objective.label, language: item.language });
    } catch {
      setError('Could not start the test-out session. Please try again.');
      setLaunching(null);
    }
  }

  function sectionKey(s: ModuleSection, i: number): string {
    return s.module?.slug ?? `__general_${i}`;
  }

  return (
    <div className="objectives-view">
      <TopBar logoLabel="MIRA">
        <button className="btn-secondary" onClick={() => navigate('user-home')}>Home</button>
      </TopBar>
      <div className="objectives-body">
        <h1>My Skills</h1>
        <p className="objectives-intro">
          Track what you've mastered and what's left to practise. If you already know a topic,
          you can <strong>test out</strong> of it in a short assessment.
        </p>

        {loading && <p>Loading…</p>}
        {error && <div className="alert alert-error">{error}</div>}
        {!loading && !error && (!data || !data.course_run) && (
          <p>No course objectives are available yet.</p>
        )}

        {data?.modules?.map((section, i) => {
          const key = sectionKey(section, i);
          const isOpen = open[key] ?? false;
          return (
            <section className="objectives-module" key={key}>
              <button
                className="objectives-module__header"
                aria-expanded={isOpen}
                onClick={() => setOpen((o) => ({ ...o, [key]: !o[key] }))}
              >
                <span className="objectives-module__caret">{isOpen ? '▾' : '▸'}</span>
                {section.module?.title ?? 'General'}
                <span className="objectives-module__count">{section.objectives.length}</span>
              </button>
              {isOpen && (
                <ul className="objectives-list">
                  {section.objectives.map((item) => (
                    <li className="objective-card" key={item.objective.slug}>
                      <div className="objective-card__head">
                        <div>
                          <div className="objective-card__label">{item.objective.label}</div>
                          {item.objective.description && (
                            <div className="objective-card__desc">{item.objective.description}</div>
                          )}
                        </div>
                        <span className={`badge ${stateClass(item.student_state)}`}>
                          {STATE_LABEL[item.student_state] ?? item.student_state}
                        </span>
                      </div>
                      {item.targeting_exercises.length > 0 && (
                        <ul className="objective-card__exercises">
                          {item.targeting_exercises.map((ex) => (
                            <li key={ex.exercise_id}>
                              <span className={ex.student_completed ? 'ex-done' : 'ex-todo'}>
                                {ex.student_completed ? '✓' : '○'}
                              </span>{' '}
                              {ex.title}
                            </li>
                          ))}
                        </ul>
                      )}
                      {item.can_test_out && (
                        <button
                          className="btn-secondary btn-sm"
                          disabled={launching === item.objective_id}
                          onClick={() => handleTestOut(item)}
                        >
                          {launching === item.objective_id ? 'Starting…' : 'Test out'}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          );
        })}
      </div>
    </div>
  );
}
