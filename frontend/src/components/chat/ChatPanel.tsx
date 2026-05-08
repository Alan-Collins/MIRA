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
}

export function ChatPanel({
  convId,
  entries,
  onSend,
  solo = false,
  onMessageClick,
  selectedTs,
  onEvidenceLinkClick,
}: ChatPanelProps) {
  return (
    <div className={`chat-panel ${solo ? 'solo' : ''}`}>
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
      <ChatInput onSend={onSend} />
    </div>
  );
}
