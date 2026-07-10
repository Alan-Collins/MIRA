import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { TourController } from './TourController';
import { getTourStepId, isTourActive, setTourStepId } from './tourState';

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
  it('renders the current step’s modal with its markdown body', () => {
    setTourStepId('welcome-dashboard');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent('Welcome to MIRA');
    // Markdown is rendered to HTML (bold + the "dashboard" copy).
    expect(dialog.querySelector('strong')).not.toBeNull();
  });

  it('advancing via the CTA persists the next step id and swaps the modal', () => {
    setTourStepId('welcome-dashboard');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Start the tour' }));
    expect(getTourStepId()).toBe('goto-practice');
    // goto-practice is a highlight step — the welcome modal is gone.
    expect(screen.queryByText('Welcome to MIRA')).toBeNull();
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
  it('shows the logged-out call to action when no token is stored', () => {
    localStorage.clear();
    setTourStepId('finale');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(screen.getByRole('dialog')).toHaveTextContent(/log in or sign up/i);
  });

  it('shows the “you’re all set” copy for a logged-in replay', () => {
    localStorage.setItem('mira:token', 'good-token');
    setTourStepId('finale');
    render(
      <TourController route="user-home">
        <div>app</div>
      </TourController>,
    );
    expect(screen.getByRole('dialog')).toHaveTextContent(/all set/i);
    localStorage.clear();
  });
});

describe('TourController — exit chip', () => {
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
});
