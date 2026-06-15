import { useCallback, useEffect, useState } from 'react';
import { CardMenu, type CardMenuItem } from '../components/CardMenu';
import { getToken } from '../lib/auth';
import { freshConvIdForPair, getOrCreateConvId, getOrCreateConvIdForPair, peekConvIdForPair } from '../lib/convId';
import { navigate } from '../lib/navigate';
import { HelpButton } from '../components/HelpButton';
import '../styles/exercise-list.css';

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description: string | null;
  topics: string | null;
  ta_topics?: TaTopic[];
  persona_names: string | null;
  created_at: string;
  updated_at: string;
  mode: string | null;
  allow_student_reset?: boolean;
  created_by_user_id?: string | null;
  target_user_id?: string | null;
  [key: string]: unknown;
};

type ProgressState = 'not_started' | 'in_progress' | 'finished';
type TopicState = { topic_uid: string; status: ProgressState };
type TaTopic = { uid: string; question: string };

type DebriefSummary = {
  needs_review: boolean;
  flagged_count: number;
  latest_event_id: number;
};

type DebriefMaterialPointer = {
  material_slug: string;
  material_title: string;
  anchor: string | null;
};

type DebriefFlaggedItem = {
  objective_slug: string;
  objective_label: string;
  status: 'misconception' | 'not_known' | 'unresolved';
  note: string | null;
  material_pointers: DebriefMaterialPointer[];
};

type DebriefTopic = {
  topic_uid: string;
  topic_question: string;
  assessed: boolean;
  conv_id: string | null;
  assessed_at: string | null;
  covered_components: number;
  total_components: number;
  flagged: DebriefFlaggedItem[];
};

type Debrief = {
  exercise_id: number;
  needs_review: boolean;
  latest_event_id: number;
  topics: DebriefTopic[];
};

type ListItem = {
  exercise: Exercise;
  display_title?: string;
  original_title?: string;
  manual_status?: ProgressState | null;
  pinned?: boolean;
  state: ProgressState;
  topic_states: TopicState[];
  archived_at: string | null;
  manager_archived: boolean;
  student_archived: boolean;
  debrief?: DebriefSummary | null;
};

type StudentListResponse = {
  active: ListItem[];
  archived: ListItem[];
};

type ShareNotice = { kind: 'info' | 'error'; text: string };

type Props = {
  kind: 'ta_office_hours' | 'pair_coding' | 'broken_code';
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

function debriefSeenKey(exerciseId: number): string {
  return `mira:debrief-seen:${exerciseId}`;
}

function hasUnseenDebrief(item: ListItem): boolean {
  const summary = item.debrief;
  if (!summary || !summary.needs_review) return false;
  const seen = Number(localStorage.getItem(debriefSeenKey(item.exercise.id)) ?? '0');
  return summary.latest_event_id > seen;
}

function displayTitle(item: ListItem): string {
  return item.display_title || item.exercise.title;
}

function safeFilename(value: string): string {
  return value.trim().toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'transcript';
}

function reportTopicsForExercise(exercise: Exercise): TaTopic[] {
  if (exercise.kind !== 'ta_office_hours') return [];
  const seen = new Set<string>();
  return (exercise.ta_topics ?? []).filter((topic): topic is TaTopic => {
    if (!topic.uid || !topic.question || seen.has(topic.uid)) return false;
    seen.add(topic.uid);
    return true;
  });
}

export function ExerciseListView({ kind }: Props) {
  const [data, setData] = useState<StudentListResponse | null>(null);
  const [archiveConfirm, setArchiveConfirm] = useState<ListItem | null>(null);
  const [restartConfirm, setRestartConfirm] = useState<ListItem | null>(null);
  const [renameTarget, setRenameTarget] = useState<ListItem | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [renameError, setRenameError] = useState<string | null>(null);
  const [reportTarget, setReportTarget] = useState<ListItem | null>(null);
  const [reportTitle, setReportTitle] = useState('');
  const [reportDescription, setReportDescription] = useState('');
  const [reportTopicUid, setReportTopicUid] = useState('');
  const [reportError, setReportError] = useState<string | null>(null);
  const [shareNotice, setShareNotice] = useState<ShareNotice | null>(null);
  const [debriefTarget, setDebriefTarget] = useState<ListItem | null>(null);
  const [debriefData, setDebriefData] = useState<Debrief | null>(null);
  const [debriefMessage, setDebriefMessage] = useState<string | null>(null);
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
    const exercise = { ...item.exercise, title: displayTitle(item), topic_states: item.topic_states };
    if (kind === 'ta_office_hours') {
      navigate('persona-select', { exercise });
    } else if (kind === 'broken_code') {
      const convId = await getOrCreateConvId('broken_code', { id: exercise.id, updated_at: exercise.updated_at as string });
      navigate('broken-code', { exerciseId: exercise.id, convId, exercise });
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

  async function patchStudentState(item: ListItem, body: Record<string, unknown>): Promise<Response | null> {
    const token = getToken();
    if (!token) return null;
    return fetch(`/exercises/${item.exercise.id}/student-state`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
  }

  function requestRename(item: ListItem) {
    setRenameTarget(item);
    setRenameValue(displayTitle(item));
    setRenameError(null);
  }

  async function saveRename() {
    if (!renameTarget) return;
    const next = renameValue.trim();
    const original = renameTarget.original_title || renameTarget.exercise.title;
    const display_title = next && next !== original ? next : null;
    const resp = await patchStudentState(renameTarget, { display_title });
    if (!resp) return;
    if (!resp.ok) {
      try {
        const data = await resp.json() as { detail?: string };
        setRenameError(data.detail || 'Rename failed.');
      } catch {
        setRenameError('Rename failed.');
      }
      return;
    }
    setRenameTarget(null);
    await refresh();
  }

  async function setManualStatus(item: ListItem, status: ProgressState) {
    const resp = await patchStudentState(item, { manual_status: status });
    if (resp?.ok) await refresh();
  }

  async function setPinned(item: ListItem, pinned: boolean) {
    const resp = await patchStudentState(item, { pinned });
    if (resp?.ok) await refresh();
  }

  function showShareNotice(notice: ShareNotice) {
    setShareNotice(notice);
    window.setTimeout(() => setShareNotice(null), 4000);
  }

  async function shareWithMentor(item: ListItem) {
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = {};
    if (kind === 'pair_coding') {
      const mode = (item.exercise.mode as string | null) ?? 'driver';
      const convId = peekConvIdForPair(item.exercise.id, mode, item.exercise.updated_at);
      if (convId) body.conv_id = convId;
    }
    try {
      const resp = await fetch(`/exercises/${item.exercise.id}/share-with-mentor`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify(body),
      });
      if (!resp.ok) {
        showShareNotice({ kind: 'error', text: 'Could not share with your mentor.' });
        return;
      }
      showShareNotice({ kind: 'info', text: 'Shared — open mentor chat to discuss.' });
    } catch {
      showShareNotice({ kind: 'error', text: 'Could not share with your mentor.' });
    }
  }

  async function openDebrief(item: ListItem) {
    setDebriefTarget(item);
    setDebriefData(null);
    setDebriefMessage(null);
    const token = getToken();
    if (!token) return;
    try {
      const resp = await fetch(`/exercises/${item.exercise.id}/debrief`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (resp.status === 204) {
        let running = false;
        try {
          const ps = await fetch('/auth/me/pipeline-status', {
            headers: { Authorization: `Bearer ${token}` },
          });
          running = ((await ps.json()) as { is_running?: boolean }).is_running ?? false;
        } catch {
          // Default to the no-debrief message when the status check fails.
        }
        setDebriefMessage(running
          ? 'Your latest session is still being analyzed — check back shortly.'
          : 'No debrief yet — finish a session with the AI student first.');
        return;
      }
      if (!resp.ok) {
        setDebriefMessage('Could not load the debrief.');
        return;
      }
      const data = (await resp.json()) as Debrief;
      localStorage.setItem(debriefSeenKey(item.exercise.id), String(data.latest_event_id));
      setDebriefData(data);
    } catch {
      setDebriefMessage('Could not load the debrief.');
    }
  }

  async function discussDebriefWithMentor() {
    if (!debriefTarget || !debriefData) return;
    const token = getToken();
    if (!token) return;
    const flaggedTopics = debriefData.topics.filter((topic) => topic.flagged.length > 0);
    try {
      // Share each flagged topic (or the exercise itself when nothing is
      // flagged); start-shared-discussion bundles all pending shares.
      const shares: Array<DebriefTopic | null> = flaggedTopics.length > 0 ? flaggedTopics : [null];
      for (const topic of shares) {
        const body: Record<string, string> = {};
        if (topic) {
          body.topic_uid = topic.topic_uid;
          if (topic.conv_id) body.conv_id = topic.conv_id;
        }
        const resp = await fetch(`/exercises/${debriefTarget.exercise.id}/share-with-mentor`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify(body),
        });
        if (!resp.ok) throw new Error('share failed');
      }
      const start = await fetch('/mentor/start-shared-discussion', {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!start.ok) throw new Error('start failed');
      const data = (await start.json()) as { conv_id: string };
      setDebriefTarget(null);
      navigate('mentor-standalone', { convId: data.conv_id });
    } catch {
      setDebriefTarget(null);
      showShareNotice({ kind: 'error', text: 'Could not share with your mentor.' });
    }
  }

  async function downloadTranscript(item: ListItem) {
    const token = getToken();
    if (!token) return;
    const resp = await fetch(`/exercises/${item.exercise.id}/student-transcript.md`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) return;
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `${safeFilename(displayTitle(item))}-transcript.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  function requestReport(item: ListItem) {
    setReportTarget(item);
    setReportTitle('');
    setReportDescription('');
    setReportTopicUid('');
    setReportError(null);
  }

  async function sendReport() {
    if (!reportTarget) return;
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = { title: reportTitle.trim() };
    if (reportDescription.trim()) body.description = reportDescription.trim();
    if (reportTopicsForExercise(reportTarget.exercise).some((topic) => topic.uid === reportTopicUid)) {
      body.topic_uid = reportTopicUid;
    }
    const resp = await fetch(`/exercises/${reportTarget.exercise.id}/issue-reports`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
    if (!resp.ok) {
      setReportError('Report could not be sent.');
      return;
    }
    setReportTarget(null);
  }

  function requestRestart(item: ListItem) {
    setRestartConfirm(item);
  }

  async function confirmRestart() {
    if (!restartConfirm) return;
    const item = restartConfirm;
    setRestartConfirm(null);
    const mode = (item.exercise.mode as string | null) ?? 'driver';
    const convId = peekConvIdForPair(item.exercise.id, mode, item.exercise.updated_at);
    if (!convId) return;
    const token = getToken();
    if (!token) return;
    const resp = await fetch(`/exercises/${item.exercise.id}/restart`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ conv_id: convId }),
    });
    if (!resp.ok) return;
    await freshConvIdForPair(item.exercise.id, mode, item.exercise.updated_at);
    await refresh();
  }

  function menuItemsFor(item: ListItem, archived: boolean): CardMenuItem[] {
    if (archived && item.manager_archived && !item.student_archived) return [];
    const archiveItem = archived
      ? { label: 'Unarchive', onClick: () => requestUnarchive(item) }
      : { label: 'Archive', onClick: () => requestArchive(item) };
    const items: CardMenuItem[] = [
      { label: item.pinned ? 'Unpin' : 'Pin', onClick: () => { void setPinned(item, !item.pinned); } },
      { label: 'Rename', onClick: () => requestRename(item) },
      { label: 'Download Transcript', onClick: () => { void downloadTranscript(item); } },
      ...(!archived && kind === 'ta_office_hours'
        ? [{ label: 'Session Debrief', onClick: () => { void openDebrief(item); } }]
        : []),
      {
        label: 'Set Status',
        children: [
          { label: 'Not Started', onClick: () => { void setManualStatus(item, 'not_started'); } },
          { label: 'In Progress', onClick: () => { void setManualStatus(item, 'in_progress'); } },
          { label: 'Finished', onClick: () => { void setManualStatus(item, 'finished'); } },
        ],
      },
      archiveItem,
      { label: 'Report a Problem', onClick: () => requestReport(item) },
    ];
    if (!archived && kind === 'pair_coding') {
      const activeItems: CardMenuItem[] = [
        { label: 'Share with my mentor', onClick: () => { void shareWithMentor(item); } },
      ];
      if (item.exercise.allow_student_reset !== false) {
        activeItems.unshift({ label: 'Restart Conversation', onClick: () => requestRestart(item) });
      }
      items.splice(4, 0, ...activeItems);
    }
    return items;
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

  const label = kind === 'ta_office_hours' ? 'TA Office Hours'
    : kind === 'broken_code' ? 'Broken Code'
    : 'Pair Coding';
  const activeItems = data?.active ?? [];
  const archivedItems = data?.archived ?? [];
  const reportTopics = reportTarget ? reportTopicsForExercise(reportTarget.exercise) : [];

  return (
    <div className="exercise-list-view">
      <header className="exercise-list-view__header">
        <button className="btn-secondary btn-sm" onClick={() => navigate('user-home')}>
          Back
        </button>
        <h2>{label}</h2>
        <div style={{ flex: 1 }} />
        <HelpButton topicId="exercise-library" />
      </header>
      <main className="exercise-list-view__main">
        {shareNotice && (
          <p className={`alert alert--${shareNotice.kind}`}>{shareNotice.text}</p>
        )}
        {data === null && <p className="text-muted">Loading…</p>}
        {data !== null && activeItems.length === 0 && archivedItems.length === 0 && (
          <p className="text-muted">No exercises are currently active.</p>
        )}
        {activeItems.length > 0 && (
          <div className="card-grid">
            {activeItems.map((item) => {
              const title = displayTitle(item);
              const menuItems = menuItemsFor(item, false);
              return (
                <div
                  key={item.exercise.id}
                  className={`card card--active${item.pinned ? ' card--pinned' : ''}`}
                  role="button"
                  onClick={() => openItem(item)}
                >
                  <div className="card__title-row">
                    <h3>{title}</h3>
                    <StateBadge state={item.state} />
                    {hasUnseenDebrief(item) && (
                      <button
                        type="button"
                        className="exercise-badge--debrief"
                        onClick={(e) => {
                          e.stopPropagation();
                          void openDebrief(item);
                        }}
                      >
                        Review suggested
                      </button>
                    )}
                    {item.exercise.created_by_user_id && (
                      <span className="exercise-badge--custom">✦ Custom</span>
                    )}
                    {kind === 'pair_coding' && item.exercise.mode === 'driver' && (
                      <span className="exercise-badge--mode">you code</span>
                    )}
                    {kind === 'pair_coding' && item.exercise.mode === 'navigator' && (
                      <span className="exercise-badge--mode">you guide</span>
                    )}
                    <CardMenu items={menuItems} ariaLabel={`Open menu for ${title}`} />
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
                  const title = displayTitle(item);
                  const menuItems = menuItemsFor(item, true);
                  return (
                    <div
                      key={item.exercise.id}
                      className={`card card--archived${item.pinned ? ' card--pinned' : ''}`}
                      role="button"
                      onClick={() => openItem(item)}
                    >
                      <div className="card__title-row">
                        <h3>{title}</h3>
                        <StateBadge state={item.state} />
                        <span className="badge badge--archived">Archived</span>
                        {item.manager_archived && (
                          <span className="exercise-badge--course-archived">Course archived</span>
                        )}
                        <CardMenu items={menuItems} ariaLabel={`Open menu for ${title}`} />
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
              "{displayTitle(archiveConfirm)}"? They will move to your Archived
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

      {restartConfirm && (
        <div className="modal-overlay" onClick={() => setRestartConfirm(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>Archive the current conversation and start fresh?</p>
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setRestartConfirm(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={() => { void confirmRestart(); }}>
                Restart
              </button>
            </div>
          </div>
        </div>
      )}

      {renameTarget && (
        <div className="modal-overlay" onClick={() => setRenameTarget(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Rename Exercise</h3>
            </div>
            <label className="form-field">
              <span>Exercise name</span>
              <input
                value={renameValue}
                onChange={(e) => {
                  setRenameValue(e.target.value);
                  setRenameError(null);
                }}
                autoFocus
              />
            </label>
            {renameError && <p className="alert alert--error">{renameError}</p>}
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setRenameTarget(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={() => { void saveRename(); }}>
                Save
              </button>
            </div>
          </div>
        </div>
      )}

      {debriefTarget && (
        <div className="modal-overlay" onClick={() => setDebriefTarget(null)}>
          <div className="modal modal--debrief" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Session Debrief</h3>
            </div>
            {debriefData === null && debriefMessage === null && (
              <p className="text-muted">Loading…</p>
            )}
            {debriefMessage && <p className="text-muted">{debriefMessage}</p>}
            {debriefData && debriefData.topics.map((topic) => (
              <section key={topic.topic_uid} className="debrief-topic">
                <h4>{topic.topic_question}</h4>
                {!topic.assessed && <p className="text-muted">Not analyzed yet.</p>}
                {topic.assessed && topic.total_components > 0 && (
                  <p className="debrief-topic__coverage">
                    {topic.covered_components} of {topic.total_components} key ideas covered
                  </p>
                )}
                {topic.assessed && topic.flagged.length === 0 && (
                  <p className="debrief-topic__clear">Nothing flagged — nice work.</p>
                )}
                {topic.flagged.length > 0 && (
                  <ul className="debrief-topic__flags">
                    {topic.flagged.map((flag) => (
                      <li
                        key={`${flag.objective_slug}-${flag.status}`}
                        className={`debrief-flag debrief-flag--${flag.status}`}
                      >
                        {flag.status === 'misconception' ? (
                          <p>
                            <strong>Worth double-checking — {flag.objective_label}:</strong>{' '}
                            {flag.note}
                          </p>
                        ) : (
                          <p>
                            Part of this topic didn't get fully resolved — worth
                            reviewing {flag.objective_label}.
                          </p>
                        )}
                        {flag.material_pointers.length > 0 && (
                          <ul className="debrief-flag__materials">
                            {flag.material_pointers.map((pointer) => (
                              <li key={`${pointer.material_slug}-${pointer.anchor ?? ''}`}>
                                Review: {pointer.anchor ? `§${pointer.anchor} — ` : ''}
                                {pointer.material_title}
                              </li>
                            ))}
                          </ul>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ))}
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setDebriefTarget(null)}>
                Close
              </button>
              {debriefData && (
                <button className="btn-primary" onClick={() => { void discussDebriefWithMentor(); }}>
                  Discuss with my mentor
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {reportTarget && (
        <div className="modal-overlay" onClick={() => setReportTarget(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Report a Problem</h3>
            </div>
            <label className="form-field">
              <span>Title</span>
              <input
                value={reportTitle}
                onChange={(e) => {
                  setReportTitle(e.target.value);
                  setReportError(null);
                }}
                required
              />
            </label>
            {reportTopics.length > 0 && (
              <label className="form-field">
                <span>Topic</span>
                <select
                  value={reportTopicUid}
                  onChange={(e) => setReportTopicUid(e.target.value)}
                >
                  <option value="">General exercise</option>
                  {reportTopics.map((topic) => (
                    <option key={topic.uid} value={topic.uid}>
                      {topic.question}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="form-field">
              <span>Description</span>
              <textarea
                value={reportDescription}
                onChange={(e) => setReportDescription(e.target.value)}
                rows={5}
              />
            </label>
            {reportError && <p className="alert alert--error">{reportError}</p>}
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setReportTarget(null)}>
                Cancel
              </button>
              <button
                className="btn-primary"
                onClick={() => { void sendReport(); }}
                disabled={reportTitle.trim().length === 0}
              >
                Send
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
