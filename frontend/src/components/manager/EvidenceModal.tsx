import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useBackdropClose } from '../../hooks/useBackdropClose';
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

/** One snippet a `predict_run` student opened, with the reveal they were shown.
 *  `output` is null for a snippet they reached but never ran. */
interface EvidencePredictRunItem {
  item_uid: string;
  language: string;
  code: string;
  question: string;
  ts: string;
  output: string | null;
}

/** One experiment from an `ai_assisted_dev` session, with what it printed. */
interface EvidenceProbeRun {
  seq: number;
  script: string;
  args: string;
  exit_code: number;
  stdout: string;
  stderr: string;
  created_at: string;
}

interface EvidencePayload {
  conv_id: string;
  user_id: string;
  exercise_id: number | null;
  exercise?: { id: number; title: string } | null;
  session_kind: string;
  transcript_messages: EvidenceTranscriptMessage[];
  code_history?: EvidenceCodeSnapshot[];
  probe_runs?: EvidenceProbeRun[];
  predict_run_items?: EvidencePredictRunItem[];
  /** Manager-scoped only — see `get_evidence(privileged=)` on the backend. */
  tool_versions?: EvidenceToolVersion[];
  decision_timeline?: EvidenceDecisionTurn[];
  highlight_candidates?: string[];
  summary_text: string | null;
}

interface EvidenceToolVersion {
  ts: string;
  language: string;
  content: string;
}

interface EvidenceDecisionEntry {
  point_uid: string;
  reading?: string;
  pinned_by_student?: boolean;
}

interface EvidenceDecisionTurn {
  ts: string;
  entries: EvidenceDecisionEntry[];
  open_uids: string[];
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

/** Where this transcript sits in the set the modal was opened from.
 *
 *  A count cell ("7 mastered") stands for seven students, and reading the
 *  evidence behind the number means reading several of them. The modal stays
 *  dumb — the owner advances its own target and re-renders — so the existing
 *  identity-key reset does the refetch with no extra machinery. */
export interface EvidencePager {
  /** 1-based, for display. */
  position: number;
  total: number;
  /** Who this one is, shown beside the position. */
  label?: string | null;
  /** What the set is — the roster's own title, and the way back to it. */
  title?: string | null;
  onPrev: () => void;
  onNext: () => void;
  onBackToList?: () => void;
}

interface EvidenceModalProps {
  convId: string;
  userId: string;
  initialTab: EvidenceTab;
  quote?: string;
  pager?: EvidencePager;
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

type EvidenceModalTab = EvidenceTab | 'hidden-tests' | 'tool';

const TAB_LABELS: Record<EvidenceModalTab, string> = {
  transcript: 'Transcript',
  summary: 'Session Summary',
  'hidden-tests': 'Hidden Tests',
  tool: 'Tool & Decisions',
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

// The server has already reduced a student turn to what they typed, dropping
// the `[CODE CHANGE]` fence and `[TERMINAL OUTPUT]` block that the code and
// terminal panes beside this transcript replay anyway. A code change sent
// without commentary is left empty by that, and an empty bubble says nothing.
function entriesFromTranscript(messages: EvidenceTranscriptMessage[], sessionKind: string): ChatEntry[] {
  return messages.filter((message) => message.content.trim() !== '').map((message, index) => {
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
  if (kind === 'ai_assisted_dev') return 'AI-assisted development';
  if (kind === 'predict_run') return 'Predict & run';
  if (kind === 'broken_code') return 'Broken code';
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

export function EvidenceModal({ convId, userId, initialTab, quote, pager, onClose, source = 'manager' }: EvidenceModalProps) {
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

  // Reset per-session UI state when the modal is pointed at a different session
  // or a different initial tab. Adjusting state during render is React's
  // recommended alternative to a setState-in-effect for prop-driven resets.
  const identityKey = `${convId} ${userId} ${initialTab}`;
  const [prevIdentityKey, setPrevIdentityKey] = useState(identityKey);
  if (identityKey !== prevIdentityKey) {
    setPrevIdentityKey(identityKey);
    setActiveTab(initialTab);
  }

  const evidenceKey = `${convId} ${urls.evidence}`;
  const [prevEvidenceKey, setPrevEvidenceKey] = useState(evidenceKey);
  if (evidenceKey !== prevEvidenceKey) {
    setPrevEvidenceKey(evidenceKey);
    setPayload(null);
    setError(null);
    setCodeIndex(0);
    setSelectedMsgTs(null);
    setTermLines([]);
    setLastRunAt(null);
    setRunError(null);
    setHiddenRuns(null);
    setHiddenRunsError(null);
  }

  useEffect(() => {
    let cancelled = false;
    const token = getToken();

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
          // Open on the last entry — where the session got to. For
          // ai_assisted_dev the replay is the probe runs and for predict_run the
          // snippets, with `code_history` empty in both, so the count has to
          // come from whichever the pane shows.
          const replayLength = data.probe_runs?.length
            || data.predict_run_items?.length
            || data.code_history?.length
            || 1;
          setCodeIndex(Math.max(0, replayLength - 1));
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
          setHiddenRunsError(null);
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

  // An ai_assisted_dev session has no code history — the AI's source never
  // reaches this view — but it does have the student's probe runs, which are
  // the bulk of what they did. They replay through the same pane, keyed on the
  // run's own timestamp so clicking a message still rewinds to the right one.
  const probeRuns = useMemo(() => payload?.probe_runs ?? [], [payload]);
  const isProbeReplay = payload?.session_kind === 'ai_assisted_dev' && probeRuns.length > 0;

  // A predict_run session replays the same way for the opposite reason: the code
  // is the exercise's, not the student's, so there are no snapshots to show. The
  // pane walks the snippets the student opened, each with the reveal they were
  // shown at the time — the transcript alone would have the coach reconciling a
  // prediction against output the reader cannot see.
  const predictItems = useMemo(() => payload?.predict_run_items ?? [], [payload]);
  const isPredictReplay = payload?.session_kind === 'predict_run' && predictItems.length > 0;

  const codeHistory = useMemo<EvidenceCodeSnapshot[]>(
    () => {
      if (isProbeReplay) {
        return probeRuns.map((run) => ({
          language: 'bash' as const,
          content: run.script,
          ts: run.created_at,
          args: run.args,
        }));
      }
      if (isPredictReplay) {
        return predictItems.map((item) => ({
          language: item.language === 'bash' ? 'bash' as const : 'python' as const,
          content: item.code,
          ts: item.ts,
        }));
      }
      return payload?.code_history ?? [];
    },
    [isProbeReplay, probeRuns, isPredictReplay, predictItems, payload],
  );
  const canReplayCode = payload?.session_kind === 'student'
    || payload?.session_kind === 'pair_coder'
    || payload?.session_kind === 'broken_code'
    || isProbeReplay
    || isPredictReplay;
  // Neither replay offers a Run button: re-running would print something other
  // than what the student saw — the aidev sandbox never installs the AI's tool,
  // and a predict_run snippet's whole point can be the traceback it produced.
  const isRecordedReplay = isProbeReplay || isPredictReplay;
  const selectedSnapshot = codeHistory[codeIndex];
  const selectedProbe = isProbeReplay ? probeRuns[codeIndex] : undefined;
  const selectedPredictItem = isPredictReplay ? predictItems[codeIndex] : undefined;
  // The recorded output, not a fresh run: the replay sandbox never installs the
  // AI's tool, so re-running a probe could only print "command not found".
  const probeLines = useMemo<TerminalLineData[]>(() => {
    if (!selectedProbe) return [];
    return [
      ...(selectedProbe.stdout
        ? [{ stream: 'stdout' as const, text: selectedProbe.stdout }] : []),
      ...(selectedProbe.stderr
        ? [{ stream: 'stderr' as const, text: selectedProbe.stderr }] : []),
    ];
  }, [selectedProbe]);

  // The reveal as recorded. The stored breadcrumb flattened stdout and stderr
  // into one blob, so the split is not recoverable — the command line above it
  // is, and it is what made the output legible as a run in the first place.
  const predictLines = useMemo<TerminalLineData[]>(() => {
    if (!selectedPredictItem || selectedPredictItem.output === null) return [];
    const interpreter = selectedPredictItem.language === 'bash' ? 'bash' : 'python3';
    const filename = selectedPredictItem.language === 'bash' ? 'snippet.sh' : 'snippet.py';
    return [
      { stream: 'stdin' as const, text: `${interpreter} ${filename}` },
      { stream: 'stdout' as const, text: selectedPredictItem.output },
    ];
  }, [selectedPredictItem]);

  const handleMessageClick = useCallback((ts: string) => {
    const idx = snapshotIndexForMessage(codeHistory, ts);
    if (idx < 0) return;
    setCodeIndex(idx);
    setSelectedMsgTs(ts);
  }, [codeHistory]);
  // The tool tab is manager-only twice over: the payload carries these fields
  // only for a privileged caller, and `source` gates the tab itself. A student
  // reviewing their own session must never reach the source — they can
  // re-attempt the exercise.
  const toolVersions = useMemo(() => payload?.tool_versions ?? [], [payload]);
  const decisionTimeline = useMemo(() => payload?.decision_timeline ?? [], [payload]);
  const showToolTab = source === 'manager'
    && (toolVersions.length > 0 || decisionTimeline.length > 0);
  const tabs = useMemo<EvidenceModalTab[]>(
    () => [
      'transcript' as const,
      'summary' as const,
      ...(payload?.session_kind === 'pair_coder' && urls.hiddenRuns !== null
        ? ['hidden-tests' as const] : []),
      ...(showToolTab ? ['tool' as const] : []),
    ],
    [payload?.session_kind, urls.hiddenRuns, showToolTab],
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

  // Close on a genuine backdrop click only; a corner-resize drag must not
  // dismiss the modal. See useBackdropClose.
  const backdrop = useBackdropClose(onClose);

  return (
    <div className="modal-overlay evidence-overlay" {...backdrop}>
      <div
        className="modal evidence-viewer"
        role="dialog"
        aria-modal="true"
        aria-label="Evidence"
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
          {pager && (
            <div className="evidence-pager">
              {pager.title && pager.onBackToList && (
                <button
                  className="btn-secondary btn-small evidence-pager__set"
                  onClick={pager.onBackToList}
                >
                  ← {pager.title}
                </button>
              )}
              <button
                className="btn-icon"
                aria-label="Previous student"
                onClick={pager.onPrev}
                disabled={pager.position <= 1}
              >
                ‹
              </button>
              <span className="evidence-pager__position">
                <span className="evidence-pager__count">
                  {pager.position} of {pager.total}
                </span>
                {pager.label && <span className="evidence-pager__label">{pager.label}</span>}
              </span>
              <button
                className="btn-icon"
                aria-label="Next student"
                onClick={pager.onNext}
                disabled={pager.position >= pager.total}
              >
                ›
              </button>
            </div>
          )}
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
                      {selectedProbe
                        ? `Probe ${selectedProbe.seq} of ${probeRuns.length} — exit ${selectedProbe.exit_code}`
                        : selectedPredictItem
                        ? `Snippet ${codeIndex + 1} of ${predictItems.length}${selectedPredictItem.question ? ` — ${selectedPredictItem.question}` : ''}`
                        : selectedSnapshot
                        ? `${selectedSnapshot.language}${selectedSnapshot.args ? ` ${selectedSnapshot.args}` : ''}`
                        : 'No code snapshots'}
                    </span>
                    {!isRecordedReplay && (
                      <button
                        className="btn-secondary"
                        onClick={handleRunSnapshot}
                        disabled={!selectedSnapshot || isRunning}
                      >
                        {isRunning ? 'Running...' : 'Run'}
                      </button>
                    )}
                  </div>
                  <NavigatorCodePanel
                    history={codeHistory}
                    historyIndex={codeHistory.length > 0 ? codeIndex : 0}
                    onBack={handleHistoryBack}
                    onForward={handleHistoryForward}
                    preferSource={isRecordedReplay}
                    // Never "solution.sh" here: the one thing this exercise
                    // withholds is the solution, and the panel holds the
                    // student's own probe. A predict_run snippet is not the
                    // student's work either — it is the thing they predicted.
                    filename={
                      isProbeReplay
                        ? 'probe.sh'
                        : isPredictReplay
                        ? (selectedPredictItem?.language === 'bash' ? 'snippet.sh' : 'snippet.py')
                        : undefined
                    }
                  />
                  {runError && <p className="alert alert--error">{runError}</p>}
                  <TerminalPanel
                    lines={
                      isProbeReplay ? probeLines : isPredictReplay ? predictLines : termLines
                    }
                    lastRunAt={isRecordedReplay ? null : lastRunAt}
                  />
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
          ) : activeTab === 'tool' ? (
            <article className="evidence-markdown" aria-label="Tool and decisions">
              <h4>What the AI wrote</h4>
              <p>
                The student never saw any of this — they characterised the tool
                by running it. {toolVersions.length} version(s).
              </p>
              {toolVersions.map((version) => (
                <section key={version.ts}>
                  <h5>{version.ts}</h5>
                  <pre><code>{version.content}</code></pre>
                </section>
              ))}
              <h4>Decision points, turn by turn</h4>
              <p>
                Each turn's record of what the persona had settled. A point stops
                being open on the turn the student's instructions finally covered it.
              </p>
              {decisionTimeline.map((turn) => (
                <section key={turn.ts}>
                  <h5>
                    {turn.ts} — {turn.open_uids.length === 0
                      ? 'all pinned'
                      : `${turn.open_uids.length} of ${turn.entries.length} still open`}
                  </h5>
                  <ul>
                    {turn.entries.map((entry) => (
                      <li key={entry.point_uid}>
                        <strong>{entry.point_uid}</strong>{' '}
                        {entry.pinned_by_student ? '(pinned)' : '(AI decided)'}:{' '}
                        {entry.reading}
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </article>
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
