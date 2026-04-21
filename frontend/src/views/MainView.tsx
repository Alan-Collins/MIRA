import { useCallback, useEffect, useRef, useState } from 'react';
import type { ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { useConvId } from '../hooks/useConvId';
import { getSupervisorConvId } from '../lib/convId';
import { getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { CodePanel, EMPTY_CODE_STATE, type CodeState } from '../components/code/CodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { SupervisorButton } from '../components/supervisor/SupervisorButton';
import { ManagerBanner } from '../components/ManagerBanner';

const WS_URL = import.meta.env.VITE_WS_URL ?? `ws://${window.location.hostname}:8765/ws`;

export function MainView() {
  const { convId } = useConvId();
  const history = useChatHistory({ peerLabel: 'Student' });
  const [codeState, setCodeState] = useState<CodeState>(EMPTY_CODE_STATE);
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);

  const { seedFromHistory, appendPeer, appendSystem } = history;
  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) seedFromHistory(msg.messages);
        break;
      case 'chat_message':
        if (msg.conv_id === convId) appendPeer(msg.sender || 'Student', msg.content, msg.timestamp);
        break;
      case 'code_update':
        setCodeState((prev) => ({
          filename: msg.filename,
          language: msg.language,
          content: msg.content,
          oldContent: prev.oldContent,
          newContent: prev.newContent,
          hasDiff: false,
        }));
        break;
      case 'diff_update':
        setCodeState({
          filename: msg.filename,
          language: msg.language,
          content: msg.new_content,
          oldContent: msg.old_content,
          newContent: msg.new_content,
          hasDiff: true,
        });
        break;
      case 'terminal_output':
        setTermLines((prev) => [...prev, ...msg.lines]);
        setLastRunAt(new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
        break;
      case 'terminal_clear':
        setTermLines([]);
        setLastRunAt(null);
        break;
      case 'code_clear':
        setCodeState(EMPTY_CODE_STATE);
        break;
      case 'system':
        appendSystem(msg.content);
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendSystem]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  useJoinOnOpen(onOpen, () => send({ type: 'join', conv_id: convId, is_popup: false, user_id: getUsername() }));

  useReconnectNotice(status, history.appendSystem);

  const handleSend = (text: string) => {
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content: text });
  };

  const handleClearChat = () => {
    if (!confirm('Clear this chat history?')) return;
    history.clear();
    history.appendSystem('History cleared.');
    send({ type: 'chat_cleared', conv_id: convId });
  };

  const handleClearTerminal = () => setTermLines([]);

  const openSupervisor = () => {
    const supConvId = getSupervisorConvId();
    const url = `${location.pathname}?popup=1&conv=${supConvId}&parent=${convId}`;
    const popup = window.open(url, supConvId, 'width=480,height=620,resizable=yes,scrollbars=no');
    if (!popup) {
      alert('Popup blocked. Please allow popups for this page.');
      return;
    }
    history.appendSystem(`Opened supervisor chat (conv: ${supConvId})`);
  };

  return (
    <>
      <ManagerBanner />
      <TopBar logoLabel="AIBiL" logoSuffix="Learn" status={status} onLeave={() => navigate('user-home')}>
        <button className="clear-chat-btn" onClick={handleClearChat}>Clear chat</button>
      </TopBar>
      <div className="main">
        <div className="left-col">
          <CodePanel state={codeState} />
          <TerminalPanel lines={termLines} lastRunAt={lastRunAt} onClear={handleClearTerminal} />
          <SupervisorButton onClick={openSupervisor} />
        </div>
        <ChatPanel convId={convId} entries={history.entries} onSend={handleSend} />
      </div>
    </>
  );
}

function useJoinOnOpen(onOpen: (h: () => void) => () => void, handler: () => void) {
  const handlerRef = useRef(handler);
  handlerRef.current = handler;
  useEffect(() => onOpen(() => handlerRef.current()), [onOpen]);
}

function useReconnectNotice(status: 'connecting' | 'connected' | 'disconnected', appendSystem: (s: string) => void) {
  const prev = useRef(status);
  useEffect(() => {
    if (prev.current !== 'disconnected' && status === 'disconnected') {
      appendSystem('Connection lost – retrying in 3 s…');
    }
    prev.current = status;
  }, [status, appendSystem]);
}
