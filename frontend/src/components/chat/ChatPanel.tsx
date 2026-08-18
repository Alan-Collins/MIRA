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
  onSend: (text: string) => void | boolean;
  solo?: boolean;
  onMessageClick?: (ts: string) => void;
  selectedTs?: string;
  onEvidenceLinkClick?: (target: EvidenceLinkTarget) => void;
  onExerciseLaunch?: (exerciseId: number) => void;
  /** Open the read-only transcript of a consulted popup mentor conversation. */
  onMarkerClick?: (popupConvId: string) => void;
  // When set, a "Retry last message" bar is shown above the input — used after a
  // daily-limit rejection so the student can resend without retyping.
  onRetry?: (() => void) | null;
  // Extra classes (e.g. `hidden` on phones when another panel is active).
  className?: string;
  // Pin newest content to the bottom as it grows (chat-style). Used by the auto-playing
  // tour so the final bubble is never clipped; off for live sessions. See MessageList.
  stickToBottom?: boolean;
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
  onMarkerClick,
  onRetry,
  className = '',
  stickToBottom = false,
}: ChatPanelProps) {
  const [retryCoolingDown, setRetryCoolingDown] = useState(false);
  const cooldownTimer = useRef<number | null>(null);
  useEffect(() => () => {
    if (cooldownTimer.current !== null) window.clearTimeout(cooldownTimer.current);
  }, []);

  // The conv id badge is click-to-copy: students paste this "Session ID" to the
  // mentor so it can look the session up (see mentor session-lookup tools).
  const [copied, setCopied] = useState(false);
  const copiedTimer = useRef<number | null>(null);
  useEffect(() => () => {
    if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current);
  }, []);

  const handleCopyConvId = async () => {
    try {
      await navigator.clipboard?.writeText(convId);
    } catch {
      return; // clipboard blocked — leave the badge unchanged
    }
    setCopied(true);
    if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current);
    copiedTimer.current = window.setTimeout(() => setCopied(false), 1500);
  };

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
        <button
          type="button"
          className="conv-id-badge"
          onClick={handleCopyConvId}
          title="Session ID — copy to reference this session when talking to your mentor"
          aria-label="Copy session ID to reference this session when talking to your mentor"
        >
          {copied ? 'Session ID copied' : `conv: ${convId}`}
        </button>
      </div>
      <MessageList
        entries={entries}
        onMessageClick={onMessageClick}
        selectedTs={selectedTs}
        onEvidenceLinkClick={onEvidenceLinkClick}
        onExerciseLaunch={onExerciseLaunch}
        onMarkerClick={onMarkerClick}
        stickToBottom={stickToBottom}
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
