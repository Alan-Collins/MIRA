import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'user-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  authedFetch: (input: RequestInfo | URL, init: RequestInit = {}) =>
    fetch(input, { ...init, headers: { Authorization: `Bearer ${mockGetToken()}` } }),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

async function renderLanding(sectionId: string) {
  vi.resetModules();
  const { SectionLandingView } = await import('./SectionLandingView');
  const { STUDENT_SECTIONS } = await import('../components/appShellNav');
  const section = STUDENT_SECTIONS.find((s) => s.id === sectionId)!;
  return render(<SectionLandingView section={section} />);
}

beforeEach(() => {
  mockFetch.mockReset();
  mockNavigate.mockReset();
});

describe('SectionLandingView — Practice', () => {
  it('renders a card with a title and description for each item', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderLanding('practice');
    expect(screen.getByText('TA Office Hours')).toBeInTheDocument();
    expect(
      screen.getByText(/Practice explaining concepts to an AI student/i),
    ).toBeInTheDocument();
    expect(screen.getByText('Mentor Chat')).toBeInTheDocument();
  });

  it('navigates with kind state when an exercise-type card is clicked', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderLanding('practice');
    const card = screen.getByText('Pair Coding').closest('[role="button"]')!;
    await userEvent.click(card);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'pair_coding' });
  });

  it('does not grey out exercise cards while counts are loading (defaults to 1)', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderLanding('practice');
    const card = screen.getByText('TA Office Hours').closest('.card');
    expect(card).toHaveClass('card--active');
    expect(card).not.toHaveClass('card--disabled');
  });

  it('greys out an exercise-type card when its kind has zero available exercises', async () => {
    mockFetch.mockReturnValue(
      Promise.resolve({
        ok: true,
        json: () => Promise.resolve({ counts: { ta_office_hours: 0, pair_coding: 3 } }),
      }),
    );
    await renderLanding('practice');
    await waitFor(() => {
      const ta = screen.getByText('TA Office Hours').closest('.card');
      expect(ta).toHaveClass('card--disabled');
    });
    const pair = screen.getByText('Pair Coding').closest('.card');
    expect(pair).toHaveClass('card--active');
  });

  it('keeps the Mentor Chat card active regardless of exercise counts', async () => {
    mockFetch.mockReturnValue(
      Promise.resolve({ ok: true, json: () => Promise.resolve({ counts: {} }) }),
    );
    await renderLanding('practice');
    await waitFor(() => {
      const mentor = screen.getByText('Mentor Chat').closest('.card');
      expect(mentor).toHaveClass('card--active');
      expect(mentor).not.toHaveClass('card--disabled');
    });
  });
});

describe('SectionLandingView — My Progress (no availability logic)', () => {
  it('renders plain active cards that navigate to their routes', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderLanding('my-progress');
    const card = screen.getByText('My Skills').closest('[role="button"]')!;
    expect(card).toHaveClass('card--active');
    await userEvent.click(card);
    expect(mockNavigate).toHaveBeenCalledWith('objectives', undefined);
  });
});

describe('SectionLandingView — Account (tour card)', () => {
  // The tour launcher lives here rather than in the sidebar footer: it is used
  // once or twice, not on every visit.
  it('offers a "Take the Tour" card', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderLanding('account');
    expect(screen.getByText('Take the Tour')).toBeInTheDocument();
    expect(screen.getByText(/guided walkthrough/i)).toBeInTheDocument();
  });

  it('starts the tour in place when the card is clicked (no route change)', async () => {
    sessionStorage.clear();
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderLanding('account');
    await userEvent.click(screen.getByText('Take the Tour').closest('[role="button"]')!);
    const { getTourStepId } = await import('../tour/tourState');
    const { TOUR_FIRST_STEP_ID } = await import('../tour/steps');
    expect(getTourStepId()).toBe(TOUR_FIRST_STEP_ID);
    // startTour re-navigates to wherever the user already is, not to a card route.
    expect(mockNavigate).toHaveBeenCalledWith('user-home', undefined);
    sessionStorage.clear();
  });
});
