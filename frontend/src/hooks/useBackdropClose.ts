import { useCallback, useRef } from 'react';
import type { MouseEvent as ReactMouseEvent } from 'react';

/**
 * Props for a modal backdrop (`.modal-overlay`) so it dismisses only on a
 * genuine backdrop click — one whose press *and* release both land on the
 * overlay itself.
 *
 * This matters for resizable modals: dragging the corner resize grip starts the
 * gesture on the dialog and can release the mouse over the backdrop. The browser
 * then fires a `click` on the overlay (the nearest common ancestor of the press
 * and release), which would otherwise dismiss the modal mid-resize. Requiring
 * the press to have also started on the overlay ignores those stray clicks.
 *
 * Because the returned `onClick` already checks `target === currentTarget`,
 * inner content does not need its own `stopPropagation` to avoid dismissing.
 *
 * Pass `undefined` to disable dismissal (e.g. while an action is in flight).
 */
export function useBackdropClose(onClose: (() => void) | undefined) {
  const pressedOnBackdrop = useRef(false);

  const onMouseDown = useCallback((event: ReactMouseEvent) => {
    pressedOnBackdrop.current = event.target === event.currentTarget;
  }, []);

  const onClick = useCallback(
    (event: ReactMouseEvent) => {
      if (!onClose) return;
      if (event.target === event.currentTarget && pressedOnBackdrop.current) {
        onClose();
      }
    },
    [onClose],
  );

  return { onMouseDown, onClick };
}
