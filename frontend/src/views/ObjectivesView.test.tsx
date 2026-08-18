import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockCreateTestout = vi.fn();
vi.mock('../lib/convId', () => ({ createTestoutConvId: (id: number) => mockCreateTestout(id) }));

const mockLaunchById = vi.fn();
vi.mock('../lib/launchExercise', () => ({
  launchExerciseById: (id: number, kind: string) => mockLaunchById(id, kind),
}));

// Authenticated context: getToken returns a token and authedFetch is a plain
// passthrough to the stubbed global fetch (the tour seam is covered by
// auth.test.ts and ObjectivesView.tour.test.tsx).
vi.mock('../lib/auth', () => ({
  getToken: () => 'user-token',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(optoutEnabled = false, filesOptedOut = false) {
  return {
    course_run: { slug: 'cs1', title: 'CS1' },
    optout_enabled: optoutEnabled,
    sections: [
      {
        section: { id: 1, slug: 'unit-1', title: 'Unit 1' },
        modules: [
          {
            module: { id: 2, slug: 'week-02', title: 'Week 2' },
            objectives: [
              {
                objective: { slug: 'files-io', label: 'File IO', description: 'Read and write files' },
                objective_id: 7,
                student_state: 'untouched',
                can_test_out: true,
                opted_out: filesOptedOut,
                language: 'python',
                targeting_exercises: [
                  { exercise_id: 1, title: 'File Drill', kind: 'pair_coding', student_completed: false },
                ],
                criteria: [
                  { label: 'Open files', position: 0, student_state: 'mastered' },
                  { label: 'Handle errors', position: 1, student_state: 'not_observed' },
                  { label: 'Write files', position: 2, student_state: 'partial', pending_unassisted: true },
                ],
              },
            ],
          },
          {
            module: { id: 1, slug: 'week-01', title: 'Week 1' },
            objectives: [
              {
                objective: { slug: 'lists', label: 'Lists', description: null },
                objective_id: 3,
                student_state: 'mastered',
                can_test_out: false,
                opted_out: false,
                language: null,
                targeting_exercises: [],
              },
            ],
          },
        ],
      },
    ],
  };
}

const RESPONSE = makeResponse();

const COLLAPSE_KEY = 'mira:objectives-collapsed';

async function renderView() {
  vi.resetModules();
  const { ObjectivesView } = await import('./ObjectivesView');
  return render(<ObjectivesView />);
}

describe('ObjectivesView', () => {
  beforeEach(() => {
    localStorage.clear();
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockCreateTestout.mockReset();
    mockLaunchById.mockReset();
    // Most tests exercise the newest module's contents; keep Week 2 expanded so
    // they don't each have to click it open. Collapse behavior is covered
    // separately below.
    localStorage.setItem(COLLAPSE_KEY, JSON.stringify({ 'week-02': false }));
  });

  it('renders module sections and a test-out button for the expanded module', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('Week 2')).toBeInTheDocument());
    expect(screen.getByText('File IO')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /test out/i })).toBeInTheDocument();
  });

  it('shows objective and criterion mastery as circles, not words', async () => {
    // The circles are the accessibility feature: one indicator vocabulary
    // everywhere, with the wording in the accessible name and the tooltip.
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    const card = screen.getByText('File IO').closest('li') as HTMLElement;
    expect(within(card).queryByText('Not started')).not.toBeInTheDocument();
    expect(within(card).getByRole('img', { name: /^Mastery: not started$/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /criteria/i }));
    const openRow = screen.getByText('Open files').closest('li') as HTMLElement;
    expect(within(openRow).queryByText('Mastered')).not.toBeInTheDocument();
    expect(within(openRow).getByRole('img', { name: /^Mastery: mastered$/i })).toBeInTheDocument();
  });

  it('collapses all module sections by default on first visit', async () => {
    localStorage.clear();
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('Week 2')).toBeInTheDocument());
    // Headers are shown but their objectives are hidden until expanded.
    expect(screen.queryByText('File IO')).not.toBeInTheDocument();
    expect(screen.queryByText('Lists')).not.toBeInTheDocument();
  });

  it('persists a module\'s expanded state across visits', async () => {
    localStorage.clear();
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    const first = await renderView();

    await waitFor(() => expect(screen.getByText('Week 2')).toBeInTheDocument());
    await userEvent.click(screen.getByText('Week 2'));
    expect(screen.getByText('File IO')).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem(COLLAPSE_KEY) || '{}')).toMatchObject({ 'week-02': false });

    // Re-mount: the expanded state is restored from storage without clicking.
    first.unmount();
    await renderView();
    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
  });

  it('collapses and expands every section via the header controls', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: /collapse all/i }));
    expect(screen.queryByText('File IO')).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /expand all/i }));
    expect(screen.getByText('File IO')).toBeInTheDocument();
    expect(screen.getByText('Lists')).toBeInTheDocument();
  });

  it('shows a per-criterion breakdown with state pills when expanded', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    // The breakdown is collapsed initially.
    expect(screen.queryByText('Open files')).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /criteria/i }));
    expect(screen.getByText('Open files')).toBeInTheDocument();
    expect(screen.getByText('Handle errors')).toBeInTheDocument();
    // The not-observed criterion is flagged distinctly from the mastered one.
    const handleRow = screen.getByText('Handle errors').closest('li') as HTMLElement;
    expect(within(handleRow).getByRole('img', { name: /not observed/i })).toBeInTheDocument();
  });

  it('reads an objective touched only by inconclusive evidence as Not started', async () => {
    // The backend stores `not_observed` on an objective whose criteria were
    // targeted but produced no meaningful signal — distinct from `untouched`
    // (no evidence at all), but not a distinction a student can act on. The
    // criteria breakdown still says "Not observed"; only the objective badge
    // collapses the two.
    const response = makeResponse();
    response.sections[0].modules[0].objectives[0].student_state = 'not_observed';
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(response) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    const card = screen.getByText('File IO').closest('li') as HTMLElement;
    expect(within(card).getByRole('img', { name: /^Mastery: not started$/i })).toBeInTheDocument();
    expect(within(card).queryByText(/not_observed/i)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /criteria/i }));
    const handleRow = screen.getByText('Handle errors').closest('li') as HTMLElement;
    expect(within(handleRow).getByRole('img', { name: /^Mastery: not observed$/i })).toBeInTheDocument();
  });

  it('shows an encouraging hint on a criterion capped pending an unassisted demo', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: /criteria/i }));

    const writeRow = screen.getByText('Write files').closest('li') as HTMLElement;
    expect(within(writeRow).getByText(/demonstrate it without help to master/i)).toBeInTheDocument();
    // Criteria without the flag do not get the hint.
    const openRow = screen.getByText('Open files').closest('li') as HTMLElement;
    expect(within(openRow).queryByText(/demonstrate it without help/i)).not.toBeInTheDocument();
  });

  it('mastered objectives do not offer a test-out button', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    // Expand Week 1 (collapsed by default) to reveal the mastered objective.
    await waitFor(() => expect(screen.getByText('Week 1')).toBeInTheDocument());
    await userEvent.click(screen.getByText('Week 1'));
    expect(screen.getByText('Lists')).toBeInTheDocument();
    // Only the untouched objective's button exists.
    expect(screen.getAllByRole('button', { name: /test out/i })).toHaveLength(1);
  });

  it('launches a test-out session and navigates to the assessor view', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    mockCreateTestout.mockResolvedValue('testout-abc');
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: /test out/i }));

    expect(mockCreateTestout).toHaveBeenCalledWith(7);
    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith('testout', {
        convId: 'testout-abc',
        objectiveLabel: 'File IO',
        language: 'python',
      })
    );
  });

  it('asks for confirmation before going to an exercise and launches on Yes', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    mockLaunchById.mockResolvedValue(true);
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'File Drill' }));

    // Confirmation modal appears; nothing launched yet.
    expect(screen.getByText(/do you want to go to/i)).toBeInTheDocument();
    expect(mockLaunchById).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: /^yes$/i }));
    expect(mockLaunchById).toHaveBeenCalledWith(1, 'pair_coding');
  });

  it('does not launch an exercise when the confirmation is dismissed', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(RESPONSE) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'File Drill' }));
    await userEvent.click(screen.getByRole('button', { name: /^no$/i }));

    expect(mockLaunchById).not.toHaveBeenCalled();
    expect(screen.queryByText(/do you want to go to/i)).not.toBeInTheDocument();
  });

  describe('exercise progress indicators', () => {
    function responseWithExercise(overrides: Record<string, unknown>) {
      const response = makeResponse();
      response.sections[0].modules[0].objectives[0].targeting_exercises = [
        { exercise_id: 1, title: 'File Drill', kind: 'pair_coding', student_completed: false, ...overrides },
      ] as never;
      return response;
    }

    async function fillsFor(overrides: Record<string, unknown>) {
      mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(responseWithExercise(overrides)) });
      const { container } = await renderView();
      await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
      const scope = container.querySelector('.objective-card__exercises')!;
      return {
        self: scope.querySelector('.progress-dot--self')!.getAttribute('data-fill'),
        criteria: scope.querySelector('.progress-dot--criteria')!.getAttribute('data-fill'),
      };
    }

    it('fills the criteria dot only when every completion criterion is met', async () => {
      const fills = await fillsFor({
        state: 'finished',
        completion: { state: 'met', met_count: 3, total_count: 3 },
      });
      expect(fills).toEqual({ self: 'full', criteria: 'full' });
    });

    it('half-fills both dots for a partly completed exercise', async () => {
      const fills = await fillsFor({
        state: 'in_progress',
        completion: { state: 'partial', met_count: 1, total_count: 3 },
      });
      expect(fills).toEqual({ self: 'half', criteria: 'half' });
    });

    it('shows an opened-then-abandoned exercise as in progress, not complete', async () => {
      // The old green check appeared as soon as a session existed. Now opening
      // an exercise can only reach the half-filled "in progress" dot, and the
      // assessed dot stays empty until criteria are actually met.
      const fills = await fillsFor({
        state: 'in_progress',
        student_completed: true,
        completion: { state: 'none', met_count: 0, total_count: 3 },
      });
      expect(fills).toEqual({ self: 'half', criteria: 'empty' });
    });

    it('leaves both dots empty for an exercise the student has never opened', async () => {
      const fills = await fillsFor({
        state: 'not_started',
        completion: { state: 'none', met_count: 0, total_count: 3 },
      });
      expect(fills).toEqual({ self: 'empty', criteria: 'empty' });
    });

    it('renders no completion tick', async () => {
      mockFetch.mockResolvedValue({
        ok: true,
        json: () => Promise.resolve(
          responseWithExercise({ state: 'finished', completion: { state: 'met', met_count: 1, total_count: 1 } }),
        ),
      });
      const { container } = await renderView();
      await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
      expect(container.textContent).not.toContain('✓');
    });
  });

  it('shows no opt-out controls when the feature is disabled', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve(makeResponse(false)) });
    await renderView();
    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /opt out/i })).not.toBeInTheDocument();
  });

  it('opts out of an objective and reloads when enabled', async () => {
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve(makeResponse(true, false)) }) // initial load
      .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve({}) })                          // POST optout
      .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve(makeResponse(true, true)) });   // reload
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    const optOutBtn = screen.getByRole('button', { name: /^opt out$/i });
    await userEvent.click(optOutBtn);

    expect(mockFetch).toHaveBeenCalledWith(
      '/me/objectives/7/optout',
      expect.objectContaining({ method: 'POST' })
    );
    await waitFor(() => expect(screen.getByRole('img', { name: /opted out/i })).toBeInTheDocument());
  });

  it('opts out of an entire module via the section control', async () => {
    mockFetch
      .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve(makeResponse(true, false)) })
      .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve({}) })
      .mockResolvedValueOnce({ ok: true, json: () => Promise.resolve(makeResponse(true, true)) });
    await renderView();

    await waitFor(() => expect(screen.getByText('File IO')).toBeInTheDocument());
    // Week 2 is the first (newest) section.
    await userEvent.click(screen.getAllByRole('button', { name: /opt out of module/i })[0]);

    expect(mockFetch).toHaveBeenCalledWith(
      '/me/modules/2/optout',
      expect.objectContaining({ method: 'POST' })
    );
  });
});
