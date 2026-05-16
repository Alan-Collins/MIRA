import { useCallback, useEffect, useState } from 'react';
import { CardMenu, type CardMenuItem } from '../components/CardMenu';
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

type ProgressState = 'not_started' | 'in_progress' | 'finished';
type TopicState = { topic_uid: string; status: ProgressState };

type ListItem = {
  exercise: Exercise;
  state: ProgressState;
  topic_states: TopicState[];
  archived_at: string | null;
  manager_archived: boolean;
  student_archived: boolean;
};

type StudentListResponse = {
  active: ListItem[];
  archived: ListItem[];
};

type Props = {
  kind: 'ta_office_hours' | 'pair_coding';
};

const STATE_LABELS: Record<ProgressState, string> = {
  not_started: 'Not Started',
  in_progress: 'In Progress',
  finished: 'Finished',
};

function StateBadge({ state }: { state: ProgressState }) {
  return <span className={`badge badge--${state.replace('_', '-')}`}>{STATE_LABELS[state]}</span>;
}

function archivedCollapsedKey(kind: string): string {
  return `mira:archived-section-collapsed:${kind}`;
}

export function ExerciseListView({ kind }: Props) {
  const [data, setData] = useState<StudentListResponse | null>(null);
  const [archiveConfirm, setArchiveConfirm] = useState<ListItem | null>(null);
  const [archivedCollapsed, setArchivedCollapsed] = useState<boolean>(
    () => localStorage.getItem(archivedCollapsedKey(kind)) !== 'false',
  );

  const refresh = useCallback(async () => {
    const token = getToken();
    if (!token) return;
    try {
      const r = await fetch(`/exercises/student-list?kind=${kind}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const d = (await r.json()) as StudentListResponse;
      setData(d);
    } catch {
      setData({ active: [], archived: [] });
    }
  }, [kind]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function openItem(item: ListItem) {
    const exercise = { ...item.exercise, topic_states: item.topic_states };
    if (kind === 'ta_office_hours') {
      navigate('persona-select', { exercise });
    } else {
      const mode = (exercise.mode as string | null) ?? 'driver';
      const convId = await getOrCreateConvIdForPair(exercise.id, mode, exercise.updated_at);
      navigate('pair-coding', { exerciseId: exercise.id, mode, convId, exercise });
    }
  }

  async function postAction(path: string) {
    const token = getToken();
    if (!token) return;
    await fetch(path, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
    await refresh();
  }

  function requestArchive(item: ListItem) {
    if (kind === 'ta_office_hours' && (item.exercise.ta_topics?.length ?? 0) > 0) {
      setArchiveConfirm(item);
    } else {
      void postAction(`/exercises/${item.exercise.id}/student-archive`);
    }
  }

  function confirmArchive() {
    if (!archiveConfirm) return;
    const id = archiveConfirm.exercise.id;
    setArchiveConfirm(null);
    void postAction(`/exercises/${id}/student-archive`);
  }

  function requestUnarchive(item: ListItem) {
    void postAction(`/exercises/${item.exercise.id}/student-unarchive`);
  }

  function toggleArchivedCollapsed() {
    setArchivedCollapsed((prev) => {
      const next = !prev;
      localStorage.setItem(archivedCollapsedKey(kind), String(next));
      return next;
    });
  }

  const label = kind === 'ta_office_hours' ? 'TA Office Hours' : 'Pair Coding';
  const activeItems = data?.active ?? [];
  const archivedItems = data?.archived ?? [];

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
        {data !== null && activeItems.length === 0 && archivedItems.length === 0 && (
          <p className="text-muted">No exercises are currently active.</p>
        )}
        {activeItems.length > 0 && (
          <div className="card-grid">
            {activeItems.map((item) => {
              const menuItems: CardMenuItem[] = [
                { label: 'Archive', onClick: () => requestArchive(item) },
              ];
              return (
                <div
                  key={item.exercise.id}
                  className="card card--active"
                  role="button"
                  onClick={() => openItem(item)}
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
                    <CardMenu items={menuItems} ariaLabel={`Open menu for ${item.exercise.title}`} />
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {archivedItems.length > 0 && (
          <section className="exercise-list-view__section" aria-label="Archived exercises">
            <div className="exercise-list-view__section-divider">
              <button
                type="button"
                className="exercise-list-view__section-toggle"
                onClick={toggleArchivedCollapsed}
                aria-expanded={!archivedCollapsed}
                aria-controls="archived-section-grid"
              >
                <span aria-hidden="true">{archivedCollapsed ? '▸' : '▾'}</span>
                Archived ({archivedItems.length})
              </button>
            </div>
            {!archivedCollapsed && (
              <div className="card-grid" id="archived-section-grid">
                {archivedItems.map((item) => {
                  const menuItems: CardMenuItem[] = item.student_archived
                    ? [{ label: 'Unarchive', onClick: () => requestUnarchive(item) }]
                    : [];
                  return (
                    <div
                      key={item.exercise.id}
                      className="card card--archived"
                      role="button"
                      onClick={() => openItem(item)}
                    >
                      <div className="card__title-row">
                        <h3>{item.exercise.title}</h3>
                        <StateBadge state={item.state} />
                        <span className="badge badge--archived">Archived</span>
                        {item.manager_archived && (
                          <span className="exercise-badge--course-archived">Course archived</span>
                        )}
                        <CardMenu items={menuItems} ariaLabel={`Open menu for ${item.exercise.title}`} />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        )}
      </main>

      {archiveConfirm && (
        <div className="modal-overlay" onClick={() => setArchiveConfirm(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>
              Archive all {archiveConfirm.exercise.ta_topics?.length ?? 0} topics in
              "{archiveConfirm.exercise.title}"? They will move to your Archived
              section. You can unarchive at any time.
            </p>
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setArchiveConfirm(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={confirmArchive}>
                Archive
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
