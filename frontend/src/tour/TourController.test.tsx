import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { TourController, useTour } from './TourController';
import { getTourStepId, isTourActive, setTourStepId, startTour } from './tourState';
import { TOUR_STEPS } from './steps';

// navigate() is a fire-and-forget event dispatch; capture the calls instead.
// tourState.endTour also routes through this mock.
vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));
import { navigate } from '../lib/navigate';

const nav = vi.mocked(navigate);

beforeEach(() => {
  sessionStorage.clear();
  nav.mockClear();
});

describe('TourController — modal steps', () => {
  const firstStep = TOUR_STEPS[0];

  it('renders the current step’s modal with its markdown body rendered to HTML', () => {
    setTourStepId(firstStep.id);
    render(
      <TourController route={firstStep.route}>
        <div>app</div>
      </TourController>,
    );
    const dialog = screen.getByRole('dialog');
    // Title comes straight from the step table (no copy duplicated here).
    expect(dialog).toHaveTextContent(firstStep.modal!.title);
    // The markdown body is converted to HTML, not shown as raw text: the body
    // container holds at least one rendered block element (<p>/<ul>/…).
    const body = dialog.querySelector('.tour-modal-body');
    expect(body?.children.length).toBeGreaterThan(0);
  });

  it('advancing via the CTA persists the next step id and swaps the modal away', () => {
    const nextStep = TOUR_STEPS[1];
    setTourStepId(firstStep.id);
    render(
      <TourController route={firstStep.route}>
        <div>app</div>
      </TourController>,
    );
    fireEvent.click(screen.getByRole('button', { name: firstStep.modal!.cta! }));
    expect(getTourStepId()).toBe(nextStep.id);
    // The first step's modal is gone (a new step is showing).
    expect(screen.queryByText(firstStep.modal!.title)).toBeNull();
  });

  it('advances the modal when Enter is pressed', () => {
    const nextStep = TOUR_STEPS[1];
    setTourStepId(firstStep.id);
    render(
      <TourController route={firstStep.route}>
        <div>app</div>
      </TourController>,
    );
    fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Enter' });
    // Exactly one advance (not two): landing on the next step, not the one after.
    expect(getTourStepId()).toBe(nextStep.id);
  });

  it('advances the modal when Space is pressed', () => {
    const nextStep = TOUR_STEPS[1];
    setTourStepId(firstStep.id);
    render(
      <TourController route={firstStep.route}>
        <div>app</div>
      </TourController>,
    );
    fireEvent.keyDown(screen.getByRole('dialog'), { key: ' ' });
    expect(getTourStepId()).toBe(nextStep.id);
  });
});

describe('TourController — highlight linearity guard', () => {
  it('blocks clicks outside the highlighted target but allows the target itself', () => {
    setTourStepId('goto-practice'); // highlight = nav-practice
    const onTarget = vi.fn();
    const onOutside = vi.fn();
    render(
      <TourController route="user-home">
        <button data-tour-id="nav-practice" onClick={onTarget}>
          Practice
        </button>
        <button onClick={onOutside}>Elsewhere</button>
      </TourController>,
    );

    fireEvent.click(screen.getByText('Elsewhere'));
    expect(onOutside).not.toHaveBeenCalled();

    fireEvent.click(screen.getByText('Practice'));
    expect(onTarget).toHaveBeenCalledTimes(1);
  });
});

describe('TourController — route watching', () => {
  it('advances when the route prop reaches the step’s advance route', () => {
    setTourStepId('goto-practice'); // advance on route 'practice'
    const { rerender } = render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(getTourStepId()).toBe('goto-practice');

    rerender(
      <TourController route="practice">
        <div>app</div>
      </TourController>,
    );
    expect(getTourStepId()).toBe('practice-intro');
  });

  it('snaps back to the anchor route on an unexpected route (browser Back)', () => {
    setTourStepId('practice-intro'); // anchored at 'practice', modal-close advance
    const { rerender } = render(
      <TourController route="practice">
        <div>app</div>
      </TourController>,
    );
    nav.mockClear();

    rerender(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(nav).toHaveBeenCalledWith('practice');
    // Still on the same step — no advance happened.
    expect(getTourStepId()).toBe('practice-intro');
  });
});

describe('TourController — finale copy branches on auth', () => {
  // 'finale' is a magic id the controller special-cases to swap in the
  // auth-aware body; steps.test.ts pins it as the last step's id.
  it('invites a logged-out viewer to log in', () => {
    localStorage.clear();
    setTourStepId('finale');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(screen.getByRole('dialog')).toHaveTextContent(/log ?in/i);
  });

  it('drops the log-in invitation for a logged-in replay', () => {
    localStorage.setItem('mira:token', 'good-token');
    setTourStepId('finale');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(screen.getByRole('dialog')).not.toHaveTextContent(/log ?in/i);
    localStorage.clear();
  });
});

describe('TourController — secondary modal CTA', () => {
  it('renders the optional secondary CTA and clicking it exits the tour', () => {
    // The prologue's closing modal is (currently) the only step declaring one;
    // the test stays prose-free by reading the label off the step table.
    const step = TOUR_STEPS.find((s) => s.modal?.secondaryCta);
    expect(step).toBeDefined();
    setTourStepId(step!.id);
    render(
      <TourController route={step!.route}>
        <div>app</div>
      </TourController>,
    );
    fireEvent.click(screen.getByRole('button', { name: step!.modal!.secondaryCta! }));
    expect(isTourActive()).toBe(false);
    expect(nav).toHaveBeenCalled();
  });
});

describe('TourController — proceed control', () => {
  // Structural: the proceed chip belongs to any step that advances on 'proceed'
  // (currently the chatbot playback scene), so the test reads it off the table.
  const proceedStep = TOUR_STEPS.find((s) => s.advance.on === 'proceed')!;

  it('offers a highlighted Proceed chip beside Exit tour, and advances on click', () => {
    expect(proceedStep).toBeDefined();
    const next = TOUR_STEPS[TOUR_STEPS.indexOf(proceedStep) + 1];
    setTourStepId(proceedStep.id);
    const { container } = render(
      <TourController route={proceedStep.route}>
        <div>app</div>
      </TourController>,
    );
    // No modal covers the scene while the visitor reads.
    expect(screen.queryByRole('dialog')).toBeNull();
    const proceed = screen.getByRole('button', { name: 'Proceed' });
    // It sits in the same corner row as the exit chip, and carries the tour id
    // the step highlights so the spotlight rings it.
    const chip = container.querySelector('.tour-exit-chip');
    expect(chip).not.toBeNull();
    expect(proceed.parentElement).toBe(chip!.parentElement);
    expect(proceed.getAttribute('data-tour-id')).toBe(proceedStep.highlight);

    fireEvent.click(proceed);
    expect(getTourStepId()).toBe(next.id);
  });

  it('shows no Proceed chip on steps that advance some other way', () => {
    setTourStepId('goto-practice'); // highlight step, advances on route
    render(
      <TourController route="user-home">
        <button data-tour-id="nav-practice">Practice</button>
      </TourController>,
    );
    expect(screen.queryByRole('button', { name: 'Proceed' })).toBeNull();
  });
});

describe('TourController — exit control', () => {
  it('clears the tour flag and navigates away', () => {
    setTourStepId('practice-intro');
    render(
      <TourController route="practice">
        <div>app</div>
      </TourController>,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Exit tour' }));
    expect(isTourActive()).toBe(false);
    expect(nav).toHaveBeenCalled();
  });

  it('hosts Exit tour inside the modal (not as a floating chip) on modal steps', () => {
    setTourStepId('practice-intro'); // a modal step
    const { container } = render(
      <TourController route="practice">
        <div>app</div>
      </TourController>,
    );
    // The exit button sits within the modal action row so it can't overlap the
    // bottom-right corner where the floating chip would collide with the CTA.
    const exit = screen.getByRole('button', { name: 'Exit tour' });
    expect(exit.closest('.tour-modal')).not.toBeNull();
    expect(exit).toHaveClass('tour-modal-exit');
    expect(container.querySelector('.tour-exit-chip')).toBeNull();
  });

  it('shows the floating chip (and no modal) on a highlight-only step', () => {
    setTourStepId('goto-practice'); // highlight nav-practice, no modal
    const { container } = render(
      <TourController route="user-home">
        <button data-tour-id="nav-practice">Practice</button>
      </TourController>,
    );
    expect(screen.queryByRole('dialog')).toBeNull();
    const chip = container.querySelector('.tour-exit-chip');
    expect(chip).not.toBeNull();
    fireEvent.click(chip!);
    expect(isTourActive()).toBe(false);
  });
});

describe('TourController — spotlight callout', () => {
  // Only a step the user advances by clicking the ringed element earns the
  // "Click here to continue" prompt. On a step that also shows a modal, the
  // click does nothing — the modal's CTA advances — so the prompt would be a lie.
  it('shows the callout on a step that advances on the highlighted click', () => {
    setTourStepId('goto-practice'); // highlight-only, advance on route
    const { container } = render(
      <TourController route="user-home">
        <button data-tour-id="nav-practice">Practice</button>
      </TourController>,
    );
    expect(container.querySelector('.tour-callout')).toHaveTextContent(/click here to continue/i);
  });

  it('shows the callout on a Proceed step (the chip it rings is the way on)', () => {
    setTourStepId('why-chatbot'); // highlight = tour-proceed, advance on proceed
    const { container } = render(
      <TourController route="tour-chatbot">
        <div>app</div>
      </TourController>,
    );
    expect(container.querySelector('.tour-callout')).toHaveTextContent(/click here to continue/i);
  });

  it('omits the callout on a step whose modal is the way on', () => {
    setTourStepId('pair-ui-code'); // highlight + modal, advance on modal-close
    const { container } = render(
      <TourController route="tour-pair-coding">
        <div data-tour-id="pair-code">editor</div>
      </TourController>,
    );
    expect(container.querySelector('.tour-ring')).not.toBeNull();
    expect(container.querySelector('.tour-callout')).toBeNull();
  });
});

describe('TourController — Back', () => {
  it('offers Back in the modal and returns to the previous step', () => {
    setTourStepId('welcome-tour');
    setTourStepId('welcome-dashboard');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^back$/i }));
    expect(getTourStepId()).toBe('welcome-tour');
  });

  // The entry step is where this visitor's tour began: "Take a tour" skips the
  // Why-MIRA prologue, so Back must not walk them into steps they never saw.
  it('offers no Back on the step the tour was entered at', () => {
    startTour();
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(screen.queryByRole('button', { name: /^back$/i })).toBeNull();
  });

  it('offers Back as a chip on a highlight step, beside Exit tour', () => {
    setTourStepId('welcome-dashboard');
    setTourStepId('goto-practice');
    render(
      <TourController route="user-home">
        <button data-tour-id="nav-practice">Practice</button>
      </TourController>,
    );
    fireEvent.click(screen.getByRole('button', { name: /^back$/i }));
    expect(getTourStepId()).toBe('welcome-dashboard');
  });

  // Stepping back onto a route-advance step lands the tour on a step whose
  // advance route is the route the app is *still* showing. Without a guard the
  // route watcher reads that as "the user just clicked" and bounces forward.
  it('returns to the anchor route of a route-advance step without bouncing forward', () => {
    setTourStepId('goto-practice');
    setTourStepId('practice-intro');
    const { rerender } = render(
      <TourController route="practice">
        <div>app</div>
      </TourController>,
    );
    nav.mockClear();

    fireEvent.click(screen.getByRole('button', { name: /^back$/i }));
    expect(getTourStepId()).toBe('goto-practice');
    // It asks to go back to that step's own page, and stays put in the meantime.
    expect(nav).toHaveBeenCalledWith('user-home');
    expect(getTourStepId()).toBe('goto-practice');

    // The app arriving at the anchor route re-arms the forward advance.
    rerender(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(getTourStepId()).toBe('goto-practice');
    rerender(
      <TourController route="practice">
        <div>app</div>
      </TourController>,
    );
    expect(getTourStepId()).toBe('practice-intro');
  });

  it('bumps the run id so a session view replays its script from the top', () => {
    setTourStepId('pair-ui-chat');
    setTourStepId('exercise-playback');
    const seen: number[] = [];
    function Probe() {
      seen.push(useTour().runId);
      return null;
    }
    render(
      <TourController route="tour-pair-coding">
        <Probe />
      </TourController>,
    );
    const before = seen[seen.length - 1];
    fireEvent.click(screen.getByRole('button', { name: /^back$/i }));
    expect(seen[seen.length - 1]).toBeGreaterThan(before);
  });
});
