import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({ getToken: () => 'test-token' }));

const mockGetOrCreate = vi.fn((_e: number, _t: string): string => 'office_hours_1_0-testid');
const mockFreshForPersona = vi.fn((_e: number, _t: string): Promise<string> => Promise.resolve('office_hours_1_0-fresh'));
const mockPeekForPersona = vi.fn((_e: number, _t: string): string | null => 'office_hours_1_0-current');
vi.mock('../lib/convId', () => ({
  getOrCreateConvIdForPersona: (exerciseId: number, topicUid: string) =>
    mockGetOrCreate(exerciseId, topicUid),
  freshConvIdForPersona: (exerciseId: number, topicUid: string) =>
    mockFreshForPersona(exerciseId, topicUid),
  peekConvIdForPersona: (exerciseId: number, topicUid: string) =>
    mockPeekForPersona(exerciseId, topicUid),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({
    ok,
    status: ok ? 200 : 500,
    json: () => Promise.resolve(body),
  } as Response);
}

/**
 * The view fetches its own per-topic progress on mount, so every test needs that
 * request answered. Queued `mockReturnValueOnce` values still work for the calls
 * a test drives itself, since they are queued after the mount fetch has run.
 */
function defaultFetch(topics: unknown = []) {
  mockFetch.mockImplementation((url: unknown) =>
    String(url).includes('/topic-progress')
      ? makeResponse(topics)
      : makeResponse({ ok: true }),
  );
}

const EXERCISE = {
  id: 1, kind: 'ta_office_hours', title: 'Intro Python',
  description: 'Learn Python basics', topics: null,
  ta_topics: [
    { uid: 'lists', question: 'Can you explain lists?' },
    { uid: 'tuples', question: 'Can you explain tuples?' },
    { uid: 'dicts', question: 'Can you explain dictionaries?' },
  ],
  persona_names: 'Kai\nAisha\nRaid',
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

async function renderView(
  exercise: typeof EXERCISE & Record<string, unknown> = EXERCISE,
) {
  vi.resetModules();
  const { PersonaSelectView } = await import('./PersonaSelectView');
  // Rendering inside act lets the mount fetch settle, so a test that asserts
  // synchronously sees the fetched state rather than racing it.
  let view!: ReturnType<typeof render>;
  await act(async () => {
    view = render(<PersonaSelectView exercise={exercise} />);
  });
  return view;
}

describe('PersonaSelectView — renders personas', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockGetOrCreate.mockReturnValue('office_hours_1_0-testid');
    mockFetch.mockReset();
    defaultFetch();
  });

  it('renders one card per topic/persona pair', async () => {
    await renderView();
    expect(screen.getByText('Kai')).toBeInTheDocument();
    expect(screen.getByText('Aisha')).toBeInTheDocument();
    expect(screen.getByText('Raid')).toBeInTheDocument();
  });

  it('shows the exercise description on each persona card', async () => {
    await renderView();
    const descriptions = screen.getAllByText('Learn Python basics');
    expect(descriptions).toHaveLength(3);
  });

  it('does not reveal the AI opening question on the card', async () => {
    await renderView();
    expect(screen.queryByText('Can you explain lists?')).not.toBeInTheDocument();
    expect(screen.queryByText('Can you explain tuples?')).not.toBeInTheDocument();
    expect(screen.queryByText(/expected/i)).not.toBeInTheDocument();
  });

  it('shows the exercise title', async () => {
    await renderView();
    expect(screen.getByText('Intro Python')).toBeInTheDocument();
  });
});

describe('PersonaSelectView — navigation', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockFetch.mockReset();
    defaultFetch();
  });

  it('clicking first persona navigates to ta-office-hours with its topic uid', async () => {
    mockGetOrCreate.mockReturnValue('office_hours_1_0-abc');
    await renderView();
    await userEvent.click(screen.getByText('Kai').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ topicUid: 'lists', exerciseId: 1 })
    );
  });

  it('clicking second persona navigates with its own topic uid', async () => {
    mockGetOrCreate.mockReturnValue('office_hours_1_1-abc');
    await renderView();
    await userEvent.click(screen.getByText('Aisha').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ topicUid: 'tuples', exerciseId: 1 })
    );
  });

  it('passes the convId from getOrCreateConvIdForPersona in navigation state', async () => {
    mockGetOrCreate.mockReturnValue('office_hours_1_0-specific');
    await renderView();
    await userEvent.click(screen.getByText('Kai').closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ convId: 'office_hours_1_0-specific' })
    );
  });

  it('does not render a Back button (the app shell owns navigation)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: /back/i })).not.toBeInTheDocument();
  });
});

describe('PersonaSelectView — manager test mode', () => {
  const TEST_EXERCISE = { ...EXERCISE, id: 99, testDraftId: 99 };

  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockFetch.mockReset();
    defaultFetch();
  });

  it('clicking a topic creates a numbered test session and opens it', async () => {
    mockFetch.mockReturnValueOnce(
      makeResponse({ conv_id: 'office_hours-test1', seq: 1, name: 'test_session_1', created_at: 't' }),
    );
    await renderView(TEST_EXERCISE);
    await userEvent.click(screen.getByText('Aisha').closest('[role="button"]')!);

    expect(mockFetch).toHaveBeenCalledWith(
      '/exercises/99/test-sessions',
      expect.objectContaining({ method: 'POST' }),
    );
    // It must not fall back to the student convId path.
    expect(mockGetOrCreate).not.toHaveBeenCalled();
    expect(mockNavigate).toHaveBeenCalledWith(
      'ta-office-hours',
      expect.objectContaining({ exerciseId: 99, topicUid: 'tuples', convId: 'office_hours-test1' }),
    );
  });

  it('does not render a Back button in test mode either', async () => {
    await renderView(TEST_EXERCISE);
    expect(screen.queryByRole('button', { name: /back/i })).not.toBeInTheDocument();
  });

  it('offers a "Return to exercise configuration" button that navigates to the config form', async () => {
    await renderView(TEST_EXERCISE);
    const btn = screen.getByRole('button', { name: /return to exercise configuration/i });
    await userEvent.click(btn);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-config');
  });

  it('does not show the return-to-config button outside test mode', async () => {
    await renderView();
    expect(
      screen.queryByRole('button', { name: /return to exercise configuration/i }),
    ).not.toBeInTheDocument();
  });
});

describe('PersonaSelectView — topic progress labels', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockFetch.mockReset();
    defaultFetch();
  });

  it('shows both progress signals on every topic card', async () => {
    await renderView();
    await waitFor(() =>
      expect(screen.getAllByRole('img', { name: /your progress/i })).toHaveLength(3),
    );
    expect(screen.getAllByRole('img', { name: /completion criteria/i })).toHaveLength(3);
    // The word badges are gone: the exercise card above these uses dots, and one
    // indicator cannot mean two different things on two cards.
    expect(screen.queryByText('Not Started')).not.toBeInTheDocument();
    expect(screen.queryByText('In Progress')).not.toBeInTheDocument();
  });

  it('seeds each topic from the launch snapshot before the fetch lands', async () => {
    // Never resolves: what the student sees in the moment before the live read
    // arrives is the snapshot they were launched with, not three blank cards.
    mockFetch.mockImplementation(() => new Promise<Response>(() => {}));
    const exercise = {
      ...EXERCISE,
      topic_states: [
        { topic_uid: 'lists', status: 'in_progress' as const },
        { topic_uid: 'tuples', status: 'finished' as const },
        // 'dicts' missing → defaults to not_started
      ],
    };
    await renderView(exercise);
    expect(screen.getByRole('img', { name: /your progress.*in progress/i })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /your progress.*finished/i })).toBeInTheDocument();
    expect(screen.getByRole('img', { name: /your progress.*not started/i })).toBeInTheDocument();
  });

  it('fetches live per-topic progress on mount', async () => {
    defaultFetch([
      { topic_uid: 'lists', state: 'finished', completion: { state: 'met', met_count: 2, total_count: 2 } },
      { topic_uid: 'tuples', state: 'in_progress', completion: { state: 'partial', met_count: 1, total_count: 2 } },
      { topic_uid: 'dicts', state: 'not_started', completion: { state: 'none', met_count: 0, total_count: 2 } },
    ]);
    await renderView();

    await waitFor(() =>
      expect(screen.getByRole('img', { name: /completion criteria.*all met/i })).toBeInTheDocument(),
    );
    expect(screen.getByRole('img', { name: /completion criteria.*partly met.*1 of 2/i })).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith(
      '/exercises/1/topic-progress',
      expect.objectContaining({ headers: expect.anything() }),
    );
  });

  it('prefers the fetched status over the stale snapshot it was launched with', async () => {
    // The exact case a student hits: they finished the topic in the session they
    // just left, but the object this view was handed predates it.
    defaultFetch([
      { topic_uid: 'lists', state: 'finished', completion: { state: 'none', met_count: 0, total_count: 1 } },
    ]);
    await renderView({
      ...EXERCISE,
      topic_states: [{ topic_uid: 'lists', status: 'not_started' as const }],
    });

    await waitFor(() =>
      expect(screen.getByRole('img', { name: /your progress.*finished/i })).toBeInTheDocument(),
    );
  });

  it('refetches when the window regains focus', async () => {
    const progressCalls = () =>
      mockFetch.mock.calls.filter((c) => String(c[0]).includes('/topic-progress')).length;
    await renderView();
    await waitFor(() => expect(progressCalls()).toBe(1));

    defaultFetch([
      { topic_uid: 'lists', state: 'finished', completion: { state: 'met', met_count: 1, total_count: 1 } },
    ]);
    fireEvent(window, new Event('focus'));

    await waitFor(() =>
      expect(screen.getByRole('img', { name: /your progress.*finished/i })).toBeInTheDocument(),
    );
  });

  it('keeps the snapshot when the request fails', async () => {
    mockFetch.mockImplementation(() => Promise.reject(new Error('offline')));
    await renderView({
      ...EXERCISE,
      topic_states: [{ topic_uid: 'lists', status: 'in_progress' as const }],
    });

    await waitFor(() =>
      expect(screen.getByRole('img', { name: /your progress.*in progress/i })).toBeInTheDocument(),
    );
  });

  it('does not fetch progress in manager test mode', async () => {
    await renderView({ ...EXERCISE, id: 99, testDraftId: 99 });
    expect(mockFetch).not.toHaveBeenCalled();
    // A test-drive has no student state to report, so neither dot is drawn.
    expect(screen.queryByRole('img', { name: /your progress/i })).not.toBeInTheDocument();
  });
});

describe('PersonaSelectView — topic actions', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockFreshForPersona.mockReset();
    mockFreshForPersona.mockResolvedValue('office_hours_1_0-fresh');
    mockPeekForPersona.mockReset();
    mockPeekForPersona.mockReturnValue('office_hours_1_0-current');
    mockFetch.mockReset();
    defaultFetch();
  });

  it('sets status for an individual topic from the card menu', async () => {
    const user = userEvent.setup();
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    await user.click(screen.getByRole('menuitem', { name: /^set status$/i }));
    await user.click(screen.getByRole('menuitem', { name: /^finished$/i }));

    expect(mockFetch).toHaveBeenCalledWith(
      '/exercises/1/student-state',
      expect.objectContaining({
        method: 'PATCH',
        body: JSON.stringify({ topic_uid: 'lists', status: 'finished' }),
      }),
    );
    await waitFor(() =>
      expect(screen.getByRole('img', { name: /your progress.*finished/i })).toBeInTheDocument(),
    );
  });

  it('reports a problem for an individual topic with the topic fixed', async () => {
    const user = userEvent.setup();
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    await user.click(screen.getByRole('menuitem', { name: /^report a problem$/i }));

    const topicField = screen.getByLabelText(/topic/i);
    expect(topicField).toBeDisabled();
    expect(topicField).toHaveValue('Can you explain lists?');
    expect(screen.queryByRole('combobox', { name: /topic/i })).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/title/i), 'Bad topic prompt');
    await user.type(screen.getByLabelText(/description/i), 'This topic was unclear.');
    mockFetch.mockReturnValueOnce(makeResponse({ id: 10 }));
    await user.click(screen.getByRole('button', { name: /^send$/i }));

    const call = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/issue-reports'),
    );
    expect(call).toBeDefined();
    expect((call![1] as RequestInit).method).toBe('POST');
    expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
      title: 'Bad topic prompt',
      description: 'This topic was unclear.',
      topic_uid: 'lists',
    });
  });

  it('topic restart shows a confirmation modal', async () => {
    const user = userEvent.setup();
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    await user.click(screen.getByRole('menuitem', { name: /^restart conversation$/i }));

    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByText(/archive the current conversation and start fresh/i)).toBeInTheDocument();
  });

  it('topic restart posts the current conv_id and stores a fresh replacement', async () => {
    const user = userEvent.setup();
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    await user.click(screen.getByRole('menuitem', { name: /^restart conversation$/i }));
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    await user.click(screen.getByRole('button', { name: /^restart$/i }));

    const call = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/restart'),
    );
    expect(call).toBeDefined();
    expect((call![1] as RequestInit).method).toBe('POST');
    expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
      conv_id: 'office_hours_1_0-current',
    });
    expect(mockPeekForPersona).toHaveBeenCalledWith(1, 'lists');
    expect(mockFreshForPersona).toHaveBeenCalledWith(1, 'lists');
  });

  it('topic restart silently no-ops when there is no existing conv_id', async () => {
    const user = userEvent.setup();
    mockPeekForPersona.mockReturnValue(null);
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    await user.click(screen.getByRole('menuitem', { name: /^restart conversation$/i }));
    await user.click(screen.getByRole('button', { name: /^restart$/i }));

    expect(
      mockFetch.mock.calls.find((args) => String(args[0]).includes('/restart')),
    ).toBeUndefined();
    expect(mockFreshForPersona).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('shares a topic with mentor including topic_uid and stored conv_id', async () => {
    const user = userEvent.setup();
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    await user.click(screen.getByRole('menuitem', { name: /^share with my mentor$/i }));

    const call = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/share-with-mentor'),
    );
    expect(call).toBeDefined();
    expect((call![1] as RequestInit).method).toBe('POST');
    expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
      topic_uid: 'lists',
      conv_id: 'office_hours_1_0-current',
    });
    expect(screen.getByText(/shared.*open mentor chat/i)).toBeInTheDocument();
  });

  it('shares a topic without conv_id when no stored conversation exists', async () => {
    const user = userEvent.setup();
    mockPeekForPersona.mockReturnValue(null);
    await renderView();

    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true }));
    await user.click(screen.getByRole('menuitem', { name: /^share with my mentor$/i }));

    const call = mockFetch.mock.calls.find(
      (args) => (args[0] as string).includes('/exercises/1/share-with-mentor'),
    );
    expect(call).toBeDefined();
    expect(JSON.parse((call![1] as RequestInit).body as string)).toEqual({
      topic_uid: 'lists',
    });
  });
});

describe('PersonaSelectView — session debrief', () => {
  const DEBRIEF = {
    exercise_id: 1,
    needs_review: true,
    latest_event_id: 7,
    topics: [
      {
        topic_uid: 'lists',
        topic_question: 'Can you explain lists?',
        assessed: true,
        conv_id: 'office_hours_1_0-conv',
        assessed_at: '2026-06-10T00:00:00Z',
        covered_components: 1,
        total_components: 2,
        flagged: [
          {
            objective_slug: 'lists-obj',
            objective_label: 'Lists',
            status: 'misconception',
            note: 'append and extend were mixed up',
            material_pointers: [],
          },
        ],
      },
      {
        topic_uid: 'tuples',
        topic_question: 'Can you explain tuples?',
        assessed: true,
        conv_id: 'office_hours_1_1-conv',
        assessed_at: null,
        covered_components: 2,
        total_components: 2,
        flagged: [],
      },
    ],
  };

  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
    mockFetch.mockReset();
    defaultFetch();
    localStorage.clear();
  });

  it('offers Session Debrief in the persona card menu', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    expect(screen.getByRole('menuitem', { name: /^session debrief$/i })).toBeInTheDocument();
  });

  it('opens a debrief scoped to that persona topic only', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('menuitem', { name: /^session debrief$/i }));

    await waitFor(() => screen.getByRole('dialog'));
    expect(screen.getByText('Can you explain lists?')).toBeInTheDocument();
    expect(screen.getByText(/1 of 2 key ideas covered/i)).toBeInTheDocument();
    expect(screen.getByText(/append and extend were mixed up/i)).toBeInTheDocument();
    // Scoped to this persona — the other topic must not appear.
    expect(screen.queryByText('Can you explain tuples?')).not.toBeInTheDocument();
  });

  it('Discuss with my mentor shares only this topic, starts a discussion, and navigates', async () => {
    const user = userEvent.setup();
    await renderView();
    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    mockFetch.mockReturnValueOnce(makeResponse(DEBRIEF));
    await user.click(screen.getByRole('menuitem', { name: /^session debrief$/i }));
    await waitFor(() => screen.getByRole('dialog'));

    mockFetch.mockReset();
    defaultFetch();
    mockFetch.mockReturnValueOnce(makeResponse({ ok: true })); // share-with-mentor
    // Resolve the freshly-created share from the pending queue…
    mockFetch.mockReturnValueOnce(makeResponse({
      count: 1,
      items: [{
        id: 42,
        exercise_id: 1,
        exercise_title: 'Intro Python',
        topic_uid: 'lists',
        topic_question: 'Can you explain lists?',
        conv_id: 'office_hours_1_0-conv',
        shared_at: '2024-01-01T00:00:00Z',
        has_summary: false,
      }],
    })); // pending-shares
    mockFetch.mockReturnValueOnce(makeResponse({ conv_id: 'mentor-standalone-abc' })); // start-review
    await user.click(screen.getByRole('button', { name: /discuss with my mentor/i }));

    await waitFor(() => {
      const share = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/exercises/1/share-with-mentor'),
      );
      expect(share).toBeDefined();
      expect(JSON.parse((share![1] as RequestInit).body as string)).toEqual({
        topic_uid: 'lists',
        conv_id: 'office_hours_1_0-conv',
      });
      const start = mockFetch.mock.calls.find(
        (args) => (args[0] as string).includes('/mentor/start-review'),
      );
      expect(start).toBeDefined();
      expect(JSON.parse((start![1] as RequestInit).body as string)).toEqual({ id: 42 });
    });
    expect(mockNavigate).toHaveBeenCalledWith('mentor-standalone', {
      convId: 'mentor-standalone-abc',
    });
  });
});

// ---------------------------------------------------------------------------
// Per-topic changelog badges
// ---------------------------------------------------------------------------

describe('PersonaSelectView — changelog badges', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockFetch.mockReset();
  });

  function entry(over: Record<string, unknown> = {}) {
    return {
      id: 1,
      created_at: '2026-08-21T14:00:00Z',
      severity: 'divergent',
      sessions_reset: false,
      topic_uid: 'tuples',
      student_note: 'Reworded the question.',
      redacted: false,
      ...over,
    };
  }

  function fetchWithChangelog(payload: Record<string, unknown>) {
    mockFetch.mockImplementation((url: unknown) => {
      const target = String(url);
      if (target.includes('/topic-progress')) return makeResponse([]);
      if (target.includes('/changelog/student')) return makeResponse(payload);
      return makeResponse({ ok: true });
    });
  }

  it('badges only the topic that actually changed', async () => {
    fetchWithChangelog({ timezone: 'UTC', entries: [entry()], unread_ids: [1] });
    await renderView();

    const badges = await screen.findAllByRole('button', { name: /updated by your manager/i });
    expect(badges).toHaveLength(1);
    // Aisha is the second persona, matching the "tuples" topic.
    expect(badges[0].getAttribute('aria-label')).toContain('Aisha');
  });

  it('shows no badge on any topic when nothing is unread', async () => {
    fetchWithChangelog({ timezone: 'UTC', entries: [entry()], unread_ids: [] });
    await renderView();
    await waitFor(() => screen.getByText('Kai'));
    expect(screen.queryByRole('button', { name: /updated by your manager/i })).toBeNull();
  });

  it('says when a topic session was reset', async () => {
    fetchWithChangelog({
      timezone: 'UTC',
      entries: [entry({ sessions_reset: true })],
      unread_ids: [1],
    });
    await renderView();
    expect(await screen.findByRole('button', { name: /was reset by your manager/i }))
      .toHaveTextContent('Session reset');
  });

  it('marks only that topic read, leaving the other topics badged', async () => {
    const user = userEvent.setup();
    fetchWithChangelog({
      timezone: 'UTC',
      entries: [entry(), entry({ id: 2, topic_uid: 'lists' })],
      unread_ids: [1, 2],
    });
    await renderView();

    const badges = await screen.findAllByRole('button', { name: /updated by your manager/i });
    expect(badges).toHaveLength(2);
    await user.click(badges[0]);

    await waitFor(() => {
      const call = mockFetch.mock.calls.find((c) =>
        String(c[0]).includes('/changelog/mark-read'),
      );
      expect(call).toBeDefined();
      expect(JSON.parse((call![1] as RequestInit).body as string)).toHaveProperty('topic_uid');
    });
  });

  it('offers What changed in every topic menu', async () => {
    const user = userEvent.setup();
    fetchWithChangelog({ timezone: 'UTC', entries: [], unread_ids: [] });
    await renderView();
    await waitFor(() => screen.getByText('Kai'));
    await user.click(screen.getByRole('button', { name: /open menu for kai/i }));
    expect(screen.getByRole('menuitem', { name: 'What changed' })).toBeInTheDocument();
  });

  it('fetches no changelog during a manager test-drive', async () => {
    fetchWithChangelog({ timezone: 'UTC', entries: [], unread_ids: [] });
    await renderView({ ...EXERCISE, id: 99, testDraftId: 99 });
    await waitFor(() => screen.getByText('Kai'));
    expect(
      mockFetch.mock.calls.some((c) => String(c[0]).includes('/changelog/student')),
    ).toBe(false);
  });
});
