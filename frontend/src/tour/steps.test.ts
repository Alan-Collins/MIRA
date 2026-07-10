import { describe, it, expect } from 'vitest';
import { remapRouteForTour } from './steps';
import type { ParsedRoute } from '../lib/routeUrl';

describe('remapRouteForTour', () => {
  it('remaps the pair-coding exercise list to the tour pair-coding view', () => {
    expect(remapRouteForTour({ route: 'exercise-list', state: { kind: 'pair_coding' } })).toEqual({
      route: 'tour-pair-coding',
    });
  });

  it('remaps mentor-standalone to the tour mentor view', () => {
    expect(remapRouteForTour({ route: 'mentor-standalone' })).toEqual({ route: 'tour-mentor' });
  });

  it('preserves any mentor-standalone state while remapping', () => {
    expect(remapRouteForTour({ route: 'mentor-standalone', state: { convId: 'x' } })).toEqual({
      route: 'tour-mentor',
    });
  });

  it('leaves exercise-list of other kinds unchanged', () => {
    const other: ParsedRoute = { route: 'exercise-list', state: { kind: 'ta_office_hours' } };
    expect(remapRouteForTour(other)).toEqual(other);
  });

  it('leaves an exercise-list with no kind unchanged', () => {
    const bare: ParsedRoute = { route: 'exercise-list' };
    expect(remapRouteForTour(bare)).toEqual(bare);
  });

  it('leaves unrelated routes untouched', () => {
    const home: ParsedRoute = { route: 'user-home' };
    expect(remapRouteForTour(home)).toBe(home);
  });
});
