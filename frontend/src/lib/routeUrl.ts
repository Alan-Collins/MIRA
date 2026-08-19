// Hash-based URL codec for the app router.
//
// The SPA and REST API share one origin (FastAPI mounts StaticFiles at `/`), so
// path-based routes could shadow REST endpoints. We use hash URLs instead
// (`/#/help/pair-coding`), which the server never sees. This module is the single
// source of truth for turning a route + its URL-serializable state into a hash and
// back. Rich, non-serializable route state (full exercise objects, live-session
// launch state) never lives in the hash — see `deepLinkFallback` for how such
// routes degrade when entered cold from a URL.

import type { AppRoute } from './navigate';

/** One URL segment per route. Must be unique so the reverse map is unambiguous. */
const SEGMENT_BY_ROUTE: Record<AppRoute, string> = {
  login: 'login',
  'lti-launch': 'lti-launch',
  'user-home': 'home',
  'manager-home': 'manager',
  practice: 'practice',
  'my-progress': 'my-progress',
  account: 'account',
  content: 'content',
  'people-progress': 'people-progress',
  system: 'system',
  'ta-office-hours': 'ta-office-hours',
  'pair-coding': 'pair-coding',
  'broken-code': 'broken-code',
  'predict-run': 'predict-run',
  'ai-assisted-dev': 'ai-assisted-dev',
  'exercise-list': 'exercises',
  'persona-select': 'persona-select',
  'exercise-config': 'exercise-config',
  'course-config': 'course-config',
  'course-packages': 'course-packages',
  'user-management': 'users',
  settings: 'settings',
  'mentor-standalone': 'mentor',
  objectives: 'objectives',
  'exercise-history': 'history',
  testout: 'testout',
  help: 'help',
  'system-config': 'system-config',
  'runner-images': 'runner-images',
  reporting: 'reporting',
  'issue-reports': 'issue-reports',
  'code-playground': 'code-playground',
  'tour-pair-coding': 'tour-pair-coding',
  'tour-mentor': 'tour-mentor',
  'tour-chatbot': 'tour-chatbot',
};

const ROUTE_BY_SEGMENT: Record<string, AppRoute> = Object.fromEntries(
  (Object.entries(SEGMENT_BY_ROUTE) as [AppRoute, string][]).map(([route, seg]) => [seg, route]),
) as Record<string, AppRoute>;

const EXERCISE_KINDS = ['ta_office_hours', 'pair_coding', 'broken_code', 'predict_run'] as const;
type ExerciseKind = (typeof EXERCISE_KINDS)[number];

export interface ParsedRoute {
  route: AppRoute;
  state?: unknown;
}

/**
 * Live-session and object-carrying routes cannot be reconstructed from a URL, so a
 * cold deep-link into them falls back to the nearest listing page. In-app
 * navigation still passes the rich state directly and is unaffected.
 */
const DEEP_LINK_FALLBACK: Partial<Record<AppRoute, ParsedRoute>> = {
  'ta-office-hours': { route: 'exercise-list', state: { kind: 'ta_office_hours' } },
  'pair-coding': { route: 'exercise-list', state: { kind: 'pair_coding' } },
  'broken-code': { route: 'exercise-list', state: { kind: 'broken_code' } },
  'predict-run': { route: 'exercise-list', state: { kind: 'predict_run' } },
  'ai-assisted-dev': { route: 'exercise-list', state: { kind: 'ai_assisted_dev' } },
  'persona-select': { route: 'exercise-list', state: { kind: 'ta_office_hours' } },
  testout: { route: 'user-home' },
  // Tour session views only exist inside a live tour; a cold deep link into one
  // has no tour context, so fall back to login.
  'tour-pair-coding': { route: 'login' },
  'tour-mentor': { route: 'login' },
  'tour-chatbot': { route: 'login' },
};

/** Serialize a route + its URL-safe state to a location hash (e.g. `#/help/pair-coding`). */
export function routeToHash(route: AppRoute, state?: unknown): string {
  const seg = SEGMENT_BY_ROUTE[route];
  if (!seg) return '#/';
  let param: string | undefined;
  if (route === 'help') {
    param = (state as { section?: string } | undefined)?.section;
  } else if (route === 'exercise-list') {
    param = (state as { kind?: string } | undefined)?.kind;
  } else if (route === 'mentor-standalone' || route === 'exercise-history') {
    param = (state as { convId?: string } | undefined)?.convId;
  }
  const tail = param ? `/${encodeURIComponent(param)}` : '';
  return `#/${seg}${tail}`;
}

/** Parse a location hash back into a route + state, or null if it isn't a MIRA hash. */
export function parseHash(hash: string): ParsedRoute | null {
  const trimmed = hash.replace(/^#/, '').replace(/^\/+/, '');
  if (!trimmed) return null;
  // Drop any hash query string (e.g. the one-time `?ticket=` on `#/lti-launch`) so
  // the segment still resolves; route-specific state is not carried in the hash query.
  const [pathAndParam] = trimmed.split('?');
  const [seg, rawParam] = pathAndParam.split('/');
  const route = ROUTE_BY_SEGMENT[seg];
  if (!route) return null;
  const param = rawParam ? decodeURIComponent(rawParam) : undefined;

  if (route === 'help') {
    return param ? { route, state: { section: param } } : { route };
  }
  if (route === 'exercise-list') {
    const kind = (EXERCISE_KINDS as readonly string[]).includes(param ?? '')
      ? (param as ExerciseKind)
      : undefined;
    return kind ? { route, state: { kind } } : { route };
  }
  if (route === 'mentor-standalone' || route === 'exercise-history') {
    return param ? { route, state: { convId: param } } : { route };
  }
  return { route };
}

/**
 * Apply the cold-deep-link fallback for routes whose state can't come from a URL.
 * Returns the parsed route unchanged when no fallback is needed.
 */
export function deepLinkFallback(parsed: ParsedRoute): ParsedRoute {
  return DEEP_LINK_FALLBACK[parsed.route] ?? parsed;
}
