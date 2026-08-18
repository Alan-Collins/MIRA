import { useCallback, useEffect, useRef, useState } from 'react';
import { ResizeHandle } from '../components/ResizeHandle';
import type { PredictRunState, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { useLeaveOnBack } from '../hooks/useLeaveOnBack';
import { freshConvId } from '../lib/convId';
import { getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { SPEND_LIMIT_MESSAGE, TOO_FAST_MESSAGE } from '../lib/limitMessages';
import { TopBar } from '../components/TopBar';
import { SourceView } from '../components/code/SourceView';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ManagerBanner } from '../components/ManagerBanner';
import { Tooltip } from '../components/Tooltip';
import { PanelToggle } from '../components/PanelToggle';
import { useIsPhone } from '../hooks/useIsPhone';
import { ExerciseDescriptionModal } from '../components/ExerciseDescriptionModal';
import { useExerciseAbout } from '../hooks/useExerciseAbout';
import { KindIntroButton } from '../components/KindIntroButton';
import { MentorButton } from '../components/mentor/MentorButton';
import { MentorModal } from '../components/mentor/MentorModal';
import { useRunGate } from '../hooks/useRunGate';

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

const PREDICTION_RE = /^\[PREDICTION item-[^\]]+\]\s?/;
const isRunOutput = (content: string) => /^\[RUN OUTPUT item-[^\]]+\]/.test(content);
// Server-authored breadcrumb posted when the student presses Next: transcript
// bookkeeping, not something the student said, so it never renders as a bubble.
const isAdvanceMarker = (content: string) => /^\[NEXT item-[^\]]+\]/.test(content);
const stripPrediction = (content: string) => content.replace(PREDICTION_RE, '');
const isCodeChangeMessage = (content: string) => content.startsWith('[CODE CHANGE]');

function predictionMessage(uid: string, text: string): string {
  return `[PREDICTION item-${uid}] ${text.trim()}`;
}

type PredictionPanelProps = {
  index: number;
  total: number;
  question: string;
  onSubmit: (text: string) => void;
};

function PredictionPanel({ index, total, question, onSubmit }: PredictionPanelProps) {
  const [text, setText] = useState('');
  return (
    <div className="diagnosis-panel" role="form" aria-label="prediction">
      <h3 className="diagnosis-panel__title">Snippet {index + 1} of {total} — predict before you run</h3>
      <p className="diagnosis-panel__hint">
        {question || 'What will this output/do when run?'} Commit your best guess — the Run button
        unlocks once you submit, and you can never take a prediction back after the reveal.
      </p>
      <textarea
        className="diagnosis-panel__input"
        aria-label="your prediction"
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={4}
        maxLength={1000}
      />
      <button
        className="btn-primary diagnosis-panel__submit"
        disabled={text.trim() === ''}
        onClick={() => onSubmit(text)}
      >
        Submit prediction
      </button>
    </div>
  );
}

export function PredictRunView({ routeState }: Props) {
  const isTest = routeState?.exercise?.testDraftId != null;
  const hasRouteConvId = Boolean(routeState?.convId);
  const loadState: 'ready' | 'no-exercise' = hasRouteConvId ? 'ready' : 'no-exercise';
  const [convId, setConvId] = useState(routeState?.convId ?? '');
  const exerciseIdRef = useRef<number | null>(routeState?.exerciseId ?? null);
  const [prState, setPrState] = useState<PredictRunState | null>(null);

  const description = routeState?.exercise?.description ?? null;
  // The About window opens itself on a student's first entry to this exercise —
  // the description is usually the brief, and it was too easy to start without it.
  // It queues behind the kind intro (and any entry modal), which is why the `?`
  // button reports whether it is up or still deciding.
  const [kindIntroBusy, setKindIntroBusy] = useState(true);
  const about = useExerciseAbout(
    routeState?.exerciseId ?? routeState?.exercise?.id ?? null,
    description,
    kindIntroBusy,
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

  const history = useChatHistory({ peerLabel: 'Prediction Coach' });
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const lastSentRef = useRef<string | null>(null);
  const [canRetry, setCanRetry] = useState(false);
  // True from the moment we hand the coach a turn until its reply lands. Next is
  // withheld while it is set, so the student is never invited on to the next
  // snippet before the question about this one has appeared.
  const [awaitingCoach, setAwaitingCoach] = useState(false);

  const { seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream, appendSystem } = history;

  // Running is not a message to the persona; the Run button gates on the
  // run already in flight rather than on the conversation's rate limit.
  const { runInFlight, noteRunStarted, noteRunFinished } = useRunGate();

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) {
          const displayable = msg.messages
            .filter(m => !isRunOutput(m.content) && !isCodeChangeMessage(m.content) && !isAdvanceMarker(m.content))
            .map(m => ({ ...m, content: stripPrediction(m.content) }))
            .filter(m => m.content.trim() !== '');
          seedFromHistory(displayable);
        }
        break;
      case 'predict_run_state':
        if (msg.conv_id === convId) setPrState(msg);
        break;
      case 'chat_message':
        if (msg.conv_id === convId) {
          appendPeer(msg.sender || 'Prediction Coach', msg.content, msg.timestamp);
          setCanRetry(false);
          setAwaitingCoach(false);
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === convId) {
          if (msg.reset) resetPeerStream();
          else appendPeerDelta(msg.sender || 'Prediction Coach', msg.delta);
          setCanRetry(false);
        }
        break;
      case 'chat_done':
        if (msg.conv_id === convId) {
          endPeerStream(msg.ts);
          setAwaitingCoach(false);
        }
        break;
      case 'terminal_output':
        noteRunFinished();
        setTermLines((prev) => [...prev, ...msg.lines]);
        setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
        break;
      case 'terminal_clear':
        setTermLines([]);
        setLastRunAt(null);
        break;
      case 'system':
        // A run that fails answers with a notice and no terminal output.
        noteRunFinished();
        appendSystem(msg.content);
        if (msg.retryable) setCanRetry(true);
        // A notice means no coach turn is coming — don't strand the student on a
        // revealed snippet with no way forward.
        setAwaitingCoach(false);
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
        setAwaitingCoach(false);
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream, appendSystem, noteRunFinished]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  useEffect(() => {
    if (!convId) return;
    return onOpen(() => send({
      type: 'join',
      conv_id: convId,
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

  const currentItem = prState?.items.find(i => i.item_uid === prState.current_uid) ?? null;
  const currentIndex = prState && prState.current_uid
    ? prState.items.findIndex(i => i.item_uid === prState.current_uid)
    : -1;
  const predicted = Boolean(prState && prState.current_uid && prState.predicted_uids.includes(prState.current_uid));
  const revealed = Boolean(prState && prState.current_uid && prState.ran_uids.includes(prState.current_uid));
  // Three phases per snippet. The reveal opens the reconciliation beat rather
  // than ending the item, so 'revealed' is where the discussion happens and the
  // student leaves it by pressing Next — never by the run doing it for them.
  const phase: 'predicting' | 'armed' | 'revealed' | null =
    !currentItem ? null : !predicted ? 'predicting' : !revealed ? 'armed' : 'revealed';
  const isLastItem = Boolean(prState && currentIndex === prState.items.length - 1);
  const canAdvance = phase === 'revealed' && !isLastItem && !awaitingCoach;
  const showsCompletion = phase === 'revealed' && isLastItem && Boolean(prState?.complete);
  // The column scrolls as a unit whenever something sits below the chat.
  const panelBelowChat = phase === 'predicting' || canAdvance || showsCompletion;
  const displayItem = currentItem ?? (prState && prState.items.length > 0 ? prState.items[prState.items.length - 1] : null);

  const handleSend = (text: string) => {
    setCanRetry(false);
    setAwaitingCoach(true);
    lastSentRef.current = text;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content: text });
  };

  const handleRetry = () => {
    if (lastSentRef.current === null) return;
    setCanRetry(false);
    send({ type: 'chat_message', conv_id: convId, content: lastSentRef.current, is_retry: true });
  };

  const handleSubmitPrediction = (text: string) => {
    if (!currentItem) return;
    const content = predictionMessage(currentItem.item_uid, text);
    setCanRetry(false);
    setAwaitingCoach(true);
    lastSentRef.current = content;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content });
  };

  const handleRunCode = () => {
    if (phase !== 'armed' || !currentItem || runInFlight) return;
    setAwaitingCoach(true);
    noteRunStarted();
    send({ type: 'run_code', conv_id: convId, code: { language: currentItem.language, content: currentItem.code, args: '' } });
  };

  const handleNextSnippet = () => {
    if (!canAdvance) return;
    setAwaitingCoach(true);
    send({ type: 'predict_run_next', conv_id: convId });
  };

  const handleClearTerminal = () => setTermLines([]);

  const resetLocalSession = (newConvId: string) => {
    setConvId(newConvId);
    history.clear();
    setPrState(null);
    setTermLines([]);
    lastSentRef.current = null;
    send({ type: 'join', conv_id: newConvId, is_popup: false, user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}) });
  };

  const handleStartAgain = async () => {
    if (!confirm('Are you sure? Your current session will be archived and a new session will start.')) return;
    const ex = routeState?.exercise;
    if (!ex) return;
    send({ type: 'archive_session', conv_id: convId });
    const newConvId = await freshConvId('predict_run', ex);
    resetLocalSession(newConvId);
  };

  const navigateToExerciseList = () => navigate('exercise-list', { kind: 'predict_run' });

  const handleLeaveInProgress = () => {
    send({ type: 'end_session', conv_id: convId, status: 'in_progress' });
    navigateToExerciseList();
  };

  const handleFinishExercise = () => {
    send({ type: 'end_session', conv_id: convId, status: 'finished' });
    navigateToExerciseList();
  };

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
          liveCode={displayItem ? { language: displayItem.language, content: displayItem.code } : { language: 'python', content: '' }}
          onClose={() => setMentorOpen(false)}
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
        <Tooltip text="Archive your current session and start fresh for this exercise." placement="below">
          <button
            className="btn-secondary"
            onClick={handleStartAgain}
            disabled={routeState?.exercise?.allow_student_reset === false}
            title={routeState?.exercise?.allow_student_reset === false ? 'This option has been turned off for this exercise by the exercise manager.' : undefined}
          >Start Again</button>
        </Tooltip>
        {phase === 'armed' && (
          <button className="btn-primary" onClick={handleRunCode} disabled={runInFlight}>Run</button>
        )}
        <div style={{ flex: 1 }} />
        <KindIntroButton kind="predict_run" suppressed={isTest} onBusyChange={setKindIntroBusy} />
      </TopBar>
      {isPhone && (
        <div className="phone-panel-bar">
          <PanelToggle
            options={[{ key: 'chat', label: 'Chat' }, { key: 'code', label: 'Snippet' }, { key: 'terminal', label: 'Terminal' }]}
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
          <div className="predict-run-code" style={{ flex: 1, minHeight: 0, overflow: 'auto' }}>
            {displayItem ? (
              <>
                <div className="predict-run-code__header">
                  {currentIndex >= 0
                    ? `Snippet ${currentIndex + 1} of ${prState?.items.length ?? 0}${
                        phase === 'armed' ? ' — predicted, press Run'
                        : phase === 'revealed' ? ' — revealed'
                        : ''}`
                    : `Snippet (${displayItem.language})`}
                </div>
                <SourceView content={displayItem.code} language={displayItem.language === 'none' ? 'plaintext' : displayItem.language} />
              </>
            ) : (
              <div className="predict-run-code__header">Loading snippets…</div>
            )}
          </div>
          <ResizeHandle
            direction="vertical"
            onDragStart={() => { startTermHeightRef.current = termHeight; }}
            onResize={handleVerticalResize}
          />
          <TerminalPanel lines={termLines} lastRunAt={lastRunAt} onClear={handleClearTerminal} style={{ height: termHeight }} />
          <MentorButton onClick={() => setMentorOpen(true)} />
        </div>
        <ResizeHandle
          direction="horizontal"
          onDragStart={() => { startLeftPctRef.current = leftPct; }}
          onResize={handleHorizontalResize}
        />
        <div
          className={`right-col${panelBelowChat ? ' right-col--diagnosis' : ''}`}
          style={{ display: isPhone && activePanel !== 'chat' ? 'none' : 'flex', flexDirection: 'column', flex: 1, minWidth: 0 }}
        >
          <ChatPanel
            convId={convId}
            entries={history.entries}
            onSend={handleSend}
            onRetry={canRetry ? handleRetry : null}
          />
          {phase === 'predicting' && currentItem && (
            <PredictionPanel
              key={currentItem.item_uid}
              index={currentIndex}
              total={prState?.items.length ?? 0}
              question={currentItem.question}
              onSubmit={handleSubmitPrediction}
            />
          )}
          {canAdvance && (
            <div className="diagnosis-panel" role="status">
              <h3 className="diagnosis-panel__title">Snippet {currentIndex + 1} revealed</h3>
              <p className="diagnosis-panel__hint">
                Talk it through with your coach for as long as you like. Move on when you're done —
                you can't come back to this snippet.
              </p>
              <button className="btn-primary diagnosis-panel__submit" onClick={handleNextSnippet}>
                Next snippet
              </button>
            </div>
          )}
          {showsCompletion && (
            <div className="diagnosis-panel" role="status">
              <h3 className="diagnosis-panel__title">You've worked through every snippet 🎉</h3>
              <p className="diagnosis-panel__hint">Wrap up the discussion with your coach, then finish the exercise from the top bar.</p>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
