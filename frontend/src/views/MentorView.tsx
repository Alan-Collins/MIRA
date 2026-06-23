import { useCallback, useEffect, useRef, useState } from 'react';
import type { ServerMessage } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { useConvId } from '../hooks/useConvId';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

export function MentorView() {
  const { convId, parentConvId } = useConvId();
  const history = useChatHistory({ peerLabel: 'Mentor' });
  // Last text sent, so a retryable failure (e.g. a transient API connection
  // issue) can resend it verbatim without re-appending the already-shown bubble.
  const lastSentRef = useRef<string | null>(null);
  const [canRetry, setCanRetry] = useState(false);

  useEffect(() => {
    document.title = 'Mentor Chat';
  }, []);

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) history.seedFromHistory(msg.messages);
        break;
      case 'chat_message':
        if (msg.conv_id === convId) {
          history.appendPeer(msg.sender || 'Mentor', msg.content, msg.timestamp);
          setCanRetry(false);  // a reply arrived — the message went through
        }
        break;
      case 'chat_chunk':
        if (msg.conv_id === convId) {
          if (msg.reset) history.resetPeerStream();
          else history.appendPeerDelta(msg.sender || 'Mentor', msg.delta);
          setCanRetry(false);
        }
        break;
      case 'chat_done':
        if (msg.conv_id === convId) history.endPeerStream(msg.ts);
        break;
      case 'system':
        history.appendSystem(msg.content);
        // A retryable notice (e.g. a transient API connection issue) leaves the
        // just-sent message un-answered — offer Retry to resend it verbatim.
        if (msg.retryable) setCanRetry(true);
        break;
      default:
        break;
    }
  }, [convId, history]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const joinHandlerRef = useRef(() => {
    send({ type: 'join', conv_id: convId, is_popup: true, parent_conv_id: parentConvId });
  });
  joinHandlerRef.current = () => {
    send({ type: 'join', conv_id: convId, is_popup: true, parent_conv_id: parentConvId });
  };
  useEffect(() => onOpen(() => joinHandlerRef.current()), [onOpen]);

  const prevStatus = useRef(status);
  useEffect(() => {
    if (prevStatus.current !== 'disconnected' && status === 'disconnected') {
      history.appendSystem('Connection lost – retrying in 3 s…');
    }
    prevStatus.current = status;
  }, [status, history]);

  const handleSend = (text: string) => {
    setCanRetry(false);
    lastSentRef.current = text;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content: text });
  };

  // Resend the last message verbatim after a retryable failure — the bubble is
  // already shown, so do not append it again.
  const handleRetry = () => {
    if (lastSentRef.current === null) return;
    setCanRetry(false);
    send({ type: 'chat_message', conv_id: convId, content: lastSentRef.current, is_retry: true });
  };

  const handleClearChat = () => {
    if (!confirm('Clear this chat history?')) return;
    setCanRetry(false);
    lastSentRef.current = null;
    history.clear();
    history.appendSystem('History cleared.');
    send({ type: 'chat_cleared', conv_id: convId });
  };

  return (
    <>
      <TopBar logoLabel="MIRA Mentor" status={status}>
        <button className="clear-chat-btn" onClick={handleClearChat}>Clear chat</button>
      </TopBar>
      <div className="main">
        <ChatPanel convId={convId} entries={history.entries} onSend={handleSend} onRetry={canRetry ? handleRetry : null} solo />
      </div>
    </>
  );
}
