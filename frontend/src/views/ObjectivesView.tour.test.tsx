import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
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

    // The tour force-expands modules and criteria, so nothing is hidden behind a
    // collapsed row — the objective the tour spotlights is already visible.
    const objectives = TOUR_OBJECTIVES.sections.flatMap((s) =>
      s.modules.flatMap((m) => m.objectives),
    );
    const mastered = objectives.find((o) => o.student_state === 'mastered')!;
    const shownWithHelp = objectives.find(
      (o) => o.student_state === 'partial' && (o.criteria ?? []).some((c) => c.pending_unassisted),
    )!;
    expect(screen.getByText(mastered.objective.label)).toBeInTheDocument();
    expect(screen.getByText(shownWithHelp.objective.label)).toBeInTheDocument();
    expect(screen.getByText(shownWithHelp.targeting_exercises[0].title)).toBeInTheDocument();

    // The card carries the tour anchor the spotlight targets, and its "shown with
    // help" criterion hint is visible without any manual expansion.
    expect(document.querySelector('[data-tour-id="objective-ambiguous-bases"]')).not.toBeNull();
    expect(screen.getByText(/demonstrate it solo to lock it in/i)).toBeInTheDocument();

    // Zero-network guarantee: the seam short-circuited before global fetch.
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
