import { useCallback, useEffect, useRef, useState } from 'react';
import { ResizeHandle } from '../components/ResizeHandle';
import type { ClientChatMessage, CodeSnapshot, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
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
import { NavigatorCodePanel } from '../components/code/NavigatorCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ExerciseDescriptionModal } from '../components/ExerciseDescriptionModal';
import { SessionResetModal } from '../components/SessionResetModal';
import { ExerciseUpdatedNotice } from '../components/ExerciseUpdatedNotice';
import { ChangelogModal } from '../components/ChangelogModal';
import { useExerciseChangelog } from '../hooks/useExerciseChangelog';
import { useExerciseAbout } from '../hooks/useExerciseAbout';
import { MentorButton } from '../components/mentor/MentorButton';
import { ExerciseDataFileList } from '../components/ExerciseDataFileList';
import { useFilesPanelHeight } from '../hooks/useFilesPanelHeight';
import { MentorModal } from '../components/mentor/MentorModal';
import { PopupTranscriptModal } from '../components/mentor/PopupTranscriptModal';
import { ManagerBanner } from '../components/ManagerBanner';
import { Tooltip } from '../components/Tooltip';
import { PanelToggle } from '../components/PanelToggle';
import { useIsPhone } from '../hooks/useIsPhone';
import { clipTerminalOutputDetailed, outputClippedNotice } from '../lib/messageLimits';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

type Exercise = { id: number; kind: string; title: string; updated_at: string; allow_student_reset: boolean; description?: string | null };

type RouteState = {
  exerciseId?: number;
  topicUid?: string;
  convId?: string;
  exercise?: Exercise & { [key: string]: unknown };
};

type Props = {
  routeState?: RouteState;
};

export function OfficeHoursView({ routeState }: Props) {
  function handleLeave() {
    if (routeState?.exercise?.id != null) {
      navigate('persona-select', { exercise: routeState.exercise });
    } else {
      navigate('user-home');
    }
  }

  // Manager test-drive: the exercise is a private test-draft. Surface a shortcut
  // back to the config form so the manager isn't stranded in the live session.
  const isTest = routeState?.exercise?.testDraftId != null;
  const hasRouteConvId = Boolean(routeState?.convId);
  const loadState: 'ready' | 'no-exercise' = hasRouteConvId ? 'ready' : 'no-exercise';
  const [convId, setConvId] = useState(routeState?.convId ?? '');
  const exerciseIdRef = useRef<number | null>(routeState?.exerciseId ?? null);
  const { changelogOpen, changelog, openChangelog, closeChangelog } =
    useExerciseChangelog(routeState?.exerciseId ?? routeState?.exercise?.id ?? null);
  const topicUidRef = useRef<string | null>(routeState?.topicUid ?? null);
  const [showResetModal, setShowResetModal] = useState(false);
  const [showUpdatedNotice, setShowUpdatedNotice] = useState(false);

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

  const history = useChatHistory({ peerLabel: 'Student' });
  const [historyState, setHistoryState] = useState<{ snapshots: CodeSnapshot[]; index: number }>({ snapshots: [], index: -1 });
  const [selectedMsgTs, setSelectedMsgTs] = useState<string | null>(null);
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const pendingCodeIndexRef = useRef<number | null>(null);
  const pendingTerminalRef = useRef<TerminalLineData[]>([]);
  // Last content actually sent (incl. any terminal-output prefix) so the daily-limit
  // Retry button can resend it verbatim without re-appending the bubble.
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

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) {
          seedFromHistory(msg.messages);
          if (msg.code_history && msg.code_history.length > 0) {
            setHistoryState({ snapshots: msg.code_history, index: msg.code_history.length - 1 });
          }
        }
        break;
      case 'chat_message':
        if (msg.conv_id === convId) {
          appendPeer(msg.sender || 'Student', msg.content, msg.timestamp);
          setCanRetry(false);  // a reply arrived — the message went through
          if (pendingCodeIndexRef.current !== null && msg.timestamp) {
            stampSnapshotTs(pendingCodeIndexRef.current, msg.timestamp);
            pendingCodeIndexRef.current = null;
          }
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === convId) {
          if (msg.reset) resetPeerStream();
          else appendPeerDelta(msg.sender || 'Student', msg.delta);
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
        setHistoryState(prev => {
          const snap: CodeSnapshot = { language: msg.language, content: msg.content, ts: new Date().toISOString() };
          const snapshots = [...prev.snapshots, snap];
          pendingCodeIndexRef.current = snapshots.length - 1;
          return { snapshots, index: snapshots.length - 1 };
        });
        setSelectedMsgTs(null);
        break;
      case 'terminal_output':
        setTermLines((prev) => [...prev, ...msg.lines]);
        pendingTerminalRef.current = [...pendingTerminalRef.current, ...msg.lines];
        setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
        break;
      case 'terminal_clear':
        setTermLines([]);
        setLastRunAt(null);
        break;
      case 'code_clear':
        setHistoryState({ snapshots: [], index: -1 });
        break;
      case 'popup_marker':
        if (msg.conv_id === convId) appendMarker(msg.mentor_conv_id, msg.ts);
        break;
      case 'system':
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
        appendSystem(
          msg.reason === 'spend_limit' ? SPEND_LIMIT_MESSAGE : TOO_FAST_MESSAGE
        );
        // The limit resets with the period; offer a Retry that resends the same
        // message (it re-shows this notice if still over, or sends once reset).
        if (msg.reason === 'spend_limit') setCanRetry(true);
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendPeerDelta, endPeerStream, resetPeerStream, appendSystem, appendMarker, setCanRetry, stampSnapshotTs]);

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
      ...(topicUidRef.current !== null ? { topic_uid: topicUidRef.current } : {}),
    }));
  }, [onOpen, convId, send]);

  const prevStatus = useRef(status);
  useEffect(() => {
    if (prevStatus.current !== 'disconnected' && status === 'disconnected') {
      appendSystem('Connection lost – retrying in 3 s…');
    }
    prevStatus.current = status;
  }, [status, appendSystem]);

  const handleHistoryBack = () =>
    setHistoryState(prev => ({ ...prev, index: Math.max(0, prev.index - 1) }));

  const handleHistoryForward = () =>
    setHistoryState(prev => ({ ...prev, index: Math.min(prev.snapshots.length - 1, prev.index + 1) }));

  const handleMessageClick = useCallback((ts: string) => {
    const idx = snapshotIndexForMessage(historyState.snapshots, ts);
    if (idx < 0) return;
    setHistoryState(prev => ({ ...prev, index: idx }));
    setSelectedMsgTs(ts);
  }, [historyState.snapshots]);

  // Pending run output travels as its own field with its own budget, so it no
  // longer eats into what the student is allowed to type; the server composes it.
  const handleSend = (text: string) => {
    const payload: ClientChatMessage = { type: 'chat_message', conv_id: convId, content: text };
    if (pendingTerminalRef.current.length > 0) {
      const output = clipTerminalOutputDetailed(
        pendingTerminalRef.current.map(l => l.text).join('\n'),
      );
      payload.terminal_output = output.text;
      pendingTerminalRef.current = [];
      // Say so in the student's own chat: otherwise the persona is the only
      // party that knows the output it is reasoning about was cut.
      if (output.omitted > 0) history.appendSystem(outputClippedNotice(output.omitted));
    }
    setCanRetry(false);
    lastSentRef.current = payload;
    history.appendUser(text);
    send(payload);
  };

  // Resend the last message verbatim after a daily-limit rejection — the bubble
  // is already shown, so do not append it again. If still capped, the server
  // replies with another rate_limited (re-showing the notice + Retry).
  const handleRetry = () => {
    if (lastSentRef.current === null) return;
    setCanRetry(false);
    send({ ...lastSentRef.current, is_retry: true });
  };

  const handleClearChat = async () => {
    if (!confirm('Are you sure? Your chat history will be saved and a new session will start.')) return;
    const ex = routeState?.exercise;
    if (!ex) return;
    send({ type: 'archive_session', conv_id: convId });
    const newConvId = await freshConvId('ta_office_hours', ex);
    setConvId(newConvId);
    history.clear();
    setHistoryState({ snapshots: [], index: -1 });
    setSelectedMsgTs(null);
    setTermLines([]);
    pendingTerminalRef.current = [];
    send({
      type: 'join',
      conv_id: newConvId,
      is_popup: false,
      user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}),
      ...(topicUidRef.current !== null ? { topic_uid: topicUidRef.current } : {}),
    });
  };

  const handleClearTerminal = () => setTermLines([]);

  const handleStartNewSession = async () => {
    const ex = routeState?.exercise;
    if (!ex) return;
    const newConvId = await freshConvId('ta_office_hours', ex);
    setConvId(newConvId);
    setShowResetModal(false);
    history.clear();
    setHistoryState({ snapshots: [], index: -1 });
    setSelectedMsgTs(null);
    setTermLines([]);
    pendingTerminalRef.current = [];
    send({
      type: 'join',
      conv_id: newConvId,
      is_popup: false,
      user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}),
      ...(topicUidRef.current !== null ? { topic_uid: topicUidRef.current } : {}),
    });
  };

  const handleLeaveInProgress = () => {
    send({ type: 'end_session', conv_id: convId, status: 'in_progress' });
    handleLeave();
  };

  // Browser Back/Forward leaves the exercise without a confirmation modal,
  // treated as "Still in progress". The router (App.tsx) handles the route
  // change on popstate; this only performs the in-progress session cleanup.
  useLeaveOnBack(() => {
    if (convId) send({ type: 'end_session', conv_id: convId, status: 'in_progress' });
  });

  const handleFinishExercise = () => {
    send({ type: 'end_session', conv_id: convId, status: 'finished' });
    handleLeave();
  };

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
        <MentorModal parentConvId={convId} liveCode={null} onClose={() => setMentorOpen(false)} />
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
            onClick={handleClearChat}
            disabled={routeState?.exercise?.allow_student_reset === false}
            title={routeState?.exercise?.allow_student_reset === false ? 'This option has been turned off for this exercise by the exercise manager.' : undefined}
          >Start Again</button>
        </Tooltip>
        <div style={{ flex: 1 }} />
        <KindIntroButton kind="ta_office_hours" suppressed={showResetModal || isTest} onBusyChange={setKindIntroBusy} />
      </TopBar>
      {showUpdatedNotice && (
        <ExerciseUpdatedNotice
          onWhatChanged={() => { void openChangelog(); }}
          onDismiss={() => setShowUpdatedNotice(false)}
          onRestart={
            routeState?.exercise?.allow_student_reset === false
              ? undefined
              : () => { setShowUpdatedNotice(false); void handleClearChat(); }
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
          <NavigatorCodePanel
            history={historyState.snapshots}
            historyIndex={Math.max(0, historyState.index)}
            onBack={handleHistoryBack}
            onForward={handleHistoryForward}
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
        <ChatPanel convId={convId} entries={history.entries} onSend={handleSend} onRetry={canRetry ? handleRetry : null} onMessageClick={handleMessageClick} selectedTs={selectedMsgTs ?? undefined} onMarkerClick={setViewerPopupConvId} className={isPhone && activePanel !== 'chat' ? 'hidden' : ''} />
      </div>
    </>
  );
}
