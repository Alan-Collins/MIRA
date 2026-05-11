import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'manager-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = { ok: boolean; status: number; json: () => Promise<unknown> };

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

const EXERCISES = [
  {
    id: 1,
    kind: 'ta_office_hours',
    title: 'Intro Python',
    description: 'Basic stuff',
    manager_prompt: null,
    topics: null,
    ta_topics: [
      {
        uid: 'lists',
        question: 'Why use lists?',
        expected_components: [{ objective_slug: 'tuple-mutability', component: 'Lists are mutable.' }],
      },
      {
        uid: 'tuples',
        question: 'Why use tuples?',
        expected_components: [{ objective_slug: 'tuple-mutability', component: 'Tuples are immutable.' }],
      },
    ],
    is_active: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  },
  {
    id: 2,
    kind: 'ta_office_hours',
    title: 'Bash Basics',
    description: null,
    manager_prompt: null,
    topics: null,
    ta_topics: [
      {
        uid: 'stdin',
        question: 'What is stdin?',
        expected_components: [{ objective_slug: 'tuple-mutability', component: 'Explains input stream.' }],
      },
    ],
    is_active: false,
    created_at: '2026-01-02T00:00:00Z',
    updated_at: '2026-01-02T00:00:00Z',
  },
];

const COURSE_RUN = { id: 10, slug: 'intro-python-spring-2027', title: 'Intro Python Spring 2027' };
const COURSE_DETAIL = {
  run: COURSE_RUN,
  modules: [{ id: 20, course_run_id: 10, slug: 'tuples', title: 'Tuples' }],
  objectives: [
    {
      id: 30,
      course_run_id: 10,
      module_id: 20,
      slug: 'tuple-mutability',
      label: 'Tuple mutability',
      description: null,
      success_criteria: 'Student predicts TypeError.',
    },
  ],
};

async function renderView() {
  vi.resetModules();
  const { ExerciseConfigView } = await import('./ExerciseConfigView');
  return render(<ExerciseConfigView />);
}

describe('ExerciseConfigView — exercise list', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('fetches and renders the list of exercises on mount', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => expect(screen.getByText('Intro Python')).toBeInTheDocument());
    expect(screen.getByText('Bash Basics')).toBeInTheDocument();
  });

  it('calls GET /exercises?kind=ta_office_hours with Bearer token', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => expect(mockFetch).toHaveBeenCalled());
    const [url, opts] = mockFetch.mock.calls[0] as [string, RequestInit];
    expect(url).toContain('/exercises');
    expect(url).toContain('kind=ta_office_hours');
    expect((opts.headers as Record<string, string>)['Authorization']).toBe('Bearer manager-token');
  });

  it('shows an active badge on the active exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    expect(screen.getByText(/active/i)).toBeInTheDocument();
  });

  it('renders empty state when no exercises exist', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() =>
      expect(screen.getByText(/no exercises/i)).toBeInTheDocument()
    );
  });
});

describe('ExerciseConfigView — create form', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows the create form when "New exercise" is clicked', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.getByLabelText(/title/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /add topic/i })).toBeInTheDocument();
  });

  it('TA topics form starts with one question and expected component', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.getAllByPlaceholderText(/ask the TA/i)).toHaveLength(1);
    expect(screen.getAllByPlaceholderText(/required point/i)).toHaveLength(1);
    expect(screen.getByRole('button', { name: /add topic/i })).toBeInTheDocument();
  });

  it('Add Topic button inserts a second question field', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    const topicInputs = screen.getAllByPlaceholderText(/ask the TA/i);
    expect(topicInputs).toHaveLength(2);
  });

  it('Remove button removes a TA topic field', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    expect(screen.getAllByPlaceholderText(/ask the TA/i)).toHaveLength(2);
    const removeButtons = screen.getAllByRole('button', { name: /remove topic/i });
    await user.click(removeButtons[0]);
    expect(screen.getAllByPlaceholderText(/ask the TA/i)).toHaveLength(1);
  });

  it('edit form pre-populates structured TA topics', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    const topicInputs = screen.getAllByPlaceholderText(/ask the TA/i);
    expect(topicInputs).toHaveLength(2);
    expect((topicInputs[0] as HTMLTextAreaElement).value).toBe('Why use lists?');
    expect((topicInputs[1] as HTMLTextAreaElement).value).toBe('Why use tuples?');
  });

  it('saves structured TA topics with objective-linked expected components', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...EXERCISES[0], id: 3, title: 'New One' }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'New One');
    await user.type(screen.getByPlaceholderText(/ask the TA/i), 'Why are tuples immutable?');
    await user.selectOptions(screen.getAllByLabelText(/^objective$/i)[0], 'tuple-mutability');
    await user.type(screen.getByPlaceholderText(/required point/i), 'Tuple item assignment raises TypeError.');
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/exercises') && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.topics).toBeUndefined();
      expect(body.ta_topics).toEqual([
        {
          uid: expect.any(String),
          question: 'Why are tuples immutable?',
          expected_components: [
            {
              objective_slug: 'tuple-mutability',
              component: 'Tuple item assignment raises TypeError.',
            },
          ],
        },
      ]);
    });
  });

  it('submits POST /exercises with form data', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    const newExercise = { ...EXERCISES[0], id: 3, title: 'New One', is_active: false };
    mockFetch.mockReturnValueOnce(makeResponse(newExercise, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([newExercise]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.clear(screen.getByLabelText(/title/i));
    await user.type(screen.getByLabelText(/title/i), 'New One');
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/exercises') && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.title).toBe('New One');
    });
  });

  it('shows schedule/status fields in the exercise form', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.getByLabelText(/status/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/available from/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/available until/i)).toBeInTheDocument();
    expect(screen.queryByLabelText(/completion criteria/i)).not.toBeInTheDocument();
  });

  it('submits TA expected components instead of global objective references', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...EXERCISES[0], id: 3, title: 'Tuple Drill' }, true, 201);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await waitFor(() => screen.getByText(/tuple mutability/i));
    await user.type(screen.getByLabelText(/title/i), 'Tuple Drill');
    await user.type(screen.getByPlaceholderText(/ask the TA/i), 'Why are tuples immutable?');
    await user.selectOptions(screen.getAllByLabelText(/^objective$/i)[0], 'tuple-mutability');
    const component = screen.getByPlaceholderText(/required point/i);
    fireEvent.change(component, {
      target: { value: 'Student predicts tuple item assignment raises TypeError.' },
    });
    await user.selectOptions(screen.getByLabelText(/status/i), 'scheduled');
    await user.click(screen.getByRole('button', { name: /save/i }));

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.course_run_id).toBe(10);
      expect(body.ta_topics[0].expected_components).toEqual([
        {
          objective_slug: 'tuple-mutability',
          component: 'Student predicts tuple item assignment raises TypeError.',
        },
      ]);
      expect(body.status).toBe('scheduled');
    });
  });

  it('saves pair-coding hidden tests separately from starter code', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 4, kind: 'pair_coding', title: 'Pair', is_active: false }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Pair');
    await user.type(screen.getByLabelText(/^starter code/i), 'def solve():\n    pass');
    await user.type(screen.getByLabelText(/hidden tests/i), 'assert solve() == 42');
    await user.click(screen.getByRole('button', { name: /save/i }));

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.starter_code).toBe('def solve():\n    pass');
      expect(body.hidden_tests).toBe('assert solve() == 42');
      expect(body.hidden_test_language).toBe('python');
    });
  });
});

describe('ExerciseConfigView — activate', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('sends POST /exercises/{id}/activate when Activate is clicked', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    const activated = { ...EXERCISES[1], is_active: true };
    mockFetch.mockReturnValueOnce(makeResponse(activated));
    mockFetch.mockReturnValueOnce(makeResponse([EXERCISES[0], activated]));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    const activateButtons = screen.getAllByRole('button', { name: /^activate$/i });
    await user.click(activateButtons[0]);
    await waitFor(() => {
      const activateCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/activate') && !(args[0] as string).includes('/deactivate') && (args[1] as RequestInit).method === 'POST'
      );
      expect(activateCall).toBeDefined();
      expect(activateCall![0]).toContain('/exercises/2/activate');
    });
  });
});

describe('ExerciseConfigView — delete flow', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('delete button opens confirmation dialog', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const deleteButtons = screen.getAllByRole('button', { name: /delete/i });
    await user.click(deleteButtons[0]);
    expect(screen.getByText(/this cannot be undone/i)).toBeInTheDocument();
  });

  it('shows active-exercise warning when deleting the active exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    // EXERCISES[0] is the active one (is_active: true)
    const deleteButtons = screen.getAllByRole('button', { name: /delete/i });
    await user.click(deleteButtons[0]);
    expect(
      screen.getByText(/currently active exercise/i)
    ).toBeInTheDocument();
  });

  it('does not show active-exercise warning when deleting an inactive exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    // EXERCISES[1] is inactive (is_active: false)
    const deleteButtons = screen.getAllByRole('button', { name: /delete/i });
    await user.click(deleteButtons[1]);
    expect(screen.queryByText(/currently active exercise/i)).not.toBeInTheDocument();
  });

  it('confirm calls DELETE API and refreshes the list', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    mockFetch.mockReturnValueOnce(makeResponse(null, true, 204));
    mockFetch.mockReturnValueOnce(makeResponse([EXERCISES[1]]));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const deleteButtons = screen.getAllByRole('button', { name: /delete/i });
    await user.click(deleteButtons[0]);
    const dialog = screen.getByRole('dialog');
    const confirmButton = within(dialog).getByRole('button', { name: /^delete$/i });
    await user.click(confirmButton);
    await waitFor(() => {
      const deleteCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/exercises/1') && (args[1] as RequestInit).method === 'DELETE'
      );
      expect(deleteCall).toBeDefined();
    });
    await waitFor(() => expect(screen.queryByText('Intro Python')).not.toBeInTheDocument());
  });

  it('cancel closes dialog without calling the API', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const deleteButtons = screen.getAllByRole('button', { name: /delete/i });
    await user.click(deleteButtons[0]);
    expect(screen.getByText(/this cannot be undone/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /cancel/i }));
    expect(screen.queryByText(/this cannot be undone/i)).not.toBeInTheDocument();
    // Only the initial GET should have been called
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });
});

describe('ExerciseConfigView — deactivate', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows Deactivate button for active exercises', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    // EXERCISES[0] is active — should have Deactivate
    const card = screen.getByText('Intro Python').closest('li')!;
    expect(within(card).getByRole('button', { name: /deactivate/i })).toBeInTheDocument();
  });

  it('does not show Deactivate button for inactive exercises', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    // EXERCISES[1] is inactive — must not have Deactivate
    const card = screen.getByText('Bash Basics').closest('li')!;
    expect(within(card).queryByRole('button', { name: /deactivate/i })).not.toBeInTheDocument();
  });

  it('calls POST /exercises/{id}/deactivate when Deactivate is confirmed', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    const deactivated = { ...EXERCISES[0], is_active: false };
    mockFetch.mockReturnValueOnce(makeResponse(deactivated));
    mockFetch.mockReturnValueOnce(makeResponse([deactivated, EXERCISES[1]]));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    await user.click(screen.getByRole('button', { name: /deactivate/i }));
    await waitFor(() => {
      const deactivateCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/exercises/1/deactivate') && (args[1] as RequestInit).method === 'POST'
      );
      expect(deactivateCall).toBeDefined();
    });
  });

  it('refreshes the exercise list after deactivation', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    const deactivated = { ...EXERCISES[0], is_active: false };
    mockFetch.mockReturnValueOnce(makeResponse(deactivated));
    mockFetch.mockReturnValueOnce(makeResponse([deactivated, EXERCISES[1]]));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    await user.click(screen.getByRole('button', { name: /deactivate/i }));
    await waitFor(() => {
      // After refresh, EXERCISES[0] is now inactive so its Deactivate button is gone
      const card = screen.getByText('Intro Python').closest('li')!;
      expect(within(card).queryByRole('button', { name: /deactivate/i })).not.toBeInTheDocument();
    });
  });

  it('does not call API when deactivation is cancelled', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    vi.spyOn(window, 'confirm').mockReturnValue(false);
    await user.click(screen.getByRole('button', { name: /deactivate/i }));
    // Only the initial GET should have fired
    expect(mockFetch).toHaveBeenCalledTimes(1);
  });
});

describe('ExerciseConfigView — tab switching', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('clears error message when switching tabs', async () => {
    const user = userEvent.setup();
    // Initial load of TA tab fails
    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Unauthorized' }, false, 401));
    await renderView();
    await waitFor(() => expect(screen.getByText(/failed to load/i)).toBeInTheDocument());

    // Switch to Pair Coding tab — needs a successful fetch response
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => expect(screen.queryByText(/failed to load/i)).not.toBeInTheDocument());
  });
});

describe('ExerciseConfigView — error handling', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows an error message when the initial fetch fails', async () => {
    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Unauthorized' }, false, 401));
    await renderView();
    await waitFor(() =>
      expect(screen.getByText(/failed to load/i)).toBeInTheDocument()
    );
  });

  it('keeps the form open and shows error when save fails', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Server error' }, false, 500));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Test');
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() =>
      expect(screen.getByText(/save failed/i)).toBeInTheDocument()
    );
    expect(screen.getByLabelText(/title/i)).toBeInTheDocument();
  });

  it('shows an error when activate fails', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    mockFetch.mockReturnValueOnce(makeResponse({ detail: 'Not found' }, false, 404));
    await renderView();
    await waitFor(() => screen.getByText('Bash Basics'));
    const activateButtons = screen.getAllByRole('button', { name: /^activate$/i });
    await user.click(activateButtons[0]);
    await waitFor(() =>
      expect(screen.getByText(/activate failed/i)).toBeInTheDocument()
    );
  });
});

describe('ExerciseConfigView — edit warning modal', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('skips warning modal and saves immediately when session-count is 0', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    // session-count returns 0
    mockFetch.mockReturnValueOnce(makeResponse({ active_count: 0 }));
    const updatedExercise = { ...EXERCISES[0], title: 'Updated Title' };
    mockFetch.mockReturnValueOnce(makeResponse(updatedExercise));
    mockFetch.mockReturnValueOnce(makeResponse([updatedExercise, EXERCISES[1]]));
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => {
      expect(screen.queryByText(/student.*active session/i)).toBeNull();
    });
    const putCall = mockFetch.mock.calls.find((args) =>
      (args[0] as string).includes('/exercises/') && (args[1] as RequestInit).method === 'PUT'
    );
    expect(putCall).toBeDefined();
  });

  it('shows warning modal when session-count > 0 for an edit', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    // session-count returns 2
    mockFetch.mockReturnValueOnce(makeResponse({ active_count: 2 }));
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() =>
      expect(screen.getByText(/2 student/i)).toBeInTheDocument()
    );
    expect(screen.getByRole('dialog')).toBeInTheDocument();
  });

  it('does NOT call PUT when warning modal is cancelled', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    mockFetch.mockReturnValueOnce(makeResponse({ active_count: 1 }));
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => screen.getByRole('dialog'));
    // Cancel the modal (scope to dialog to avoid matching the form's Cancel button)
    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /cancel/i }));
    expect(screen.queryByRole('dialog')).toBeNull();
    // Only the initial GET and session-count calls — no PUT
    const putCalls = mockFetch.mock.calls.filter((args) =>
      (args[1] as RequestInit)?.method === 'PUT'
    );
    expect(putCalls).toHaveLength(0);
  });

  it('calls PUT when warning modal is confirmed', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    mockFetch.mockReturnValueOnce(makeResponse({ active_count: 1 }));
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => screen.getByRole('dialog'));
    const updatedExercise = { ...EXERCISES[0], title: 'Intro Python' };
    mockFetch.mockReturnValueOnce(makeResponse(updatedExercise));
    mockFetch.mockReturnValueOnce(makeResponse([updatedExercise, EXERCISES[1]]));
    await user.click(screen.getByRole('button', { name: /save and reset/i }));
    await waitFor(() => {
      const putCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/exercises/') && (args[1] as RequestInit).method === 'PUT'
      );
      expect(putCall).toBeDefined();
    });
  });

  it('does not show warning modal for a new exercise (no session-count check)', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Brand New');
    const newExercise = { ...EXERCISES[0], id: 10, title: 'Brand New', is_active: false };
    mockFetch.mockReturnValueOnce(makeResponse(newExercise, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([newExercise]));
    await user.click(screen.getByRole('button', { name: /save/i }));
    // No dialog should appear for a create
    expect(screen.queryByRole('dialog')).toBeNull();
    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit)?.method === 'POST'
      );
      expect(postCall).toBeDefined();
    });
  });
});

describe('ExerciseConfigView — allow_student_reset checkbox', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('create form for TA Office Hours includes allow_student_reset checkbox checked by default', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    const checkbox = screen.getByRole('checkbox', { name: /allow students to reset/i });
    expect(checkbox).toBeInTheDocument();
    expect(checkbox).toBeChecked();
  });

  it('create form for Pair Coding includes allow_student_reset checkbox checked by default', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    // Switch to Pair Coding tab
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    const checkbox = screen.getByRole('checkbox', { name: /allow students to reset/i });
    expect(checkbox).toBeInTheDocument();
    expect(checkbox).toBeChecked();
  });

  it('create form submits allow_student_reset=false when checkbox is unchecked', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Locked Ex');
    await user.click(screen.getByRole('checkbox', { name: /allow students to reset/i }));
    const newExercise = { ...EXERCISES[0], id: 5, title: 'Locked Ex', allow_student_reset: false, is_active: false };
    mockFetch.mockReturnValueOnce(makeResponse(newExercise, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([newExercise]));
    await user.click(screen.getByRole('button', { name: /save/i }));
    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string) === '/exercises' && (args[1] as RequestInit)?.method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.allow_student_reset).toBe(false);
    });
  });

  it('edit form pre-populates allow_student_reset checkbox from existing exercise (false)', async () => {
    const user = userEvent.setup();
    const lockedExercise = { ...EXERCISES[0], allow_student_reset: false };
    mockFetch.mockReturnValueOnce(makeResponse([lockedExercise]));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    const checkbox = screen.getByRole('checkbox', { name: /allow students to reset/i });
    expect(checkbox).not.toBeChecked();
  });

  it('edit form pre-populates allow_student_reset checkbox from existing exercise (true)', async () => {
    const user = userEvent.setup();
    const openExercise = { ...EXERCISES[0], allow_student_reset: true };
    mockFetch.mockReturnValueOnce(makeResponse([openExercise]));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    const checkbox = screen.getByRole('checkbox', { name: /allow students to reset/i });
    expect(checkbox).toBeChecked();
  });
});

describe('ExerciseConfigView — TA form has no description field', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('TA Office Hours create form does not include a Description field', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.queryByText(/^description$/i)).not.toBeInTheDocument();
  });

  it('Pair Coding form still includes a Description field', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.getByLabelText(/description/i)).toBeInTheDocument();
  });
});
