import { useEffect, useRef } from 'react';
import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageBubble } from './MessageBubble';
import { SystemMessage } from './SystemMessage';
import type { EvidenceLinkTarget } from '../../lib/evidenceLinks';

interface MessageListProps {
  entries: ChatEntry[];
  onMessageClick?: (ts: string) => void;
  selectedTs?: string;
  onEvidenceLinkClick?: (target: EvidenceLinkTarget) => void;
}

export function MessageList({
  entries,
  onMessageClick,
  selectedTs,
  onEvidenceLinkClick,
}: MessageListProps) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [entries]);

  // The reply is being generated whenever the user spoke last; any peer reply
  // or system notice (errors, rate limits) ends the wait.
  const last = entries[entries.length - 1];
  const awaitingReply = last !== undefined && last.kind === 'chat' && last.role === 'user';

  return (
    <div className="chat-messages" ref={ref} role="log" aria-live="polite">
      {entries.map((e) =>
        e.kind === 'system' ? (
          <SystemMessage key={e.id} text={e.text} />
        ) : (
          <MessageBubble
            key={e.id}
            role={e.role}
            senderName={e.senderName}
            text={e.text}
            ts={e.ts}
            onClick={e.role === 'peer' && onMessageClick ? () => onMessageClick(e.ts) : undefined}
            selected={e.role === 'peer' && e.ts === selectedTs}
            onEvidenceLinkClick={e.role === 'peer' ? onEvidenceLinkClick : undefined}
          />
        ),
      )}
      {awaitingReply && (
        <div className="typing-indicator" aria-label="Waiting for reply">
          <span /><span /><span />
        </div>
      )}
    </div>
  );
}
