import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ObjectivesView } from './ObjectivesView';
import { setTourStepId } from '../tour/tourState';
import { TOUR_OBJECTIVES } from '../tour/demoData';

// This suite exercises the *real* auth/demoData/tourState modules (no auth mock):
// with the tour flag set and no token, ObjectivesView must render the canned
// profile through the `authedFetch` → `resolveTourFetch` seam and hit no network.

describe('ObjectivesView during the tour', () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders the canned profile with no token and no network calls', async () => {
    const fetchSpy = vi.fn();
    vi.stubGlobal('fetch', fetchSpy);
    setTourStepId('skills-intro');

    render(<ObjectivesView />);

    // Section header from the canned data renders once the seam resolves.
    const section = TOUR_OBJECTIVES.sections[0].section!;
    await waitFor(() => expect(screen.getByText(section.title)).toBeInTheDocument());

    // Reveal every objective, then assert the story the canned profile tells.
    await userEvent.click(screen.getByRole('button', { name: /expand all/i }));

    const objectives = TOUR_OBJECTIVES.sections.flatMap((s) =>
      s.modules.flatMap((m) => m.objectives),
    );
    const mastered = objectives.find((o) => o.student_state === 'mastered')!;
    const misconception = objectives.find((o) => o.student_state === 'misconception')!;
    expect(screen.getByText(mastered.objective.label)).toBeInTheDocument();
    expect(screen.getByText(misconception.objective.label)).toBeInTheDocument();
    expect(screen.getByText(misconception.targeting_exercises[0].title)).toBeInTheDocument();

    // Zero-network guarantee: the seam short-circuited before global fetch.
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
