import { renderMarkdown } from '../../lib/markdown';

interface MessageBubbleProps {
  role: 'user' | 'peer';
  senderName: string;
  text: string;
  ts: string;
}

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

export function MessageBubble({ role, senderName, text, ts }: MessageBubbleProps) {
  return (
    <div className={`msg-row ${role}`}>
      <div className="msg-label">{senderName}</div>
      <div className="msg-bubble" dangerouslySetInnerHTML={{ __html: renderMarkdown(text) }} />
      <div className="msg-time">{formatTime(ts)}</div>
    </div>
  );
}
