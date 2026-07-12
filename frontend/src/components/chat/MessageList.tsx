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
  onExerciseLaunch?: (exerciseId: number) => void;
  /** Open the read-only transcript of a consulted popup mentor conversation. */
  onMarkerClick?: (popupConvId: string) => void;
  /**
   * Keep the newest content pinned to the bottom of the viewport as it grows, chat-style
   * (used by the auto-playing tour, where nobody can scroll to chase a reply). Off by
   * default: live sessions instead land the top of each new reply at the top so a long
   * answer reads from its beginning.
   */
  stickToBottom?: boolean;
}

export function MessageList({
  entries,
  onMessageClick,
  selectedTs,
  onEvidenceLinkClick,
  onExerciseLaunch,
  onMarkerClick,
  stickToBottom = false,
}: MessageListProps) {
  const ref = useRef<HTMLDivElement>(null);
  const prevLenRef = useRef(0);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const prevLen = prevLenRef.current;
    const len = entries.length;
    prevLenRef.current = len;

    // Stick-to-bottom mode: follow the newest content on every change (append *or*
    // streaming growth) so the final bubble's bottom (plus the list's padding) always
    // stays in view instead of being clipped below the fold.
    if (stickToBottom) {
      el.scrollTop = el.scrollHeight;
      return;
    }

    if (prevLen === 0) {
      // First population — initial mount or a resumed session's history load.
      // Land at the latest message.
      el.scrollTop = el.scrollHeight;
      return;
    }
    if (len > prevLen) {
      // A new message was appended: a student send, or the start of a peer
      // reply. Bring the top of the first new row to the top of the viewport
      // so a long reply reads from its beginning.
      const rows = el.querySelectorAll<HTMLElement>('.msg-row, .msg-system');
      rows[prevLen]?.scrollIntoView?.({ block: 'start' });
    }
    // len <= prevLen: a streaming delta grew the last entry's text (or it was
    // trimmed on retry). Leave the scroll position alone — don't chase the
    // stream or fight a reader who scrolled up.
  }, [entries, stickToBottom]);

  // The reply is being generated whenever the user spoke last, or while a mid-turn tool-use notice
  // is the latest entry (the AI called a tool and is still composing its reply). A peer reply or a
  // terminal system notice (errors, rate limits) ends the wait.
  const last = entries[entries.length - 1];
  const awaitingReply =
    last !== undefined &&
    ((last.kind === 'chat' && last.role === 'user') || (last.kind === 'system' && last.pending === true));

  return (
    <div className="chat-messages" ref={ref} role="log" aria-live="polite">
      {entries.map((e) =>
        e.kind === 'system' ? (
          <SystemMessage key={e.id} text={e.text} action={e.action} onExerciseLaunch={onExerciseLaunch} />
        ) : e.kind === 'marker' ? (
          <button
            key={e.id}
            type="button"
            className="msg-marker"
            onClick={onMarkerClick ? () => onMarkerClick(e.popupConvId) : undefined}
          >
            💬 You consulted your mentor here — view chat
          </button>
        ) : (
          <MessageBubble
            key={e.id}
            role={e.role}
            senderName={e.senderName}
            text={e.text}
            ts={e.ts}
            onClick={onMessageClick ? () => onMessageClick(e.ts) : undefined}
            selected={e.ts === selectedTs}
            onEvidenceLinkClick={e.role === 'peer' ? onEvidenceLinkClick : undefined}
            onExerciseLaunch={e.role === 'peer' ? onExerciseLaunch : undefined}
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
