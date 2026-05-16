import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'test-token' }));

const mockGetOrCreateForPair = vi.fn(() => 'pair_1_driver-testid');
vi.mock('../lib/convId', () => ({
  getOrCreateConvIdForPair: mockGetOrCreateForPair,
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 401,
    json: () => Promise.resolve(body),
  } as Response);
}

const EX_1 = {
  id: 1, kind: 'ta_office_hours', title: 'Intro Python',
  description: 'Learn basic Python', topics: null,
  ta_topics: [
    { uid: 'lists', question: 'Why use lists?' },
    { uid: 'tuples', question: 'Why use tuples?' },
  ],
  persona_names: 'Kai\nAisha', is_active: true,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

const EX_2 = {
  id: 2, kind: 'ta_office_hours', title: 'Bash Basics',
  description: 'Shell scripting', topics: null,
  ta_topics: [
    { uid: 'stdin', question: 'What is stdin?' },
    { uid: 'stdout', question: 'What is stdout?' },
  ],
  persona_names: 'Raid\nShai', is_active: true,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

function item(
  exercise: typeof EX_1,
  state: 'not_started' | 'in_progress' | 'finished' = 'not_started',
  topic_states: Array<{ topic_uid: string; status: string }> = [],
) {
  return { exercise, state, topic_states, archived_at: null, manager_archived: false };
}

async function renderView(kind: 'ta_office_hours' | 'pair_coding' = 'ta_office_hours') {
  vi.resetModules();
  const { ExerciseListView } = await import('./ExerciseListView');
  return render(<ExerciseListView kind={kind} />);
}

describe('ExerciseListView — renders exercises', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows a card for each active exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1), item(EX_2)], archived: [] }));
    await renderView();
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(screen.getByText('Bash Basics')).toBeInTheDocument();
  });

  it('does not show exercise description on cards', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView();
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(screen.queryByText('Learn basic Python')).not.toBeInTheDocument();
  });

  it('renders no .card__subtitle elements', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1), item(EX_2)], archived: [] }));
    await renderView();
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(document.querySelectorAll('.card__subtitle')).toHaveLength(0);
  });

  it('shows empty state when no exercises are active', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [] }));
    await renderView();
    await waitFor(() =>
      expect(screen.getByText(/no exercises are currently active/i)).toBeInTheDocument()
    );
  });

  it('does not render hidden test content returned by mistake', async () => {
    const pairEx = {
      ...EX_1,
      kind: 'pair_coding',
      mode: 'driver',
      hidden_tests: 'assert solve() == 42',
    };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(screen.queryByText(/assert solve/i)).not.toBeInTheDocument();
  });
});

describe('ExerciseListView — progress labels', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders a Not Started badge for a fresh exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'not_started')], archived: [] }));
    await renderView();
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(screen.getByText('Not Started')).toBeInTheDocument();
  });

  it('renders an In Progress badge when state is in_progress', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'in_progress')], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.getByText('In Progress')).toBeInTheDocument();
    expect(screen.getByText('In Progress')).toHaveClass('badge--in-progress');
  });

  it('renders a Finished badge when state is finished', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'finished')], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.getByText('Finished')).toBeInTheDocument();
    expect(screen.getByText('Finished')).toHaveClass('badge--finished');
  });

  it('does not render the archived section in Phase 4 (cards in archived bucket are not shown)', async () => {
    const archivedItem = { ...item(EX_2, 'finished'), archived_at: '2026-05-01T00:00:00Z' };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [archivedItem] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByText('Bash Basics')).not.toBeInTheDocument();
  });
});

describe('ExerciseListView — navigation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('clicking a TA exercise card navigates to persona-select with that exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await userEvent.click(screen.getByText('Intro Python').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'persona-select',
      expect.objectContaining({ exercise: expect.objectContaining({ id: EX_1.id }) }),
    );
  });

  it('passes topic_states through to persona-select', async () => {
    const topic_states = [{ topic_uid: 'lists', status: 'finished' }];
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'in_progress', topic_states)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await userEvent.click(screen.getByText('Intro Python').closest('[role="button"]')!);
    const navState = mockNavigate.mock.calls[0][1] as { exercise: { topic_states: unknown } };
    expect(navState.exercise.topic_states).toEqual(topic_states);
  });

  it('clicking a pair coding exercise card navigates directly to pair-coding with mode and convId', async () => {
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver' };
    mockGetOrCreateForPair.mockReturnValueOnce('pair_1_driver-abc');
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));
    await userEvent.click(screen.getByText('Intro Python').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith('pair-coding', expect.objectContaining({
      exerciseId: pairEx.id,
      mode: 'driver',
      convId: 'pair_1_driver-abc',
    }));
  });

  it('back button navigates to user-home', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /back/i }));
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home');
  });
});

describe('ExerciseListView — fetch', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches /exercises/student-list with the correct kind', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    const url = mockFetch.mock.calls[0][0] as string;
    expect(url).toContain('/exercises/student-list');
    expect(url).toContain('kind=ta_office_hours');
  });
});

describe('ExerciseListView — custom exercises', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('renders a custom badge on user-scoped exercises', async () => {
    const customEx = { ...EX_1, created_by_user_id: 'alice', target_user_id: 'alice' };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(customEx)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.getByText(/custom/i)).toBeInTheDocument();
  });

  it('does not render a custom badge on manager-created exercises', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByText(/custom/i)).not.toBeInTheDocument();
  });
});
