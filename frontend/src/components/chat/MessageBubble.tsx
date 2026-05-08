import { renderMarkdown } from '../../lib/markdown';
import { parseEvidenceLinkHref, type EvidenceLinkTarget } from '../../lib/evidenceLinks';

interface MessageBubbleProps {
  role: 'user' | 'peer';
  senderName: string;
  text: string;
  ts: string;
  onClick?: () => void;
  selected?: boolean;
  onEvidenceLinkClick?: (target: EvidenceLinkTarget) => void;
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
}: MessageBubbleProps) {
  const classes = ['msg-row', role, onClick ? 'msg-clickable' : '', selected ? 'selected' : '']
    .filter(Boolean)
    .join(' ');

  function handleBubbleClick(event: React.MouseEvent<HTMLDivElement>) {
    if (!onEvidenceLinkClick) return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    const anchor = target.closest('a');
    const href = anchor?.getAttribute('href');
    if (!href) return;
    const parsed = parseEvidenceLinkHref(href);
    if (!parsed) return;
    event.preventDefault();
    event.stopPropagation();
    onEvidenceLinkClick(parsed);
  }

  return (
    <div className={classes} onClick={onClick}>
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
