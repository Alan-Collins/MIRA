// AI-assisted development: the student holds the specification, the AI does not.
//
// The layout deliberately matches Pair Coding — probe editor and terminal left,
// chat right — because the muscle memory transfers and the exercise is hard
// enough without a new interface. The one addition is the collapsible **code
// surface** above the chat: the tool's own `--help`, which is all the student
// ever sees of what the AI wrote.
//
// Two things this view must *not* do, both of which every other coding view
// does: it never rides the student's editor contents along with a chat message
// (`[CODE CHANGE]`), and never prefixes pending run output (`[TERMINAL
// OUTPUT]`). Everything the AI learns, the student typed on purpose — the probe
// script in particular would show it every edge case the student thought to
// test.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ResizeHandle } from '../components/ResizeHandle';
import type {
  AidevState,
  Language,
  ServerMessage,
  TerminalLine as TerminalLineData,
} from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { useLeaveOnBack } from '../hooks/useLeaveOnBack';
import { freshConvId } from '../lib/convId';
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
import { MentorModal } from '../components/mentor/MentorModal';
import { PopupTranscriptModal } from '../components/mentor/PopupTranscriptModal';
import { ExerciseDataFileList } from '../components/ExerciseDataFileList';
import { useFilesPanelHeight } from '../hooks/useFilesPanelHeight';
import { useRunGate, useInFlightGate, RUN_BACKSTOP_MS, TURN_BACKSTOP_MS } from '../hooks/useRunGate';
import { AidevSurfacePanel } from '../components/aidev/AidevSurfacePanel';
import { AidevCheckPanel } from '../components/aidev/AidevCheckPanel';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

const INTERFACE_CHANGED_MARKER = '[INTERFACE CHANGED]';

/**
 * What an empty probe editor starts with.
 *
 * First users could not tell what language the panel took or what belonged in
 * it — reasonably, since the language is a hardcoded constant and the panel
 * opened blank. The seed answers both where the question is asked, and the
 * sample invocation is the exercise's own contract rather than an invented
 * name, so running it as-is does something real.
 */
function probeSeed(contract: string): string {
  return [
    '# Your test script. This is bash, and the tool is on the PATH.',
    '# Neither this script nor its output is ever shown to the AI.',
    '',
    contract.trim(),
    '',
  ].join('\n');
}

type Exercise = {
  id: number;
  kind: string;
  title: string;
  updated_at: string;
  allow_student_reset: boolean;
  description?: string | null;
};

type RouteState = {
  exerciseId?: number;
  convId?: string;
  exercise?: Exercise & { [key: string]: unknown };
};

type Props = { routeState?: RouteState };

const EMPTY_STATE: AidevState = {
  type: 'aidev_state',
  conv_id: '',
  invocation_contract: '',
  help_text: null,
  tool_exists: false,
  submissions_used: 0,
  submission_limit: 3,
  checks_total: 0,
  checks_failed: 0,
  submitted: false,
  complete: false,
  revealed: [],
  decisions_open: null,
  decisions_total: null,
  revealed_hints: [],
  decisions: [],
  missed_first_time: [],
};

export function AiAssistedDevView({ routeState }: Props) {
  const isTest = routeState?.exercise?.testDraftId != null;
  const hasRouteConvId = Boolean(routeState?.convId);
  const loadState: 'ready' | 'no-exercise' = hasRouteConvId ? 'ready' : 'no-exercise';
  const [convId, setConvId] = useState(routeState?.convId ?? '');
  const exerciseIdRef = useRef<number | null>(routeState?.exerciseId ?? null);
  const { changelogOpen, changelog, openChangelog, closeChangelog } =
    useExerciseChangelog(routeState?.exerciseId ?? routeState?.exercise?.id ?? null);
  const [showResetModal, setShowResetModal] = useState(false);
  const [showUpdatedNotice, setShowUpdatedNotice] = useState(false);
  const [aidev, setAidev] = useState<AidevState>(EMPTY_STATE);
  // Collapsed by default so the chat has room; the "interface changed"
  // breadcrumb is what pulls the student back to it.
  const [surfaceOpen, setSurfaceOpen] = useState(false);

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
  const filesPanel = useFilesPanelHeight(termHeight, setTermHeight);
  // Running is not a message to the persona; the Run button gates on the
  // run already in flight rather than on the conversation's rate limit.
  const { runInFlight, noteRunStarted, noteRunFinished } = useRunGate();
  // Unique to this kind: the persona's *code* is part of the reply, and it is
  // generated after the text the student is already reading. Until the turn
  // closes, the tool in the sandbox is the previous build — so probing it
  // silently tests the old one, and submitting spends budget on the old one.
  const {
    inFlight: turnInFlight,
    noteStarted: noteTurnStarted,
    noteFinished: noteTurnFinished,
  } = useInFlightGate(TURN_BACKSTOP_MS);
  // Submitting is a sandbox run of the hidden checks, so it takes about as long
  // as Run does and shows nothing while it works. Gate it the same way: a second
  // click would spend another submission on the build just checked. Same backstop
  // as a run, for the same reason — the checks obey the exercise's run timeout.
  const {
    inFlight: submitInFlight,
    noteStarted: noteSubmitStarted,
    noteFinished: noteSubmitFinished,
  } = useInFlightGate(RUN_BACKSTOP_MS);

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

  const history = useChatHistory({ peerLabel: 'AI Coder' });
  const [probe, setProbe] = useState('');
  const [probeLanguage] = useState<Language>('bash');
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const lastSentRef = useRef<string | null>(null);
  const probeSeededRef = useRef(false);
  const toolSeenRef = useRef(false);
  const [canRetry, setCanRetry] = useState(false);
  const [viewerPopupConvId, setViewerPopupConvId] = useState<string | null>(null);

  const {
    seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream,
    appendSystem, appendMarker,
  } = history;

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) {
          seedFromHistory(msg.messages.filter(m => m.content.trim() !== ''));
          // The probe script is the student's own work; the server replays it
          // as the code snapshot.
          const last = msg.code_history[msg.code_history.length - 1];
          if (last) setProbe(last.content);
        }
        break;
      case 'chat_message':
        if (msg.conv_id === convId) {
          // A reply short enough never to have streamed arrives whole, with no
          // ChatDone behind it — so this ends the turn too.
          noteTurnFinished();
          appendPeer(msg.sender || 'AI Coder', msg.content, msg.timestamp);
          setCanRetry(false);
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === convId) {
          if (msg.reset) resetPeerStream();
          else appendPeerDelta(msg.sender || 'AI Coder', msg.delta);
          setCanRetry(false);
        }
        break;
      case 'chat_done':
        if (msg.conv_id === convId) {
          // The turn is over only here: the server holds ChatDone back until
          // the whole payload has been parsed and the new tool stored.
          noteTurnFinished();
          endPeerStream(msg.ts);
        }
        break;
      case 'code_update':
        // Only ever the student's own probe script — the AI's code never
        // crosses the socket in this exercise.
        setProbe(msg.content);
        break;
      case 'aidev_state':
        if (msg.conv_id === convId) {
          // Every path out of a submission ends in fresh state — the verdict,
          // or the notice explaining why nothing was spent — so this is what
          // reopens the Submit button.
          noteSubmitFinished();
          setAidev(msg);
          // Seed once, and never over the top of the student's own work: the
          // history snapshot restores a saved probe, and a student who clears
          // the panel meant to clear it.
          if (!probeSeededRef.current && msg.invocation_contract.trim()) {
            probeSeededRef.current = true;
            setProbe(prev => (prev.trim() ? prev : probeSeed(msg.invocation_contract)));
          }
          // The panel is collapsed by default to leave the chat room, so a
          // student had no reason to suspect it held anything. Open it the
          // first time there is something to see; after that the "interface
          // changed" notice is what points them back at it, since reopening a
          // panel they deliberately closed would be worse.
          if (msg.tool_exists && !toolSeenRef.current) {
            toolSeenRef.current = true;
            setSurfaceOpen(true);
          }
        }
        break;
      case 'terminal_output':
        noteRunFinished();
        setTermLines(prev => [...prev, ...msg.lines]);
        setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
        break;
      case 'terminal_clear':
        setTermLines([]);
        setLastRunAt(null);
        break;
      case 'popup_marker':
        if (msg.conv_id === convId) appendMarker(msg.mentor_conv_id, msg.ts);
        break;
      case 'system':
        // A run that fails (setup script, busy runner) answers with a notice
        // and no terminal output, so the gate has to open here too.
        noteRunFinished();
        noteSubmitFinished();
        // Same for a turn that errored before it produced a reply. Releasing on
        // an unrelated notice re-enables the buttons a little early; never
        // releasing strands them for the rest of the session.
        noteTurnFinished();
        if (msg.content === INTERFACE_CHANGED_MARKER) {
          // A silent panel update would leave the student probing an interface
          // that has already moved, so say so in the conversation.
          appendSystem('The AI changed the tool — check the interface panel.');
        } else {
          appendSystem(msg.content);
        }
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
        noteTurnFinished();
        noteSubmitFinished();
        appendSystem(
          msg.reason === 'spend_limit'
            ? SPEND_LIMIT_MESSAGE
            : msg.reason === 'too_fast_run'
            ? 'Please wait a moment before running again.'
            : TOO_FAST_MESSAGE
        );
        if (msg.reason === 'spend_limit') setCanRetry(true);
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream, appendSystem, appendMarker, noteRunFinished, noteTurnFinished, noteSubmitFinished]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const convIdRef = useRef(convId);
  useEffect(() => { convIdRef.current = convId; });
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

  // Note what is absent: no [CODE CHANGE] rider, no [TERMINAL OUTPUT] prefix.
  // The message is exactly what the student typed.
  const handleSend = (text: string) => {
    setCanRetry(false);
    noteTurnStarted();
    lastSentRef.current = text;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content: text });
  };

  const handleRetry = () => {
    if (lastSentRef.current === null) return;
    setCanRetry(false);
    noteTurnStarted();
    send({ type: 'chat_message', conv_id: convId, content: lastSentRef.current, is_retry: true });
  };

  const handleRunProbe = () => {
    if (!probe.trim() || runInFlight || turnInFlight) return;
    noteRunStarted();
    send({
      type: 'run_code',
      conv_id: convId,
      code: { language: probeLanguage, content: probe, args: '' },
    });
  };

  const handleSubmit = () => {
    if (turnInFlight || submitInFlight) return;
    noteSubmitStarted();
    send({ type: 'aidev_submit', conv_id: convId });
  };
  const handleReveal = () => send({ type: 'aidev_reveal', conv_id: convId, target: 'check' });
  const handleRevealHint = () =>
    send({ type: 'aidev_reveal', conv_id: convId, target: 'decision' });
  const handleClearTerminal = () => setTermLines([]);

  const resetLocalSession = (newConvId: string) => {
    setConvId(newConvId);
    history.clear();
    setProbe('');
    setTermLines([]);
    setAidev(EMPTY_STATE);
    send({ type: 'join', conv_id: newConvId, is_popup: false, user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}) });
  };

  const handleStartAgain = async () => {
    if (!confirm('Are you sure? Your current session will be archived and a new session will start.')) return;
    const ex = routeState?.exercise;
    if (!ex) return;
    send({ type: 'archive_session', conv_id: convId });
    resetLocalSession(await freshConvId('ai_assisted_dev', ex));
  };

  const handleStartNewSession = async () => {
    const ex = routeState?.exercise;
    if (!ex) return;
    setShowResetModal(false);
    resetLocalSession(await freshConvId('ai_assisted_dev', ex));
  };

  const navigateToExerciseList = () => navigate('exercise-list', { kind: 'ai_assisted_dev' });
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
          liveCode={{ language: probeLanguage, content: probe }}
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
        <Tooltip
          text={turnInFlight
            ? 'Wait for the AI to finish — the tool is still being rewritten.'
            : 'Run your script. This is unlimited and is not shared with the AI.'}
          placement="below"
        >
          <button
            className="btn-primary"
            onClick={handleRunProbe}
            disabled={runInFlight || turnInFlight}
          >Run</button>
        </Tooltip>
        <div style={{ flex: 1 }} />
        <KindIntroButton kind="ai_assisted_dev" suppressed={showResetModal || isTest} onBusyChange={setKindIntroBusy} />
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
            options={[{ key: 'chat', label: 'Chat' }, { key: 'code', label: 'Script' }, { key: 'terminal', label: 'Terminal' }]}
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
            title="Test script — bash"
            language={probeLanguage}
            value={probe}
            onChange={setProbe}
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
          className="right-col"
          style={{ display: isPhone && activePanel !== 'chat' ? 'none' : 'flex', flexDirection: 'column', flex: 1, minWidth: 0 }}
        >
          <AidevSurfacePanel
            state={aidev}
            open={surfaceOpen}
            onToggle={() => setSurfaceOpen(o => !o)}
          />
          <ChatPanel
            convId={convId}
            entries={history.entries}
            onSend={handleSend}
            onRetry={canRetry ? handleRetry : null}
            onMarkerClick={setViewerPopupConvId}
          />
          <AidevCheckPanel
            state={aidev}
            onSubmit={handleSubmit}
            onReveal={handleReveal}
            onRevealHint={handleRevealHint}
            turnInFlight={turnInFlight}
            submitInFlight={submitInFlight}
          />
        </div>
      </div>
    </>
  );
}
