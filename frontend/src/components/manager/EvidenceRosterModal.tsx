import { useBackdropClose } from '../../hooks/useBackdropClose';
import { displayUserName } from '../../views/reporting/shared';
import type { RosterEntry } from '../../views/reporting/types';

type Props = {
  /** Which count this is — the column and the row it was opened from. */
  title: string;
  entries: RosterEntry[];
  /** What an entry is. A regression roster holds two sessions per student. */
  unit?: 'student' | 'session';
  /** Open the evidence pager at this position in `entries`. */
  onSelect: (index: number) => void;
  onClose: () => void;
};

/**
 * The students behind one count, each linking to their own session.
 *
 * The list comes before the transcripts on purpose: a count of twenty is a
 * roster to scan, not twenty modals to open. Choosing one hands the whole list
 * to the evidence pager, so reading several is stepping right rather than
 * coming back here each time.
 */
export function EvidenceRosterModal({ title, entries, unit = 'student', onSelect, onClose }: Props) {
  const backdrop = useBackdropClose(onClose);
  const openable = entries.filter((entry) => entry.evidence_link).length;

  return (
    <div className="modal-overlay" {...backdrop}>
      <div className="modal roster-modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-header">
          <div>
            <h3>{title}</h3>
            <p className="text-muted">
              {entries.length} {entries.length === 1 ? unit : `${unit}s`}
            </p>
          </div>
          <button className="btn-icon" aria-label="Close" onClick={onClose}>×</button>
        </div>

        <div className="roster-modal__body">
          {openable > 1 && (
            <button className="btn-secondary btn-small" onClick={() => onSelect(0)}>
              Read all {openable} transcripts
            </button>
          )}
          <ul className="roster-list">
            {entries.map((entry, index) => (
              <li key={`${entry.user_id}-${index}`} className="roster-list__item">
                {entry.evidence_link ? (
                  <button className="roster-list__button" onClick={() => onSelect(index)}>
                    <span className="roster-list__name">{displayUserName(entry)}</span>
                    {entry.detail && <span className="roster-list__detail">{entry.detail}</span>}
                  </button>
                ) : (
                  <div className="roster-list__button roster-list__button--inert">
                    <span className="roster-list__name">{displayUserName(entry)}</span>
                    <span className="roster-list__detail">No session recorded</span>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
