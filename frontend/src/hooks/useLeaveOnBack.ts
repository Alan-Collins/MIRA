import { useEffect, useRef } from 'react';

/**
 * Runs `onBack` when the user navigates away via the browser Back/Forward
 * buttons (a `popstate` event).
 *
 * The app router in `App.tsx` performs the actual route change on `popstate`;
 * exercise views use this hook to run their "still in progress" cleanup first,
 * so pressing Back leaves an exercise without a confirmation modal — exactly as
 * if the user had clicked "Still in progress" on the leave-confirmation modal.
 *
 * `onBack` is read through a ref so callers can pass a fresh closure (capturing
 * the current `convId`/`send`) on every render without re-registering the
 * listener.
 */
export function useLeaveOnBack(onBack: () => void): void {
  const ref = useRef(onBack);
  useEffect(() => {
    ref.current = onBack;
  });
  useEffect(() => {
    const handler = () => ref.current();
    window.addEventListener('popstate', handler);
    return () => window.removeEventListener('popstate', handler);
  }, []);
}
