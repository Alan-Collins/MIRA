import type { ReactNode } from 'react';

type ConfirmDeleteModalProps = {
  title: string;
  itemLabel: ReactNode;
  childCounts?: Record<string, number> | null;
  onConfirm: () => void;
  onBack: () => void;
};

export function ConfirmDeleteModal({
  title,
  itemLabel,
  childCounts,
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
            Back
          </button>
          <button type="button" className="btn-danger" onClick={onConfirm}>
            Confirm delete
          </button>
        </div>
      </div>
    </div>
  );
}
