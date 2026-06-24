import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { getToken } from '../../lib/auth';
import { snapshotIndexForMessage } from '../../lib/codeSnapshots';
import type { EvidenceTab } from '../../lib/evidenceLinks';
import { renderMarkdown } from '../../lib/markdown';
import type { CodeSnapshot, TerminalLine as TerminalLineData } from '../../lib/protocol';
import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageBubble } from '../chat/MessageBubble';
import { NavigatorCodePanel } from '../code/NavigatorCodePanel';
import { TerminalPanel } from '../terminal/TerminalPanel';

const API_BASE = import.meta.env.VITE_API_URL ?? '';

interface EvidenceTranscriptMessage {
  role: string;
  content: string;
  ts: string;
}

interface EvidenceCodeSnapshot extends CodeSnapshot {
  args?: string;
}

interface EvidencePayload {
  conv_id: string;
  user_id: string;
  exercise_id: number | null;
  exercise?: { id: number; title: string } | null;
  session_kind: string;
  transcript_messages: EvidenceTranscriptMessage[];
  code_history?: EvidenceCodeSnapshot[];
  highlight_candidates?: string[];
  summary_text: string | null;
}

interface EvidenceRunPayload {
  exit_code: number;
  lines: TerminalLineData[];
}

interface HiddenTestRunPayload {
  id: number;
  run_uid: string;
  exercise: { id: number; title: string | null; slug: string | null };
  user_id: string | null;
  code_snapshot: string;
  test_code: string;
  stdout: string;
  stderr: string;
  exit_code: number;
  status: string;
  created_at: string;
}

interface HiddenTestRunsPayload {
  conv_id: string;
  runs: HiddenTestRunPayload[];
}

interface EvidenceModalProps {
  convId: string;
  userId: string;
  initialTab: EvidenceTab;
  quote?: string;
  onClose: () => void;
  // 'manager' (default) reads the manager analytics endpoints; 'self' reads the
  // student's own-session endpoints so a student can review their own transcript.
  source?: 'manager' | 'self';
}

function evidenceUrls(convId: string, source: 'manager' | 'self') {
  const id = encodeURIComponent(convId);
  if (source === 'self') {
    return {
      evidence: `${API_BASE}/me/conversations/${id}/evidence`,
      runCode: `${API_BASE}/me/conversations/${id}/run-code`,
      hiddenRuns: null as string | null,
    };
  }
  const base = `${API_BASE}/manager/analytics/evidence/${id}`;
  return {
    evidence: base,
    runCode: `${base}/run-code`,
    hiddenRuns: `${base}/hidden-test-runs` as string | null,
  };
}

type EvidenceModalTab = EvidenceTab | 'hidden-tests';

const TAB_LABELS: Record<EvidenceModalTab, string> = {
  transcript: 'Transcript',
  summary: 'Session Summary',
  'hidden-tests': 'Hidden Tests',
};

function normalize(text: string): string {
  return text.toLowerCase().replace(/\s+/g, ' ').trim();
}

function messageSender(role: string, sessionKind: string): { role: 'user' | 'peer'; senderName: string } {
  if (role === 'user') {
    return { role: 'user', senderName: 'Student' };
  }
  if (sessionKind === 'mentor' || sessionKind === 'mentor_standalone') {
    return { role: 'peer', senderName: 'Mentor' };
  }
  if (sessionKind === 'pair_coder') {
    return { role: 'peer', senderName: 'Pair Coder' };
  }
  if (sessionKind === 'broken_code') {
    return { role: 'peer', senderName: 'Debugging Coach' };
  }
  return { role: 'peer', senderName: 'Assistant' };
}

function entriesFromTranscript(messages: EvidenceTranscriptMessage[], sessionKind: string): ChatEntry[] {
  return messages.map((message, index) => {
    const sender = messageSender(message.role, sessionKind);
    return {
      kind: 'chat',
      id: `evidence-${index}-${message.ts}`,
      role: sender.role,
      senderName: sender.senderName,
      text: message.content,
      ts: message.ts,
    };
  });
}

function findHighlightTs(
  messages: EvidenceTranscriptMessage[],
  candidates: string[],
): string | null {
  const normalizedCandidates = candidates.map(normalize).filter(Boolean);
  if (normalizedCandidates.length === 0) return null;
  for (const message of messages) {
    const haystack = normalize(message.content);
    if (normalizedCandidates.some((candidate) => haystack.includes(candidate))) {
      return message.ts;
    }
  }
  return null;
}

function readableSessionKind(kind: string): string {
  if (kind === 'mentor_standalone') return 'Mentor standalone';
  if (kind === 'pair_coder') return 'Pair coding';
  if (kind === 'student') return 'Student exercise';
  if (kind === 'mentor') return 'Mentor';
  return kind;
}

function EvidenceChatTranscript({
  entries,
  highlightedTs,
  onMessageClick,
}: {
  entries: ChatEntry[];
  highlightedTs: string | null;
  onMessageClick?: (ts: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const selected = el.querySelector('.msg-row.selected');
    if (selected instanceof HTMLElement) {
      selected.scrollIntoView?.({ block: 'center' });
    } else {
      el.scrollTop = 0;
    }
  }, [entries, highlightedTs]);

  return (
    <div className="evidence-chat" ref={ref} aria-label="Transcript">
      {entries.length === 0 ? (
        <p>No transcript available.</p>
      ) : (
        entries.map((entry) =>
          entry.kind === 'chat' ? (
            <MessageBubble
              key={entry.id}
              role={entry.role}
              senderName={entry.senderName}
              text={entry.text}
              ts={entry.ts}
              onClick={onMessageClick ? () => onMessageClick(entry.ts) : undefined}
              selected={entry.ts === highlightedTs}
            />
          ) : null,
        )
      )}
    </div>
  );
}

export function EvidenceModal({ convId, userId, initialTab, quote, onClose, source = 'manager' }: EvidenceModalProps) {
  const urls = useMemo(() => evidenceUrls(convId, source), [convId, source]);
  const [activeTab, setActiveTab] = useState<EvidenceModalTab>(initialTab);
  const [payload, setPayload] = useState<EvidencePayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hiddenRuns, setHiddenRuns] = useState<HiddenTestRunPayload[] | null>(null);
  const [hiddenRunsError, setHiddenRunsError] = useState<string | null>(null);
  const [codeIndex, setCodeIndex] = useState(0);
  const [selectedMsgTs, setSelectedMsgTs] = useState<string | null>(null);
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const [runError, setRunError] = useState<string | null>(null);
  const [isRunning, setIsRunning] = useState(false);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [convId, userId, initialTab]);

  useEffect(() => {
    let cancelled = false;
    const token = getToken();

    setPayload(null);
    setError(null);
    setCodeIndex(0);
    setSelectedMsgTs(null);
    setTermLines([]);
    setLastRunAt(null);
    setRunError(null);
    setHiddenRuns(null);
    setHiddenRunsError(null);

    fetch(urls.evidence, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(async (resp) => {
        if (!resp.ok) {
          throw new Error(`Failed to load evidence: ${resp.status}`);
        }
        const data = await resp.json() as EvidencePayload;
        if (!cancelled) {
          setPayload(data);
          setCodeIndex(Math.max(0, (data.code_history?.length ?? 1) - 1));
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError('Failed to load evidence.');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [convId, urls.evidence]);

  useEffect(() => {
    if (
      activeTab !== 'hidden-tests'
      || payload?.session_kind !== 'pair_coder'
      || hiddenRuns !== null
      || urls.hiddenRuns === null
    ) {
      return;
    }
    let cancelled = false;
    const token = getToken();
    setHiddenRunsError(null);

    fetch(urls.hiddenRuns, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(async (resp) => {
        if (!resp.ok) {
          throw new Error(`Failed to load hidden test runs: ${resp.status}`);
        }
        const data = await resp.json() as HiddenTestRunsPayload;
        if (!cancelled) {
          setHiddenRuns(data.runs);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setHiddenRunsError('Failed to load hidden test runs.');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [activeTab, hiddenRuns, payload?.session_kind, urls.hiddenRuns]);

  const entries = useMemo(
    () => entriesFromTranscript(payload?.transcript_messages ?? [], payload?.session_kind ?? ''),
    [payload],
  );
  const highlightedTs = useMemo(() => {
    if (!payload) return null;
    const candidates = [
      ...(quote ? [quote] : []),
      ...(payload.highlight_candidates ?? []),
    ];
    return findHighlightTs(payload.transcript_messages, candidates);
  }, [payload, quote]);

  const codeHistory = payload?.code_history ?? [];
  const canReplayCode = payload?.session_kind === 'student'
    || payload?.session_kind === 'pair_coder'
    || payload?.session_kind === 'broken_code';
  const selectedSnapshot = codeHistory[codeIndex];

  const handleMessageClick = useCallback((ts: string) => {
    const idx = snapshotIndexForMessage(codeHistory, ts);
    if (idx < 0) return;
    setCodeIndex(idx);
    setSelectedMsgTs(ts);
  }, [codeHistory]);
  const tabs = useMemo<EvidenceModalTab[]>(
    () => (payload?.session_kind === 'pair_coder' && urls.hiddenRuns !== null
      ? ['transcript', 'summary', 'hidden-tests']
      : ['transcript', 'summary']),
    [payload?.session_kind, urls.hiddenRuns],
  );

  const handleHistoryBack = () => setCodeIndex((prev) => Math.max(0, prev - 1));
  const handleHistoryForward = () => setCodeIndex((prev) => Math.min(codeHistory.length - 1, prev + 1));

  async function handleRunSnapshot() {
    if (!selectedSnapshot || isRunning) return;
    const token = getToken();
    setIsRunning(true);
    setRunError(null);
    try {
      const resp = await fetch(
        urls.runCode,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify({ snapshot_index: codeIndex }),
        },
      );
      if (!resp.ok) {
        throw new Error(`Failed to run code: ${resp.status}`);
      }
      const data = await resp.json() as EvidenceRunPayload;
      setTermLines(data.lines);
      setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
    } catch {
      setRunError('Failed to run code.');
    } finally {
      setIsRunning(false);
    }
  }

  return (
    <div className="modal-overlay evidence-overlay" onClick={onClose}>
      <div
        className="modal evidence-viewer"
        role="dialog"
        aria-modal="true"
        aria-label="Evidence"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-header evidence-viewer__header">
          <div>
            <h3>Evidence</h3>
            <p>
              {payload ? readableSessionKind(payload.session_kind) : 'Conversation'}{' '}
              <strong>{convId}</strong> for user <strong>{userId}</strong>
              {payload?.exercise ? <> - {payload.exercise.title}</> : null}
            </p>
          </div>
          <button className="btn-icon" aria-label="Close evidence" onClick={onClose}>×</button>
        </div>

        <div className="detail-tabs" role="tablist" aria-label="Evidence tabs">
          {tabs.map((tab) => (
            <button
              key={tab}
              role="tab"
              aria-selected={activeTab === tab}
              className={`detail-tab${activeTab === tab ? ' detail-tab--active' : ''}`}
              onClick={() => setActiveTab(tab)}
            >
              {TAB_LABELS[tab]}
            </button>
          ))}
        </div>

        <div className="evidence-viewer__body">
          {error ? (
            <p className="alert alert--error">{error}</p>
          ) : payload === null ? (
            <p>Loading evidence...</p>
          ) : activeTab === 'transcript' ? (
            canReplayCode ? (
              <div className="evidence-replay">
                <section className="evidence-replay__workspace">
                  <div className="evidence-runbar">
                    <span>
                      {selectedSnapshot
                        ? `${selectedSnapshot.language}${selectedSnapshot.args ? ` ${selectedSnapshot.args}` : ''}`
                        : 'No code snapshots'}
                    </span>
                    <button
                      className="btn-secondary"
                      onClick={handleRunSnapshot}
                      disabled={!selectedSnapshot || isRunning}
                    >
                      {isRunning ? 'Running...' : 'Run'}
                    </button>
                  </div>
                  <NavigatorCodePanel
                    history={codeHistory}
                    historyIndex={codeHistory.length > 0 ? codeIndex : 0}
                    onBack={handleHistoryBack}
                    onForward={handleHistoryForward}
                  />
                  {runError && <p className="alert alert--error">{runError}</p>}
                  <TerminalPanel lines={termLines} lastRunAt={lastRunAt} />
                </section>
                <EvidenceChatTranscript
                  entries={entries}
                  highlightedTs={selectedMsgTs ?? highlightedTs}
                  onMessageClick={handleMessageClick}
                />
              </div>
            ) : (
              <EvidenceChatTranscript entries={entries} highlightedTs={highlightedTs} />
            )
          ) : activeTab === 'summary' ? (
            payload.summary_text ? (
              <article
                className="evidence-markdown"
                dangerouslySetInnerHTML={{ __html: renderMarkdown(payload.summary_text) }}
              />
            ) : (
              <p>No session summary available.</p>
            )
          ) : hiddenRunsError ? (
            <p className="alert alert--error">{hiddenRunsError}</p>
          ) : hiddenRuns === null ? (
            <p>Loading hidden test runs...</p>
          ) : hiddenRuns.length === 0 ? (
            <p>No hidden test runs recorded.</p>
          ) : (
            <article
              className="evidence-markdown"
              aria-label="Hidden test runs"
            >
              {hiddenRuns.map((run) => (
                <section key={run.id}>
                  <h4>{run.status} - exit {run.exit_code}</h4>
                  <p>
                    <strong>{run.exercise.slug ?? run.exercise.title ?? `Exercise ${run.exercise.id}`}</strong>
                    {' '}at {run.created_at}
                  </p>
                  <h5>Code snapshot</h5>
                  <pre><code>{run.code_snapshot}</code></pre>
                  <h5>Hidden test code</h5>
                  <pre><code>{run.test_code}</code></pre>
                  {run.stdout ? (
                    <>
                      <h5>Stdout</h5>
                      <pre><code>{run.stdout}</code></pre>
                    </>
                  ) : null}
                  {run.stderr ? (
                    <>
                      <h5>Stderr</h5>
                      <pre><code>{run.stderr}</code></pre>
                    </>
                  ) : null}
                </section>
              ))}
            </article>
          )}
        </div>
      </div>
    </div>
  );
}
