import { useState } from 'react';
import { Tooltip } from '../Tooltip';

export type ConversationMeta = {
  conv_id: string;
  title: string | null;
  created_at: string;
  last_message_at: string | null;
};

type Props = {
  conversations: ConversationMeta[];
  activeConvId: string | null;
  onSelect: (convId: string) => void;
  onNew: () => void;
  onRename: (convId: string, title: string) => void;
  onDelete?: (convId: string) => void;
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

export function ConversationSidebar({ conversations, activeConvId, onSelect, onNew, onRename, onDelete, newButtonDisabled, newButtonTooltip, reviewQueueCount = 0, onOpenReviewQueue }: Props) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editValue, setEditValue] = useState('');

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
                    {conv.title || `Conversation ${i + 1}`}
                  </span>
                  <span className="conv-sidebar__date">
                    {relativeDate(conv.last_message_at ?? conv.created_at)}
                  </span>
                </button>
                {onDelete && (
                  <button
                    className="conv-sidebar__delete-btn"
                    aria-label="Delete conversation"
                    onClick={(e) => { e.stopPropagation(); onDelete(conv.conv_id); }}
                  >
                    🗑
                  </button>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </aside>
  );
}
