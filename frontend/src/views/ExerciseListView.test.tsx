import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'test-token', getUsername: () => 'alice' }));

const mockGetOrCreateForPair = vi.fn(() => 'pair_1_driver-testid');
const mockFreshForPair = vi.fn(() => Promise.resolve('pair_1_driver-fresh'));
const mockPeekForPair = vi.fn((): string | null => 'pair_1_driver-current');
const mockGetOrCreateConvId = vi.fn(() => Promise.resolve('broken-code-testid'));
const mockPeekConvId = vi.fn((): string | null => 'broken-code-current');
vi.mock('../lib/convId', () => ({
  getOrCreateConvIdForPair: mockGetOrCreateForPair,
  freshConvIdForPair: mockFreshForPair,
  peekConvIdForPair: mockPeekForPair,
  getOrCreateConvId: mockGetOrCreateConvId,
  peekConvId: mockPeekConvId,
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 401,
    json: () => Promise.resolve(body),
    blob: () => Promise.resolve(new Blob([String(body)])),
  } as Response);
}

const EX_1 = {
  id: 1, kind: 'ta_office_hours', title: 'Intro Python',
  description: 'Learn basic Python', topics: null,
  ta_topics: [
    { uid: 'lists', question: 'Why use lists?' },
    { uid: 'tuples', question: 'Why use tuples?' },
  ],
  persona_names: 'Kai\nAisha',
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

const EX_2 = {
  id: 2, kind: 'ta_office_hours', title: 'Bash Basics',
  description: 'Shell scripting', topics: null,
  ta_topics: [
    { uid: 'stdin', question: 'What is stdin?' },
    { uid: 'stdout', question: 'What is stdout?' },
  ],
  persona_names: 'Raid\nShai',
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

function item(
  exercise: typeof EX_1,
  state: 'not_started' | 'in_progress' | 'finished' = 'not_started',
  topic_states: Array<{ topic_uid: string; status: string }> = [],
  pinned = false,
) {
  return {
    exercise,
    display_title: exercise.title,
    original_title: exercise.title,
    manual_status: null,
    state,
    topic_states,
    archived_at: null,
    manager_archived: false,
    student_archived: false,
    pinned,
  };
}

function archivedItem(
  exercise: typeof EX_1,
  opts: { state?: 'not_started' | 'in_progress' | 'finished'; manager_archived?: boolean; student_archived?: boolean; archived_at?: string } = {},
) {
  return {
    exercise,
    display_title: exercise.title,
    original_title: exercise.title,
    manual_status: null,
    state: opts.state ?? 'in_progress',
    topic_states: [],
    archived_at: opts.archived_at ?? '2026-05-15T10:00:00Z',
    manager_archived: opts.manager_archived ?? false,
    student_archived: opts.student_archived ?? true,
    pinned: false,
  };
}

async function renderView(kind: 'ta_office_hours' | 'pair_coding' | 'broken_code' = 'ta_office_hours') {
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

  it('shows the self dot empty for a fresh exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'not_started')], archived: [] }));
    const { container } = await renderView();
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(container.querySelector('.progress-dot--self')).toHaveAttribute('data-fill', 'empty');
  });

  it('shows the self dot half-filled when state is in_progress', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'in_progress')], archived: [] }));
    const { container } = await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(container.querySelector('.progress-dot--self')).toHaveAttribute('data-fill', 'half');
  });

  it('shows the self dot full when state is finished', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'finished')], archived: [] }));
    const { container } = await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(container.querySelector('.progress-dot--self')).toHaveAttribute('data-fill', 'full');
  });

  it('renders the assessed criteria dot alongside the self dot', async () => {
    const withCriteria = {
      ...item(EX_1, 'finished'),
      completion: { state: 'partial', met_count: 1, total_count: 2 },
    };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [withCriteria], archived: [] }));
    const { container } = await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    // A student-finished exercise whose criteria are only partly met keeps both
    // signals visible rather than letting one overwrite the other.
    expect(container.querySelector('.progress-dot--self')).toHaveAttribute('data-fill', 'full');
    expect(container.querySelector('.progress-dot--criteria')).toHaveAttribute('data-fill', 'half');
    expect(screen.getByRole('img', { name: /1 of 2 met/i })).toBeInTheDocument();
  });

  it('offers Session Summary once a session has been assessed', async () => {
    const user = userEvent.setup();
    const assessed = { ...item(EX_1, 'in_progress'), latest_conv_id: 'office_hours-1' };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [assessed], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    expect(screen.getByRole('menuitem', { name: /session summary/i })).toBeInTheDocument();
  });

  it('hides Session Summary until the pipeline has produced evidence', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    expect(screen.queryByRole('menuitem', { name: /session summary/i })).not.toBeInTheDocument();
  });

  it('opens the latest assessed session summary from the menu', async () => {
    const user = userEvent.setup();
    const assessed = { ...item(EX_1, 'in_progress'), latest_conv_id: 'office_hours-1' };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [assessed], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValue(makeResponse({
      conv_id: 'office_hours-1',
      user_id: 'alice',
      exercise_id: 1,
      session_kind: 'student',
      transcript_messages: [],
      summary_text: '## Exercise Outcome\n- Status: in_progress',
    }));
    await user.click(screen.getByRole('menuitem', { name: /session summary/i }));
    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/me/conversations/office_hours-1/evidence'),
      );
      expect(call).toBeDefined();
    });
  });

  it('shows the criteria dot as not applicable when the exercise sets none', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'in_progress')], archived: [] }));
    const { container } = await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(container.querySelector('.progress-dot--criteria')).toHaveAttribute('data-fill', 'none');
  });

});

describe('ExerciseListView — Archived section', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('hides the Archived section when there are no archived items', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByLabelText(/archived exercises/i)).not.toBeInTheDocument();
  });

  it('renders the Archived section when there are archived items', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(EX_2)] }));
    await renderView();
    await waitFor(() => screen.getByText(/archived \(1\)/i));
    expect(screen.getByLabelText(/archived exercises/i)).toBeInTheDocument();
  });

  it('archived section starts collapsed by default and toggles to expanded on click', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(EX_2)] }));
    await renderView();
    await waitFor(() => screen.getByText(/archived \(1\)/i));
    expect(screen.queryByText('Bash Basics')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /archived \(1\)/i }));
    expect(screen.getByText('Bash Basics')).toBeInTheDocument();
  });

  it('persists archived collapsed state in localStorage', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(EX_2)] }));
    await renderView();
    await waitFor(() => screen.getByText(/archived \(1\)/i));
    await user.click(screen.getByRole('button', { name: /archived \(1\)/i }));
    expect(
      JSON.parse(localStorage.getItem('mira:exlist-collapsed:ta_office_hours')!).archived,
    ).toBe(false);
  });

  it('shows a Course archived sub-label when manager_archived is true', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({
      active: [],
      archived: [archivedItem(EX_2, { manager_archived: true, student_archived: false })],
    }));
    localStorage.setItem('mira:exlist-collapsed:ta_office_hours', JSON.stringify({ archived: false }));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    expect(screen.getByText(/course archived/i)).toBeInTheDocument();
  });
});

describe('ExerciseListView — Archive flow', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('TA archive shows a confirmation modal with the topic count', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /archive/i }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/archive all 2 topics/i)).toBeInTheDocument();
  });

  it('TA archive Cancel does not POST', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /archive/i }));
    mockFetch.mockClear();
    await user.click(screen.getByRole('button', { name: /cancel/i }));
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('TA archive Confirm POSTs /student-archive and refreshes', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /archive/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(EX_1)] }));
    await user.click(screen.getByRole('button', { name: /^archive$/i }));
    await waitFor(() => {
      const archiveCall = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/student-archive'),
      );
      expect(archiveCall).toBeDefined();
      expect((archiveCall![1] as RequestInit).method).toBe('POST');
    });
  });

  it('pair coding archive POSTs directly without a confirmation modal', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(pairEx)] }));
    await user.click(screen.getByRole('menuitem', { name: /archive/i }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await waitFor(() => {
      const archiveCall = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/student-archive'),
      );
      expect(archiveCall).toBeDefined();
    });
  });

  it('opening the menu does not bubble to the card and trigger navigation', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});

describe('ExerciseListView — Restart flow', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockPeekForPair.mockReset();
    mockPeekForPair.mockReturnValue('pair_1_driver-current');
    mockFreshForPair.mockReset();
    mockFreshForPair.mockResolvedValue('pair_1_driver-fresh');
  });

  it('pair coding restart shows a confirmation modal', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));

    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^restart conversation$/i }));

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/archive the current conversation and start fresh/i)).toBeInTheDocument();
  });

  it('pair coding restart posts the current conv_id and stores a fresh replacement', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));

    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^restart conversation$/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await user.click(screen.getByRole('button', { name: /^restart$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/restart'),
      );
      expect(call).toBeDefined();
      expect((call![1] as RequestInit).method).toBe('POST');
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        conv_id: 'pair_1_driver-current',
      });
    });
    expect(mockPeekForPair).toHaveBeenCalledWith(1, 'driver');
    expect(mockFreshForPair).toHaveBeenCalledWith(1, 'driver');
  });

  it('restart silently no-ops when there is no existing conv_id', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockPeekForPair.mockReturnValue(null);
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));

    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^restart conversation$/i }));
    mockFetch.mockClear();
    await user.click(screen.getByRole('button', { name: /^restart$/i }));

    expect(mockFetch).not.toHaveBeenCalled();
    expect(mockFreshForPair).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('ExerciseListView — Share with mentor', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockPeekForPair.mockReset();
    mockPeekForPair.mockReturnValue('pair_1_driver-current');
  });

  it('pair coding share POSTs with conv_id when one is stored', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));

    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    await user.click(screen.getByRole('menuitem', { name: /^share with my mentor$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/share-with-mentor'),
      );
      expect(call).toBeDefined();
      expect((call![1] as RequestInit).method).toBe('POST');
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        conv_id: 'pair_1_driver-current',
      });
    });
    expect(screen.getByText(/shared with your mentor/i)).toBeInTheDocument();
    // The success notice links straight to the mentor chat.
    await user.click(screen.getByRole('button', { name: /discuss with your mentor/i }));
    expect(mockNavigate).toHaveBeenCalledWith('mentor-standalone');
  });

  it('pair coding share omits conv_id when no stored conversation exists', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockPeekForPair.mockReturnValue(null);
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));

    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    await user.click(screen.getByRole('menuitem', { name: /^share with my mentor$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/share-with-mentor'),
      );
      expect(call).toBeDefined();
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({});
    });
  });

  it('share failure shows an error banner', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));

    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'failed' }, false));
    await user.click(screen.getByRole('menuitem', { name: /^share with my mentor$/i }));

    expect(await screen.findByText(/could not share/i)).toBeInTheDocument();
  });
});

describe('ExerciseListView — card actions', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows exercise menu actions in the expected order', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    const labels = screen.getAllByRole('menuitem').map((el) => el.textContent);
    expect(labels).toEqual([
      'Pin',
      'Rename',
      'Download Transcript',
      'Session Debrief',
      'Set Status',
      'Archive',
      'What changed',
      'Report a Problem',
    ]);
  });

  it('shows Unpin for pinned exercises and applies the pinned card class', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'not_started', [], true)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));

    expect(screen.getByText('Intro Python').closest('.card')).toHaveClass('card--pinned');
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    expect(screen.getByRole('menuitem', { name: /^unpin$/i })).toBeInTheDocument();
  });

  it('pins an exercise with a student-state PATCH and refreshes', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'not_started', [], true)], archived: [] }));
    await user.click(screen.getByRole('menuitem', { name: /^pin$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/student-state'),
      );
      expect(call).toBeDefined();
      expect((call![1] as RequestInit).method).toBe('PATCH');
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        pinned: true,
      });
    });
    expect(await screen.findByText('Intro Python')).toBeInTheDocument();
  });

  it('renames an exercise with a student-state PATCH and refreshes', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^rename$/i }));
    await user.clear(screen.getByLabelText(/exercise name/i));
    await user.type(screen.getByLabelText(/exercise name/i), 'Python Warmup');
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({
      active: [{ ...item(EX_1), display_title: 'Python Warmup' }],
      archived: [],
    }));
    await user.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/student-state'),
      );
      expect(call).toBeDefined();
      expect((call![1] as RequestInit).method).toBe('PATCH');
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        display_title: 'Python Warmup',
      });
    });
    expect(await screen.findByText('Python Warmup')).toBeInTheDocument();
  });

  it('shows a duplicate-name error from rename PATCH', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^rename$/i }));
    await user.clear(screen.getByLabelText(/exercise name/i));
    await user.type(screen.getByLabelText(/exercise name/i), 'Bash Basics');
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Exercise name already exists' }, false));
    await user.click(screen.getByRole('button', { name: /^save$/i }));
    expect(await screen.findByText(/already exists/i)).toBeInTheDocument();
  });

  it('sets manual status from the status flyout', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^set status$/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1, 'finished')], archived: [] }));
    await user.click(screen.getByRole('menuitem', { name: /^finished$/i }));
    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/student-state'),
      );
      expect(call).toBeDefined();
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        manual_status: 'finished',
      });
    });
  });

  it('downloads the markdown transcript from the transcript endpoint', async () => {
    const user = userEvent.setup();
    const createObjectURL = vi.fn(() => 'blob:transcript');
    const revokeObjectURL = vi.fn();
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL, revokeObjectURL }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse('# Transcript'));
    await user.click(screen.getByRole('menuitem', { name: /^download transcript$/i }));
    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith(
        '/exercises/1/student-transcript.md',
        expect.objectContaining({ headers: expect.any(Object) }),
      );
      expect(createObjectURL).toHaveBeenCalled();
    });
  });

  it('reports a TA problem with the selected topic', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^report a problem$/i }));
    await user.type(screen.getByLabelText(/title/i), 'Bad instructions');
    await user.selectOptions(screen.getByLabelText(/topic/i), 'tuples');
    await user.type(screen.getByLabelText(/description/i), 'The prompt was unclear.');
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ id: 1 }));
    await user.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/issue-reports'),
      );
      expect(call).toBeDefined();
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        title: 'Bad instructions',
        description: 'The prompt was unclear.',
        topic_uid: 'tuples',
      });
    });
  });

  it('does not show a topic picker for pair coding reports even if stale topic data exists', async () => {
    const user = userEvent.setup();
    const pairEx = {
      ...EX_1,
      kind: 'pair_coding',
      mode: 'driver',
      ta_topics: [{ uid: 'stale-topic', question: 'Stale Pair Drill Topic' }],
    };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    await user.click(screen.getByRole('menuitem', { name: /^report a problem$/i }));

    expect(screen.queryByRole('combobox', { name: /topic/i })).not.toBeInTheDocument();
    expect(screen.queryByText('Stale Pair Drill Topic')).not.toBeInTheDocument();
  });
});

describe('ExerciseListView — Unarchive flow', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.setItem('mira:exlist-collapsed:ta_office_hours', JSON.stringify({ archived: false }));
  });

  it('archived items with student_archived=true show an Unarchive menu item', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(EX_2)] }));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    await user.click(screen.getByRole('button', { name: /open menu for bash basics/i }));
    expect(screen.getByRole('menuitem', { name: /unarchive/i })).toBeInTheDocument();
  });

  it('manager-only-archived items do not show an Unarchive menu (menu hidden)', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({
      active: [],
      archived: [archivedItem(EX_2, { manager_archived: true, student_archived: false })],
    }));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    expect(screen.queryByRole('button', { name: /open menu for bash basics/i })).not.toBeInTheDocument();
  });

  it('clicking Unarchive POSTs /student-unarchive and refreshes', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [archivedItem(EX_2)] }));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    await user.click(screen.getByRole('button', { name: /open menu for bash basics/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_2)], archived: [] }));
    await user.click(screen.getByRole('menuitem', { name: /unarchive/i }));
    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/2/student-unarchive'),
      );
      expect(call).toBeDefined();
      expect((call![1] as RequestInit).method).toBe('POST');
    });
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

  it('does not render a Back button (the app shell owns navigation)', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [], archived: [] }));
    await renderView();
    await waitFor(() => screen.getByRole('heading', { name: /ta office hours/i }));
    expect(screen.queryByRole('button', { name: /back/i })).not.toBeInTheDocument();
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
    // The card badge, not the "Custom Exercises" group header.
    expect(screen.getByText('✦ Custom')).toBeInTheDocument();
  });

  it('does not render a custom badge on manager-created exercises', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByText('✦ Custom')).not.toBeInTheDocument();
  });
});


describe('ExerciseListView — Session debrief', () => {
  function debriefItem(show_review_badge = true, latest_event_id = 42) {
    return {
      ...item(EX_1),
      debrief: { needs_review: true, flagged_count: 2, latest_event_id, show_review_badge },
    };
  }

  const DEBRIEF = {
    exercise_id: 1,
    needs_review: true,
    latest_event_id: 42,
    topics: [
      {
        topic_uid: 'lists',
        topic_question: 'Why use lists?',
        assessed: true,
        conv_id: 'office_hours-conv-1',
        assessed_at: '2026-06-10T00:00:00Z',
        covered_components: 1,
        total_components: 2,
        flagged: [
          {
            objective_slug: 'lists-objective',
            objective_label: 'Lists',
            status: 'misconception',
            note: 'The session suggests append and extend were mixed up.',
            material_pointers: [
              { material_slug: 'lists-chapter', material_title: 'Lists and Iteration', anchor: 'Loops' },
            ],
          },
          {
            objective_slug: 'tuples-objective',
            objective_label: 'Tuples',
            status: 'unresolved',
            note: null,
            material_pointers: [],
          },
        ],
      },
      {
        topic_uid: 'tuples',
        topic_question: 'Why use tuples?',
        assessed: false,
        conv_id: null,
        assessed_at: null,
        covered_components: 0,
        total_components: 0,
        flagged: [],
      },
    ],
  };

  function statusResponse(status: number, body: unknown = null): Promise<Response> {
    return Promise.resolve({
      ok: status >= 200 && status < 300,
      status,
      json: () => Promise.resolve(body),
    } as Response);
  }

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('shows a Review suggested badge when the server sets show_review_badge', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.getByRole('button', { name: /^review suggested$/i })).toBeInTheDocument();
  });

  it('shows no badge when the item has no debrief', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [{ ...item(EX_1), debrief: null }], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByRole('button', { name: /^review suggested$/i })).not.toBeInTheDocument();
  });

  it('shows no badge when show_review_badge is false even if needs_review is true', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem(false)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByRole('button', { name: /^review suggested$/i })).not.toBeInTheDocument();
  });

  it('dismissing the badge posts to the clear endpoint and refreshes', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    // clear endpoint response, then the refreshed (now-cleared) list.
    mockFetch.mockReturnValueOnce(statusResponse(204));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem(false)], archived: [] }));
    await user.click(screen.getByRole('button', { name: /dismiss review flag for/i }));
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: /^review suggested$/i })).not.toBeInTheDocument(),
    );
    const clearCall = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/review-flag/clear'),
    );
    expect(clearCall).toBeDefined();
    expect((clearCall?.[1] as RequestInit).method).toBe('POST');
  });

  it('clicking the badge opens the debrief modal without navigating to the exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('button', { name: /^review suggested$/i }));

    await waitFor(() => expect(screen.getByRole('dialog')).toBeInTheDocument());
    expect(mockNavigate).not.toHaveBeenCalled();
    const call = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/debrief'),
    );
    expect(call).toBeDefined();
  });

  it('renders coverage counts, flagged items, and material pointers in the modal', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('button', { name: /^review suggested$/i }));

    await waitFor(() => screen.getByRole('dialog'));
    expect(screen.getByText('Why use lists?')).toBeInTheDocument();
    expect(screen.getByText(/1 of 2 key ideas covered/i)).toBeInTheDocument();
    // Misconception: tentative wording plus the interpretation note.
    expect(screen.getByText(/worth double-checking/i)).toBeInTheDocument();
    expect(screen.getByText(/append and extend were mixed up/i)).toBeInTheDocument();
    // Generic item for unresolved: names the objective only.
    expect(screen.getByText(/worth reviewing Tuples/i)).toBeInTheDocument();
    // Material pointer text.
    expect(screen.getByText(/§Loops — Lists and Iteration/i)).toBeInTheDocument();
    // Unassessed topic note.
    expect(screen.getByText('Why use tuples?')).toBeInTheDocument();
    expect(screen.getByText(/not analyzed yet/i)).toBeInTheDocument();
  });

  it('renders the "did not independently complete" line when the topic marks it', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    const assistedDebrief = {
      ...DEBRIEF,
      topics: [{ ...DEBRIEF.topics[0], not_independently_completed: true }],
    };
    mockFetch.mockReturnValueOnce(makeResponse(assistedDebrief));
    await user.click(screen.getByRole('button', { name: /^review suggested$/i }));
    await waitFor(() => screen.getByRole('dialog'));
    expect(screen.getByText(/did not independently complete the exercise objectives/i)).toBeInTheDocument();
  });

  it('opens the debrief from the card menu', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('menuitem', { name: /^session debrief$/i }));
    await waitFor(() => expect(screen.getByRole('dialog')).toBeInTheDocument());
  });

  it('does not offer Session Debrief in pair coding menus', async () => {
    const user = userEvent.setup();
    const pairEx = { ...EX_1, kind: 'pair_coding', mode: 'driver', ta_topics: [] };
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(pairEx)], archived: [] }));
    await renderView('pair_coding');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    expect(screen.queryByRole('menuitem', { name: /session debrief/i })).not.toBeInTheDocument();
  });

  it('opening the debrief modal does not clear the badge (only an explicit dismiss does)', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('button', { name: /^review suggested$/i }));
    await waitFor(() => screen.getByRole('dialog'));
    // Opening the modal must not hit the clear endpoint.
    expect(
      mockFetch.mock.calls.find((args) => (args[0] as string).includes('/review-flag/clear')),
    ).toBeUndefined();
    await user.click(screen.getByRole('button', { name: /^close$/i }));
    // Badge remains — the list was never refreshed to a cleared state.
    expect(screen.getByRole('button', { name: /^review suggested$/i })).toBeInTheDocument();
  });

  it('dismisses the review flag from inside the modal', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('button', { name: /^review suggested$/i }));
    await waitFor(() => screen.getByRole('dialog'));
    mockFetch.mockReturnValueOnce(statusResponse(204));
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem(false)], archived: [] }));
    await user.click(screen.getByRole('button', { name: /^dismiss review flag$/i }));
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: /^review suggested$/i })).not.toBeInTheDocument(),
    );
    const clearCall = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/review-flag/clear'),
    );
    expect(clearCall).toBeDefined();
  });

  it('shows a pipeline-running message when the debrief is empty and analysis is in flight', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(statusResponse(204));
    mockFetch.mockReturnValueOnce(makeResponse({ is_running: true }));
    await user.click(screen.getByRole('menuitem', { name: /^session debrief$/i }));
    expect(await screen.findByText(/still being analyzed/i)).toBeInTheDocument();
  });

  it('shows a no-debrief message when empty and no analysis is running', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(EX_1)], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(statusResponse(204));
    mockFetch.mockReturnValueOnce(makeResponse({ is_running: false }));
    await user.click(screen.getByRole('menuitem', { name: /^session debrief$/i }));
    expect(await screen.findByText(/no debrief yet/i)).toBeInTheDocument();
  });

  it('parent debrief modal is read-only — no Discuss with my mentor button', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [debriefItem()], archived: [] }));
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('button', { name: /^review suggested$/i }));
    await waitFor(() => screen.getByRole('dialog'));

    expect(screen.queryByRole('button', { name: /discuss with my mentor/i })).not.toBeInTheDocument();
  });
});


describe('ExerciseListView — broken code', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockGetOrCreateConvId.mockClear();
    mockPeekConvId.mockReset();
    mockPeekConvId.mockReturnValue('broken-code-current');
  });

  const BROKEN_EX = {
    id: 9, kind: 'broken_code', title: 'Off By One',
    description: 'Find the bug', topics: null,
    ta_topics: [],
    persona_names: null,
    created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-02T00:00:00Z',
  };

  it('shows the Broken Code heading and opens the broken-code view on click', async () => {
    mockFetch.mockReturnValue(makeResponse({ active: [item(BROKEN_EX as unknown as typeof EX_1)], archived: [] }));
    await renderView('broken_code');
    expect(await screen.findByText('Broken Code')).toBeInTheDocument();

    await userEvent.click(screen.getByText('Off By One'));

    await waitFor(() => {
      expect(mockGetOrCreateConvId).toHaveBeenCalledWith('broken_code', { id: 9 });
      expect(mockNavigate).toHaveBeenCalledWith('broken-code', expect.objectContaining({
        exerciseId: 9,
        convId: 'broken-code-testid',
      }));
    });
  });

  it('offers Share with my mentor and POSTs with the peeked conv_id', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse({ active: [item(BROKEN_EX as unknown as typeof EX_1)], archived: [] }));
    await renderView('broken_code');
    await waitFor(() => screen.getByText('Off By One'));

    await user.click(screen.getByRole('button', { name: /open menu for off by one/i }));
    mockFetch.mockClear();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    await user.click(screen.getByRole('menuitem', { name: /^share with my mentor$/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/9/share-with-mentor'),
      );
      expect(call).toBeDefined();
      expect((call![1] as RequestInit).method).toBe('POST');
      expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
        conv_id: 'broken-code-current',
      });
    });
    expect(mockPeekConvId).toHaveBeenCalledWith('broken_code', { id: 9 });
    expect(screen.getByText(/shared with your mentor/i)).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------------------
// Changelog badge
// ---------------------------------------------------------------------------

describe('ExerciseListView — changelog badge', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  const BADGE = {
    unread_count: 1,
    latest_at: '2026-08-21T14:00:00Z',
    sessions_reset: false,
  };

  function withChangelog(over: Record<string, unknown> = {}) {
    return { ...item(EX_1), changelog: BADGE, ...over };
  }

  it('shows an Updated badge when there are unread changes', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({ active: [withChangelog()], archived: [], timezone: 'UTC' }),
    );
    await renderView('ta_office_hours');
    expect(await screen.findByRole('button', { name: /was updated by your manager/i }))
      .toHaveTextContent('Updated');
  });

  it('shows no badge when there is nothing unread', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({ active: [item(EX_1)], archived: [], timezone: 'UTC' }),
    );
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.queryByRole('button', { name: /updated by your manager/i })).toBeNull();
  });

  it('says a session was reset rather than merely updated', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({
        active: [withChangelog({ changelog: { ...BADGE, sessions_reset: true } })],
        archived: [],
        timezone: 'UTC',
      }),
    );
    await renderView('ta_office_hours');
    expect(await screen.findByRole('button', { name: /was reset by your manager/i }))
      .toHaveTextContent('Session reset');
  });

  it('counts changed topics on the parent card rather than claiming the whole exercise changed', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({
        active: [withChangelog({ changelog_topic_count: 2 })],
        archived: [],
        timezone: 'UTC',
      }),
    );
    await renderView('ta_office_hours');
    expect(await screen.findByRole('button', { name: /updated by your manager/i }))
      .toHaveTextContent('2 topics updated');
  });

  it('dates the change in the course timezone, not the viewer local one', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({
        active: [withChangelog()],
        archived: [],
        timezone: 'Australia/Sydney',
      }),
    );
    await renderView('ta_office_hours');
    const badge = await screen.findByRole('button', { name: /updated by your manager/i });
    expect(badge.getAttribute('aria-label')).toContain('Aug 22');
  });

  it('puts the notice badges on their own row, clear of the progress dots', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({ active: [withChangelog()], archived: [], timezone: 'UTC' }),
    );
    await renderView('ta_office_hours');
    const badge = await screen.findByRole('button', { name: /updated by your manager/i });
    expect(badge.closest('.card__badge-row')).not.toBeNull();
    expect(badge.closest('.card__title-row')).toBeNull();
  });

  it('opens the changelog and marks it read', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeResponse({ active: [withChangelog()], archived: [], timezone: 'UTC' }),
    );
    await renderView('ta_office_hours');
    const badge = await screen.findByRole('button', { name: /updated by your manager/i });

    mockFetch.mockReturnValueOnce(
      makeResponse({
        timezone: 'UTC',
        entries: [
          {
            id: 5,
            created_at: '2026-08-21T14:00:00Z',
            severity: 'cosmetic',
            sessions_reset: false,
            topic_uid: '',
            student_note: 'Fixed a typo in the brief.',
            redacted: false,
          },
        ],
        unread_ids: [5],
      }),
    );
    mockFetch.mockReturnValue(makeResponse({ ok: true }));
    await user.click(badge);

    expect(await screen.findByText('Fixed a typo in the brief.')).toBeInTheDocument();
    await waitFor(() =>
      expect(
        mockFetch.mock.calls.some(
          (c) =>
            String(c[0]).includes('/changelog/mark-read') &&
            (c[1] as RequestInit)?.method === 'POST',
        ),
      ).toBe(true),
    );
  });

  it('keeps the changelog reachable from the card menu after it is read', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(
      makeResponse({ active: [item(EX_1)], archived: [], timezone: 'UTC' }),
    );
    await renderView('ta_office_hours');
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /open menu for intro python/i }));
    expect(screen.getByRole('menuitem', { name: 'What changed' })).toBeInTheDocument();
  });
});
