import { useId, useState } from 'react';
import type { ReactNode } from 'react';

type ConfirmDeleteModalProps = {
  title: string;
  itemLabel: ReactNode;
  childCounts?: Record<string, number> | null;
  // Wording for the escape hatch. Defaults to "Back", which fits a dialog opened from a
  // Delete button — nothing has happened yet, so leaving changes nothing. Callers where
  // backing out actually *undoes* staged work should say so instead.
  backLabel?: string;
  // When set, the manager must type this exact string before Confirm becomes live.
  // Reserved for deletes whose blast radius is a whole term of other people's work
  // (a course run), where the impact list alone is not enough friction — and where,
  // once MIRA runs several courses at once, the row on screen may not be the one the
  // manager has in mind. Left unset, the dialog behaves exactly as before.
  confirmPhrase?: string;
  onConfirm: () => void;
  onBack: () => void;
};

export function ConfirmDeleteModal({
  title,
  itemLabel,
  childCounts,
  backLabel = 'Back',
  confirmPhrase,
  onConfirm,
  onBack,
}: ConfirmDeleteModalProps) {
  const [typed, setTyped] = useState('');
  const inputId = useId();
  const nonZero = childCounts
    ? Object.entries(childCounts).filter(([, count]) => count > 0)
    : [];
  const confirmBlocked = confirmPhrase !== undefined && typed.trim() !== confirmPhrase;

  return (
    <div className="modal-overlay">
      <div className="modal" role="dialog" aria-modal="true" aria-label={title}>
        <h2>{title}</h2>
        <p>Permanently delete {itemLabel}?</p>
        {childCounts === null && <p>Checking impact…</p>}
        {childCounts !== null && nonZero.length > 0 && (
          <>
            <p>The following associated items will also be deleted:</p>
            <ul>
              {nonZero.map(([kind, count]) => (
                <li key={kind}>
                  {count} {kind}
                </li>
              ))}
            </ul>
          </>
        )}
        {confirmPhrase !== undefined && (
          <p>
            <label htmlFor={inputId}>
              Type <strong>{confirmPhrase}</strong> to confirm
            </label>
            <input
              id={inputId}
              value={typed}
              autoComplete="off"
              onChange={(e) => setTyped(e.target.value)}
            />
          </p>
        )}
        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onBack}>
            {backLabel}
          </button>
          <button
            type="button"
            className="btn-danger"
            disabled={confirmBlocked}
            onClick={onConfirm}
          >
            Confirm delete
          </button>
        </div>
      </div>
    </div>
  );
}
