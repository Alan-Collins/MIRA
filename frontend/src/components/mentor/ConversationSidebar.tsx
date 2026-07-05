import { useEffect, useRef, useState } from 'react';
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
  /** Pending shares count; when > 0 a "Review queue (N)" button is shown. */
  reviewQueueCount?: number;
  onOpenReviewQueue?: () => void;
};

function relativeDate(iso: string | null): string {
  if (!iso) return '';
  const diff = Date.now() - new Date(iso).getTime();
  const days = Math.floor(diff / 86_400_000);
  if (days === 0) return 'today';
  if (days === 1) return 'yesterday';
  return `${days} days ago`;
}

export function ConversationSidebar({ conversations, activeConvId, onSelect, onNew, onRename, onDelete, onToggleStar, onReport, newButtonDisabled, newButtonTooltip, reviewQueueCount = 0, onOpenReviewQueue }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const copiedTimer = useRef<number | null>(null);
  useEffect(() => () => {
    if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current);
  }, []);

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
    if (copiedTimer.current !== null) window.clearTimeout(copiedTimer.current);
    copiedTimer.current = window.setTimeout(() => setCopiedId(null), 1500);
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
        {reviewQueueCount > 0 && onOpenReviewQueue && (
          <button
            className="btn-secondary conv-sidebar__queue-btn"
            onClick={onOpenReviewQueue}
          >
            Review queue ({reviewQueueCount})
          </button>
        )}
      </div>
      <ul className="conv-sidebar__list">
        {conversations.map((conv, i) => (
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
