import { describe, it, expect } from 'vitest';
import {
  resolveTourFetch,
  TOUR_STATS,
  TOUR_BANNER,
  TOUR_EXERCISE_COUNTS,
  TOUR_OBJECTIVES,
  TOUR_CONVERSATIONS,
} from './demoData';

describe('resolveTourFetch', () => {
  const cases: Array<[string, unknown]> = [
    ['/me/stats', TOUR_STATS],
    ['/banner', TOUR_BANNER],
    ['/exercises/counts', TOUR_EXERCISE_COUNTS],
    ['/me/objectives', TOUR_OBJECTIVES],
  ];

  it.each(cases)('returns 200 JSON for %s matching the canned constant', async (path, expected) => {
    const resp = resolveTourFetch(path);
    expect(resp.status).toBe(200);
    expect(resp.headers.get('content-type')).toContain('application/json');
    await expect(resp.json()).resolves.toEqual(expected);
  });

  it('keys on the pathname, ignoring an absolute origin and query string', async () => {
    const resp = resolveTourFetch('https://mira.example/me/stats?x=1');
    expect(resp.status).toBe(200);
    await expect(resp.json()).resolves.toEqual(TOUR_STATS);
  });

  it('accepts a Request object', async () => {
    const resp = resolveTourFetch(new Request('http://localhost/banner'));
    expect(resp.status).toBe(200);
    await expect(resp.json()).resolves.toEqual(TOUR_BANNER);
  });

  it('returns 404 for an unmapped path (e.g. an optout POST)', () => {
    expect(resolveTourFetch('/me/objectives/7/optout').status).toBe(404);
    expect(resolveTourFetch('/totally/unknown').status).toBe(404);
  });
});

describe('TOUR_OBJECTIVES story', () => {
  const objectives = TOUR_OBJECTIVES.sections.flatMap((s) =>
    s.modules.flatMap((m) => m.objectives),
  );

  it('never enables opt-out (no unmapped optout calls during the tour)', () => {
    expect(TOUR_OBJECTIVES.optout_enabled).toBe(false);
  });

  it('includes at least one fully mastered objective', () => {
    expect(objectives.some((o) => o.student_state === 'mastered')).toBe(true);
  });

  it('includes an objective with mastered + partial + not_observed criteria', () => {
    const mixed = objectives.find((o) => {
      const states = new Set((o.criteria ?? []).map((c) => c.student_state));
      return states.has('mastered') && states.has('partial') && states.has('not_observed');
    });
    expect(mixed).toBeDefined();
  });

  it('includes a "shown with help" objective (partial + pending_unassisted) with targeting exercises', () => {
    // The DNA ambiguous-base objective the student completed only with the pair
    // partner's help: in progress, with the key criterion capped pending an
    // unassisted re-demonstration — the gap the mentor chat helps lock in.
    const shownWithHelp = objectives.find(
      (o) =>
        o.student_state === 'partial' &&
        (o.criteria ?? []).some((c) => c.pending_unassisted),
    );
    expect(shownWithHelp).toBeDefined();
    expect(shownWithHelp!.targeting_exercises.length).toBeGreaterThan(0);
    // No objective in the tour profile is left as an unresolved misconception.
    expect(objectives.some((o) => o.student_state === 'misconception')).toBe(false);
  });
});

describe('TOUR_CONVERSATIONS', () => {
  it('provides 3–5 canned prior conversation titles', () => {
    expect(TOUR_CONVERSATIONS.length).toBeGreaterThanOrEqual(3);
    expect(TOUR_CONVERSATIONS.length).toBeLessThanOrEqual(5);
    for (const c of TOUR_CONVERSATIONS) {
      expect(typeof c.conv_id).toBe('string');
      expect(c.title && c.title.length).toBeTruthy();
    }
  });
});
