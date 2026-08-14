import { useState } from 'react';
import { useBackdropClose } from '../../hooks/useBackdropClose';
import { renderMarkdown } from '../../lib/markdown';
import { formatDateTime } from '../../lib/datetime';
import { Tooltip } from '../Tooltip';
import {
  fetchShareSummary,
  fetchShareTranscript,
  type PendingShare,
} from '../../lib/reviewQueue';

type Props = {
  items: PendingShare[];
  /** When true, "Start review" is disabled (the summarization pipeline is running). */
  startDisabled?: boolean;
  startDisabledReason?: string;
  onStartReview: (shareId: number) => void;
  onClose: () => void;
};

type PreviewKind = 'summary' | 'transcript';
type PreviewState = { kind: PreviewKind; loading: boolean; content: string | null };

const BROWSER_TZ =
  Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

/**
 * The mentor review queue: one row per pending share. Each row can expand an
 * inline read-only preview (session summary or transcript, lazily fetched) and
 * offers "Start review", which opens a mentor session scoped to that exercise.
 */
export function ReviewQueueModal({
  items,
  startDisabled,
  startDisabledReason,
  onStartReview,
  onClose,
}: Props) {
  // Per-share expanded preview, keyed by share id. Absent = collapsed.
  const [previews, setPreviews] = useState<Record<number, PreviewState>>({});
  const backdrop = useBackdropClose(onClose);

  async function togglePreview(item: PendingShare, kind: PreviewKind) {
    const current = previews[item.id];
    if (current && current.kind === kind) {
      // Same button toggles the preview closed.
      setPreviews((prev) => {
        const next = { ...prev };
        delete next[item.id];
        return next;
      });
      return;
    }
    setPreviews((prev) => ({ ...prev, [item.id]: { kind, loading: true, content: null } }));
    const content =
      kind === 'summary'
        ? await fetchShareSummary(item.id)
        : await fetchShareTranscript(item.exercise_id);
    setPreviews((prev) => ({ ...prev, [item.id]: { kind, loading: false, content } }));
  }

  const startBtn = (item: PendingShare) => {
    const btn = (
      <button
        className="btn-primary btn-sm"
        disabled={startDisabled}
        onClick={() => onStartReview(item.id)}
      >
        Start review
      </button>
    );
    return startDisabled && startDisabledReason ? (
      <Tooltip text={startDisabledReason}>{btn}</Tooltip>
    ) : (
      btn
    );
  };

  return (
    <div className="modal-overlay" {...backdrop}>
      <div
        className="modal modal--review-queue"
        role="dialog"
        aria-modal="true"
        aria-label="Review queue"
      >
        <div className="modal-header">
          <h3>Review queue</h3>
        </div>
        {items.length === 0 ? (
          <p className="text-muted">Nothing shared to review right now.</p>
        ) : (
          <ul className="review-queue__list">
            {items.map((item) => {
              const preview = previews[item.id];
              return (
                <li key={item.id} className="review-queue__item">
                  <div className="review-queue__head">
                    <div className="review-queue__meta">
                      <span className="review-queue__title">{item.exercise_title}</span>
                      {item.topic_question && (
                        <span className="review-queue__topic">{item.topic_question}</span>
                      )}
                      <span className="review-queue__date">
                        Shared {formatDateTime(item.shared_at, BROWSER_TZ) ?? ''}
                      </span>
                      {!item.has_summary && (
                        // Without this the row just omits "View summary", which
                        // reads as an empty summary rather than one still being
                        // written. Not a gate: your mentor reads the transcript
                        // and the exercise itself either way.
                        <span className="review-queue__pending">
                          Still writing up this session — your mentor will read the
                          transcript instead.
                        </span>
                      )}
                    </div>
                    <div className="review-queue__actions">
                      {item.has_summary && (
                        <button
                          className="btn-secondary btn-sm"
                          aria-pressed={preview?.kind === 'summary'}
                          onClick={() => void togglePreview(item, 'summary')}
                        >
                          View summary
                        </button>
                      )}
                      <button
                        className="btn-secondary btn-sm"
                        aria-pressed={preview?.kind === 'transcript'}
                        onClick={() => void togglePreview(item, 'transcript')}
                      >
                        View transcript
                      </button>
                      {startBtn(item)}
                    </div>
                  </div>
                  {preview && (
                    <div className="review-queue__preview">
                      {preview.loading ? (
                        <p className="text-muted">Loading…</p>
                      ) : preview.content ? (
                        <div
                          className="review-queue__markdown"
                          dangerouslySetInnerHTML={{ __html: renderMarkdown(preview.content) }}
                        />
                      ) : (
                        <p className="text-muted">
                          {preview.kind === 'summary'
                            ? 'No summary available yet.'
                            : 'No transcript available.'}
                        </p>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        <div className="modal-actions">
          <button className="btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
