import { useEffect, useRef, useState } from 'react';
import type { ChatEntry } from '../../hooks/useChatHistory';
import { MessageBubble } from './MessageBubble';
import { SystemMessage } from './SystemMessage';
import type { EvidenceLinkTarget } from '../../lib/evidenceLinks';

// How close to the end of the reply the viewport bottom must be for the reader to
// count as "pinned to the bottom" (and therefore be carried along by streaming).
const BOTTOM_THRESHOLD_PX = 40;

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
   * default: live sessions instead anchor the student's message at the top when they send
   * so the reply that follows reads from its beginning.
   */
  stickToBottom?: boolean;
  /**
   * Never move the viewport in response to new content: whatever the reader is
   * looking at stays exactly where it is as messages arrive or grow. Used by the
   * Why-use-MIRA chatbot scene, where the AI's wall-of-text answer lands in one
   * go below a prompt the reader is still on — chasing it would throw them past
   * both. Takes precedence over `stickToBottom`.
   */
  holdScroll?: boolean;
}

export function MessageList({
  entries,
  onMessageClick,
  selectedTs,
  onEvidenceLinkClick,
  onExerciseLaunch,
  onMarkerClick,
  stickToBottom = false,
  holdScroll = false,
}: MessageListProps) {
  const ref = useRef<HTMLDivElement>(null);
  const spacerRef = useRef<HTMLDivElement>(null);
  const prevLenRef = useRef(0);
  // Whether the reader is currently parked at the end of the reply. Streaming only
  // carries them along while this is true; kept in a ref so the scroll effect reads
  // the latest value without re-subscribing.
  const atBottomRef = useRef(true);
  const [showJump, setShowJump] = useState(false);

  // The end of the message content is the spacer's top edge (the spacer is the last
  // child, and its own reserved height sits below that edge).
  const replyBottom = (el: HTMLDivElement) =>
    spacerRef.current ? spacerRef.current.offsetTop : el.scrollHeight;

  // Pinned means the reply's end sits near the viewport bottom. The absolute value
  // matters: when the end is far *above* the fold — as right after the student's
  // message is anchored to the top with empty runway below — the reader is at the
  // top of the turn and must not be carried by streaming.
  const isAtBottom = (el: HTMLDivElement) =>
    Math.abs(replyBottom(el) - (el.scrollTop + el.clientHeight)) <= BOTTOM_THRESHOLD_PX;

  const scrollToReplyBottom = (el: HTMLDivElement) => {
    el.scrollTop = Math.max(0, replyBottom(el) - el.clientHeight);
  };

  // Reserve just enough empty room below the last message that the current turn's
  // first row (the student's latest message) can be lifted to the very top of the
  // viewport. Without this runway, scrolling the prompt up would clamp at the bottom
  // of the content and a short reply would stream in off the fold.
  const reserveTailSpace = (el: HTMLDivElement) => {
    const spacer = spacerRef.current;
    if (!spacer) return;
    // The spacer's top edge IS the content-only end — its own height sits below it —
    // so measure without collapsing it first: shrinking the spacer, even transiently,
    // lets the browser clamp scrollTop downward and drop the anchored prompt.
    const contentEnd = spacer.offsetTop;
    const userRows = el.querySelectorAll<HTMLElement>('.msg-row.user');
    const turnStartTop = userRows.length ? userRows[userRows.length - 1].offsetTop : 0;
    const turnHeight = contentEnd - turnStartTop;
    const needed = el.clientHeight - turnHeight;
    spacer.style.minHeight = `${Math.max(0, Number.isFinite(needed) ? needed : 0)}px`;
  };

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const prevLen = prevLenRef.current;
    const len = entries.length;
    prevLenRef.current = len;

    // Hold mode: the reader owns the viewport outright. No anchoring, no tail
    // runway, no chasing — the transcript grows beneath them and they scroll it
    // themselves if they want to.
    if (holdScroll) return;

    // Stick-to-bottom mode: follow the newest content on every change (append *or*
    // streaming growth) so the final bubble's bottom always stays in view.
    if (stickToBottom) {
      el.scrollTop = el.scrollHeight;
      return;
    }

    reserveTailSpace(el);

    if (prevLen === 0) {
      // First population — initial mount or a resumed session's history load.
      // Land at the latest message.
      el.scrollTop = el.scrollHeight;
      atBottomRef.current = true;
      setShowJump(false);
      return;
    }

    const last = entries[len - 1];
    const appendedUserMessage =
      len > prevLen && last?.kind === 'chat' && last.role === 'user';

    if (appendedUserMessage) {
      // The turn anchor: the student just sent. Lift the top of their message to the
      // top of the viewport; the reply streams into the reserved room below it. The
      // reader is now at the top, not the bottom.
      const rows = el.querySelectorAll<HTMLElement>('.msg-row, .msg-system, .msg-marker');
      rows[prevLen]?.scrollIntoView?.({ block: 'start' });
      atBottomRef.current = false;
      setShowJump(false);
      return;
    }

    // Everything else — a peer/system append, or a streaming delta growing the last
    // bubble. Carry the reader along only if they are pinned to the bottom; otherwise
    // leave the scroll position alone and surface the "jump to latest" affordance so
    // they know content has grown below the fold.
    if (atBottomRef.current) {
      scrollToReplyBottom(el);
      setShowJump(false);
    } else if (len > prevLen) {
      setShowJump(true);
    }
    // The scroll helpers are stable in behavior; re-run only when the entries or mode change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [entries, stickToBottom, holdScroll]);

  // Recompute the reserved tail room when the viewport height changes.
  useEffect(() => {
    const el = ref.current;
    if (!el || stickToBottom || holdScroll) return;
    const onResize = () => reserveTailSpace(el);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [stickToBottom, holdScroll]);

  const handleScroll = () => {
    const el = ref.current;
    if (!el) return;
    const atBottom = isAtBottom(el);
    atBottomRef.current = atBottom;
    if (atBottom) setShowJump(false);
  };

  const handleJumpClick = () => {
    const el = ref.current;
    if (!el) return;
    scrollToReplyBottom(el);
    atBottomRef.current = true;
    setShowJump(false);
  };

  // The reply is being generated whenever the user spoke last, or while a mid-turn tool-use notice
  // is the latest entry (the AI called a tool and is still composing its reply). A peer reply or a
  // terminal system notice (errors, rate limits) ends the wait.
  const last = entries[entries.length - 1];
  const awaitingReply =
    last !== undefined &&
    ((last.kind === 'chat' && last.role === 'user') || (last.kind === 'system' && last.pending === true));

  return (
    <div className="chat-messages-wrap">
      <div className="chat-messages" ref={ref} role="log" aria-live="polite" onScroll={handleScroll}>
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
        <div className="chat-scroll-spacer" ref={spacerRef} aria-hidden="true" />
      </div>
      {showJump && (
        <button
          type="button"
          className="chat-jump-latest"
          onClick={handleJumpClick}
          aria-label="Jump to latest message"
        >
          <span aria-hidden="true">↓</span>
        </button>
      )}
    </div>
  );
}
