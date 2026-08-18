import { useEffect, type ReactNode } from 'react';
import { useBackdropClose } from '../../hooks/useBackdropClose';

/**
 * A manager-facing debug payload, shown over the page rather than under it.
 *
 * These dumps used to render inline at the foot of the table that launched
 * them. On any table long enough to fill the viewport — which is most of them —
 * clicking Debug then appeared to do nothing at all: the payload was there,
 * several screens below the click. A dialog puts the answer where the question
 * was asked, and gives the JSON somewhere to scroll that is not the page.
 *
 * `payload` is rendered as formatted JSON. `children` sits above it for callers
 * with their own view controls (a JSON/Markdown toggle, say), and `body`
 * replaces the dump outright for callers that render their own — the copy
 * action still hands over the underlying text either way.
 */
type Props = {
  title: string;
  /** Which row this was opened from — the dialog is otherwise unattributed. */
  subtitle?: string | null;
  payload: unknown;
  /** Rendered instead of the JSON dump. */
  body?: ReactNode;
  /** What "Copy JSON" puts on the clipboard; defaults to the formatted payload. */
  copyText?: string;
  loading?: boolean;
  error?: string | null;
  onClose: () => void;
  children?: ReactNode;
};

export function DebugJsonModal({
  title,
  subtitle,
  payload,
  body,
  copyText,
  loading = false,
  error = null,
  onClose,
  children,
}: Props) {
  const backdrop = useBackdropClose(onClose);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const json = payload == null ? '' : JSON.stringify(payload, null, 2);
  const clipboard = copyText ?? json;

  return (
    <div className="modal-overlay" {...backdrop}>
      <div className="modal modal--debug-json" role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-header">
          <h3>{title}</h3>
          {subtitle && <p className="debug-json__subtitle">{subtitle}</p>}
        </div>

        {children}

        {loading && <p className="text-muted">Loading…</p>}
        {error && <p className="alert alert--error">{error}</p>}
        {!loading && !error && body}
        {!loading && !error && !body && payload != null && (
          <pre className="profile-text debug-json__body" data-testid="debug-json">
            {json}
          </pre>
        )}

        <div className="modal-actions">
          {clipboard && (
            <button
              className="btn-secondary"
              onClick={() => { void navigator.clipboard?.writeText(clipboard); }}
            >
              Copy JSON
            </button>
          )}
          <button className="btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
