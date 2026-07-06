import { useBackdropClose } from '../hooks/useBackdropClose';
import type { Debrief } from '../lib/debrief';

type Props = {
  debrief: Debrief | null;
  message: string | null;
  onClose: () => void;
  /** When provided, renders a "Discuss with my mentor" button (only once data is loaded). */
  onDiscuss?: () => void;
  /** When provided, renders a "Dismiss review flag" button that clears the badge. */
  onClear?: () => void;
};

/**
 * Presentational post-session debrief modal. Renders whatever topics are in
 * `debrief.topics`, so callers pass an already-filtered debrief (e.g. a single
 * topic for a persona card, or all topics for the parent exercise card).
 */
export function DebriefModal({ debrief, message, onClose, onDiscuss, onClear }: Props) {
  const backdrop = useBackdropClose(onClose);
  return (
    <div className="modal-overlay" {...backdrop}>
      <div className="modal modal--debrief" role="dialog" aria-modal="true">
        <div className="modal-header">
          <h3>Session Debrief</h3>
        </div>
        {debrief === null && message === null && <p className="text-muted">Loading…</p>}
        {message && <p className="text-muted">{message}</p>}
        {debrief && debrief.topics.map((topic) => (
          <section key={topic.topic_uid} className="debrief-topic">
            <h4>{topic.topic_question}</h4>
            {!topic.assessed && <p className="text-muted">Not analyzed yet.</p>}
            {topic.assessed && topic.total_components > 0 && (
              <p className="debrief-topic__coverage">
                {topic.covered_components} of {topic.total_components} key ideas covered
              </p>
            )}
            {topic.not_independently_completed && (
              <p className="debrief-topic__assisted">
                Did not independently complete the exercise objectives (mentor help was used).
              </p>
            )}
            {topic.assessed && topic.flagged.length === 0 && (
              <p className="debrief-topic__clear">Nothing flagged — nice work.</p>
            )}
            {topic.flagged.length > 0 && (
              <ul className="debrief-topic__flags">
                {topic.flagged.map((flag) => (
                  <li
                    key={`${flag.objective_slug}-${flag.status}`}
                    className={`debrief-flag debrief-flag--${flag.status}`}
                  >
                    {flag.status === 'misconception' ? (
                      <p>
                        <strong>Worth double-checking — {flag.objective_label}:</strong>{' '}
                        {flag.note}
                      </p>
                    ) : (
                      <p>
                        Part of this topic didn't get fully resolved — worth
                        reviewing {flag.objective_label}.
                      </p>
                    )}
                    {flag.material_pointers.length > 0 && (
                      <ul className="debrief-flag__materials">
                        {flag.material_pointers.map((pointer) => (
                          <li key={`${pointer.material_slug}-${pointer.anchor ?? ''}`}>
                            Review: {pointer.anchor ? `§${pointer.anchor} — ` : ''}
                            {pointer.material_title}
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
        <div className="modal-actions">
          <button className="btn-secondary" onClick={onClose}>
            Close
          </button>
          {debrief && onClear && (
            <button className="btn-secondary" onClick={onClear}>
              Dismiss review flag
            </button>
          )}
          {debrief && onDiscuss && (
            <button className="btn-primary" onClick={onDiscuss}>
              Discuss with my mentor
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
