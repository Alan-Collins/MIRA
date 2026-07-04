import { describe, it, expect, beforeEach } from 'vitest';
import { loadCollapseState, saveCollapseState } from './collapseState';

const KEY = 'mira:test-collapse';

describe('collapseState', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('returns an empty map when nothing is stored', () => {
    expect(loadCollapseState(KEY)).toEqual({});
  });

  it('round-trips a saved map', () => {
    saveCollapseState(KEY, { 'week-01': true, 'week-02': false });
    expect(loadCollapseState(KEY)).toEqual({ 'week-01': true, 'week-02': false });
  });

  it('returns an empty map for corrupt JSON instead of throwing', () => {
    localStorage.setItem(KEY, 'not json');
    expect(loadCollapseState(KEY)).toEqual({});
  });

  it('returns an empty map when the stored value is not an object', () => {
    localStorage.setItem(KEY, '42');
    expect(loadCollapseState(KEY)).toEqual({});
  });
});
