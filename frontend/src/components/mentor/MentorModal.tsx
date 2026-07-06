import { useCallback, useEffect, useRef, useState } from 'react';
import { useBackdropClose } from '../../hooks/useBackdropClose';
import type { Language, ServerMessage } from '../../lib/protocol';
import { useWebSocket } from '../../hooks/useWebSocket';
import { useChatHistory } from '../../hooks/useChatHistory';
import { getOrCreateMentorConvIdForParent } from '../../lib/convId';
import { ChatPanel } from '../chat/ChatPanel';

const WS_URL = import.meta.env.VITE_WS_URL ?? `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`;

export interface MentorLiveCode {
  language: Language;
  content: string;
}

interface MentorModalProps {
  /** The parent (exercise) conversation this mentor chat is scoped to. */
  parentConvId: string;
  /**
   * Snapshot of the student's editor at open time, sent to the mentor so it can
   * see unsent code. `null` for views with no editor (e.g. TA office hours).
   */
  liveCode?: MentorLiveCode | null;
  onClose: () => void;
}

export function MentorModal({ parentConvId, liveCode, onClose }: MentorModalProps) {
  // Resolved lazily: the first open for a parent creates the mentor conversation
  // server-side, so the chat body waits until we have its id.
  const [convId, setConvId] = useState<string | null>(null);
  const history = useChatHistory({ peerLabel: 'Mentor' });
  // Last text sent, so a retryable failure can resend it verbatim without
  // re-appending the already-shown bubble.
  const lastSentRef = useRef<string | null>(null);
  const [canRetry, setCanRetry] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getOrCreateMentorConvIdForParent(parentConvId).then((id) => {
      if (!cancelled) setConvId(id);
    });
    return () => { cancelled = true; };
  }, [parentConvId]);

  // Esc closes the modal — closing ends the visit and returns to the exercise.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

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
        // A retryable notice leaves the just-sent message un-answered — offer
        // Retry to resend it verbatim.
        if (msg.retryable) setCanRetry(true);
        break;
      default:
        break;
    }
  }, [convId, history]);

  const { status, send, onOpen } = useWebSocket(WS_URL, handleServerMessage);

  // Register the join only once the conv id has resolved. `onOpen` fires the
  // handler immediately if the socket is already open, and again on reconnect,
  // so the join replays the same parent_code snapshot each time.
  useEffect(() => {
    if (!convId) return;
    return onOpen(() => {
      send({
        type: 'join',
        conv_id: convId,
        is_popup: true,
        parent_conv_id: parentConvId,
        parent_code: liveCode?.content ?? null,
        parent_code_language: liveCode?.language ?? null,
      });
    });
  }, [convId, parentConvId, liveCode, onOpen, send]);

  const prevStatus = useRef(status);
  useEffect(() => {
    if (prevStatus.current !== 'disconnected' && status === 'disconnected') {
      history.appendSystem('Connection lost – retrying in 3 s…');
    }
    prevStatus.current = status;
  }, [status, history]);

  const handleSend = (text: string) => {
    if (!convId) return;
    setCanRetry(false);
    lastSentRef.current = text;
    history.appendUser(text);
    send({ type: 'chat_message', conv_id: convId, content: text });
  };

  // Resend the last message verbatim after a retryable failure — the bubble is
  // already shown, so do not append it again.
  const handleRetry = () => {
    if (!convId || lastSentRef.current === null) return;
    setCanRetry(false);
    send({ type: 'chat_message', conv_id: convId, content: lastSentRef.current, is_retry: true });
  };

  const handleClearChat = () => {
    if (!convId) return;
    if (!confirm('Clear this chat history?')) return;
    setCanRetry(false);
    lastSentRef.current = null;
    history.clear();
    history.appendSystem('History cleared.');
    send({ type: 'chat_cleared', conv_id: convId });
  };

  const backdrop = useBackdropClose(onClose);

  return (
    <div className="modal-overlay mentor-modal-overlay" {...backdrop}>
      <div
        className="modal mentor-modal"
        role="dialog"
        aria-modal="true"
        aria-label="Mentor chat"
      >
        <div className="modal-header mentor-modal__header">
          <h3>Mentor</h3>
          <div className="mentor-modal__header-actions">
            {status !== 'connected' && (
              <span className="mentor-modal__status">Reconnecting…</span>
            )}
            <button className="clear-chat-btn" onClick={handleClearChat} disabled={!convId}>
              Clear chat
            </button>
            <button className="btn-icon" aria-label="Close mentor chat" onClick={onClose}>×</button>
          </div>
        </div>
        <div className="mentor-modal__body">
          {convId ? (
            <ChatPanel
              convId={convId}
              entries={history.entries}
              onSend={handleSend}
              onRetry={canRetry ? handleRetry : null}
              solo
            />
          ) : (
            <div className="route-loading">Loading…</div>
          )}
        </div>
      </div>
    </div>
  );
}
