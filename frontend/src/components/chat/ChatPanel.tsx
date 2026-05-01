import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageList } from './MessageList';
import { ChatInput } from './ChatInput';

interface ChatPanelProps {
  convId: string;
  entries: ChatEntry[];
  onSend: (text: string) => void;
  solo?: boolean;
  onMessageClick?: (ts: string) => void;
  selectedTs?: string;
}

export function ChatPanel({ convId, entries, onSend, solo = false, onMessageClick, selectedTs }: ChatPanelProps) {
  return (
    <div className={`chat-panel ${solo ? 'solo' : ''}`}>
      <div className="panel-header">
        <span className="panel-title">Chat</span>
        <span className="conv-id-badge">conv: {convId}</span>
      </div>
      <MessageList entries={entries} onMessageClick={onMessageClick} selectedTs={selectedTs} />
      <ChatInput onSend={onSend} />
    </div>
  );
}
