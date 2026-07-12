import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import {
  isTourActive,
  getTourStepId,
  setTourStepId,
  startTour,
  endTour,
} from './tourState';
import { TOUR_STEPS } from './steps';

describe('tourState', () => {
  let routes: string[];
  const onNav = (e: Event) => {
    routes.push((e as CustomEvent).detail.route);
  };

  beforeEach(() => {
    routes = [];
    sessionStorage.clear();
    localStorage.clear();
    window.addEventListener('mira:navigate', onNav);
  });

  afterEach(() => {
    window.removeEventListener('mira:navigate', onNav);
  });

  it('is inactive with a null step id before starting', () => {
    expect(isTourActive()).toBe(false);
    expect(getTourStepId()).toBeNull();
  });

  it('startTour sets the flag to the tour’s first step and navigates to its anchor route', () => {
    // Cross-check the two sources of truth agree: tourState's first-step
    // constant must match the head of the TOUR_STEPS table, whatever it's named,
    // and startTour must land on that step's own route (not a hardcoded page).
    startTour();
    expect(isTourActive()).toBe(true);
    expect(getTourStepId()).toBe(TOUR_STEPS[0].id);
    expect(routes).toEqual([TOUR_STEPS[0].route]);
  });

  it('setTourStepId updates the stored step id without a navigation', () => {
    startTour();
    routes.length = 0;
    setTourStepId('goto-practice');
    expect(getTourStepId()).toBe('goto-practice');
    expect(isTourActive()).toBe(true);
    expect(routes).toEqual([]);
  });

  it('endTour clears the flag and routes to login when no token is present', () => {
    startTour();
    routes.length = 0;
    endTour();
    expect(isTourActive()).toBe(false);
    expect(getTourStepId()).toBeNull();
    expect(routes).toEqual(['login']);
  });

  it('endTour clears the flag and routes to user-home when a token is present', () => {
    localStorage.setItem('mira:token', 'tok');
    startTour();
    routes.length = 0;
    endTour();
    expect(isTourActive()).toBe(false);
    expect(routes).toEqual(['user-home']);
  });

  it('never reads or writes token/role/username localStorage', () => {
    localStorage.setItem('mira:token', 'tok');
    localStorage.setItem('mira:role', 'user');
    localStorage.setItem('mira:username', 'alice');
    startTour();
    setTourStepId('goto-practice');
    endTour();
    expect(localStorage.getItem('mira:token')).toBe('tok');
    expect(localStorage.getItem('mira:role')).toBe('user');
    expect(localStorage.getItem('mira:username')).toBe('alice');
  });
});
