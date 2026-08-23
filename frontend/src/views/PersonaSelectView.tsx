import { useCallback, useEffect, useState } from 'react';
import { CardMenu, type CardMenuItem } from '../components/CardMenu';
import { ProgressDots, type Completion } from '../components/ProgressDots';
import { ChangelogBadge, type ChangelogBadgeData } from '../components/ChangelogBadge';
import { ChangelogModal, type ChangelogEntry } from '../components/ChangelogModal';
import { getToken } from '../lib/auth';
import { freshConvIdForPersona, getOrCreateConvIdForPersona, peekConvIdForPersona } from '../lib/convId';
import { navigate } from '../lib/navigate';
import { createTestSession } from '../lib/testExercise';
import { HelpButton } from '../components/HelpButton';
import { DebriefModal } from '../components/DebriefModal';
import { loadDebrief, shareAndStartDiscussion, type Debrief } from '../lib/debrief';
import '../styles/persona-select.css';

type TopicState = { topic_uid: string; status: 'not_started' | 'in_progress' | 'finished' };
type TaTopic = { uid: string; question: string };

type Exercise = {
  id: number;
  kind: string;
  title: string;
  description?: string | null;
  topics: string | null;
  ta_topics?: TaTopic[];
  persona_names: string | null;
  updated_at: string;
  allow_student_reset?: boolean;
  topic_states?: TopicState[];
  [key: string]: unknown;
};

type Props = {
  exercise: Exercise;
};

type ShareNotice = { kind: 'info' | 'error'; text: string };

type TopicProgress = {
  topic_uid: string;
  state: TopicState['status'];
  completion: Completion;
};

type StudentChangelog = {
  timezone: string;
  entries: ChangelogEntry[];
  unread_ids: number[];
};

/**
 * Per-topic badges from a flat entry list.
 *
 * The list is already gated server-side to the topics this student has started,
 * so grouping it here cannot surface an entry they are not allowed to read —
 * which for TA office hours would mean a question they have not been asked yet.
 */
function badgesByTopic(
  changelog: StudentChangelog | null,
): Record<string, ChangelogBadgeData> {
  if (!changelog || !Array.isArray(changelog.entries)) return {};
  const unread = new Set(changelog.unread_ids ?? []);
  const badges: Record<string, ChangelogBadgeData> = {};
  for (const entry of changelog.entries) {
    if (!entry.topic_uid || !unread.has(entry.id)) continue;
    const existing = badges[entry.topic_uid];
    badges[entry.topic_uid] = {
      unread_count: (existing?.unread_count ?? 0) + 1,
      // Entries arrive newest first, so the first one seen for a topic is its
      // latest.
      latest_at: existing?.latest_at ?? entry.created_at,
      sessions_reset: existing?.sessions_reset ?? entry.sessions_reset,
    };
  }
  return badges;
}

export function PersonaSelectView({ exercise }: Props) {
  const topics = exercise.ta_topics?.length ? exercise.ta_topics : [];
  const [topicStates, setTopicStates] = useState<TopicState[]>(exercise.topic_states ?? []);
  const [completions, setCompletions] = useState<Record<string, Completion>>({});
  const [reportTopic, setReportTopic] = useState<TaTopic | null>(null);
  const [reportTitle, setReportTitle] = useState('');
  const [reportDescription, setReportDescription] = useState('');
  const [reportError, setReportError] = useState<string | null>(null);
  const [restartTopic, setRestartTopic] = useState<TaTopic | null>(null);
  const [shareNotice, setShareNotice] = useState<ShareNotice | null>(null);
  const [debriefTopic, setDebriefTopic] = useState<TaTopic | null>(null);
  const [debriefData, setDebriefData] = useState<Debrief | null>(null);
  const [debriefMessage, setDebriefMessage] = useState<string | null>(null);
  const [changelog, setChangelog] = useState<StudentChangelog | null>(null);
  const [changelogTopic, setChangelogTopic] = useState<TaTopic | null>(null);
  // Manager "test exercise" mode: the exercise is a private test-draft, topic
  // clicks start numbered test sessions, and student-only card actions are hidden.
  const testDraftId = typeof exercise.testDraftId === 'number' ? exercise.testDraftId : null;
  const names = exercise.persona_names
    ? exercise.persona_names.split('\n').map((n) => n.trim()).filter(Boolean)
    : [];
  const changelogBadges = badgesByTopic(changelog);
  const timeZone = changelog?.timezone ?? 'UTC';
  const stateByUid = new Map<string, TopicState['status']>(
    topicStates.map((ts) => [ts.topic_uid, ts.status]),
  );

  // The exercise arrives as a snapshot taken when it was launched, and leaving a
  // session returns here with that same object — so a status the student changed
  // in the session just ended would still read as it did before it. The assessed
  // half can only ever arrive this way: it is written after the session, by the
  // summarisation pipeline. Refetching on focus covers the return trip and a
  // verdict that lands while the tab sits open.
  const refreshProgress = useCallback(async () => {
    if (testDraftId !== null) return;
    const token = getToken();
    if (!token) return;
    try {
      const resp = await fetch(`/exercises/${exercise.id}/topic-progress`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) return;
      const items = (await resp.json()) as TopicProgress[];
      if (!Array.isArray(items)) return;
      // Merged onto what we have rather than replacing it: the server is
      // authoritative for the topics it reports, and silent about the rest.
      setTopicStates((prev) => {
        const next = new Map(prev.map((ts) => [ts.topic_uid, ts.status]));
        for (const item of items) next.set(item.topic_uid, item.state);
        return Array.from(next, ([topic_uid, status]) => ({ topic_uid, status }));
      });
      setCompletions((prev) => ({
        ...prev,
        ...Object.fromEntries(items.map((i) => [i.topic_uid, i.completion])),
      }));
    } catch {
      // Keep the snapshot rather than blanking the cards on a failed refresh.
    }
  }, [exercise.id, testDraftId]);

  const refreshChangelog = useCallback(async () => {
    if (testDraftId !== null) return;
    const token = getToken();
    if (!token) return;
    try {
      const resp = await fetch(`/exercises/${exercise.id}/changelog/student`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) return;
      setChangelog((await resp.json()) as StudentChangelog);
    } catch {
      // No badges rather than a broken topic list.
    }
  }, [exercise.id, testDraftId]);

  useEffect(() => {
    void refreshChangelog();
  }, [refreshChangelog]);

  /**
   * Open one topic's changelog and mark *only that topic* read.
   *
   * Scoping the mark-read matters: the entries for a single save are written
   * across several topics at once, so clearing the lot would silence a badge
   * for a topic the student has not opened yet.
   */
  async function openChangelog(topic: TaTopic) {
    const token = getToken();
    if (!token) return;
    setChangelogTopic(topic);
    try {
      await fetch(`/exercises/${exercise.id}/changelog/mark-read`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ topic_uid: topic.uid }),
      });
      await refreshChangelog();
    } catch {
      /* the modal still shows what was already fetched */
    }
  }

  useEffect(() => {
    void refreshProgress();
    window.addEventListener('focus', refreshProgress);
    return () => window.removeEventListener('focus', refreshProgress);
  }, [refreshProgress]);

  async function handlePersonaClick(topicIndex: number) {
    const topicUid = topics[topicIndex]?.uid ?? '';
    if (testDraftId !== null) {
      const session = await createTestSession(testDraftId, topicIndex);
      navigate('ta-office-hours', {
        exerciseId: testDraftId,
        topicUid,
        convId: session.conv_id,
        exercise,
      });
      return;
    }
    const convId = await getOrCreateConvIdForPersona(exercise.id, topicUid);
    navigate('ta-office-hours', {
      exerciseId: exercise.id,
      topicUid,
      convId,
      exercise,
    });
  }

  async function setTopicStatus(topic: TaTopic, status: TopicState['status']) {
    const token = getToken();
    if (!token) return;
    const resp = await fetch(`/exercises/${exercise.id}/student-state`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ topic_uid: topic.uid, status }),
    });
    if (!resp.ok) return;
    setTopicStates((prev) => {
      const next = new Map(prev.map((item) => [item.topic_uid, item.status]));
      next.set(topic.uid, status);
      return Array.from(next, ([topic_uid, value]) => ({ topic_uid, status: value }));
    });
  }

  function requestReport(topic: TaTopic) {
    setReportTopic(topic);
    setReportTitle('');
    setReportDescription('');
    setReportError(null);
  }

  async function sendReport() {
    if (!reportTopic) return;
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = {
      title: reportTitle.trim(),
      topic_uid: reportTopic.uid,
    };
    if (reportDescription.trim()) body.description = reportDescription.trim();
    const resp = await fetch(`/exercises/${exercise.id}/issue-reports`, {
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
    setReportTopic(null);
  }

  function showShareNotice(notice: ShareNotice) {
    setShareNotice(notice);
    window.setTimeout(() => setShareNotice(null), 4000);
  }

  async function shareWithMentor(topic: TaTopic) {
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = { topic_uid: topic.uid };
    const convId = peekConvIdForPersona(exercise.id, topic.uid);
    if (convId) body.conv_id = convId;
    try {
      const resp = await fetch(`/exercises/${exercise.id}/share-with-mentor`, {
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

  function requestRestart(topic: TaTopic) {
    setRestartTopic(topic);
  }

  async function confirmRestart() {
    if (!restartTopic) return;
    const target = restartTopic;
    setRestartTopic(null);
    const convId = peekConvIdForPersona(exercise.id, target.uid);
    if (!convId) return;
    const token = getToken();
    if (!token) return;
    const resp = await fetch(`/exercises/${exercise.id}/restart`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ conv_id: convId }),
    });
    if (!resp.ok) return;
    await freshConvIdForPersona(exercise.id, target.uid);
  }

  async function openDebrief(topic: TaTopic) {
    setDebriefTopic(topic);
    setDebriefData(null);
    setDebriefMessage(null);
    const { data, message } = await loadDebrief(exercise.id);
    setDebriefData(data);
    setDebriefMessage(message);
  }

  async function discussTopicWithMentor(topic: TaTopic) {
    if (!debriefData) return;
    const topicData = debriefData.topics.find((t) => t.topic_uid === topic.uid);
    if (!topicData) {
      setDebriefTopic(null);
      return;
    }
    try {
      const convId = await shareAndStartDiscussion(exercise.id, [topicData]);
      setDebriefTopic(null);
      navigate('mentor-standalone', convId ? { convId } : undefined);
    } catch {
      setDebriefTopic(null);
      showShareNotice({ kind: 'error', text: 'Could not share with your mentor.' });
    }
  }

  function menuItemsFor(topic: TaTopic): CardMenuItem[] {
    const items: CardMenuItem[] = [
      {
        label: 'Set Status',
        children: [
          { label: 'Not Started', onClick: () => { void setTopicStatus(topic, 'not_started'); } },
          { label: 'In Progress', onClick: () => { void setTopicStatus(topic, 'in_progress'); } },
          { label: 'Finished', onClick: () => { void setTopicStatus(topic, 'finished'); } },
        ],
      },
    ];
    items.push({ label: 'Session Debrief', onClick: () => { void openDebrief(topic); } });
    if (exercise.allow_student_reset !== false) {
      items.push({ label: 'Restart Conversation', onClick: () => requestRestart(topic) });
    }
    items.push({ label: 'Share with my mentor', onClick: () => { void shareWithMentor(topic); } });
    items.push({ label: 'What changed', onClick: () => { void openChangelog(topic); } });
    items.push({ label: 'Report a Problem', onClick: () => requestReport(topic) });
    return items;
  }

  return (
    <div className="persona-select-view">
      <header className="persona-select-view__header">
        <h2>{exercise.title}</h2>
        <div style={{ flex: 1 }} />
        {testDraftId !== null && (
          <button
            className="btn-secondary return-to-config-btn"
            onClick={() => navigate('exercise-config')}
          >
            Return to exercise configuration
          </button>
        )}
        <HelpButton topicId="exercise-library" />
      </header>
      <main className="persona-select-view__main">
        {shareNotice && (
          <p className={`alert alert--${shareNotice.kind}`}>{shareNotice.text}</p>
        )}
        <div className="card-grid">
          {topics.map((topic, i) => {
            const status = stateByUid.get(topic.uid) ?? 'not_started';
            const personaName = names[i] ?? `Student ${i + 1}`;
            return (
              <div
                key={topic.uid}
                className="card card--active"
                role="button"
                onClick={() => handlePersonaClick(i)}
              >
                <div className="card__title-row">
                  <p className="persona-card__name">{personaName}</p>
                  {/* The same pair the exercise card above carries, meaning the
                      same two things — a manager test-drive has neither. */}
                  {testDraftId === null && (
                    <>
                      <ProgressDots state={status} completion={completions[topic.uid]} />
                      <CardMenu items={menuItemsFor(topic)} ariaLabel={`Open menu for ${personaName}`} />
                    </>
                  )}
                </div>
                {/* A topic badge appears only when *this* topic changed: a badge
                    on the topics the manager did not touch would assert
                    something false. */}
                {testDraftId === null && changelogBadges[topic.uid] && (
                  <div className="card__badge-row">
                    <ChangelogBadge
                      badge={changelogBadges[topic.uid]!}
                      timeZone={timeZone}
                      label={personaName}
                      onClick={() => { void openChangelog(topic); }}
                    />
                  </div>
                )}
                {/* The AI's opening question is intentionally not shown on the card —
                    revealing it pre-empts the office-hours interaction. */}
                {exercise.description && <p className="persona-card__description">{exercise.description}</p>}
              </div>
            );
          })}
        </div>
      </main>

      {reportTopic && (
        <div className="modal-overlay" onClick={() => setReportTopic(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Report a Problem</h3>
            </div>
            <label className="form-field">
              <span>Topic</span>
              <input value={reportTopic.question} disabled readOnly />
            </label>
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
              <button className="btn-secondary" onClick={() => setReportTopic(null)}>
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

      {changelogTopic && (
        <ChangelogModal
          title={
            names[topics.findIndex((t) => t.uid === changelogTopic.uid)] ?? exercise.title
          }
          entries={(changelog?.entries ?? []).filter(
            (e) => e.topic_uid === changelogTopic.uid || e.topic_uid === '',
          )}
          unreadIds={changelog?.unread_ids ?? []}
          timeZone={timeZone}
          onClose={() => setChangelogTopic(null)}
        />
      )}
      {restartTopic && (
        <div className="modal-overlay" onClick={() => setRestartTopic(null)}>
          <div className="modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <p>Archive the current conversation and start fresh?</p>
            <div className="modal-actions">
              <button className="btn-secondary" onClick={() => setRestartTopic(null)}>
                Cancel
              </button>
              <button className="btn-primary" onClick={() => { void confirmRestart(); }}>
                Restart
              </button>
            </div>
          </div>
        </div>
      )}

      {debriefTopic && (
        <DebriefModal
          debrief={debriefData
            ? { ...debriefData, topics: debriefData.topics.filter((t) => t.topic_uid === debriefTopic.uid) }
            : null}
          message={debriefMessage}
          onClose={() => setDebriefTopic(null)}
          onDiscuss={() => { void discussTopicWithMentor(debriefTopic); }}
        />
      )}
    </div>
  );
}
