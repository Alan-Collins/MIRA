import { useEffect, useState } from 'react';
import { Tooltip } from '../Tooltip';
import { CardMenu, type CardMenuItem } from '../CardMenu';

export type ConversationMeta = {
  conv_id: string;
  title: string | null;
  created_at: string;
  last_message_at: string | null;
  starred?: boolean;
};

type Props = {
  conversations: ConversationMeta[];
  activeConvId: string | null;
  onSelect: (convId: string) => void;
  onNew: () => void;
  onRename: (convId: string, title: string) => void;
  onDelete?: (convId: string) => void;
  /** Toggle the star on a conversation; receives the desired next state. */
  onToggleStar?: (convId: string, starred: boolean) => void;
  /** Open the "report an issue" flow for a conversation. */
  onReport?: (convId: string) => void;
  newButtonDisabled?: boolean;
  newButtonTooltip?: string;
  /**
   * Sessions queued for a deferred (batch) summary. Shown as a warning badge on
   * the New-conversation button rather than disabling it: a batch window runs to
   * hours, so blocking would lock the student out of the mentor entirely.
   */
  awaitingSummaryCount?: number;
  /** Pending shares count; when > 0 a "Review queue (N)" button is shown. */
  reviewQueueCount?: number;
  onOpenReviewQueue?: () => void;
};

/**
 * Warning marker for sessions whose summary has not landed yet. Advisory only —
 * the mentor still works, it just may not know about those sessions.
 */
function AwaitingSummaryBadge({ count }: { count: number }) {
  if (count <= 0) return null;
  const label =
    count === 1
      ? '1 session is still awaiting summary — the mentor may not know about it yet.'
      : `${count} sessions are still awaiting summary — the mentor may not know about them yet.`;
  return (
    <span
      className="conv-sidebar__awaiting-badge"
      role="img"
      aria-label={label}
      title={label}
    >
      ⚠
    </span>
  );
}

function relativeDate(iso: string | null): string {
  if (!iso) return '';
  const diff = Date.now() - new Date(iso).getTime();
  // Clamp to 0 so a timestamp a hair in the future (client/server clock skew) reads as "today"
  // rather than "-1 days ago".
  const days = Math.max(0, Math.floor(diff / 86_400_000));
  if (days === 0) return 'today';
  if (days === 1) return 'yesterday';
  return `${days} days ago`;
}

/** The instant a conversation was last touched — its last message, or failing that
 *  its creation. Used to order the list newest-first. */
function recencyOf(conv: ConversationMeta): number {
  const iso = conv.last_message_at ?? conv.created_at;
  const t = iso ? new Date(iso).getTime() : 0;
  return Number.isNaN(t) ? 0 : t;
}

export function ConversationSidebar({ conversations, activeConvId, onSelect, onNew, onRename, onDelete, onToggleStar, onReport, newButtonDisabled, newButtonTooltip, awaitingSummaryCount = 0, reviewQueueCount = 0, onOpenReviewQueue }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [starredOnly, setStarredOnly] = useState(false);
  useEffect(() => {
    if (copiedId === null) return;
    const timer = window.setTimeout(() => setCopiedId(null), 1500);
    return () => window.clearTimeout(timer);
  }, [copiedId]);

  function handleTitleClick(conv: ConversationMeta) {
    if (conv.conv_id === activeConvId) {
      setEditingId(conv.conv_id);
      setEditValue(conv.title ?? '');
    } else {
      onSelect(conv.conv_id);
    }
  }

  function handleBlur(convId: string) {
    setEditingId(null);
    if (editValue.trim() !== '') {
      onRename(convId, editValue);
    }
  }

  async function handleCopyId(convId: string) {
    try {
      await navigator.clipboard?.writeText(convId);
    } catch {
      return; // clipboard blocked — leave the row unchanged
    }
    setCopiedId(convId);
  }

  function menuItemsFor(conv: ConversationMeta): CardMenuItem[] {
    const items: CardMenuItem[] = [];
    if (onToggleStar) {
      items.push({
        label: conv.starred ? 'Unstar' : 'Star',
        onClick: () => onToggleStar(conv.conv_id, !conv.starred),
      });
    }
    if (onReport) {
      items.push({ label: 'Report an issue', onClick: () => onReport(conv.conv_id) });
    }
    items.push({ label: 'Copy conversation ID', onClick: () => { void handleCopyId(conv.conv_id); } });
    if (onDelete) {
      items.push({ label: 'Delete conversation', onClick: () => onDelete(conv.conv_id) });
    }
    return items;
  }

  // Newest-first, always. Starred conversations are no longer floated to the top —
  // instead the "Starred only" toggle filters the list down to them (still
  // newest-first), so the default view stays a pure recency timeline.
  const hasStarred = conversations.some((c) => c.starred);
  const visible = [...conversations]
    .filter((c) => !starredOnly || c.starred)
    .sort((a, b) => recencyOf(b) - recencyOf(a));

  return (
    <aside className="conv-sidebar">
      <div className="conv-sidebar__header">
        {newButtonTooltip ? (
          <Tooltip text={newButtonTooltip}>
            <button className="btn-primary conv-sidebar__new-btn" onClick={onNew} disabled={newButtonDisabled}>
              New conversation
            </button>
          </Tooltip>
        ) : (
          <button className="btn-primary conv-sidebar__new-btn" onClick={onNew} disabled={newButtonDisabled}>
            New conversation
          </button>
        )}
        {/* Sibling of the button, never a child: folding the warning into the
            button would rewrite its accessible name, and the warning is about
            the sessions, not about what the button does. */}
        <AwaitingSummaryBadge count={awaitingSummaryCount} />
        {reviewQueueCount > 0 && onOpenReviewQueue && (
          <button
            className="btn-secondary conv-sidebar__queue-btn"
            onClick={onOpenReviewQueue}
          >
            Review queue ({reviewQueueCount})
          </button>
        )}
        {hasStarred && (
          <label className="conv-sidebar__filter">
            <input
              type="checkbox"
              checked={starredOnly}
              onChange={(e) => setStarredOnly(e.target.checked)}
            />
            <span>★ Starred only</span>
          </label>
        )}
      </div>
      <ul className="conv-sidebar__list">
        {visible.map((conv, i) => (
          <li
            key={conv.conv_id}
            className={`conv-sidebar__item${conv.conv_id === activeConvId ? ' active' : ''}`}
          >
            {editingId === conv.conv_id ? (
              <input
                className="conv-sidebar__rename-input"
                aria-label="Rename conversation"
                value={editValue}
                autoFocus
                onChange={(e) => setEditValue(e.target.value)}
                onBlur={() => handleBlur(conv.conv_id)}
              />
            ) : (
              <div className="conv-sidebar__item-row">
                <button
                  className="conv-sidebar__item-btn"
                  onClick={() => handleTitleClick(conv)}
                >
                  <span className="conv-sidebar__title">
                    {conv.starred && <span className="conv-sidebar__star" aria-label="Starred">★ </span>}
                    {conv.title || `Conversation ${i + 1}`}
                  </span>
                  <span className="conv-sidebar__date">
                    {copiedId === conv.conv_id ? 'ID copied' : relativeDate(conv.last_message_at ?? conv.created_at)}
                  </span>
                </button>
                <CardMenu items={menuItemsFor(conv)} ariaLabel="Conversation actions" />
              </div>
            )}
          </li>
        ))}
      </ul>
    </aside>
  );
}
