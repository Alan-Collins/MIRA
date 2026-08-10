import type { ReactNode } from 'react';

type ConfirmDeleteModalProps = {
  title: string;
  itemLabel: ReactNode;
  childCounts?: Record<string, number> | null;
  // Wording for the escape hatch. Defaults to "Back", which fits a dialog opened from a
  // Delete button — nothing has happened yet, so leaving changes nothing. Callers where
  // backing out actually *undoes* staged work should say so instead.
  backLabel?: string;
  onConfirm: () => void;
  onBack: () => void;
};

export function ConfirmDeleteModal({
  title,
  itemLabel,
  childCounts,
  backLabel = 'Back',
  onConfirm,
  onBack,
}: ConfirmDeleteModalProps) {
  const nonZero = childCounts
    ? Object.entries(childCounts).filter(([, count]) => count > 0)
    : [];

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
        <div className="modal-actions">
          <button type="button" className="btn-secondary" onClick={onBack}>
            {backLabel}
          </button>
          <button type="button" className="btn-danger" onClick={onConfirm}>
            Confirm delete
          </button>
        </div>
      </div>
    </div>
  );
}
