import { describe, it, expect } from 'vitest';
import { routeToHash, parseHash, deepLinkFallback } from './routeUrl';
import type { AppRoute } from './navigate';

describe('routeToHash', () => {
  it('serializes a plain route', () => {
    expect(routeToHash('settings')).toBe('#/settings');
    expect(routeToHash('user-home')).toBe('#/home');
    expect(routeToHash('exercise-history')).toBe('#/history');
  });

  it('encodes the help section as a param', () => {
    expect(routeToHash('help', { section: 'pair-coding' })).toBe('#/help/pair-coding');
    expect(routeToHash('help')).toBe('#/help');
  });

  it('encodes the exercise-list kind as a param', () => {
    expect(routeToHash('exercise-list', { kind: 'pair_coding' })).toBe('#/exercises/pair_coding');
    expect(routeToHash('exercise-list')).toBe('#/exercises');
  });

  it('encodes the mentor conversation id as a param', () => {
    expect(routeToHash('mentor-standalone', { convId: 'abc-123' })).toBe('#/mentor/abc-123');
    expect(routeToHash('mentor-standalone')).toBe('#/mentor');
  });

  it('URL-encodes param values that contain reserved characters', () => {
    expect(routeToHash('mentor-standalone', { convId: 'a/b c' })).toBe('#/mentor/a%2Fb%20c');
  });
});

describe('parseHash', () => {
  it('returns null for an empty or bare hash', () => {
    expect(parseHash('')).toBeNull();
    expect(parseHash('#')).toBeNull();
    expect(parseHash('#/')).toBeNull();
  });

  it('returns null for an unknown segment', () => {
    expect(parseHash('#/nonsense')).toBeNull();
  });

  it('parses a plain route', () => {
    expect(parseHash('#/settings')).toEqual({ route: 'settings' });
    expect(parseHash('#/home')).toEqual({ route: 'user-home' });
  });

  it('parses the tour session routes', () => {
    expect(parseHash('#/tour-pair-coding')).toEqual({ route: 'tour-pair-coding' });
    expect(parseHash('#/tour-mentor')).toEqual({ route: 'tour-mentor' });
  });

  it('parses the LTI landing route, ignoring the one-time ticket query', () => {
    expect(parseHash('#/lti-launch')).toEqual({ route: 'lti-launch' });
    // The `?ticket=` query must not prevent the segment from resolving.
    expect(parseHash('#/lti-launch?ticket=abc123')).toEqual({ route: 'lti-launch' });
  });

  it('parses the help section', () => {
    expect(parseHash('#/help/pair-coding')).toEqual({ route: 'help', state: { section: 'pair-coding' } });
    expect(parseHash('#/help')).toEqual({ route: 'help' });
  });

  it('parses a valid exercise-list kind and drops an invalid one', () => {
    expect(parseHash('#/exercises/broken_code')).toEqual({
      route: 'exercise-list',
      state: { kind: 'broken_code' },
    });
    expect(parseHash('#/exercises/bogus')).toEqual({ route: 'exercise-list' });
  });

  it('parses and decodes the mentor conversation id', () => {
    expect(parseHash('#/mentor/abc-123')).toEqual({
      route: 'mentor-standalone',
      state: { convId: 'abc-123' },
    });
    expect(parseHash('#/mentor/a%2Fb%20c')).toEqual({
      route: 'mentor-standalone',
      state: { convId: 'a/b c' },
    });
  });
});

describe('round-trip', () => {
  const cases: [AppRoute, unknown][] = [
    ['settings', undefined],
    ['user-home', undefined],
    ['practice', undefined],
    ['people-progress', undefined],
    ['reporting', undefined],
    ['help', { section: 'faq' }],
    ['exercise-list', { kind: 'ta_office_hours' }],
    ['mentor-standalone', { convId: 'conv-99' }],
    ['tour-pair-coding', undefined],
    ['tour-mentor', undefined],
  ];
  it.each(cases)('routeToHash → parseHash preserves %s', (route, state) => {
    const parsed = parseHash(routeToHash(route, state));
    expect(parsed).toEqual(state === undefined ? { route } : { route, state });
  });
});

describe('deepLinkFallback', () => {
  it('falls a cold pair-coding link back to its exercise list', () => {
    expect(deepLinkFallback({ route: 'pair-coding' })).toEqual({
      route: 'exercise-list',
      state: { kind: 'pair_coding' },
    });
  });

  it('falls persona-select back to the TA office hours list', () => {
    expect(deepLinkFallback({ route: 'persona-select' })).toEqual({
      route: 'exercise-list',
      state: { kind: 'ta_office_hours' },
    });
  });

  it('falls testout back to the user home', () => {
    expect(deepLinkFallback({ route: 'testout' })).toEqual({ route: 'user-home' });
  });

  it('leaves a reconstructable route untouched', () => {
    const parsed = { route: 'help' as AppRoute, state: { section: 'faq' } };
    expect(deepLinkFallback(parsed)).toBe(parsed);
  });

  it('falls a cold tour session deep-link back to login', () => {
    // Tour routes require live tour context; entered cold from a URL they have
    // none, so they degrade to the login page rather than a broken tour view.
    expect(deepLinkFallback({ route: 'tour-pair-coding' })).toEqual({ route: 'login' });
    expect(deepLinkFallback({ route: 'tour-mentor' })).toEqual({ route: 'login' });
  });
});

describe('exercise-history session deep link', () => {
  it('carries a conv id into the hash and back', () => {
    expect(routeToHash('exercise-history', { convId: 'office_hours-abc' })).toBe(
      '#/history/office_hours-abc',
    );
    expect(parseHash('#/history/office_hours-abc')).toEqual({
      route: 'exercise-history',
      state: { convId: 'office_hours-abc' },
    });
  });

  it('parses a bare history hash with no session', () => {
    expect(parseHash('#/history')).toEqual({ route: 'exercise-history' });
  });
});
