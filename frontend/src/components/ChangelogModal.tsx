import { useState } from 'react';
import { useBackdropClose } from '../hooks/useBackdropClose';
import { formatDateTime } from '../lib/datetime';
import { renderMarkdown } from '../lib/markdown';

export type ChangelogEntry = {
  id: number;
  created_at: string;
  severity: string;
  sessions_reset: boolean;
  topic_uid: string;
  student_note: string;
  redacted: boolean;
  /** Manager view only. */
  internal_note?: string;
};

type Props = {
  title: string;
  entries: ChangelogEntry[];
  timeZone: string;
  /** Entry ids the student has not read, marked out in the list. */
  unreadIds?: number[];
  /**
   * Manager view: show the Public/Internal tabs and offer redaction. Students
   * never receive the internal note at all — it is filtered server-side, not
   * hidden here.
   */
  manager?: boolean;
  onRedact?: (entryId: number) => void;
  /** Human label for a TA topic uid, so entries can say which topic they are about. */
  topicLabel?: (topicUid: string) => string | null;
  onClose: () => void;
};

type Tab = 'public' | 'internal';

/**
 * The full changelog, newest first.
 *
 * A modal rather than a tooltip because the list grows without bound: a
 * changelog cannot scroll or render markdown inside a hover target, and the
 * notes are authored as markdown.
 */
export function ChangelogModal({
  title,
  entries,
  timeZone,
  unreadIds = [],
  manager = false,
  onRedact,
  topicLabel,
  onClose,
}: Props) {
  const backdrop = useBackdropClose(onClose);
  const [tab, setTab] = useState<Tab>('public');
  const unread = new Set(unreadIds);

  const shown = manager && tab === 'internal'
    ? entries.filter((e) => (e.internal_note ?? '').trim())
    : entries.filter((e) => e.student_note.trim() || e.redacted);

  return (
    <div className="modal-overlay" {...backdrop}>
      <div
        className="modal modal--changelog"
        role="dialog"
        aria-modal="true"
        aria-label={`What changed in ${title}`}
      >
        <div className="modal-header">
          <h3>What changed</h3>
          <button className="btn-icon" aria-label="Close" onClick={onClose}>×</button>
        </div>

        {manager && (
          <div className="changelog-tabs" role="tablist" aria-label="Changelog audience">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'public'}
              className={`changelog-tab${tab === 'public' ? ' changelog-tab--active' : ''}`}
              onClick={() => setTab('public')}
            >
              Public
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'internal'}
              className={`changelog-tab${tab === 'internal' ? ' changelog-tab--active' : ''}`}
              onClick={() => setTab('internal')}
            >
              Internal
            </button>
          </div>
        )}

        {shown.length === 0 ? (
          <p className="changelog-empty">
            {manager && tab === 'internal'
              ? 'No internal notes yet.'
              : 'No changes have been recorded yet.'}
          </p>
        ) : (
          <ol className="changelog-list">
            {shown.map((entry) => {
              const when = formatDateTime(entry.created_at, timeZone) ?? entry.created_at;
              const topic = entry.topic_uid ? topicLabel?.(entry.topic_uid) : null;
              const body = manager && tab === 'internal'
                ? entry.internal_note ?? ''
                : entry.student_note;
              return (
                <li key={entry.id} className="changelog-entry">
                  <h4 className="changelog-entry__when">
                    {when}
                    {topic && <span className="changelog-entry__topic"> · {topic}</span>}
                    {unread.has(entry.id) && (
                      <span className="changelog-entry__new"> · New</span>
                    )}
                  </h4>
                  {entry.sessions_reset && (
                    <p className="changelog-entry__reset">
                      Sessions were reset for this change.
                    </p>
                  )}
                  {entry.redacted && !(manager && tab === 'internal') ? (
                    <p className="changelog-entry__redacted">
                      This note was withdrawn.
                    </p>
                  ) : (
                    <div
                      className="help-content changelog-entry__note"
                      dangerouslySetInnerHTML={{ __html: renderMarkdown(body) }}
                    />
                  )}
                  {manager && tab === 'public' && !entry.redacted && onRedact && (
                    <button
                      type="button"
                      className="btn-secondary changelog-entry__redact"
                      onClick={() => onRedact(entry.id)}
                    >
                      Withdraw this note
                    </button>
                  )}
                </li>
              );
            })}
          </ol>
        )}
      </div>
    </div>
  );
}
