import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import {
  isTourActive,
  getTourStepId,
  setTourStepId,
  startTour,
  startWhyMira,
  endTour,
} from './tourState';
import { TOUR_FIRST_STEP_ID, WHY_MIRA_FIRST_STEP_ID } from './steps';

describe('tourState', () => {
  let routes: string[];
  const onNav = (e: Event) => {
    routes.push((e as CustomEvent).detail.route);
  };

  beforeEach(() => {
    routes = [];
    sessionStorage.clear();
    localStorage.clear();
    window.history.replaceState(null, '', '/');
    window.addEventListener('mira:navigate', onNav);
  });

  afterEach(() => {
    window.removeEventListener('mira:navigate', onNav);
  });

  it('is inactive with a null step id before starting', () => {
    expect(isTourActive()).toBe(false);
    expect(getTourStepId()).toBeNull();
  });

  it('startTour sets the flag to the main tour’s entry step and stays on the current page', () => {
    // The entry step is a floating welcome modal, so the tour begins wherever the
    // user already is (read from the URL hash) rather than jumping to a fixed
    // page. The prologue steps ahead of it in TOUR_STEPS are skipped.
    window.history.replaceState(null, '', '#/practice');
    startTour();
    expect(isTourActive()).toBe(true);
    expect(getTourStepId()).toBe(TOUR_FIRST_STEP_ID);
    expect(routes).toEqual(['practice']);
  });

  it('startWhyMira sets the flag to the prologue’s entry step and stays on the current page', () => {
    window.history.replaceState(null, '', '#/login');
    startWhyMira();
    expect(isTourActive()).toBe(true);
    expect(getTourStepId()).toBe(WHY_MIRA_FIRST_STEP_ID);
    expect(routes).toEqual(['login']);
  });

  it('startWhyMira falls back to user-home when the current route is unknown', () => {
    window.history.replaceState(null, '', '/');
    startWhyMira();
    expect(routes).toEqual(['user-home']);
  });

  it('startTour falls back to user-home when the current route is unknown', () => {
    window.history.replaceState(null, '', '/');
    startTour();
    expect(routes).toEqual(['user-home']);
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
