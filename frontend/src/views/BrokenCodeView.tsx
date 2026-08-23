import { useCallback, useEffect, useRef, useState } from 'react';
import { ResizeHandle } from '../components/ResizeHandle';
import type { ClientChatMessage, CodeSnapshot, Language, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { useLeaveOnBack } from '../hooks/useLeaveOnBack';
import { freshConvId } from '../lib/convId';
import { snapshotIndexForMessage } from '../lib/codeSnapshots';
import { getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { SPEND_LIMIT_MESSAGE, TOO_FAST_MESSAGE } from '../lib/limitMessages';
import { TopBar } from '../components/TopBar';
import { KindIntroButton } from '../components/KindIntroButton';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ManagerBanner } from '../components/ManagerBanner';
import { ExerciseDescriptionModal } from '../components/ExerciseDescriptionModal';
import { SessionResetModal } from '../components/SessionResetModal';
import { ExerciseUpdatedNotice } from '../components/ExerciseUpdatedNotice';
import { ChangelogModal } from '../components/ChangelogModal';
import { useExerciseChangelog } from '../hooks/useExerciseChangelog';
import { useExerciseAbout } from '../hooks/useExerciseAbout';
import { Tooltip } from '../components/Tooltip';
import { PanelToggle } from '../components/PanelToggle';
import { useIsPhone } from '../hooks/useIsPhone';
import { MentorButton } from '../components/mentor/MentorButton';
import { ExerciseDataFileList } from '../components/ExerciseDataFileList';
import { useFilesPanelHeight } from '../hooks/useFilesPanelHeight';
import { MentorModal } from '../components/mentor/MentorModal';
import { PopupTranscriptModal } from '../components/mentor/PopupTranscriptModal';
import { useRunGate } from '../hooks/useRunGate';
import { MAX_CHAT_CODE_CHARS, clipTerminalOutputDetailed, codeTooLongNotice, outputClippedNotice } from '../lib/messageLimits';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

type Exercise = { id: number; kind: string; title: string; updated_at: string; allow_student_reset: boolean; description?: string | null };

type RouteState = {
  exerciseId?: number;
  convId?: string;
  exercise?: Exercise & { [key: string]: unknown };
};

type Props = {
  routeState?: RouteState;
};

const DIAGNOSIS_MARKER = '[DIAGNOSIS]';
const isCodeChangeMessage = (content: string) => content.startsWith('[CODE CHANGE]');
const isDiagnosisMessage = (content: string) => content.startsWith(DIAGNOSIS_MARKER);

function extractCodeChangeText(content: string): string {
  const body = content.slice('[CODE CHANGE]\n'.length);
  const codeStart = body.indexOf('\n\n```');
  return codeStart === -1 ? body : body.slice(0, codeStart);
}

function formatDiagnosis(intent: string, bug: string, fix: string): string {
  return `${DIAGNOSIS_MARKER}\nIntended behavior: ${intent.trim()}\nWhat's wrong: ${bug.trim()}\nProposed fix: ${fix.trim()}`;
}

// Drop the [DIAGNOSIS] marker line for display while keeping the three answers.
function extractDiagnosisText(content: string): string {
  return content.startsWith(`${DIAGNOSIS_MARKER}\n`)
    ? content.slice(DIAGNOSIS_MARKER.length + 1)
    : content.slice(DIAGNOSIS_MARKER.length).replace(/^\s+/, '');
}

type DiagnosisPanelProps = {
  onSubmit: (intent: string, bug: string, fix: string) => void;
};

function DiagnosisPanel({ onSubmit }: DiagnosisPanelProps) {
  const [intent, setIntent] = useState('');
  const [bug, setBug] = useState('');
  const [fix, setFix] = useState('');
  const complete = intent.trim() !== '' && bug.trim() !== '' && fix.trim() !== '';

  return (
    <div className="diagnosis-panel" role="form" aria-label="bug diagnosis">
      <h3 className="diagnosis-panel__title">Diagnose before you edit</h3>
      <p className="diagnosis-panel__hint">
        Read the code on the left, then answer all three questions. The editor and
        Run button unlock once the coach agrees your diagnosis is sound — revise and
        resubmit if it isn't there yet.
      </p>
      <label className="diagnosis-panel__label" htmlFor="diagnosis-intent">
        1. What is this code intended to do?
      </label>
      <textarea
        id="diagnosis-intent"
        className="diagnosis-panel__input"
        value={intent}
        onChange={(e) => setIntent(e.target.value)}
        rows={3}
        maxLength={600}
      />
      <label className="diagnosis-panel__label" htmlFor="diagnosis-bug">
        2. What is wrong with it?
      </label>
      <textarea
        id="diagnosis-bug"
        className="diagnosis-panel__input"
        value={bug}
        onChange={(e) => setBug(e.target.value)}
        rows={3}
        maxLength={600}
      />
      <label className="diagnosis-panel__label" htmlFor="diagnosis-fix">
        3. How would you fix it?
      </label>
      <textarea
        id="diagnosis-fix"
        className="diagnosis-panel__input"
        value={fix}
        onChange={(e) => setFix(e.target.value)}
        rows={3}
        maxLength={600}
      />
      <button
        className="btn-primary diagnosis-panel__submit"
        disabled={!complete}
        onClick={() => onSubmit(intent, bug, fix)}
      >
        Submit diagnosis
      </button>
    </div>
  );
}

export function BrokenCodeView({ routeState }: Props) {
  const isTest = routeState?.exercise?.testDraftId != null;
  const hasRouteConvId = Boolean(routeState?.convId);
  const loadState: 'ready' | 'no-exercise' = hasRouteConvId ? 'ready' : 'no-exercise';
  const [convId, setConvId] = useState(routeState?.convId ?? '');
  const exerciseIdRef = useRef<number | null>(routeState?.exerciseId ?? null);
  const { changelogOpen, changelog, openChangelog, closeChangelog } =
    useExerciseChangelog(routeState?.exerciseId ?? routeState?.exercise?.id ?? null);
  const [showResetModal, setShowResetModal] = useState(false);
  const [showUpdatedNotice, setShowUpdatedNotice] = useState(false);
  const [editorUnlocked, setEditorUnlocked] = useState(false);

  const description = routeState?.exercise?.description ?? null;
  // The About window opens itself on a student's first entry to this exercise —
  // the description is usually the brief, and it was too easy to start without it.
  // It queues behind the kind intro (and any entry modal), which is why the `?`
  // button reports whether it is up or still deciding.
  const [kindIntroBusy, setKindIntroBusy] = useState(true);
  const about = useExerciseAbout(
    routeState?.exerciseId ?? routeState?.exercise?.id ?? null,
    description,
    kindIntroBusy || showResetModal,
  );

  const [leftPct, setLeftPct] = useState(() =>
    Number(localStorage.getItem('mira_layout_left_pct')) || 52
  );
  const [termHeight, setTermHeight] = useState(() =>
    Number(localStorage.getItem('mira_layout_term_px')) || 180
  );
  const containerRef = useRef<HTMLDivElement>(null);
  const startLeftPctRef = useRef(leftPct);
  const startTermHeightRef = useRef(termHeight);
  // The Files panel keeps its own height, trading with the terminal across
  // the border they share.
  const filesPanel = useFilesPanelHeight(termHeight, setTermHeight);

  // On phones the panels stack into one view switched by a top toggle.
  const isPhone = useIsPhone();
  const [activePanel, setActivePanel] = useState<'chat' | 'code' | 'terminal'>('chat');
  const leftColPhoneClass = !isPhone
    ? ''
    : activePanel === 'chat' ? 'hidden'
    : activePanel === 'terminal' ? 'phone-terminal'
    : 'phone-code';

  const handleHorizontalResize = (delta: number) => {
    const containerWidth = containerRef.current?.clientWidth ?? 1;
    const newPct = Math.max(25, Math.min(75, startLeftPctRef.current + (delta / containerWidth) * 100));
    setLeftPct(newPct);
    localStorage.setItem('mira_layout_left_pct', String(newPct));
  };

  const handleVerticalResize = (delta: number) => {
    const newH = Math.max(80, Math.min(window.innerHeight * 0.5, startTermHeightRef.current - delta));
    setTermHeight(newH);
    localStorage.setItem('mira_layout_term_px', String(newH));
  };

  const history = useChatHistory({ peerLabel: 'Debugging Coach' });
  const [codeValue, setCodeValue] = useState('');
  const [codeLanguage, setCodeLanguage] = useState<Language>('python');
  const [historyState, setHistoryState] = useState<{ snapshots: CodeSnapshot[]; index: number }>({ snapshots: [], index: -1 });
  const [selectedMsgTs, setSelectedMsgTs] = useState<string | null>(null);
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const lastSentCodeRef = useRef<string>('');
  const pendingCodeIndexRef = useRef<number | null>(null);
  const pendingTerminalRef = useRef<TerminalLineData[]>([]);
  // Last content sent, for the daily-limit Retry button.
  const lastSentRef = useRef<ClientChatMessage | null>(null);
  const [canRetry, setCanRetry] = useState(false);

  const { seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream, appendSystem, appendMarker } = history;
  const [viewerPopupConvId, setViewerPopupConvId] = useState<string | null>(null);

  // Re-stamp a live snapshot with the server timestamp of the message it belongs
  // to, so message→snapshot resolution stays consistent with reloaded sessions.
  const stampSnapshotTs = useCallback((index: number, ts: string) => {
    setHistoryState(prev => ({
      ...prev,
      snapshots: prev.snapshots.map((s, i) => (i === index ? { ...s, ts } : s)),
    }));
  }, []);

  // Running is not a message to the persona; the Run button gates on the
  // run already in flight rather than on the conversation's rate limit.
  const { runInFlight, noteRunStarted, noteRunFinished } = useRunGate();

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) {
          if (msg.editor_unlocked) setEditorUnlocked(true);
          const displayable = msg.messages
            .map(m => isCodeChangeMessage(m.content) ? { ...m, content: extractCodeChangeText(m.content) } : m)
            .map(m => isDiagnosisMessage(m.content) ? { ...m, content: extractDiagnosisText(m.content) } : m)
            .filter(m => m.content.trim() !== '');
          seedFromHistory(displayable);
          if (msg.code_history.length > 0) {
            setHistoryState({ snapshots: msg.code_history, index: msg.code_history.length - 1 });
          }
        }
        break;
      case 'chat_message':
        if (msg.conv_id === convId) {
          appendPeer(msg.sender || 'Debugging Coach', msg.content, msg.timestamp);
          setCanRetry(false);
          if (pendingCodeIndexRef.current !== null && msg.timestamp) {
            stampSnapshotTs(pendingCodeIndexRef.current, msg.timestamp);
            pendingCodeIndexRef.current = null;
          }
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === convId) {
          if (msg.reset) resetPeerStream();
          else appendPeerDelta(msg.sender || 'Debugging Coach', msg.delta);
          setCanRetry(false);
        }
        break;
      case 'chat_done':
        if (msg.conv_id === convId) {
          endPeerStream(msg.ts);
          if (pendingCodeIndexRef.current !== null && msg.ts) {
            stampSnapshotTs(pendingCodeIndexRef.current, msg.ts);
            pendingCodeIndexRef.current = null;
          }
        }
        break;
      case 'code_update':
        setCodeValue(msg.content);
        setCodeLanguage(msg.language);
        setHistoryState(prev => {
          // On resume the server replays code_history and then re-sends the
          // latest code as a code_update; skip appending when it merely repeats
          // the last snapshot so the replayed history isn't duplicated.
          const last = prev.snapshots[prev.snapshots.length - 1];
          if (last && last.content === msg.content && last.language === msg.language) {
            pendingCodeIndexRef.current = null;
            return { ...prev, index: prev.snapshots.length - 1 };
          }
          const next = [...prev.snapshots, { language: msg.language, content: msg.content, ts: new Date().toISOString() }];
          pendingCodeIndexRef.current = next.length - 1;
          return { snapshots: next, index: next.length - 1 };
        });
        setSelectedMsgTs(null);
        break;
      case 'terminal_output':
        noteRunFinished();
        setTermLines((prev) => [...prev, ...msg.lines]);
        pendingTerminalRef.current = [...pendingTerminalRef.current, ...msg.lines];
        setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
        break;
      case 'terminal_clear':
        setTermLines([]);
        setLastRunAt(null);
        break;
      case 'code_clear':
        setCodeValue('');
        setCodeLanguage('python');
        setHistoryState({ snapshots: [], index: -1 });
        break;
      case 'popup_marker':
        if (msg.conv_id === convId) appendMarker(msg.mentor_conv_id, msg.ts);
        break;
      case 'system':
        // A run that fails answers with a notice and no terminal output.
        noteRunFinished();
        appendSystem(msg.content);
        // A retryable notice (e.g. a transient API connection issue) leaves the
        // just-sent message un-answered — offer Retry to resend it verbatim.
        if (msg.retryable) setCanRetry(true);
        break;
      case 'exercise_reset':
        setShowResetModal(true);
        break;
      case 'exercise_updated':
        // The session was kept: a notice the student may ignore, not an
        // eviction. It will pick up the new exercise at its next join.
        setShowUpdatedNotice(true);
        break;
      case 'rate_limited':
        noteRunFinished();
        appendSystem(
          msg.reason === 'spend_limit'
            ? SPEND_LIMIT_MESSAGE
            : msg.reason === 'too_fast_run'
            ? 'Please wait a moment before running again.'
            : TOO_FAST_MESSAGE
        );
        if (msg.reason === 'spend_limit') setCanRetry(true);
        break;
      case 'editor_unlocked':
        if (msg.conv_id === convId) {
          setEditorUnlocked(true);
          appendSystem('The coach unlocked the editor — make your fix.');
        }
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream, appendSystem, appendMarker, setCanRetry, stampSnapshotTs, noteRunFinished]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const convIdRef = useRef(convId);
  useEffect(() => {
    convIdRef.current = convId;
  });
  useEffect(() => {
    if (!convId) return;
    return onOpen(() => send({
      type: 'join',
      conv_id: convIdRef.current,
      is_popup: false,
      user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}),
    }));
  }, [onOpen, convId, send]);

  const prevStatus = useRef(status);
  useEffect(() => {
    if (prevStatus.current !== 'disconnected' && status === 'disconnected') {
      appendSystem('Connection lost – retrying in 3 s…');
    }
    prevStatus.current = status;
  }, [status, appendSystem]);

  // Text, editor buffer and pending run output travel as separate fields with
  // separate budgets; the server composes them. Returns false to leave the
  // student's text in the box when the turn cannot be sent.
  const handleSend = (text: string): boolean => {
    const attachCode = editorUnlocked && Boolean(codeValue.trim()) && codeValue !== lastSentCodeRef.current;
    if (attachCode && codeValue.length > MAX_CHAT_CODE_CHARS) {
      appendSystem(codeTooLongNotice(codeValue.length));
      return false;
    }
    const payload: ClientChatMessage = { type: 'chat_message', conv_id: convId, content: text };
    if (attachCode) {
      payload.code = codeValue;
      payload.code_language = codeLanguage;
      lastSentCodeRef.current = codeValue;
      const snap: CodeSnapshot = { language: codeLanguage, content: codeValue, ts: new Date().toISOString() };
      setHistoryState(prev => ({
        snapshots: [...prev.snapshots, snap],
        index: prev.snapshots.length,
      }));
    }
    if (pendingTerminalRef.current.length > 0) {
      const output = clipTerminalOutputDetailed(
        pendingTerminalRef.current.map(l => l.text).join('\n'),
      );
      payload.terminal_output = output.text;
      pendingTerminalRef.current = [];
      // Say so in the student's own chat: otherwise the persona is the only
      // party that knows the output it is reasoning about was cut.
      if (output.omitted > 0) appendSystem(outputClippedNotice(output.omitted));
    }
    setCanRetry(false);
    setSelectedMsgTs(null);
    lastSentRef.current = payload;
    history.appendUser(text);
    send(payload);
    return true;
  };

  // Resend the last message verbatim after a daily-limit rejection (bubble is
  // already shown). Re-shows the notice if still capped, or sends once reset.
  const handleRetry = () => {
    if (lastSentRef.current === null) return;
    setCanRetry(false);
    send({ ...lastSentRef.current, is_retry: true });
  };

  const handleSubmitDiagnosis = (intent: string, bug: string, fix: string) => {
    const content = formatDiagnosis(intent, bug, fix);
    const payload: ClientChatMessage = { type: 'chat_message', conv_id: convId, content };
    // Show the answers without the [DIAGNOSIS] marker; send the marked form so
    // the coach still detects the diagnosis. Editor stays locked until the coach
    // unlocks it via the editor_unlocked message.
    setCanRetry(false);
    lastSentRef.current = payload;
    history.appendUser(extractDiagnosisText(content));
    send(payload);
  };

  const handleRunCode = () => {
    if (!codeValue.trim() || runInFlight) return;
    noteRunStarted();
    send({ type: 'run_code', conv_id: convId, code: { language: codeLanguage, content: codeValue, args: '' } });
  };

  const handleClearTerminal = () => setTermLines([]);

  const resetLocalSession = (newConvId: string) => {
    setConvId(newConvId);
    history.clear();
    setCodeValue('');
    setCodeLanguage('python');
    setHistoryState({ snapshots: [], index: -1 });
    setSelectedMsgTs(null);
    setTermLines([]);
    setEditorUnlocked(false);
    lastSentCodeRef.current = '';
    pendingTerminalRef.current = [];
    send({ type: 'join', conv_id: newConvId, is_popup: false, user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}) });
  };

  const handleStartAgain = async () => {
    if (!confirm('Are you sure? Your current session will be archived and a new session will start.')) return;
    const ex = routeState?.exercise;
    if (!ex) return;
    send({ type: 'archive_session', conv_id: convId });
    const newConvId = await freshConvId('broken_code', ex);
    resetLocalSession(newConvId);
  };

  const handleStartNewSession = async () => {
    const ex = routeState?.exercise;
    if (!ex) return;
    const newConvId = await freshConvId('broken_code', ex);
    setShowResetModal(false);
    resetLocalSession(newConvId);
  };

  const isAtCurrent =
    historyState.snapshots.length === 0 ||
    historyState.index === historyState.snapshots.length - 1;
  const handleHistoryBack = () => {
    setHistoryState(prev => ({ ...prev, index: Math.max(0, prev.index - 1) }));
  };
  const handleHistoryForward = () => {
    setHistoryState(prev => ({ ...prev, index: Math.min(prev.snapshots.length - 1, prev.index + 1) }));
  };
  const handleMessageClick = useCallback((ts: string) => {
    const idx = snapshotIndexForMessage(historyState.snapshots, ts);
    if (idx < 0) return;
    setHistoryState(prev => ({ ...prev, index: idx }));
    setSelectedMsgTs(ts);
  }, [historyState.snapshots]);

  const navigateToExerciseList = () => navigate('exercise-list', { kind: 'broken_code' });

  const handleLeaveInProgress = () => {
    send({ type: 'end_session', conv_id: convId, status: 'in_progress' });
    navigateToExerciseList();
  };

  const handleFinishExercise = () => {
    send({ type: 'end_session', conv_id: convId, status: 'finished' });
    navigateToExerciseList();
  };

  // Browser Back/Forward leaves the exercise without a confirmation modal,
  // treated as "Still in progress". The router (App.tsx) handles the route
  // change on popstate; this only performs the in-progress session cleanup.
  useLeaveOnBack(() => {
    if (convId) send({ type: 'end_session', conv_id: convId, status: 'in_progress' });
  });

  const [mentorOpen, setMentorOpen] = useState(false);

  if (loadState === 'no-exercise') return (
    <div className="no-exercise-view">
      <ManagerBanner />
      <TopBar logoLabel="MIRA" logoSuffix="- Mentored Interactive Roleplay Assistant" status={status} onLeave={() => navigate('user-home')} />
      <div className="no-exercise-message">No active exercise. Ask your manager to activate one.</div>
    </div>
  );

  return (
    <>
      <ManagerBanner />
      {mentorOpen && (
        <MentorModal
          parentConvId={convId}
          liveCode={{ language: codeLanguage, content: codeValue }}
          onClose={() => setMentorOpen(false)}
        />
      )}
      {viewerPopupConvId && (
        <PopupTranscriptModal convId={viewerPopupConvId} onClose={() => setViewerPopupConvId(null)} />
      )}
      {showResetModal && (
        <SessionResetModal
          onWhatChanged={() => { void openChangelog(); }}
          onStartFresh={handleStartNewSession}
        />
      )}
      {changelogOpen && (
        <ChangelogModal
          title={routeState?.exercise?.title ?? 'this exercise'}
          entries={changelog.entries}
          unreadIds={changelog.unread_ids}
          timeZone={changelog.timezone}
          onClose={closeChangelog}
        />
      )}
      {about.open && description && (
        <ExerciseDescriptionModal
          description={description}
          onClose={about.close}
        />
      )}
      <TopBar
        logoLabel="MIRA"
        logoSuffix="- Mentored Interactive Roleplay Assistant"
        status={status}
        onLeave={handleLeaveInProgress}
        onEnd={handleFinishExercise}
        onReturnToConfig={isTest ? () => navigate('exercise-config') : undefined}
      >
        {description && (
          <Tooltip text="View a description of this exercise." placement="below">
            <button className="btn-secondary" onClick={about.show}>About</button>
          </Tooltip>
        )}
        <Tooltip text="Archive your current chat and start a fresh session for this exercise." placement="below">
          <button
            className="btn-secondary"
            onClick={handleStartAgain}
            disabled={routeState?.exercise?.allow_student_reset === false}
            title={routeState?.exercise?.allow_student_reset === false ? 'This option has been turned off for this exercise by the exercise manager.' : undefined}
          >Start Again</button>
        </Tooltip>
        {editorUnlocked && (
          <button className="btn-primary" onClick={handleRunCode} disabled={runInFlight}>Run</button>
        )}
        <div style={{ flex: 1 }} />
        <KindIntroButton kind="broken_code" suppressed={showResetModal || isTest} onBusyChange={setKindIntroBusy} />
      </TopBar>
      {showUpdatedNotice && (
        <ExerciseUpdatedNotice
          onWhatChanged={() => { void openChangelog(); }}
          onDismiss={() => setShowUpdatedNotice(false)}
          onRestart={
            routeState?.exercise?.allow_student_reset === false
              ? undefined
              : () => { setShowUpdatedNotice(false); void handleStartAgain(); }
          }
        />
      )}
      {isPhone && (
        <div className="phone-panel-bar">
          <PanelToggle
            options={[{ key: 'chat', label: 'Chat' }, { key: 'code', label: 'Code' }, { key: 'terminal', label: 'Terminal' }]}
            value={activePanel}
            onChange={setActivePanel}
          />
        </div>
      )}
      <div className="main" ref={containerRef}>
        <div
          className={`left-col${leftColPhoneClass ? ' ' + leftColPhoneClass : ''}`}
          style={{ width: `${leftPct}%` }}
        >
          <EditableCodePanel
            language={codeLanguage}
            value={isAtCurrent ? codeValue : (historyState.snapshots[historyState.index]?.content ?? codeValue)}
            onChange={setCodeValue}
            readOnly={!editorUnlocked || !isAtCurrent}
            historyIndex={historyState.index}
            historyLength={historyState.snapshots.length}
            onBack={handleHistoryBack}
            onForward={handleHistoryForward}
            shareBudget={MAX_CHAT_CODE_CHARS}
          />
          <ResizeHandle
            direction="vertical"
            onDragStart={() => { startTermHeightRef.current = termHeight; }}
            onResize={handleVerticalResize}
          />
          <TerminalPanel lines={termLines} lastRunAt={lastRunAt} onClear={handleClearTerminal} style={{ height: termHeight }} />
          <ExerciseDataFileList
            exerciseId={routeState?.exerciseId}
            height={filesPanel.filesHeight}
            onResize={filesPanel.onResize}
            onResizeStart={filesPanel.onDragStart}
          />
          <MentorButton onClick={() => setMentorOpen(true)} />
        </div>
        <ResizeHandle
          direction="horizontal"
          onDragStart={() => { startLeftPctRef.current = leftPct; }}
          onResize={handleHorizontalResize}
        />
        <div
          className={`right-col${!editorUnlocked ? ' right-col--diagnosis' : ''}`}
          style={{ display: isPhone && activePanel !== 'chat' ? 'none' : 'flex', flexDirection: 'column', flex: 1, minWidth: 0 }}
        >
          {/* Chat sits above the diagnosis form; the column scrolls as one unit so a
              short window or phone can scroll down from the chat to the form. */}
          <ChatPanel
            convId={convId}
            entries={history.entries}
            onSend={handleSend}
            onRetry={canRetry ? handleRetry : null}
            onMessageClick={handleMessageClick}
            selectedTs={selectedMsgTs ?? undefined}
            onMarkerClick={setViewerPopupConvId}
          />
          {!editorUnlocked && <DiagnosisPanel onSubmit={handleSubmitDiagnosis} />}
        </div>
      </div>
    </>
  );
}
