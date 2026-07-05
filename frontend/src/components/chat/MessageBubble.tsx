import { renderMarkdown } from '../../lib/markdown';
import { parseEvidenceLinkHref, type EvidenceLinkTarget } from '../../lib/evidenceLinks';
import { parseExerciseLinkHref } from '../../lib/exerciseLinks';

interface MessageBubbleProps {
  role: 'user' | 'peer';
  senderName: string;
  text: string;
  ts: string;
  onClick?: () => void;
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

export function MessageBubble({
  role,
  senderName,
  text,
  ts,
  onClick,
  selected,
  onEvidenceLinkClick,
  onExerciseLaunch,
}: MessageBubbleProps) {
  const classes = ['msg-row', role, onClick ? 'msg-clickable' : '', selected ? 'selected' : '']
    .filter(Boolean)
    .join(' ');

  function handleRowClick() {
    // A click that ends a text selection (e.g. selecting suggested code to copy)
    // should not be treated as a navigation click.
    if (window.getSelection()?.toString()) return;
    onClick?.();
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
        dangerouslySetInnerHTML={{ __html: renderMarkdown(text) }}
      />
      <div className="msg-time">{formatTime(ts)}</div>
    </div>
  );
}
