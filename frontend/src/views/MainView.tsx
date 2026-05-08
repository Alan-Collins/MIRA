import { useCallback, useEffect, useRef, useState } from 'react';
import { ResizeHandle } from '../components/ResizeHandle';
import type { CodeSnapshot, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { getOrCreateConvId, freshConvId, exerciseWasUpdatedSinceLastSession, getMentorConvId } from '../lib/convId';
import { getToken, getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { NavigatorCodePanel } from '../components/code/NavigatorCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { MentorButton } from '../components/mentor/MentorButton';
import { ManagerBanner } from '../components/ManagerBanner';
import { Tooltip } from '../components/Tooltip';

const WS_URL = import.meta.env.VITE_WS_URL ?? `ws://${window.location.hostname}:8765/ws`;

type Exercise = { id: number; kind: string; title: string; updated_at: string; allow_student_reset: boolean; description?: string | null };

type RouteState = {
  exerciseId?: number;
  topicIndex?: number;
  convId?: string;
  exercise?: { allow_student_reset?: boolean; id?: number; description?: string | null; [key: string]: unknown };
};

type Props = {
  routeState?: RouteState;
};

async function fetchActiveExercise(): Promise<Exercise | null> {
  const token = getToken();
  const resp = await fetch('/exercises/active?kind=ta_office_hours', {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!resp.ok) return null;
  return resp.json();
}

export function MainView({ routeState }: Props) {
  function handleLeave() {
    if (routeState?.exercise?.id != null) {
      navigate('persona-select', { exercise: routeState.exercise });
    } else {
      navigate('user-home');
    }
  }

  const hasRouteConvId = Boolean(routeState?.convId);
  const [loadState, setLoadState] = useState<'loading' | 'ready' | 'no-exercise'>(
    hasRouteConvId ? 'ready' : 'loading'
  );
  const [activeExercise, setExercise] = useState<Exercise | null>(null);
  const [convId, setConvId] = useState(routeState?.convId ?? '');
  const exerciseIdRef = useRef<number | null>(routeState?.exerciseId ?? null);
  const topicIndexRef = useRef<number | null>(routeState?.topicIndex ?? null);
  const [showUpdateBanner, setShowUpdateBanner] = useState(false);
  const [showResetModal, setShowResetModal] = useState(false);
  const [showDescriptionModal, setShowDescriptionModal] = useState(false);

  const description = routeState?.exercise?.description ?? activeExercise?.description ?? null;

  const [leftPct, setLeftPct] = useState(() =>
    Number(localStorage.getItem('mira_layout_left_pct')) || 52
  );
  const [termHeight, setTermHeight] = useState(() =>
    Number(localStorage.getItem('mira_layout_term_px')) || 180
  );
  const containerRef = useRef<HTMLDivElement>(null);
  const startLeftPctRef = useRef(leftPct);
  const startTermHeightRef = useRef(termHeight);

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
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const pendingTerminalRef = useRef<TerminalLineData[]>([]);

  useEffect(() => {
    if (hasRouteConvId) return;
    fetchActiveExercise().then(async (ex) => {
      if (!ex) { setLoadState('no-exercise'); return; }
      const wasUpdated = exerciseWasUpdatedSinceLastSession('ta_office_hours', ex);
      const cid = await getOrCreateConvId('ta_office_hours', ex);
      setConvId(cid);
      setExercise(ex);
      if (wasUpdated) setShowUpdateBanner(true);
      setLoadState('ready');
    }).catch(() => setLoadState('no-exercise'));
  }, [hasRouteConvId]);

  const { seedFromHistory, appendPeer, appendSystem } = history;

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
        if (msg.conv_id === convId) appendPeer(msg.sender || 'Student', msg.content, msg.timestamp);
        break;
      case 'code_update':
        setHistoryState(prev => {
          const snap: CodeSnapshot = { language: msg.language, content: msg.content, ts: new Date().toISOString() };
          const snapshots = [...prev.snapshots, snap];
          return { snapshots, index: snapshots.length - 1 };
        });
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
      case 'system':
        appendSystem(msg.content);
        break;
      case 'exercise_reset':
        setShowResetModal(true);
        break;
      case 'rate_limited':
        appendSystem(
          msg.reason === 'daily_cap'
            ? "You've reached your daily usage limit. Access resets at midnight UTC."
            : 'Please wait a moment before sending another message.'
        );
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendSystem]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const convIdRef = useRef(convId);
  convIdRef.current = convId;
  useEffect(() => {
    if (!convId) return;
    return onOpen(() => send({
      type: 'join',
      conv_id: convIdRef.current,
      is_popup: false,
      user_id: getUsername(),
      ...(exerciseIdRef.current !== null ? { exercise_id: exerciseIdRef.current } : {}),
      ...(topicIndexRef.current !== null ? { topic_index: topicIndexRef.current } : {}),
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

  const handleSend = (text: string) => {
    let content = text;
    if (pendingTerminalRef.current.length > 0) {
      content = `[TERMINAL OUTPUT]\n\`\`\`\n${pendingTerminalRef.current.map(l => l.text).join('\n').slice(-1500)}\n\`\`\`\n\n${text}`;
      pendingTerminalRef.current = [];
    }
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content });
  };

  const handleClearChat = async () => {
    if (!confirm('Are you sure? Your chat history will be saved and a new session will start.')) return;
    // TODO(step7-roadmap): When session summarization is implemented, the archive
    // step should also trigger an async summary job via the backend.
    // See docs/prompts/summarize_session.md and docs/Roadmap.md step 7.
    send({ type: 'archive_session', conv_id: convId, reason: 'student_reset' });
    const freshEx = await fetchActiveExercise();
    if (!freshEx) return;
    const newConvId = await freshConvId('ta_office_hours', freshEx);
    setConvId(newConvId);
    setExercise(freshEx);
    history.clear();
    setHistoryState({ snapshots: [], index: -1 });
    setTermLines([]);
    pendingTerminalRef.current = [];
    send({ type: 'join', conv_id: newConvId, is_popup: false, user_id: getUsername() });
  };

  const handleClearTerminal = () => setTermLines([]);

  const handleStartNewSession = async () => {
    const freshEx = await fetchActiveExercise();
    if (!freshEx) return;
    const newConvId = await freshConvId('ta_office_hours', freshEx);
    setConvId(newConvId);
    setExercise(freshEx);
    setShowResetModal(false);
    history.clear();
    setHistoryState({ snapshots: [], index: -1 });
    setTermLines([]);
    pendingTerminalRef.current = [];
    send({ type: 'join', conv_id: newConvId, is_popup: false, user_id: getUsername() });
  };

  const openMentor = async () => {
    const supConvId = await getMentorConvId();
    const url = `${location.pathname}?popup=1&conv=${supConvId}&parent=${convId}`;
    const popup = window.open(url, supConvId, 'width=480,height=620,resizable=yes,scrollbars=no');
    if (!popup) {
      alert('Popup blocked. Please allow popups for this page.');
      return;
    }
    history.appendSystem(`Opened mentor chat (conv: ${supConvId})`);
  };

  if (loadState === 'loading') return <div className="loading">Loading exercise…</div>;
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
      {showUpdateBanner && (
        <div className="alert alert--info exercise-update-banner" role="status">
          <span>This exercise has been updated since your last session. A new session has been started.</span>
          <button className="btn-icon" aria-label="Dismiss" onClick={() => setShowUpdateBanner(false)}>×</button>
        </div>
      )}
      {showResetModal && (
        <div className="modal-overlay">
          <div className="modal" role="dialog" aria-modal="true">
            <p>This exercise has been updated by your manager. Your current session has been archived.</p>
            <div className="modal-actions">
              <button className="btn-primary" onClick={handleStartNewSession}>Start New Session</button>
            </div>
          </div>
        </div>
      )}
      {showDescriptionModal && (
        <div className="modal-overlay" onClick={() => setShowDescriptionModal(false)}>
          <div className="modal modal--description" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Exercise</h3>
              <button className="btn-icon" aria-label="Close" onClick={() => setShowDescriptionModal(false)}>×</button>
            </div>
            <p>{description}</p>
          </div>
        </div>
      )}
      <TopBar logoLabel="MIRA" logoSuffix="- Mentored Interactive Roleplay Assistant" status={status} onLeave={handleLeave}>
        {description && (
          <Tooltip text="View a description of this exercise.">
            <button className="btn-secondary" onClick={() => setShowDescriptionModal(true)}>About</button>
          </Tooltip>
        )}
        <Tooltip text="Archive your current chat and start a fresh session for this exercise.">
          <button
            className="btn-secondary"
            onClick={handleClearChat}
            disabled={(routeState?.exercise?.allow_student_reset ?? activeExercise?.allow_student_reset) === false}
            title={(routeState?.exercise?.allow_student_reset ?? activeExercise?.allow_student_reset) === false ? 'This option has been turned off for this exercise by the exercise manager.' : undefined}
          >Start Again</button>
        </Tooltip>
        <div style={{ flex: 1 }} />
        <Tooltip text="End your session and return to the home screen. Your conversation will be saved.">
          <button
            className="btn-danger"
            onClick={() => { send({ type: 'end_session', conv_id: convId }); handleLeave(); }}
          >End Session</button>
        </Tooltip>
      </TopBar>
      <div className="main" ref={containerRef}>
        <div className="left-col" style={{ width: `${leftPct}%` }}>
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
          <MentorButton onClick={openMentor} />
        </div>
        <ResizeHandle
          direction="horizontal"
          onDragStart={() => { startLeftPctRef.current = leftPct; }}
          onResize={handleHorizontalResize}
        />
        <ChatPanel convId={convId} entries={history.entries} onSend={handleSend} />
      </div>
    </>
  );
}
