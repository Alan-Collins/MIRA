import { useBackdropClose } from '../hooks/useBackdropClose';
import { formatDateTime } from '../lib/datetime';

/**
 * The sessions a student has finished that the mentor cannot discuss yet,
 * because their summary is queued on a deferred (batch) LLM job.
 *
 * Rows lead with the exercise title: that is how a student recognises the work
 * they did. ``conv_id`` is an internal routing key, so it is offered only as a
 * copy action for support — the same treatment the exercise-history view gives
 * it. Clicking a row opens the ordinary read-only transcript.
 */

export type PendingSummary = {
  conv_id: string;
  kind: string;
  exercise_title: string | null;
  ended_at: string | null;
};

type Props = {
  items: PendingSummary[];
  onOpen: (convId: string) => void;
  onClose: () => void;
};

const BROWSER_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

// Mirrors ExerciseHistoryView's labels so the same session reads the same way
// wherever a student meets it.
const KIND_LABEL: Record<string, string> = {
  student: 'TA Office Hours',
  pair_coder: 'Pair Coding',
  broken_code: 'Broken Code',
  predict_run: 'Predict and Run',
  testout: 'Test Out',
  mentor_standalone: 'Mentor Chat',
};

function kindLabel(kind: string): string {
  return KIND_LABEL[kind] ?? kind;
}

export function PendingSummariesModal({ items, onOpen, onClose }: Props) {
  const backdrop = useBackdropClose(onClose);

  return (
    <div className="modal-overlay" {...backdrop}>
      <div
        className="modal modal--pending-summaries"
        role="dialog"
        aria-modal="true"
        aria-label="Sessions awaiting summary"
      >
        <div className="modal-header">
          <h3>Awaiting summary{items.length > 0 ? ` (${items.length})` : ''}</h3>
        </div>
        <p className="text-muted pending-summaries__intro">
          These sessions are still being written up. You can review them here,
          but the mentor may not know about them yet.
        </p>

        {items.length === 0 ? (
          <p className="text-muted">Nothing is waiting to be summarised.</p>
        ) : (
          <ul className="pending-summaries__list">
            {items.map((item) => {
              const ended = formatDateTime(item.ended_at, BROWSER_TZ);
              return (
                <li key={item.conv_id} className="pending-summaries__item">
                  <button
                    className="pending-summaries__open"
                    onClick={() => onOpen(item.conv_id)}
                  >
                    <span className="pending-summaries__title">
                      {item.exercise_title || kindLabel(item.kind)}
                    </span>
                    <span className="pending-summaries__meta">
                      {kindLabel(item.kind)}
                      {ended ? ` · ended ${ended}` : ''}
                    </span>
                  </button>
                  <button
                    className="btn-icon pending-summaries__copy"
                    aria-label={`Copy session ID for ${item.exercise_title || kindLabel(item.kind)}`}
                    title="Copy session ID"
                    onClick={() => { void navigator.clipboard?.writeText(item.conv_id); }}
                  >
                    ⧉
                  </button>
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
