import { useCallback, useEffect, useState } from 'react';
import { CardMenu, type CardMenuItem } from '../components/CardMenu';
import { ProgressDots, type Completion } from '../components/ProgressDots';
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

export function PersonaSelectView({ exercise }: Props) {
  const topics = exercise.ta_topics?.length ? exercise.ta_topics : [];
  const [topicStates, setTopicStates] = useState<TopicState[]>(exercise.topic_states ?? []);
  const [completions, setCompletions] = useState<Record<string, Completion>>({});
  const [reportTopic, setReportTopic] = useState<TaTopic | null>(null);
  const [reportTitle, setReportTitle] = useState('');
  const [reportDescription, setReportDescription] = useState('');
  const [reportError, setReportError] = useState<string | null>(null);
  const [restartTopic, setRestartTopic] = useState<{ topic: TaTopic; topicIndex: number } | null>(null);
  const [shareNotice, setShareNotice] = useState<ShareNotice | null>(null);
  const [debriefTopic, setDebriefTopic] = useState<TaTopic | null>(null);
  const [debriefData, setDebriefData] = useState<Debrief | null>(null);
  const [debriefMessage, setDebriefMessage] = useState<string | null>(null);
  // Manager "test exercise" mode: the exercise is a private test-draft, topic
  // clicks start numbered test sessions, and student-only card actions are hidden.
  const testDraftId = typeof exercise.testDraftId === 'number' ? exercise.testDraftId : null;
  const names = exercise.persona_names
    ? exercise.persona_names.split('\n').map((n) => n.trim()).filter(Boolean)
    : [];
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

  useEffect(() => {
    void refreshProgress();
    window.addEventListener('focus', refreshProgress);
    return () => window.removeEventListener('focus', refreshProgress);
  }, [refreshProgress]);

  async function handlePersonaClick(topicIndex: number) {
    if (testDraftId !== null) {
      const session = await createTestSession(testDraftId, topicIndex);
      navigate('ta-office-hours', {
        exerciseId: testDraftId,
        topicIndex,
        convId: session.conv_id,
        exercise,
      });
      return;
    }
    const convId = await getOrCreateConvIdForPersona(exercise.id, topicIndex, exercise.updated_at);
    navigate('ta-office-hours', {
      exerciseId: exercise.id,
      topicIndex,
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

  async function shareWithMentor(topic: TaTopic, topicIndex: number) {
    const token = getToken();
    if (!token) return;
    const body: Record<string, string> = { topic_uid: topic.uid };
    const convId = peekConvIdForPersona(exercise.id, topicIndex, exercise.updated_at);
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

  function requestRestart(topic: TaTopic, topicIndex: number) {
    setRestartTopic({ topic, topicIndex });
  }

  async function confirmRestart() {
    if (!restartTopic) return;
    const target = restartTopic;
    setRestartTopic(null);
    const convId = peekConvIdForPersona(exercise.id, target.topicIndex, exercise.updated_at);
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
    await freshConvIdForPersona(exercise.id, target.topicIndex, exercise.updated_at);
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

  function menuItemsFor(topic: TaTopic, topicIndex: number): CardMenuItem[] {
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
      items.push({ label: 'Restart Conversation', onClick: () => requestRestart(topic, topicIndex) });
    }
    items.push({ label: 'Share with my mentor', onClick: () => { void shareWithMentor(topic, topicIndex); } });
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
                      <CardMenu items={menuItemsFor(topic, i)} ariaLabel={`Open menu for ${personaName}`} />
                    </>
                  )}
                </div>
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
