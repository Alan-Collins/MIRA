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

  return (
    <div className="chat-messages" ref={ref}>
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
    </div>
  );
}
