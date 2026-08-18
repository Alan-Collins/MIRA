import { useCallback, useEffect, useRef, useState } from 'react';
import type { ClientChatMessage, Language, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { navigate } from '../lib/navigate';
import { SPEND_LIMIT_MESSAGE, TOO_FAST_MESSAGE } from '../lib/limitMessages';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ResizeHandle } from '../components/ResizeHandle';
import { PanelToggle } from '../components/PanelToggle';
import { useIsPhone } from '../hooks/useIsPhone';
import { useRunGate } from '../hooks/useRunGate';
import { MAX_CHAT_CODE_CHARS, clipTerminalOutputDetailed, codeTooLongNotice, outputClippedNotice } from '../lib/messageLimits';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

type Props = {
  convId?: string | null;
  objectiveLabel?: string | null;
  language?: string | null;
};

const isCodeChangeMessage = (content: string) => content.startsWith('[CODE CHANGE]');

function extractCodeChangeText(content: string): string {
  const body = content.slice('[CODE CHANGE]\n'.length);
  const codeStart = body.indexOf('\n\n```');
  return codeStart === -1 ? body : body.slice(0, codeStart);
}

/** A single test-out (assessor) chat. Coding objectives (a derived language) also
 *  get an editable code panel + terminal so mastery can be shown in code. */
export function AssessorView({ convId = null, objectiveLabel = null, language = null }: Props = {}) {
  const history = useChatHistory({ peerLabel: 'Assessor' });
  const lastSentRef = useRef<ClientChatMessage | null>(null);
  const [canRetry, setCanRetry] = useState(false);
  const [assessing, setAssessing] = useState(false);

  const codeEnabled = language === 'python' || language === 'bash';
  // On phones the code/terminal and chat panels can't sit side by side, so a
  // segmented toggle switches which single panel is visible (matching OfficeHoursView).
  const isPhone = useIsPhone();
  const [activePanel, setActivePanel] = useState<'chat' | 'code' | 'terminal'>('chat');
  const [codeValue, setCodeValue] = useState('');
  const [codeLanguage, setCodeLanguage] = useState<Language>(codeEnabled ? (language as Language) : 'python');
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);
  const lastSentCodeRef = useRef<string>('');
  const pendingTerminalRef = useRef<TerminalLineData[]>([]);
  const [termHeight, setTermHeight] = useState(180);
  const startTermHeightRef = useRef(termHeight);

  useEffect(() => {
    document.title = 'Test Out';
  }, []);

  // Running is not a message to the persona; the Run button gates on the
  // run already in flight rather than on the conversation's rate limit.
  const { runInFlight, noteRunStarted, noteRunFinished } = useRunGate();

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) {
          const displayable = msg.messages
            .map((m) => (isCodeChangeMessage(m.content) ? { ...m, content: extractCodeChangeText(m.content) } : m))
            .filter((m) => m.content.trim() !== '');
          history.seedFromHistory(displayable);
        }
        break;
      case 'chat_message':
        if (msg.conv_id === convId) {
          history.appendPeer(msg.sender || 'Assessor', msg.content, msg.timestamp);
          setCanRetry(false);
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === convId) {
          if (msg.reset) history.resetPeerStream();
          else history.appendPeerDelta(msg.sender || 'Assessor', msg.delta);
          setCanRetry(false);
        }
        break;
      case 'chat_done':
        if (msg.conv_id === convId) history.endPeerStream(msg.ts);
        break;
      case 'code_update':
        setCodeValue(msg.content);
        setCodeLanguage(msg.language);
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
      case 'assessment_status':
        if (msg.conv_id === convId) setAssessing(msg.state === 'running');
        break;
      case 'system':
        // A run that fails answers with a notice and no terminal output.
        noteRunFinished();
        history.appendSystem(msg.content);
        if (msg.retryable) setCanRetry(true);
        break;
      case 'rate_limited':
        noteRunFinished();
        history.appendSystem(
          msg.reason === 'spend_limit'
            ? SPEND_LIMIT_MESSAGE
            : msg.reason === 'too_fast_run'
            ? 'Please wait a moment before running again.'
            : TOO_FAST_MESSAGE
        );
        if (msg.reason === 'spend_limit') setCanRetry(true);
        break;
      default:
        break;
    }
  }, [convId, history, noteRunFinished]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const joinRef = useRef<() => void>(() => {});
  useEffect(() => {
    joinRef.current = () => {
      if (convId) send({ type: 'join', conv_id: convId, is_popup: false, parent_conv_id: null });
    };
  });
  useEffect(() => onOpen(() => joinRef.current()), [onOpen]);

  const joinedRef = useRef(false);
  useEffect(() => {
    if (convId && !joinedRef.current && status === 'connected') {
      joinedRef.current = true;
      send({ type: 'join', conv_id: convId, is_popup: false, parent_conv_id: null });
    }
  }, [convId, status, send]);

  // Text, editor buffer and pending run output travel as separate fields with
  // separate budgets; the server composes them. Returns false to leave the
  // student's text in the box when the turn cannot be sent.
  const handleSend = (text: string): boolean => {
    if (!convId) return false;
    const attachCode = codeEnabled && Boolean(codeValue.trim()) && codeValue !== lastSentCodeRef.current;
    if (attachCode && codeValue.length > MAX_CHAT_CODE_CHARS) {
      history.appendSystem(codeTooLongNotice(codeValue.length));
      return false;
    }
    const payload: ClientChatMessage = { type: 'chat_message', conv_id: convId, content: text };
    if (attachCode) {
      payload.code = codeValue;
      payload.code_language = codeLanguage;
      lastSentCodeRef.current = codeValue;
    }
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
    return true;
  };

  const handleRetry = () => {
    if (!convId || lastSentRef.current === null) return;
    setCanRetry(false);
    send({ ...lastSentRef.current, is_retry: true });
  };

  const handleRunCode = () => {
    if (!convId || !codeValue.trim() || runInFlight) return;
    noteRunStarted();
    send({ type: 'run_code', conv_id: convId, code: { language: codeLanguage, content: codeValue, args: '' } });
  };

  const handleVerticalResize = (delta: number) => {
    setTermHeight(Math.max(80, Math.min(window.innerHeight * 0.5, startTermHeightRef.current - delta)));
  };

  const banner = objectiveLabel && (
    <div className="assessor-banner">
      Test-out assessment: <strong>{objectiveLabel}</strong>
    </div>
  );

  const assessingIndicator = assessing && (
    <div className="assessor-assessing" role="status">
      Assessing your responses… please wait, this takes a minute.
    </div>
  );

  const leftColPhoneClass = !isPhone
    ? ''
    : activePanel === 'chat'
      ? 'hidden'
      : activePanel === 'terminal'
        ? 'phone-terminal'
        : 'phone-code';

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="MIRA Test Out" status={status}>
        <button className="btn-secondary" onClick={() => navigate('objectives')}>
          Back to My Skills
        </button>
        {codeEnabled && <button className="btn-primary" onClick={handleRunCode} disabled={runInFlight}>Run</button>}
      </TopBar>

      {!convId ? (
        <div className="mentor-standalone-body">
          <div className="mentor-standalone-splash">
            <p>No assessment session. Return to My Skills to start one.</p>
          </div>
        </div>
      ) : codeEnabled ? (
        <>
          {isPhone && (
            <div className="phone-panel-bar">
              <PanelToggle
                options={[{ key: 'chat', label: 'Chat' }, { key: 'code', label: 'Code' }, { key: 'terminal', label: 'Terminal' }]}
                value={activePanel}
                onChange={setActivePanel}
              />
            </div>
          )}
          <div className="main">
            <div className={`left-col${leftColPhoneClass ? ' ' + leftColPhoneClass : ''}`} style={{ width: '52%' }}>
              <EditableCodePanel
                language={codeLanguage}
                value={codeValue}
                onChange={setCodeValue}
                shareBudget={MAX_CHAT_CODE_CHARS}
              />
              <ResizeHandle
                direction="vertical"
                onDragStart={() => { startTermHeightRef.current = termHeight; }}
                onResize={handleVerticalResize}
              />
              <TerminalPanel lines={termLines} lastRunAt={lastRunAt} onClear={() => setTermLines([])} style={{ height: termHeight }} />
            </div>
            <ResizeHandle direction="horizontal" onDragStart={() => {}} onResize={() => {}} />
            <div className="assessor-chat-col">
              {banner}
              {assessingIndicator}
              <ChatPanel
                convId={convId}
                entries={history.entries}
                onSend={handleSend}
                onRetry={canRetry ? handleRetry : null}
                solo
                className={isPhone && activePanel !== 'chat' ? 'hidden' : ''}
              />
            </div>
          </div>
        </>
      ) : (
        <div className="mentor-standalone-body">
          <div className="mentor-standalone-chat">
            {banner}
            {assessingIndicator}
            <ChatPanel convId={convId} entries={history.entries} onSend={handleSend} onRetry={canRetry ? handleRetry : null} solo />
          </div>
        </div>
      )}
    </div>
  );
}
