import { useCallback, useEffect, useRef, useState } from 'react';
import type { ServerMessage } from '../lib/protocol';
import { useWebSocket } from '../hooks/useWebSocket';
import { useChatHistory } from '../hooks/useChatHistory';
import { getToken } from '../lib/auth';
import { navigate } from '../lib/navigate';
import { TopBar } from '../components/TopBar';
import { ChatPanel } from '../components/chat/ChatPanel';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

type Props = {
  convId?: string | null;
  objectiveLabel?: string | null;
};

/** A single test-out (assessor) chat: one objective, no sidebar. */
export function AssessorView({ convId = null, objectiveLabel = null }: Props = {}) {
  const history = useChatHistory({ peerLabel: 'Assessor' });
  const lastSentRef = useRef<string | null>(null);
  const [canRetry, setCanRetry] = useState(false);

  useEffect(() => {
    document.title = 'Test Out';
  }, []);

  const handleServerMessage = useCallback((msg: ServerMessage) => {
    switch (msg.type) {
      case 'history_snapshot':
        if (msg.conv_id === convId) history.seedFromHistory(msg.messages);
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
      case 'system':
        history.appendSystem(msg.content);
        if (msg.retryable) setCanRetry(true);
        break;
      case 'rate_limited':
        history.appendSystem(
          msg.reason === 'daily_cap'
            ? "You've reached your daily usage limit. Access resets at midnight UTC."
            : 'Please wait a moment before sending another message.'
        );
        if (msg.reason === 'daily_cap') setCanRetry(true);
        break;
      default:
        break;
    }
  }, [convId, history]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  const joinRef = useRef<() => void>(() => {});
  joinRef.current = () => {
    if (convId) send({ type: 'join', conv_id: convId, is_popup: false, parent_conv_id: null });
  };
  useEffect(() => onOpen(() => joinRef.current()), [onOpen]);

  const joinedRef = useRef(false);
  useEffect(() => {
    if (convId && !joinedRef.current && status === 'connected') {
      joinedRef.current = true;
      send({ type: 'join', conv_id: convId, is_popup: false, parent_conv_id: null });
    }
  }, [convId, status, send]);

  const handleSend = (text: string) => {
    if (!convId) return;
    setCanRetry(false);
    lastSentRef.current = text;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content: text });
  };

  const handleRetry = () => {
    if (!convId || lastSentRef.current === null) return;
    setCanRetry(false);
    send({ type: 'chat_message', conv_id: convId, content: lastSentRef.current });
  };

  return (
    <div className="mentor-standalone-view">
      <TopBar logoLabel="MIRA Test Out" status={status}>
        <button className="btn-secondary" onClick={() => navigate('objectives')}>
          Back to My Skills
        </button>
      </TopBar>
      <div className="mentor-standalone-body">
        <div className="mentor-standalone-chat">
          {objectiveLabel && (
            <div className="assessor-banner">
              Test-out assessment: <strong>{objectiveLabel}</strong>
            </div>
          )}
          {convId ? (
            <ChatPanel
              convId={convId}
              entries={history.entries}
              onSend={handleSend}
              onRetry={canRetry ? handleRetry : null}
              solo
            />
          ) : (
            <div className="mentor-standalone-splash">
              <p>No assessment session. Return to My Skills to start one.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
