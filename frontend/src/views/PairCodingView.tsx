import { useCallback, useEffect, useRef, useState } from 'react';
import type { Language, ServerMessage, TerminalLine as TerminalLineData } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { getPairConvId } from '../lib/convId';
import { getUsername } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { EditableCodePanel } from '../components/code/EditableCodePanel';
import { TerminalPanel } from '../components/terminal/TerminalPanel';
import { ChatPanel } from '../components/chat/ChatPanel';
import { ManagerBanner } from '../components/ManagerBanner';

const WS_URL = import.meta.env.VITE_WS_URL ?? `ws://${window.location.hostname}:8765/ws`;

const isCodeChangeMessage = (content: string) => content.startsWith('[CODE CHANGE]');

export function PairCodingView() {
  const convId = getPairConvId();
  const history = useChatHistory({ peerLabel: 'Pair Coder' });
  const [codeValue, setCodeValue] = useState('');
  const [codeLanguage, setCodeLanguage] = useState<Language>('python');
  const [termLines, setTermLines] = useState<TerminalLineData[]>([]);
  const [lastRunAt, setLastRunAt] = useState<string | null>(null);

  const { seedFromHistory, appendPeer, appendSystem } = history;

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) seedFromHistory(msg.messages.filter(m => !isCodeChangeMessage(m.content)));
        break;
      case 'chat_message':
        if (msg.conv_id === convId) appendPeer(msg.sender || 'Pair Coder', msg.content, msg.timestamp);
        break;
      case 'code_update':
        setCodeValue(msg.content);
        setCodeLanguage(msg.language);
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
        setCodeValue('');
        setCodeLanguage('python');
        break;
      case 'system':
        appendSystem(msg.content);
        break;
    }
  }, [convId, seedFromHistory, appendPeer, appendSystem]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const handlerRef = useRef(() => send({ type: 'join', conv_id: convId, is_popup: false, user_id: getUsername() }));
  handlerRef.current = () => send({ type: 'join', conv_id: convId, is_popup: false, user_id: getUsername() });
  useEffect(() => onOpen(() => handlerRef.current()), [onOpen]);

  const prevStatus = useRef(status);
  useEffect(() => {
    if (prevStatus.current !== 'disconnected' && status === 'disconnected') {
      appendSystem('Connection lost – retrying in 3 s…');
    }
    prevStatus.current = status;
  }, [status, appendSystem]);

  const handleSend = (text: string) => {
    let content = text;
    if (codeValue.trim()) {
      content = `[CODE CHANGE]\n${text}\n\n\`\`\`${codeLanguage}\n${codeValue}\n\`\`\``;
    }
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content });
  };

  const handleRunCode = () => {
    if (!codeValue.trim()) return;
    send({ type: 'run_code', conv_id: convId, code: { language: codeLanguage, content: codeValue, args: '' } });
  };

  const handleClearTerminal = () => setTermLines([]);

  return (
    <>
      <ManagerBanner />
      <TopBar logoLabel="AIBiL" logoSuffix="Learn" status={status} onLeave={() => navigate('user-home')}>
        <button className="btn-primary run-code-btn" onClick={handleRunCode}>Run</button>
      </TopBar>
      <div className="main">
        <div className="left-col">
          <EditableCodePanel language={codeLanguage} value={codeValue} onChange={setCodeValue} />
          <TerminalPanel lines={termLines} lastRunAt={lastRunAt} onClear={handleClearTerminal} />
        </div>
        <ChatPanel convId={convId} entries={history.entries} onSend={handleSend} />
      </div>
    </>
  );
}
