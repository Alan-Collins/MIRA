import type { ParsedRoute } from '../lib/routeUrl';

// The full declarative `TOUR_STEPS` table (design §3) lands in session 04. This
// file exists now only to host `remapRouteForTour`, which App.tsx applies to
// navigation while the tour is active so real exercise/mentor entry points land
// on the purpose-built, zero-network tour views instead of the raw ones.

/**
 * While the tour is active, redirect the real pair-coding and mentor entry
 * points to their tour stand-ins. Every other route is returned unchanged.
 */
export function remapRouteForTour(parsed: ParsedRoute): ParsedRoute {
  if (
    parsed.route === 'exercise-list' &&
    (parsed.state as { kind?: string } | undefined)?.kind === 'pair_coding'
  ) {
    return { route: 'tour-pair-coding' };
  }
  if (parsed.route === 'mentor-standalone') {
    return { route: 'tour-mentor' };
  }
  return parsed;
}
