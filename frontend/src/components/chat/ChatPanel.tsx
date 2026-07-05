import { useEffect, useRef, useState } from 'react';
import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageList } from './MessageList';
import { ChatInput } from './ChatInput';
import type { EvidenceLinkTarget } from '../../lib/evidenceLinks';

// Retries bypass the server-side rate limiter, so the only guard against
// resend-spam is this client cooldown: the button is disabled for 5s after a press.
const RETRY_COOLDOWN_MS = 5000;

interface ChatPanelProps {
  convId: string;
  entries: ChatEntry[];
  onSend: (text: string) => void;
  solo?: boolean;
  onMessageClick?: (ts: string) => void;
  selectedTs?: string;
  onEvidenceLinkClick?: (target: EvidenceLinkTarget) => void;
  onExerciseLaunch?: (exerciseId: number) => void;
  // When set, a "Retry last message" bar is shown above the input — used after a
  // daily-limit rejection so the student can resend without retyping.
  onRetry?: (() => void) | null;
  // Extra classes (e.g. `hidden` on phones when another panel is active).
  className?: string;
}

export function ChatPanel({
  convId,
  entries,
  onSend,
  solo = false,
  onMessageClick,
  selectedTs,
  onEvidenceLinkClick,
  onExerciseLaunch,
  onRetry,
  className = '',
}: ChatPanelProps) {
  const [retryCoolingDown, setRetryCoolingDown] = useState(false);
  const cooldownTimer = useRef<number | null>(null);
  useEffect(() => () => {
    if (cooldownTimer.current !== null) window.clearTimeout(cooldownTimer.current);
  }, []);

  const handleRetryClick = () => {
    if (retryCoolingDown) return;
    onRetry?.();
    setRetryCoolingDown(true);
    cooldownTimer.current = window.setTimeout(() => setRetryCoolingDown(false), RETRY_COOLDOWN_MS);
  };

  return (
    <div className={`chat-panel ${solo ? 'solo' : ''} ${className}`.trim()}>
      <div className="panel-header">
        <span className="panel-title">Chat</span>
        <span className="conv-id-badge">conv: {convId}</span>
      </div>
      <MessageList
        entries={entries}
        onMessageClick={onMessageClick}
        selectedTs={selectedTs}
        onEvidenceLinkClick={onEvidenceLinkClick}
        onExerciseLaunch={onExerciseLaunch}
      />
      {onRetry && (
        <div className="chat-retry-bar">
          <button
            type="button"
            className="btn btn--secondary chat-retry-bar__button"
            onClick={handleRetryClick}
            disabled={retryCoolingDown}
          >
            Retry last message
          </button>
        </div>
      )}
      <ChatInput onSend={onSend} />
    </div>
  );
}
