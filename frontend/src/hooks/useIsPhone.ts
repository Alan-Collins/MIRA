import { useEffect, useState } from 'react';

/**
 * Phone breakpoint shared by the JS layout logic and the CSS media queries.
 * Keep this value in sync with the `@media (max-width: 700px)` rules in the
 * style files (global.css, mentor-standalone.css, topbar.css, …).
 */
export const PHONE_MAX_WIDTH = 700;
const QUERY = `(max-width: ${PHONE_MAX_WIDTH}px)`;

/**
 * Returns `true` when the viewport is at or below the phone breakpoint.
 *
 * Used by views to switch from the desktop side-by-side layout to a single
 * panel with a top segmented toggle. Falls back to `false` when `matchMedia`
 * is unavailable (e.g. SSR or test environments without it), so the desktop
 * layout is the safe default.
 */
export function useIsPhone(): boolean {
  const [isPhone, setIsPhone] = useState<boolean>(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return false;
    return window.matchMedia(QUERY).matches;
  });

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return;
    const mql = window.matchMedia(QUERY);
    const onChange = (e: MediaQueryListEvent | { matches: boolean }) => setIsPhone(e.matches);
    // Sync once in case the viewport changed between initial state and effect.
    setIsPhone(mql.matches);
    mql.addEventListener('change', onChange);
    return () => mql.removeEventListener('change', onChange);
  }, []);

  return isPhone;
}
