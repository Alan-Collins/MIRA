import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageList } from './MessageList';
import { ChatInput } from './ChatInput';
import type { EvidenceLinkTarget } from '../../lib/evidenceLinks';

interface ChatPanelProps {
  convId: string;
  entries: ChatEntry[];
  onSend: (text: string) => void;
  solo?: boolean;
  onMessageClick?: (ts: string) => void;
  selectedTs?: string;
  onEvidenceLinkClick?: (target: EvidenceLinkTarget) => void;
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
  onRetry,
  className = '',
}: ChatPanelProps) {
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
      />
      {onRetry && (
        <div className="chat-retry-bar">
          <button type="button" className="btn btn--secondary chat-retry-bar__button" onClick={onRetry}>
            Retry last message
          </button>
        </div>
      )}
      <ChatInput onSend={onSend} />
    </div>
  );
}
