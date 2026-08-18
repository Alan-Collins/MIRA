import { memo, useMemo } from 'react';
import { renderMarkdown } from '../../lib/markdown';
import { parseEvidenceLinkHref, type EvidenceLinkTarget } from '../../lib/evidenceLinks';
import { parseExerciseLinkHref } from '../../lib/exerciseLinks';

interface MessageBubbleProps {
  role: 'user' | 'peer';
  senderName: string;
  text: string;
  ts: string;
  /** Called with this message's `ts`, so the list can pass one stable callback. */
  onClick?: (ts: string) => void;
  selected?: boolean;
  onEvidenceLinkClick?: (target: EvidenceLinkTarget) => void;
  onExerciseLaunch?: (exerciseId: number) => void;
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

/**
 * One chat message. Memoized, and its `dangerouslySetInnerHTML` object is memoized
 * on the message text, because React 19 re-applies that prop whenever the *object*
 * changes identity — it never compares the HTML. An inline `{ __html: … }` therefore
 * tore down and rebuilt every bubble's DOM on every render of the list, which
 * happens on each chunk of a streaming reply: a selection in an earlier message
 * collapsed, and a click could land on a node that had just been replaced.
 */
export const MessageBubble = memo(function MessageBubble({
  role,
  senderName,
  text,
  ts,
  onClick,
  selected,
  onEvidenceLinkClick,
  onExerciseLaunch,
}: MessageBubbleProps) {
  // Keyed on the text alone: the same markdown always renders to the same HTML.
  const body = useMemo(() => ({ __html: renderMarkdown(text) }), [text]);

  const classes = ['msg-row', role, onClick ? 'msg-clickable' : '', selected ? 'selected' : '']
    .filter(Boolean)
    .join(' ');

  function handleRowClick() {
    // A click that ends a text selection (e.g. selecting suggested code to copy)
    // should not be treated as a navigation click.
    if (window.getSelection()?.toString()) return;
    onClick?.(ts);
  }

  function handleBubbleClick(event: React.MouseEvent<HTMLDivElement>) {
    if (!onEvidenceLinkClick && !onExerciseLaunch) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    const anchor = target.closest('a');
    const href = anchor?.getAttribute('href');
    if (!href) return;
    // Internal exercise-launch links take priority; a real external link matches
    // neither parser and is left to open normally.
    if (onExerciseLaunch) {
      const exerciseId = parseExerciseLinkHref(href);
      if (exerciseId !== null) {
        event.preventDefault();
        event.stopPropagation();
        onExerciseLaunch(exerciseId);
        return;
      }
    }
    if (onEvidenceLinkClick) {
      const parsed = parseEvidenceLinkHref(href);
      if (!parsed) return;
      event.preventDefault();
      event.stopPropagation();
      onEvidenceLinkClick(parsed);
    }
  }

  return (
    <div className={classes} onClick={onClick ? handleRowClick : undefined}>
      <div className="msg-label">{senderName}</div>
      <div
        className="msg-bubble"
        onClick={handleBubbleClick}
        dangerouslySetInnerHTML={body}
      />
      <div className="msg-time">{formatTime(ts)}</div>
    </div>
  );
});
