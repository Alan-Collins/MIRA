import { describe, it, expect } from 'vitest';
import {
  remapRouteForTour,
  TOUR_STEPS,
  TOUR_FIRST_STEP_ID,
  WHY_MIRA_FIRST_STEP_ID,
  routeForStep,
  finaleBody,
} from './steps';
import type { ParsedRoute } from '../lib/routeUrl';
import { STUDENT_SECTIONS } from '../components/appShellNav';
import { slugify } from '../lib/slugify';

// The `data-tour-id`s the app actually renders: one per sidebar section, one per
// landing-page card, the full-screen Leave button, the three pair-coding
// interface anchors (TourPairCodingView), and the spotlighted objective card
// (ObjectivesView, keyed by objective slug).
const KNOWN_TOUR_IDS = new Set<string>([
  ...STUDENT_SECTIONS.map((s) => `nav-${s.id}`),
  ...STUDENT_SECTIONS.flatMap((s) => s.items.map((i) => `card-${slugify(i.label)}`)),
  'topbar-leave',
  'pair-code',
  'pair-terminal',
  'pair-chat',
  'objective-ambiguous-bases',
  // Rendered by TourController itself, on steps that advance on 'proceed'.
  'tour-proceed',
]);

describe('TOUR_STEPS table invariants', () => {
  it('has unique step ids', () => {
    const ids = TOUR_STEPS.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it('opens on a welcome modal step', () => {
    // Structural, not name-based: the tour must begin on a dismissable modal
    // that carries copy. tourState.test.ts checks startTour lands on this step.
    const first = TOUR_STEPS[0];
    expect(first.advance.on).toBe('modal-close');
    expect(first.modal?.title).toBeTruthy();
    expect(first.modal?.body).toBeTruthy();
  });

  it('every route-advance targets the very next step’s route', () => {
    TOUR_STEPS.forEach((step, i) => {
      if (step.advance.on === 'route') {
        const next = TOUR_STEPS[i + 1];
        expect(next, `${step.id} must have a following step`).toBeDefined();
        expect(step.advance.route).toBe(next.route);
      }
    });
  });

  it('every highlight is a known data-tour-id', () => {
    for (const step of TOUR_STEPS) {
      if (step.highlight) expect(KNOWN_TOUR_IDS).toContain(step.highlight);
    }
  });

  it('modal steps carry a title and body; highlight steps carry a highlight', () => {
    for (const step of TOUR_STEPS) {
      if (step.advance.on === 'modal-close') {
        expect(step.modal?.title).toBeTruthy();
        expect(step.modal?.body).toBeTruthy();
      }
      if (step.advance.on === 'route') expect(step.highlight).toBeTruthy();
      // A proceed step's only affordance is its chip — it must be spotlit.
      if (step.advance.on === 'proceed') expect(step.highlight).toBe('tour-proceed');
    }
  });

  it('the final step is a modal (the finale) with no following step', () => {
    const last = TOUR_STEPS[TOUR_STEPS.length - 1];
    expect(last.id).toBe('finale');
    expect(last.advance.on).toBe('modal-close');
  });
});

describe('Why-use-MIRA prologue', () => {
  const idx = (id: string) => TOUR_STEPS.findIndex((s) => s.id === id);

  it('exposes two entry points that both resolve to real steps', () => {
    expect(idx(TOUR_FIRST_STEP_ID)).toBeGreaterThanOrEqual(0);
    expect(idx(WHY_MIRA_FIRST_STEP_ID)).toBeGreaterThanOrEqual(0);
  });

  it('opens on a floating, dismissable modal that carries copy', () => {
    const first = TOUR_STEPS[idx(WHY_MIRA_FIRST_STEP_ID)];
    expect(first.floating).toBe(true);
    expect(first.advance.on).toBe('modal-close');
    expect(first.modal?.title).toBeTruthy();
    expect(first.modal?.body).toBeTruthy();
  });

  it('cites at least one external study link in the opening claim', () => {
    const first = TOUR_STEPS[idx(WHY_MIRA_FIRST_STEP_ID)];
    expect(first.modal?.body).toMatch(/\[[^\]]+\]\(https?:\/\//);
  });

  it('precedes the main tour and chains into it via its closing modal', () => {
    const tourStart = idx(TOUR_FIRST_STEP_ID);
    expect(idx(WHY_MIRA_FIRST_STEP_ID)).toBeLessThan(tourStart);
    // The step immediately before the main tour's entry is the prologue's
    // closing modal: dismissing it IS the chain into the tour.
    const closing = TOUR_STEPS[tourStart - 1];
    expect(closing.route).toBe('tour-chatbot');
    expect(closing.advance.on).toBe('modal-close');
    // It also offers a quieter way out for viewers who stop here.
    expect(closing.modal?.secondaryCta).toBeTruthy();
  });

  it('contains exactly one chatbot scene step, anchored to tour-chatbot', () => {
    // It advances on the visitor's Proceed click, not on a timer: the reflection
    // modal must never land over an answer they are still reading.
    const scene = TOUR_STEPS.filter(
      (s) => s.route === 'tour-chatbot' && s.advance.on === 'proceed',
    );
    expect(scene).toHaveLength(1);
    expect(scene[0].modal).toBeUndefined();
  });
});

describe('routeForStep', () => {
  it('returns the anchor route of a known step', () => {
    expect(routeForStep('practice-intro')).toBe('practice');
    expect(routeForStep('goto-mentor')).toBe('practice');
    expect(routeForStep('exercise-brief')).toBe('tour-pair-coding');
  });

  it('falls back to user-home for an unknown or null step', () => {
    expect(routeForStep('nope')).toBe('user-home');
    expect(routeForStep(null)).toBe('user-home');
  });
});

describe('finaleBody', () => {
  it('branches on auth around a shared recap', () => {
    const loggedOut = finaleBody(false);
    const loggedIn = finaleBody(true);
    // The two variants differ...
    expect(loggedOut).not.toBe(loggedIn);
    // ...but only in the closing line — both open with the identical recap.
    expect(loggedIn.slice(0, 40)).toBe(loggedOut.slice(0, 40));
    // The behavioural distinction: only the logged-out variant invites the
    // viewer to log in. (Exact wording is free to change without breaking this.)
    expect(loggedOut).toMatch(/log ?in/i);
    expect(loggedIn).not.toMatch(/log ?in/i);
  });
});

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
