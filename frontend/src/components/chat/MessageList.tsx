import { useEffect, useRef } from 'react';
import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageBubble } from './MessageBubble';
import { SystemMessage } from './SystemMessage';

export function MessageList({ entries }: { entries: ChatEntry[] }) {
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
          <MessageBubble key={e.id} role={e.role} senderName={e.senderName} text={e.text} ts={e.ts} />
        ),
      )}
    </div>
  );
}
