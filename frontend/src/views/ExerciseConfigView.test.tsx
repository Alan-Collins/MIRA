import { describe, it, expect, vi, beforeEach, beforeAll } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EditorView } from '@codemirror/view';

// Code-input fields render CodeMirror editors, which need ResizeObserver (absent
// in jsdom) and schedule layout via requestAnimationFrame; stub both.
beforeAll(() => {
  global.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  vi.stubGlobal('requestAnimationFrame', () => 0);
  vi.stubGlobal('cancelAnimationFrame', () => {});
});

// The open form is stashed to localStorage and auto-restored on mount, so a form
// left open by one test would otherwise bleed into the next. Start each test with
// clean storage; describes that seed it do so in their own (later) beforeEach.
beforeEach(() => {
  localStorage.clear();
});

// Set the entire contents of a CodeField (CodeMirror editor) located by its
// accessible name. user.type/fireEvent don't drive contenteditable editors, so
// dispatch a document-replacing transaction directly, like the panel's own tests.
function codeFieldView(label: RegExp | string) {
  const content = screen.getByLabelText(label);
  return EditorView.findFromDOM(content.closest('.cm-editor') as HTMLElement)!;
}

function setCodeField(label: RegExp | string, value: string) {
  const view = codeFieldView(label);
  act(() => {
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value } });
  });
}

// Read the current document text of a CodeField located by its accessible name.
function readCodeField(label: RegExp | string): string {
  return codeFieldView(label).state.doc.toString();
}

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'manager-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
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
        objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
        expected_answers: ['Lists are mutable.'],
      },
      {
        uid: 'tuples',
        question: 'Why use tuples?',
        objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
        expected_answers: ['Tuples are immutable.'],
      },
    ],
    status: 'available',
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
        objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
        expected_answers: ['Explains input stream.'],
      },
    ],
    status: 'draft',
    created_at: '2026-01-02T00:00:00Z',
    updated_at: '2026-01-02T00:00:00Z',
  },
];

const COURSE_RUN = { id: 10, slug: 'intro-python-spring-2027', title: 'Intro Python Spring 2027' };
const TUPLE_OBJECTIVE = {
  id: 30,
  course_run_id: 10,
  module_id: 20,
  slug: 'tuple-mutability',
  label: 'Tuple mutability',
  description: null,
};
const COURSE_DETAIL = {
  run: COURSE_RUN,
  modules: [{ id: 20, course_run_id: 10, slug: 'tuples', title: 'Tuples' }],
  objectives: [TUPLE_OBJECTIVE],
};
// The exercise form's objective picker is sourced from the coverage endpoint.
const COVERAGE = {
  objectives: [
    {
      objective: TUPLE_OBJECTIVE,
      covered: false,
      practice_excluded: false,
      status: 'needs_attention',
      criteria: [
        { criterion_uid: 'crit-type', label: 'Identify tuple type', position: 0 },
        { criterion_uid: 'crit-typeerror', label: 'Predict TypeError', position: 1 },
      ],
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

  it('shows the status badge on each exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    // EXERCISES[0] is status=available, EXERCISES[1] defaults to draft
    expect(screen.getByText(/available/i)).toBeInTheDocument();
    expect(screen.getByText(/draft/i)).toBeInTheDocument();
  });

  it('shows only the title, objectives and actions on a card', async () => {
    const detailed = [
      {
        ...EXERCISES[0],
        completion_criteria: 'Student explains why tuples are immutable',
        objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
        persona_names: 'Sam\nJo',
        available_from: '2027-01-01T00:00:00Z',
      },
    ];
    // The list filter's course fetches also supply the objective labels the
    // cards render in place of slugs.
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(detailed);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      // No modules, so the list filter shows every exercise (legacy path).
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse({ ...COURSE_DETAIL, modules: [] });
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));

    // Kept: title, status badge, objectives, the three actions.
    expect(screen.getByText(/available/i)).toBeInTheDocument();
    // Objectives are named by label; the slug is internal and never shown.
    expect(await screen.findByText(/Objectives: Tuple mutability/)).toBeInTheDocument();
    expect(screen.queryByText(/Objectives: tuple-mutability/)).toBeNull();
    expect(screen.getByRole('button', { name: /^edit$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^test$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^delete$/i })).toBeInTheDocument();

    // Dropped: task framing (completion_criteria), description, availability, personas.
    expect(screen.queryByText(/Student explains why tuples are immutable/)).toBeNull();
    expect(screen.queryByText('Basic stuff')).toBeNull();
    expect(screen.queryByText(/Availability:/)).toBeNull();
    expect(screen.queryByText(/Personas:/)).toBeNull();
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

  it('repeats Save / Test exercise / Cancel in a header row at the top of the form', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    const header = screen.getByTestId('form-header-actions');
    expect(within(header).getByRole('button', { name: /^save$/i })).toBeInTheDocument();
    expect(within(header).getByRole('button', { name: /^test exercise$/i })).toBeInTheDocument();
    expect(within(header).getByRole('button', { name: /^cancel$/i })).toBeInTheDocument();

    // Still present at the bottom too.
    expect(screen.getAllByRole('button', { name: /^save$/i })).toHaveLength(2);
    expect(screen.getAllByRole('button', { name: /^cancel$/i })).toHaveLength(2);
  });

  it('the top Cancel button closes the form', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    const header = screen.getByTestId('form-header-actions');
    await user.click(within(header).getByRole('button', { name: /^cancel$/i }));
    expect(screen.queryByTestId('form-header-actions')).toBeNull();
  });

  it('TA topics form starts with one question field and an Add Topic button', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.getAllByPlaceholderText(/ask the TA/i)).toHaveLength(1);
    expect(screen.getByRole('button', { name: /add topic/i })).toBeInTheDocument();
  });

  it('Add Topic button inserts a second topic', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    // Topics collapse to one header each; only the newest one is expanded.
    expect(screen.getAllByTestId('topic-headline')).toHaveLength(2);
    expect(screen.getAllByPlaceholderText(/ask the TA/i)).toHaveLength(1);
  });

  it('Remove button removes a TA topic', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    expect(screen.getAllByTestId('topic-headline')).toHaveLength(2);
    const removeButtons = screen.getAllByRole('button', { name: /remove topic/i });
    await user.click(removeButtons[0]);
    expect(screen.getAllByTestId('topic-headline')).toHaveLength(1);
  });

  it('edit form pre-populates structured TA topics', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    const editButtons = screen.getAllByRole('button', { name: /edit/i });
    await user.click(editButtons[0]);
    // Multi-topic exercises open fully collapsed, so read each question by
    // expanding its topic in turn.
    expect(screen.getAllByTestId('topic-headline').map((el) => el.textContent)).toEqual([
      'Why use lists?',
      'Why use tuples?',
    ]);
    await user.click(screen.getByRole('button', { name: /why use lists\?/i }));
    expect((screen.getByPlaceholderText(/ask the TA/i) as HTMLTextAreaElement).value).toBe('Why use lists?');
    await user.click(screen.getByRole('button', { name: /why use tuples\?/i }));
    expect((screen.getByPlaceholderText(/ask the TA/i) as HTMLTextAreaElement).value).toBe('Why use tuples?');
  });

  it('saves structured TA topics with per-topic objectives and expected answers', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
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
    // Expand the module group, then select the objective (mastery scope) and fill
    // the separate, decoupled expected answer.
    await user.click(await screen.findByRole('button', { name: /tuples \(1\)/i }));
    await user.click(screen.getByRole('checkbox', { name: /tuple mutability/i }));
    await user.type(screen.getByLabelText(/expected answer 1/i), 'Tuple item assignment raises TypeError.');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);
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
          objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
          expected_answers: ['Tuple item assignment raises TypeError.'],
        },
      ]);
    });
  });

  it('submits POST /exercises with form data', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    const newExercise = { ...EXERCISES[0], id: 3, title: 'New One' };
    mockFetch.mockReturnValueOnce(makeResponse(newExercise, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([newExercise]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.clear(screen.getByLabelText(/title/i));
    await user.type(screen.getByLabelText(/title/i), 'New One');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);
    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/exercises') && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.title).toBe('New One');
    });
  });

  it('auto-generates the slug from the title while creating', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Week 03: Tuples Practice!');
    expect((screen.getByLabelText(/^slug$/i) as HTMLInputElement).value).toBe('week-03-tuples-practice');
  });

  it('stops auto-generating the slug once the manager edits it', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Tuples');
    const slugInput = screen.getByLabelText(/^slug$/i) as HTMLInputElement;
    expect(slugInput.value).toBe('tuples');
    await user.clear(slugInput);
    await user.type(slugInput, 'custom-slug');
    // Further title edits must not clobber the manager's hand-picked slug.
    await user.type(screen.getByLabelText(/title/i), ' Practice');
    expect(slugInput.value).toBe('custom-slug');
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

  it('submits per-topic objective references and expected answers', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...EXERCISES[0], id: 3, title: 'Tuple Drill' }, true, 201);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await waitFor(() => screen.getByRole('button', { name: /tuples \(1\)/i }));
    await user.type(screen.getByLabelText(/title/i), 'Tuple Drill');
    await user.type(screen.getByPlaceholderText(/ask the TA/i), 'Why are tuples immutable?');
    await user.click(screen.getByRole('button', { name: /tuples \(1\)/i }));
    await user.click(screen.getByRole('checkbox', { name: /tuple mutability/i }));
    const answer = screen.getByLabelText(/expected answer 1/i);
    fireEvent.change(answer, {
      target: { value: 'Student predicts tuple item assignment raises TypeError.' },
    });
    await user.selectOptions(screen.getByLabelText(/status/i), 'scheduled');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.course_run_id).toBe(10);
      expect(body.ta_topics[0].objective_references).toEqual([
        { objective_slug: 'tuple-mutability', criterion_uids: [] },
      ]);
      expect(body.ta_topics[0].expected_answers).toEqual([
        'Student predicts tuple item assignment raises TypeError.',
      ]);
      expect(body.status).toBe('scheduled');
    });
  });

  it('sends a per-topic mastery criterion in the topic objective_references', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...EXERCISES[0], id: 3, title: 'Tuple Drill' }, true, 201);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Tuple Drill');
    await user.type(screen.getByPlaceholderText(/ask the TA/i), 'Why are tuples immutable?');
    await user.click(await screen.findByRole('button', { name: /tuples \(1\)/i }));
    // Expand this topic's objective criteria and check one (auto-links the objective).
    await user.click(screen.getByRole('button', { name: /2 criteria/i }));
    await user.click(screen.getByRole('checkbox', { name: /predict typeerror/i }));
    await user.type(screen.getByLabelText(/expected answer 1/i), 'Tuples cannot be reassigned.');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.ta_topics[0].objective_references).toEqual([
        { objective_slug: 'tuple-mutability', criterion_uids: ['crit-typeerror'] },
      ]);
      expect(body.ta_topics[0].expected_answers).toEqual(['Tuples cannot be reassigned.']);
    });
  });

  it('links an objective targeting all criteria when none are checked', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 3, kind: 'pair_coding', title: 'Tuple Drill' }, true, 201);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(await screen.findByRole('button', { name: /tuples \(1\)/i }));
    // Linking the objective without checking any criterion targets the whole rubric.
    await user.click(screen.getByRole('checkbox', { name: /tuple mutability/i }));
    await user.type(screen.getByLabelText(/title/i), 'Tuple Drill');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.objective_references).toEqual([
        { objective_slug: 'tuple-mutability', criterion_uids: [] },
      ]);
    });
  });

  it('targets the selected mastery criteria via criterion_uids on save', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 3, kind: 'pair_coding', title: 'Tuple Drill' }, true, 201);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(await screen.findByRole('button', { name: /tuples \(1\)/i }));
    // Expand the objective's criteria and check one (auto-links the objective).
    await user.click(screen.getByRole('button', { name: /2 criteria/i }));
    await user.click(screen.getByRole('checkbox', { name: /predict typeerror/i }));
    await user.type(screen.getByLabelText(/title/i), 'Tuple Drill');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.objective_references).toEqual([
        { objective_slug: 'tuple-mutability', criterion_uids: ['crit-typeerror'] },
      ]);
    });
  });

  it('ticking a completion criterion sends it in completion_criterion_uids', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 3, kind: 'pair_coding', title: 'Tuple Drill' }, true, 201);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(await screen.findByRole('button', { name: /tuples \(1\)/i }));
    // Target one criterion (auto-links the objective) so it becomes eligible for completion.
    await user.click(screen.getByRole('button', { name: /2 criteria/i }));
    await user.click(screen.getByRole('checkbox', { name: /predict typeerror/i }));
    // The completion-criteria picker now lists that criterion; tick it (2nd match).
    await waitFor(() => screen.getByText(/more ticks = higher bar/i));
    const boxes = screen.getAllByRole('checkbox', { name: /predict typeerror/i });
    await user.click(boxes[boxes.length - 1]);
    await user.type(screen.getByLabelText(/title/i), 'Tuple Drill');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.completion_criterion_uids).toEqual(['crit-typeerror']);
    });
  });

  it('does not offer navigator mode, and saves a new pair exercise as driver', async () => {
    // Navigator is soft-deprecated: too passive in practice, since the student
    // types very little and the AI does the work. The code paths stay, so an
    // exercise already saved as navigator keeps running — it just can't be
    // chosen for a new one.
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 4, kind: 'pair_coding', title: 'Pair' }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    expect(screen.queryByDisplayValue('Driver (User writes code)')).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue('Navigator (User guides)')).not.toBeInTheDocument();

    await user.type(screen.getByLabelText(/title/i), 'Pair');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      expect(JSON.parse(postCall![1].body as string).mode).toBe('driver');
    });
  });

  // Navigator's own advisory warnings are still exercised where the logic
  // lives (lib/verbFit.test.ts) — an exercise already saved as navigator keeps
  // getting them, since only the picker was withdrawn.

  it('saves pair-coding hidden tests separately from starter code', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 4, kind: 'pair_coding', title: 'Pair' }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Pair');
    setCodeField(/^starter code/i, 'def solve():\n    pass');
    setCodeField(/hidden tests/i, 'assert solve() == 42');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.starter_code).toBe('def solve():\n    pass');
      expect(body.hidden_tests).toBe('assert solve() == 42');
      // hidden_test_language was retired — the runtime derives the language from
      // starter_code_language now, so the form does not send a separate value.
      expect(body.hidden_test_language).toBeUndefined();
    });
  });

  it('copy-down: starter-code language follows the selected module/section, until overridden', async () => {
    const user = userEvent.setup();
    // python section (id 1) with an inheriting module (20); bash section (id 2)
    // with an inheriting module (21); and a bash-override module (22) in the python section.
    const detail = {
      run: COURSE_RUN,
      sections: [
        { id: 1, language: 'python' },
        { id: 2, language: 'bash' },
      ],
      modules: [
        { id: 20, course_run_id: 10, section_id: 1, slug: 'py-mod', title: 'Py Module', language: null },
        { id: 21, course_run_id: 10, section_id: 2, slug: 'sh-mod', title: 'Shell Module', language: null },
        { id: 22, course_run_id: 10, section_id: 1, slug: 'ovr-mod', title: 'Override Module', language: 'bash' },
      ],
      objectives: [],
    };
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(detail);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse({ objectives: [] });
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    const langSelect = () => screen.getByRole('combobox', { name: /^language/i }) as HTMLSelectElement;
    // No course selected yet → default python.
    expect(langSelect().value).toBe('python');

    await user.selectOptions(screen.getByLabelText(/course run/i), '10');
    // Scope to the form's own Module select — the list filter also lists modules.
    const formModule = () => screen.getByLabelText(/^module$/i) as HTMLSelectElement;
    await waitFor(() => within(formModule()).getByRole('option', { name: 'Shell Module' }));

    // Bash section, inheriting module → bash.
    await user.selectOptions(formModule(), '21');
    await waitFor(() => expect(langSelect().value).toBe('bash'));

    // Python section, inheriting module → python.
    await user.selectOptions(screen.getByLabelText(/^module/i), '20');
    await waitFor(() => expect(langSelect().value).toBe('python'));

    // Module override wins over its python section → bash.
    await user.selectOptions(screen.getByLabelText(/^module/i), '22');
    await waitFor(() => expect(langSelect().value).toBe('bash'));

    // Author overrides to python; switching modules no longer changes it.
    await user.selectOptions(langSelect(), 'python');
    await user.selectOptions(screen.getByLabelText(/^module/i), '21');
    // Give the copy-down effect a chance to (not) fire.
    await new Promise((r) => setTimeout(r, 0));
    expect(langSelect().value).toBe('python');
  });

  it('copy-down: a new predict-run snippet follows the selected module/section language', async () => {
    const user = userEvent.setup();
    const detail = {
      run: COURSE_RUN,
      sections: [
        { id: 1, language: 'python' },
        { id: 2, language: 'bash' },
      ],
      modules: [
        { id: 20, course_run_id: 10, section_id: 1, slug: 'py-mod', title: 'Py Module', language: null },
        { id: 21, course_run_id: 10, section_id: 2, slug: 'sh-mod', title: 'Shell Module', language: null },
      ],
      objectives: [],
    };
    mockFetch.mockImplementation((url: string) => {
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(detail);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse({ objectives: [] });
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /predict & run/i }));
    await user.click(screen.getByRole('button', { name: /predict & run/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    const snippetLang = () => screen.getByRole('combobox', { name: /^language/i }) as HTMLSelectElement;
    // No course selected yet → default python.
    expect(snippetLang().value).toBe('python');

    await user.selectOptions(screen.getByLabelText(/course run/i), '10');
    const formModule = () => screen.getByLabelText(/^module$/i) as HTMLSelectElement;
    await waitFor(() => within(formModule()).getByRole('option', { name: 'Shell Module' }));

    // Bash section, inheriting module → the first snippet becomes bash.
    await user.selectOptions(formModule(), '21');
    await waitFor(() => expect(snippetLang().value).toBe('bash'));

    // Author overrides a snippet to python; switching modules no longer changes it.
    await user.selectOptions(snippetLang(), 'python');
    await user.selectOptions(formModule(), '20');
    await new Promise((r) => setTimeout(r, 0));
    expect(snippetLang().value).toBe('python');
  });

  it('saves a per-snippet sandbox setup script as before_script on the item', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 7, kind: 'predict_run', title: 'Contrived' }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /predict & run/i }));
    await user.click(screen.getByRole('button', { name: /predict & run/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    await user.type(screen.getByLabelText(/title/i), 'Contrived');
    setCodeField(/snippet 1 code/i, "print(open('in.txt').read())");
    setCodeField(/snippet 1 sandbox setup script/i, 'echo seed > in.txt');
    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.prediction_items[0].before_script).toBe('echo seed > in.txt');
    });
  });

  it('test-runs a snippet with its setup script and shows the raw output', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises/debug/predict-run-snippet' && opts?.method === 'POST') {
        return makeResponse({
          exit_code: 0, stdout: 'seed\n', stderr: '', language: 'python', setup_failed: false,
        });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /predict & run/i }));
    await user.click(screen.getByRole('button', { name: /predict & run/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    setCodeField(/snippet 1 code/i, "print(open('in.txt').read())");
    setCodeField(/snippet 1 sandbox setup script/i, 'echo seed > in.txt');
    await user.click(screen.getByRole('button', { name: /test run this snippet/i }));

    // The editor's current snippet + setup script are forwarded to the diagnostic.
    await waitFor(() => {
      const call = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises/debug/predict-run-snippet'
      );
      expect(call).toBeDefined();
      const body = JSON.parse(call![1].body as string);
      expect(body.code).toBe("print(open('in.txt').read())");
      expect(body.before_script).toBe('echo seed > in.txt');
      // Creating (not editing) → no saved exercise to mount data files from.
      expect(body.exercise_id).toBeUndefined();
    });
    // The raw output is rendered back to the author.
    const result = await screen.findByLabelText(/snippet 1 test run result/i);
    expect(within(result).getByText('seed')).toBeInTheDocument();
    // While creating, the author is told data files aren't available yet.
    expect(screen.getByText(/save and upload data files first/i)).toBeInTheDocument();
  });

  it('saves the pair-coding sandbox setup script as before_script', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 5, kind: 'pair_coding', title: 'Setup' }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Setup');
    setCodeField(/sandbox setup script/i, 'mkdir data');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.before_script).toBe('mkdir data');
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

  it('confirm calls DELETE API and refreshes the list', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    mockFetch.mockReturnValueOnce(makeResponse([])); // mount filter: no course runs
    mockFetch.mockReturnValueOnce(makeResponse({ images: [] })); // sandbox-image picker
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
    await user.click(screen.getAllByRole('button', { name: /cancel/i })[0]);
    expect(screen.queryByText(/this cannot be undone/i)).not.toBeInTheDocument();
    // No DELETE should fire — only the three mount GETs: exercises, the
    // filter's course runs, and the sandbox-image picker's list.
    expect(mockFetch).toHaveBeenCalledTimes(3);
    expect(mockFetch.mock.calls.some((c) => (c[1] as RequestInit)?.method === 'DELETE')).toBe(false);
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

  // Routes by URL rather than queueing responses: the open form also fetches
  // courses and coverage, so a queue would hand one of those the save's answer.
  function stubSaveFailure(body: unknown, status: number) {
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse(body, false, status);
      }
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
  }

  async function saveNewExercise(user: ReturnType<typeof userEvent.setup>, title: string) {
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), title);
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);
  }

  it('keeps the form open and shows the reason when save fails', async () => {
    const user = userEvent.setup();
    stubSaveFailure({ detail: 'Server error' }, 500);
    await saveNewExercise(user, 'Test');
    await waitFor(() =>
      expect(screen.getAllByText(/server error/i)[0]).toBeInTheDocument()
    );
    expect(screen.getByLabelText(/title/i)).toBeInTheDocument();
  });

  it('falls back to the status code when the body carries no detail', async () => {
    const user = userEvent.setup();
    stubSaveFailure({}, 500);
    await saveNewExercise(user, 'Test');
    await waitFor(() =>
      expect(screen.getAllByText(/save failed \(500\)/i)[0]).toBeInTheDocument()
    );
  });

  // A bare "Save failed (422)" is what made a blocked save unexplainable: the
  // backend names the exact problem and the form threw the message away.
  it('shows the server’s reason for a rejected save, beside the Save button', async () => {
    const user = userEvent.setup();
    stubSaveFailure({ detail: 'Exercise title already exists for this kind' }, 409);
    await saveNewExercise(user, 'Taken');

    await waitFor(() =>
      expect(screen.getAllByText(/title already exists/i)[0]).toBeInTheDocument()
    );
    // Repeated with the buttons, so a long form never hides the reason it did
    // not save.
    expect(screen.getAllByText(/title already exists/i)).toHaveLength(2);
  });

  // The slug field is hand-editable, so a unique title does not imply a unique
  // slug — and a duplicate one only announces itself much later, when the course
  // package fails to import. The rejection has to name the field to fix.
  it('shows the duplicate-slug rejection so the manager knows which field to change', async () => {
    const user = userEvent.setup();
    stubSaveFailure(
      { detail: 'Exercise slug already exists in this course run. Rename to a unique slug.' },
      409,
    );
    await saveNewExercise(user, 'Find Homologs');

    await waitFor(() =>
      expect(screen.getAllByText(/slug already exists in this course run/i)[0]).toBeInTheDocument()
    );
    expect(screen.getByLabelText(/^slug$/i)).toBeInTheDocument();
  });

  it('renders FastAPI’s field-validation detail, which arrives as a list', async () => {
    const user = userEvent.setup();
    stubSaveFailure({
      detail: [
        { loc: ['body', 'invocation_contract'], msg: 'String should have at most 500 characters', type: 'x' },
      ],
    }, 422);
    await saveNewExercise(user, 'Long');

    await waitFor(() =>
      expect(screen.getAllByText(/invocation_contract: String should have at most 500/i)[0])
        .toBeInTheDocument()
    );
  });

});

describe('ExerciseConfigView — saving a live exercise', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  function impact(over: Record<string, unknown> = {}) {
    return {
      severity: 'cosmetic',
      fields: [
        {
          field: 'description',
          label: 'Description',
          severity: 'cosmetic',
          reason: 'Students see the new brief.',
          topic_uid: null,
          concealed: false,
        },
      ],
      topic_uids: [],
      exercise_scoped: true,
      conceals_content: false,
      active_session_count: 2,
      affected_session_count: 2,
      students_touched: true,
      ...over,
    };
  }

  async function openEditForm(user: ReturnType<typeof userEvent.setup>) {
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
  }

  it('saves straight through when no student has ever touched the exercise', async () => {
    // Pre-release iteration should write no history and interrupt nobody.
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(
      makeResponse(impact({ students_touched: false, affected_session_count: 0 })),
    );
    const updated = { ...EXERCISES[0], title: 'Updated Title' };
    mockFetch.mockReturnValueOnce(makeResponse(updated));
    mockFetch.mockReturnValueOnce(makeResponse([updated, EXERCISES[1]]));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        (args) =>
          (args[0] as string).includes('/exercises/') &&
          (args[1] as RequestInit).method === 'PUT',
      );
      expect(put).toBeDefined();
    });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('saves straight through when nothing student-facing changed', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(
      makeResponse(impact({ severity: 'silent', fields: [] })),
    );
    const updated = { ...EXERCISES[0] };
    mockFetch.mockReturnValueOnce(makeResponse(updated));
    mockFetch.mockReturnValueOnce(makeResponse([updated, EXERCISES[1]]));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);

    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some((args) => (args[1] as RequestInit)?.method === 'PUT'),
      ).toBe(true);
    });
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('names the fields that changed and what each does to an open session', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact()));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);

    await waitFor(() => screen.getByRole('dialog'));
    expect(screen.getByText('Description')).toBeInTheDocument();
    expect(screen.getByText(/students see the new brief/i)).toBeInTheDocument();
  });

  it('defaults to keeping sessions, so a typo fix costs nobody their work', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact()));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('checkbox')).not.toBeChecked();
    expect(
      screen.getByRole('button', { name: /save, keeping sessions/i }),
    ).toBeInTheDocument();
  });

  it('preselects a reset for a breaking change', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact({ severity: 'breaking' })));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByRole('checkbox')).toBeChecked();
    expect(
      screen.getByRole('button', { name: /save and reset sessions/i }),
    ).toBeInTheDocument();
  });

  it('blocks a reset until a note to students is written', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact({ severity: 'breaking' })));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    expect(screen.getByRole('button', { name: /save and reset sessions/i })).toBeDisabled();
    await user.type(screen.getByLabelText(/note to students/i), 'Please start again.');
    expect(screen.getByRole('button', { name: /save and reset sessions/i })).toBeEnabled();
  });

  it('needs no note when sessions are being kept', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact()));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    expect(screen.getByRole('button', { name: /save, keeping sessions/i })).toBeEnabled();
  });

  it('sends both notes and the reset decision with the save', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact()));
    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    await user.type(screen.getByLabelText(/note to students/i), 'Fixed a typo.');
    await user.type(screen.getByLabelText(/internal note/i), 'It read ambiguously.');
    const updated = { ...EXERCISES[0] };
    mockFetch.mockReturnValueOnce(makeResponse(updated));
    mockFetch.mockReturnValueOnce(makeResponse([updated, EXERCISES[1]]));

    await user.click(screen.getByRole('button', { name: /save, keeping sessions/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        (args) => (args[1] as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeDefined();
      const body = JSON.parse((put![1] as RequestInit).body as string);
      expect(body.changelog_student_note).toBe('Fixed a typo.');
      expect(body.changelog_internal_note).toBe('It read ambiguously.');
      expect(body.reset_sessions).toBe(false);
    });
  });

  it('leaves the student note empty for a change students never see', async () => {
    // The field a manager most wants to describe is the one they most must not
    // quote, so the student-visible note is opt-in here.
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact({ conceals_content: true })));

    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    const note = screen.getByLabelText(/note to students/i) as HTMLTextAreaElement;
    expect(note.value).toBe('');
    expect(note.placeholder).toMatch(/students never see/i);
  });

  it('does not call PUT when the dialog is cancelled', async () => {
    const user = userEvent.setup();
    await openEditForm(user);
    mockFetch.mockReturnValueOnce(makeResponse(impact()));
    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => screen.getByRole('dialog'));

    const dialog = screen.getByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: /cancel/i }));

    expect(screen.queryByRole('dialog')).toBeNull();
    expect(
      mockFetch.mock.calls.filter((args) => (args[1] as RequestInit)?.method === 'PUT'),
    ).toHaveLength(0);
  });

  it('opens the changelog from the form, with Public and Internal tabs', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);

    mockFetch.mockReturnValueOnce(
      makeResponse({
        timezone: 'UTC',
        entries: [
          {
            id: 3,
            created_at: '2026-08-21T14:00:00Z',
            severity: 'divergent',
            sessions_reset: false,
            topic_uid: '',
            student_note: 'Broadened the criteria.',
            redacted: false,
            internal_note: 'The rubric was too narrow.',
          },
        ],
      }),
    );
    await user.click(screen.getByRole('button', { name: /^changelog$/i }));

    expect(await screen.findByText('Broadened the criteria.')).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Internal' })).toBeInTheDocument();
  });

  it('offers exactly one changelog button on a saved exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);

    expect(screen.getAllByRole('button', { name: /^changelog$/i })).toHaveLength(1);
  });

  it('offers no changelog button on an unsaved exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    expect(screen.queryByRole('button', { name: /^changelog$/i })).toBeNull();
  });

  it('withdraws a note that leaked, keeping the entry', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);

    const entry = {
      id: 3,
      created_at: '2026-08-21T14:00:00Z',
      severity: 'divergent',
      sessions_reset: false,
      topic_uid: '',
      student_note: 'The answer is 42',
      redacted: false,
      internal_note: '',
    };
    mockFetch.mockReturnValueOnce(makeResponse({ timezone: 'UTC', entries: [entry] }));
    await user.click(screen.getByRole('button', { name: /^changelog$/i }));
    await screen.findByText('The answer is 42');

    mockFetch.mockReturnValueOnce(makeResponse({ ...entry, student_note: '', redacted: true }));
    mockFetch.mockReturnValueOnce(
      makeResponse({
        timezone: 'UTC',
        entries: [{ ...entry, student_note: '', redacted: true }],
      }),
    );
    await user.click(screen.getByRole('button', { name: /withdraw this note/i }));

    await waitFor(() => {
      const call = mockFetch.mock.calls.find((args) =>
        (args[0] as string).includes('/changelog/3/redact'),
      );
      expect(call).toBeDefined();
    });
    expect(await screen.findByText(/withdrawn/i)).toBeInTheDocument();
  });

  it('asks about no impact for a new exercise — there are no sessions to affect', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Brand New');
    const newExercise = { ...EXERCISES[0], id: 10, title: 'Brand New' };
    mockFetch.mockReturnValueOnce(makeResponse(newExercise, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([newExercise]));
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);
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
    const newExercise = { ...EXERCISES[0], id: 5, title: 'Locked Ex', allow_student_reset: false };
    mockFetch.mockReturnValueOnce(makeResponse(newExercise, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([newExercise]));
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);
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

describe('ExerciseConfigView — collapsible TA topics', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  // A topic's body (question, objective picker, expected answers) is only in the
  // DOM while that topic is expanded, so counting question textareas counts the
  // expanded topics.
  function expandedQuestionFields() {
    return screen.queryAllByPlaceholderText(/ask the TA/i);
  }

  it('opens the single topic of a fresh create form', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(expandedQuestionFields()).toHaveLength(1);
  });

  it('collapses every topic when opening an exercise that has more than one', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    expect(expandedQuestionFields()).toHaveLength(0);
    // Both topics are still identifiable from their collapsed headers.
    expect(screen.getByRole('button', { name: /why use lists\?/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /why use tuples\?/i })).toBeInTheDocument();
  });

  it('expands a collapsed topic when its header is clicked', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    await user.click(screen.getByRole('button', { name: /why use tuples\?/i }));
    const fields = expandedQuestionFields();
    expect(fields).toHaveLength(1);
    expect((fields[0] as HTMLTextAreaElement).value).toBe('Why use tuples?');
    expect(screen.getByRole('button', { name: /why use tuples\?/i })).toHaveAttribute('aria-expanded', 'true');
  });

  it('collapses an expanded topic when its header is clicked again', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    await user.click(screen.getByRole('button', { name: /why use lists\?/i }));
    expect(expandedQuestionFields()).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: /why use lists\?/i }));
    expect(expandedQuestionFields()).toHaveLength(0);
  });

  it('keeps only one topic open at a time', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    await user.click(screen.getByRole('button', { name: /why use lists\?/i }));
    await user.click(screen.getByRole('button', { name: /why use tuples\?/i }));
    const fields = expandedQuestionFields();
    expect(fields).toHaveLength(1);
    expect((fields[0] as HTMLTextAreaElement).value).toBe('Why use tuples?');
    expect(screen.getByRole('button', { name: /why use lists\?/i })).toHaveAttribute('aria-expanded', 'false');
  });

  it('opens a newly added topic and collapses the previous one', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByPlaceholderText(/ask the TA/i), 'Why use lists?');
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    const fields = expandedQuestionFields();
    expect(fields).toHaveLength(1);
    expect((fields[0] as HTMLTextAreaElement).value).toBe('');
    expect(screen.getByRole('button', { name: /why use lists\?/i })).toHaveAttribute('aria-expanded', 'false');
  });

  it('shows the first line of a multi-line question in the collapsed header', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(
      screen.getByPlaceholderText(/ask the TA/i),
      'Why use a list here?{Enter}And when would a tuple be better?'
    );
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    expect(screen.getByRole('button', { name: /Why use a list here\?…/ })).toBeInTheDocument();
    expect(screen.queryByText(/And when would a tuple be better\?/)).toBeNull();
  });

  it('labels a still-blank topic in its header', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    expect(screen.getAllByRole('button', { name: /untitled topic/i })).toHaveLength(2);
  });

  it('summarises objective and expected-answer counts on a collapsed topic', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    const header = screen.getByRole('button', { name: /why use lists\?/i }).closest('.topic-card__header')!;
    expect(within(header as HTMLElement).getByText(/1 objective/i)).toBeInTheDocument();
    expect(within(header as HTMLElement).getByText(/1 expected answer/i)).toBeInTheDocument();
  });

  it('flags what an incomplete topic is still missing', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /add topic/i }));
    const header = screen.getAllByRole('button', { name: /untitled topic/i })[0].closest('.topic-card__header')!;
    expect(
      within(header as HTMLElement).getByText(/needs question, objectives, expected answers/i)
    ).toBeInTheDocument();
  });

  it('reorders and removes topics from the collapsed header, without expanding', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);

    const headlines = () =>
      screen.getAllByTestId('topic-headline').map((el) => el.textContent);
    expect(headlines()).toEqual(['Why use lists?', 'Why use tuples?']);

    await user.click(screen.getAllByRole('button', { name: /move topic down/i })[0]);
    expect(headlines()).toEqual(['Why use tuples?', 'Why use lists?']);
    expect(expandedQuestionFields()).toHaveLength(0);

    await user.click(screen.getAllByRole('button', { name: /remove topic/i })[0]);
    expect(headlines()).toEqual(['Why use lists?']);
  });

  it('still saves every topic while the others are collapsed', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(EXERCISES);
      if (url.startsWith('/exercises/1/session-count')) return makeResponse({ count: 0 });
      if (url === '/exercises/1' && opts?.method === 'PUT') return makeResponse(EXERCISES[0]);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    // Edit only the second topic; the first stays collapsed the whole time.
    await user.click(screen.getByRole('button', { name: /why use tuples\?/i }));
    await user.clear(screen.getByPlaceholderText(/ask the TA/i));
    await user.type(screen.getByPlaceholderText(/ask the TA/i), 'Why are tuples hashable?');
    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises/1' && (args[1] as RequestInit)?.method === 'PUT'
      );
      expect(put).toBeDefined();
      const body = JSON.parse(put![1].body as string);
      expect(body.ta_topics.map((t: { question: string }) => t.question)).toEqual([
        'Why use lists?',
        'Why are tuples hashable?',
      ]);
    });
  });
});

describe('ExerciseConfigView — collapsible prediction snippets', () => {
  const PREDICT_EXERCISE = {
    id: 8,
    kind: 'predict_run',
    title: 'Aliasing',
    description: null,
    manager_prompt: null,
    topics: null,
    ta_topics: [],
    persona_names: null,
    mode: null,
    focus: null,
    starter_code: null,
    starter_code_language: 'python',
    allow_student_reset: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    slug: 'aliasing',
    course_run_id: null,
    module_id: null,
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    objective_references: [],
    completion_criteria: null,
    prediction_items: [
      { item_uid: 'one', language: 'python', code: 'print(len([1, 2]))', question: '', before_script: null },
      { item_uid: 'two', language: 'bash', code: 'ls -l', question: '', before_script: null },
    ],
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  // A snippet's body (code, prompt, setup script, test-run panel) is only in the
  // DOM while that snippet is expanded, so counting code fields counts the
  // expanded snippets.
  function expandedCodeFields() {
    return screen.queryAllByLabelText(/^snippet \d+ code$/i);
  }

  async function openCreateForm(user: ReturnType<typeof userEvent.setup>) {
    mockFetch.mockImplementation(() => makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /predict & run/i }));
    await user.click(screen.getByRole('button', { name: /predict & run/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
  }

  async function openSavedExercise(user: ReturnType<typeof userEvent.setup>) {
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /predict & run/i }));
    await user.click(screen.getByRole('button', { name: /predict & run/i }));
    await waitFor(() => screen.getByText('Aliasing'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
  }

  it('opens the single snippet of a fresh create form', async () => {
    const user = userEvent.setup();
    await openCreateForm(user);
    expect(expandedCodeFields()).toHaveLength(1);
  });

  it('names a collapsed snippet by the first line of its code', async () => {
    const user = userEvent.setup();
    await openCreateForm(user);
    setCodeField(/snippet 1 code/i, 'x = [1, 2]\ny = x\ny.append(3)');
    await user.click(screen.getByRole('button', { name: /add snippet/i }));
    expect(screen.getByRole('button', { name: /x = \[1, 2\]…/ })).toBeInTheDocument();
    expect(screen.getAllByTestId('snippet-headline')[0]).toHaveTextContent('x = [1, 2]…');
  });

  it('opens a newly added snippet and collapses the previous one', async () => {
    const user = userEvent.setup();
    await openCreateForm(user);
    setCodeField(/snippet 1 code/i, 'print(len([1, 2]))');
    await user.click(screen.getByRole('button', { name: /add snippet/i }));
    const fields = expandedCodeFields();
    expect(fields).toHaveLength(1);
    expect(readCodeField(/snippet 2 code/i)).toBe('');
    expect(screen.getByRole('button', { name: /print\(len/ })).toHaveAttribute('aria-expanded', 'false');
  });

  it('falls back to the prompt and flags a snippet that has no code yet', async () => {
    const user = userEvent.setup();
    await openCreateForm(user);
    await user.type(screen.getByPlaceholderText(/what will this output/i), 'What does this print?');
    await user.click(screen.getByRole('button', { name: /add snippet/i }));
    const header = screen
      .getByRole('button', { name: /what does this print\?/i })
      .closest('.topic-card__header')!;
    expect(within(header as HTMLElement).getByText(/needs code/i)).toBeInTheDocument();
    // The still-untouched snippet 2 has neither code nor prompt to name it by.
    expect(screen.getByRole('button', { name: /empty snippet/i })).toBeInTheDocument();
  });

  it('collapses every snippet when opening an exercise that has more than one', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) =>
      url === '/exercises?kind=predict_run' ? makeResponse([PREDICT_EXERCISE]) : makeResponse([])
    );
    await openSavedExercise(user);
    expect(expandedCodeFields()).toHaveLength(0);
    // Both snippets are still identifiable from their collapsed headers.
    expect(screen.getByRole('button', { name: /print\(len/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /ls -l/ })).toBeInTheDocument();
  });

  it('keeps only one snippet open at a time, and closes one clicked twice', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) =>
      url === '/exercises?kind=predict_run' ? makeResponse([PREDICT_EXERCISE]) : makeResponse([])
    );
    await openSavedExercise(user);

    await user.click(screen.getByRole('button', { name: /print\(len/ }));
    expect(expandedCodeFields()).toHaveLength(1);

    await user.click(screen.getByRole('button', { name: /ls -l/ }));
    expect(expandedCodeFields()).toHaveLength(1);
    expect(readCodeField(/snippet 2 code/i)).toBe('ls -l');
    expect(screen.getByRole('button', { name: /print\(len/ })).toHaveAttribute('aria-expanded', 'false');

    await user.click(screen.getByRole('button', { name: /ls -l/ }));
    expect(expandedCodeFields()).toHaveLength(0);
  });

  it('reorders and removes snippets from the collapsed header, without expanding', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) =>
      url === '/exercises?kind=predict_run' ? makeResponse([PREDICT_EXERCISE]) : makeResponse([])
    );
    await openSavedExercise(user);

    const headlines = () => screen.getAllByTestId('snippet-headline').map((el) => el.textContent);
    expect(headlines()).toEqual(['print(len([1, 2]))', 'ls -l']);

    await user.click(screen.getAllByRole('button', { name: /move snippet down/i })[0]);
    expect(headlines()).toEqual(['ls -l', 'print(len([1, 2]))']);
    expect(expandedCodeFields()).toHaveLength(0);

    await user.click(screen.getAllByRole('button', { name: /remove snippet/i })[0]);
    expect(headlines()).toEqual(['print(len([1, 2]))']);
  });

  it('keeps the open snippet open when it is moved', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) =>
      url === '/exercises?kind=predict_run' ? makeResponse([PREDICT_EXERCISE]) : makeResponse([])
    );
    await openSavedExercise(user);

    await user.click(screen.getByRole('button', { name: /ls -l/ }));
    await user.click(screen.getAllByRole('button', { name: /move snippet up/i })[1]);
    // The moved snippet is still the expanded one — now first in the list.
    expect(expandedCodeFields()).toHaveLength(1);
    expect(readCodeField(/snippet 1 code/i)).toBe('ls -l');
    expect(screen.getByRole('button', { name: /ls -l/ })).toHaveAttribute('aria-expanded', 'true');
  });

  it('still saves every snippet while the others are collapsed', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=predict_run') return makeResponse([PREDICT_EXERCISE]);
      if (url.startsWith('/exercises/8/session-count')) return makeResponse({ count: 0 });
      if (url === '/exercises/8' && opts?.method === 'PUT') return makeResponse(PREDICT_EXERCISE);
      return makeResponse([]);
    });
    await openSavedExercise(user);
    // Edit only the second snippet; the first stays collapsed the whole time.
    await user.click(screen.getByRole('button', { name: /ls -l/ }));
    setCodeField(/snippet 2 code/i, 'ls -a');
    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises/8' && (args[1] as RequestInit)?.method === 'PUT'
      );
      expect(put).toBeDefined();
      const body = JSON.parse(put![1].body as string);
      expect(body.prediction_items.map((it: { code: string }) => it.code)).toEqual([
        'print(len([1, 2]))',
        'ls -a',
      ]);
    });
  });
});

describe('ExerciseConfigView — hidden tests debug panel', () => {
  const PAIR_WITH_TESTS = {
    id: 7,
    kind: 'pair_coding',
    title: 'Tuple Drill',
    description: null,
    manager_prompt: null,
    topics: null,
    ta_topics: [],
    persona_names: null,
    mode: 'driver',
    focus: 'medium',
    starter_code: 'def solve():\n    pass\n',
    starter_code_language: 'python',
    allow_student_reset: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    slug: 'tuple-drill',
    course_run_id: null,
    module_id: null,
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    objective_references: [],
    completion_criteria: null,
    hidden_tests: 'assert solve() == 42',
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('does not show the debug panel on the create form before hidden tests are entered', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.queryByRole('button', { name: /^run hidden tests$/i })).not.toBeInTheDocument();
  });

  it('shows the debug panel on the create form once hidden tests are entered and posts the ad-hoc endpoint', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises/debug/hidden-tests' && opts?.method === 'POST') {
        return makeResponse({
          status: 'passed',
          exit_code: 0,
          stdout: 'ok\n',
          stderr: '',
          language: 'python',
        });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    // No panel until hidden tests are present.
    expect(screen.queryByRole('button', { name: /^run hidden tests$/i })).not.toBeInTheDocument();
    setCodeField(/hidden tests/i, 'assert solve() == 42');
    expect(screen.getByRole('button', { name: /^run hidden tests$/i })).toBeInTheDocument();

    setCodeField(/candidate solution/i, 'def solve():\n    return 42\n');
    // The editor's current (unsaved) setup script must ride along so the
    // diagnostic runs the same before-script -> student path as a real session.
    setCodeField(/sandbox setup script/i, 'touch a.txt b.txt\n');
    await user.click(screen.getByRole('button', { name: /^run hidden tests$/i }));

    await waitFor(() => {
      const debugCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises/debug/hidden-tests'
        && (args[1] as RequestInit).method === 'POST',
      );
      expect(debugCall).toBeDefined();
      const body = JSON.parse(debugCall![1].body as string);
      expect(body.hidden_tests).toBe('assert solve() == 42');
      expect(body.candidate_solution).toBe('def solve():\n    return 42\n');
      expect(body.language).toBe('python');
      expect(body.before_script).toBe('touch a.txt b.txt\n');
      // Creating (not editing) → no saved exercise to mount data files from.
      expect(body.exercise_id).toBeUndefined();
    });
    const result = await screen.findByLabelText(/hidden tests result/i);
    expect(within(result).getByText('passed')).toBeInTheDocument();
  });

  it('shows the debug panel when editing a pair-coding exercise with hidden tests', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    // Module-less fixtures live in the "No module" bucket; the list is gated
    // until a module is chosen when the course has modules.
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    expect(screen.getByRole('button', { name: /^run hidden tests$/i })).toBeInTheDocument();
    expect(readCodeField(/candidate solution/i)).toBe('def solve():\n    pass\n');
  });

  // The candidate is what proves a hidden test is right, and it was form-local:
  // reopening the exercise to add one assertion meant pasting the whole solution
  // back in from wherever the manager had kept it.
  it('seeds the candidate from the exercise\'s stored reference solution', async () => {
    const user = userEvent.setup();
    const withSolution = {
      ...PAIR_WITH_TESTS,
      reference_solution: 'def solve():\n    return 42\n',
    };
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([withSolution]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    expect(readCodeField(/candidate solution/i)).toBe('def solve():\n    return 42\n');
  });

  it('saves the candidate solution with the exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === `/exercises/${PAIR_WITH_TESTS.id}/session-count`) {
        return makeResponse({ active_count: 0 });
      }
      if (url === `/exercises/${PAIR_WITH_TESTS.id}` && opts?.method === 'PUT') {
        return makeResponse({ ...PAIR_WITH_TESTS });
      }
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    setCodeField(/candidate solution/i, 'def solve():\n    return 42\n');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        (args) => args[0] === `/exercises/${PAIR_WITH_TESTS.id}`
          && (args[1] as RequestInit).method === 'PUT'
      );
      expect(put).toBeDefined();
      const body = JSON.parse((put![1] as RequestInit).body as string);
      expect(body.reference_solution).toBe('def solve():\n    return 42\n');
    });
  });

  it('posts the candidate solution to the debug endpoint and renders the result', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises/debug/hidden-tests'
          && opts?.method === 'POST') {
        return makeResponse({
          status: 'passed',
          exit_code: 0,
          stdout: 'ok\n',
          stderr: '',
          language: 'python',
        });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    // Module-less fixtures live in the "No module" bucket; the list is gated
    // until a module is chosen when the course has modules.
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    setCodeField(/candidate solution/i, 'def solve():\n    return 42\n');
    await user.click(screen.getByRole('button', { name: /^run hidden tests$/i }));

    await waitFor(() => {
      const debugCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises/debug/hidden-tests'
        && (args[1] as RequestInit).method === 'POST'
      );
      expect(debugCall).toBeDefined();
      const body = JSON.parse(debugCall![1].body as string);
      expect(body.candidate_solution).toBe('def solve():\n    return 42\n');
      expect(body.hidden_tests).toBe('assert solve() == 42');
      // Editing a saved exercise → its id rides along so the diagnostic mounts
      // that exercise's uploaded data files.
      expect(body.exercise_id).toBe(7);
    });
    const result = await screen.findByLabelText(/hidden tests result/i);
    expect(within(result).getByText('passed')).toBeInTheDocument();
    expect(within(result).getByText('0')).toBeInTheDocument();
  });

  it('reports what the test run cost against the exercise limits', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises/debug/hidden-tests' && opts?.method === 'POST') {
        return makeResponse({
          status: 'passed',
          exit_code: 0,
          stdout: 'ok\n',
          stderr: '',
          language: 'python',
          resources: {
            peak_mem_mb: 128.5,
            mem_limit_mb: 512,
            mem_pct: 25.1,
            duration_ms: 2400,
            timeout_s: 12,
            time_pct: 20.0,
            oom_killed: false,
            warnings: [],
          },
        });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    setCodeField(/candidate solution/i, 'def solve():\n    return 42\n');
    await user.click(screen.getByRole('button', { name: /^run hidden tests$/i }));

    const result = await screen.findByLabelText(/hidden tests result/i);
    // Both measurements, each against the limit it will be judged by.
    expect(within(result).getByText(/128.5 MB/)).toBeInTheDocument();
    expect(within(result).getByText(/512 MB/)).toBeInTheDocument();
    expect(within(result).getByText(/2.4 s/)).toBeInTheDocument();
    expect(within(result).getByText(/12 s/)).toBeInTheDocument();
  });

  it('warns when the run nearly exhausts a limit', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises/debug/hidden-tests' && opts?.method === 'POST') {
        return makeResponse({
          status: 'passed',
          exit_code: 0,
          stdout: '',
          stderr: '',
          language: 'python',
          resources: {
            peak_mem_mb: 500.0,
            mem_limit_mb: 512,
            mem_pct: 97.7,
            duration_ms: 1000,
            timeout_s: 12,
            time_pct: 8.3,
            oom_killed: false,
            warnings: ['Peak memory reached 97.7% of the 512 MB limit. Raise this exercise\'s memory limit.'],
          },
        });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    setCodeField(/candidate solution/i, 'x = 1');
    await user.click(screen.getByRole('button', { name: /^run hidden tests$/i }));

    const warning = await screen.findByRole('alert');
    expect(warning).toHaveTextContent(/97.7% of the 512 MB limit/);
  });

  it('renders the result unchanged when the backend reports no measurements', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises/debug/hidden-tests' && opts?.method === 'POST') {
        return makeResponse({
          status: 'passed', exit_code: 0, stdout: '', stderr: '', language: 'python',
        });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    setCodeField(/candidate solution/i, 'x = 1');
    await user.click(screen.getByRole('button', { name: /^run hidden tests$/i }));

    const result = await screen.findByLabelText(/hidden tests result/i);
    expect(within(result).getByText('passed')).toBeInTheDocument();
    expect(within(result).queryByText(/MB/)).not.toBeInTheDocument();
  });

  it('surfaces an error from the debug endpoint', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([PAIR_WITH_TESTS]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises/debug/hidden-tests'
          && opts?.method === 'POST') {
        return makeResponse({ detail: 'Exercise has no hidden tests configured.' }, false, 400);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    // Module-less fixtures live in the "No module" bucket; the list is gated
    // until a module is chosen when the course has modules.
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Tuple Drill'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    setCodeField(/candidate solution/i, 'whatever');
    await user.click(screen.getByRole('button', { name: /^run hidden tests$/i }));
    await waitFor(() => {
      expect(screen.getByText(/Exercise has no hidden tests configured/i)).toBeInTheDocument();
    });
  });
});

describe('ExerciseConfigView — broken-code answer-key fields', () => {
  const BROKEN_WITH_KEY = {
    id: 9,
    kind: 'broken_code',
    title: 'Off By One',
    description: 'sum_to(n) should sum 1..n.',
    manager_prompt: '## Intended behavior\nSum 1..n inclusive\n\n## The bug\nrange(n) stops at n-1\n\n## The fix\nUse range(1, n + 1)',
    topics: null,
    ta_topics: [],
    persona_names: null,
    mode: 'driver',
    focus: 'medium',
    starter_code: 'def sum_to(n):\n    return sum(range(n))\n',
    starter_code_language: 'python',
    allow_student_reset: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    slug: 'off-by-one',
    course_run_id: null,
    module_id: null,
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    objective_references: [],
    completion_criteria: null,
    hidden_tests: 'assert sum_to(3) == 6',
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('shows the answer-key fields plus a manager-prompt field and hides completion criteria', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=broken_code') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /broken code/i }));
    await user.click(screen.getByRole('button', { name: /broken code/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    expect(screen.getByPlaceholderText(/what the code is meant to do/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/specific defect/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/correct change that resolves/i)).toBeInTheDocument();
    // Manager-prompt (behavioural guidance) field is present on broken code too.
    expect(screen.getByPlaceholderText(/coaching guidance for the AI/i)).toBeInTheDocument();
    expect(screen.queryByText(/^Completion criteria$/)).not.toBeInTheDocument();
  });

  it('appends the manager prompt as a Manager guidance section on save', async () => {
    const user = userEvent.setup();
    const WITH_GUIDANCE = {
      ...BROKEN_WITH_KEY,
      id: 13,
      manager_prompt:
        '## Intended behavior\nSum 1..n inclusive\n\n## The bug\nrange(n) stops at n-1\n\n## The fix\nUse range(1, n + 1)\n\n## Manager guidance\nBe patient; let them trace it.',
    };
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=broken_code') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...WITH_GUIDANCE }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /broken code/i }));
    await user.click(screen.getByRole('button', { name: /broken code/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    await user.type(screen.getByLabelText(/title/i), 'Off By One');
    await user.type(screen.getByPlaceholderText(/what the code is meant to do/i), 'Sum 1..n inclusive');
    await user.type(screen.getByPlaceholderText(/specific defect/i), 'range(n) stops at n-1');
    await user.type(screen.getByPlaceholderText(/correct change that resolves/i), 'Use range(1, n + 1)');
    await user.type(screen.getByPlaceholderText(/coaching guidance for the AI/i), 'Be patient; let them trace it.');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.manager_prompt).toContain('## Manager guidance\nBe patient; let them trace it.');
    });
    // Five long user.type() runs over a form that re-renders on every keystroke
    // outgrow vitest's 5 s default on a loaded machine.
  }, 20000);

  it('composes the three answer-key fields into manager_prompt and nulls completion_criteria', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=broken_code') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...BROKEN_WITH_KEY, id: 12 }, true, 201);
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /broken code/i }));
    await user.click(screen.getByRole('button', { name: /broken code/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));

    await user.type(screen.getByLabelText(/title/i), 'Off By One');
    await user.type(screen.getByPlaceholderText(/what the code is meant to do/i), 'Sum 1..n inclusive');
    await user.type(screen.getByPlaceholderText(/specific defect/i), 'range(n) stops at n-1');
    await user.type(screen.getByPlaceholderText(/correct change that resolves/i), 'Use range(1, n + 1)');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find((args) =>
        args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(postCall).toBeDefined();
      const body = JSON.parse(postCall![1].body as string);
      expect(body.manager_prompt).toContain('## Intended behavior\nSum 1..n inclusive');
      expect(body.manager_prompt).toContain('## The bug\nrange(n) stops at n-1');
      expect(body.manager_prompt).toContain('## The fix\nUse range(1, n + 1)');
      expect(body.completion_criteria).toBeNull();
    });
    // Same reason as the test above: four long user.type() runs over a form that
    // re-renders on every keystroke outgrow vitest's 5 s default.
  }, 20000);

  it('parses an existing manager_prompt back into the three fields on edit', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=broken_code') return makeResponse([BROKEN_WITH_KEY]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /broken code/i }));
    await user.click(screen.getByRole('button', { name: /broken code/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Off By One'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);

    expect((screen.getByPlaceholderText(/what the code is meant to do/i) as HTMLTextAreaElement).value)
      .toBe('Sum 1..n inclusive');
    expect((screen.getByPlaceholderText(/specific defect/i) as HTMLTextAreaElement).value)
      .toBe('range(n) stops at n-1');
    expect((screen.getByPlaceholderText(/correct change that resolves/i) as HTMLTextAreaElement).value)
      .toBe('Use range(1, n + 1)');
    // No Manager guidance section in the stored key ⇒ the manager-prompt field is
    // empty, not the whole composed answer-key blob.
    expect((screen.getByPlaceholderText(/coaching guidance for the AI/i) as HTMLTextAreaElement).value)
      .toBe('');
  });

  it('parses an existing Manager guidance section back into the manager-prompt field on edit', async () => {
    const user = userEvent.setup();
    const WITH_GUIDANCE = {
      ...BROKEN_WITH_KEY,
      manager_prompt:
        BROKEN_WITH_KEY.manager_prompt + '\n\n## Manager guidance\nBe patient; let them trace it.',
    };
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=broken_code') return makeResponse([WITH_GUIDANCE]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /broken code/i }));
    await user.click(screen.getByRole('button', { name: /broken code/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Off By One'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);

    expect((screen.getByPlaceholderText(/coaching guidance for the AI/i) as HTMLTextAreaElement).value)
      .toBe('Be patient; let them trace it.');
    // The guidance must not bleed into the answer-key fields.
    expect((screen.getByPlaceholderText(/what the code is meant to do/i) as HTMLTextAreaElement).value)
      .toBe('Sum 1..n inclusive');
  });
});

describe('ExerciseConfigView — test exercise', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('confirming "Test exercise" creates a draft + session and opens the live view', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 99 });
      }
      if (url === '/exercises/99/test-sessions' && opts?.method === 'POST') {
        return makeResponse({ conv_id: 'pair-xyz', seq: 1, name: 'test_session_1', created_at: 't' });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'My Pair');

    await user.click(screen.getAllByRole('button', { name: /test exercise/i })[0]);
    await user.click(screen.getByRole('button', { name: /start test session/i }));

    await waitFor(() => {
      const draftCall = mockFetch.mock.calls.find(
        (a) => a[0] === '/exercises/test-draft' && (a[1] as RequestInit)?.method === 'POST',
      );
      expect(draftCall).toBeDefined();
      expect(JSON.parse((draftCall![1] as RequestInit).body as string)).toMatchObject({
        kind: 'pair_coding', title: 'My Pair', source_exercise_id: null,
      });
    });
    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith(
        'pair-coding',
        expect.objectContaining({ exerciseId: 99, convId: 'pair-xyz' }),
      ),
    );
  });

  it('passes the description into the test-session view so the About button appears', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=broken_code') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 99 });
      }
      if (url === '/exercises/99/test-sessions' && opts?.method === 'POST') {
        return makeResponse({ conv_id: 'broken-code-xyz', seq: 1, name: 'test_session_1', created_at: 't' });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /broken code/i }));
    await user.click(screen.getByRole('button', { name: /broken code/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Off By One');
    await user.type(screen.getByLabelText(/^description/i), 'sum_to(n) should sum 1..n.');

    await user.click(screen.getAllByRole('button', { name: /test exercise/i })[0]);
    await user.click(screen.getByRole('button', { name: /start test session/i }));

    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith(
        'broken-code',
        expect.objectContaining({
          exercise: expect.objectContaining({ description: 'sum_to(n) should sum 1..n.' }),
        }),
      ),
    );
  });

  it('card "Test" button tests the saved exercise without opening the form first', async () => {
    const user = userEvent.setup();
    const SAVED = {
      id: 7, kind: 'pair_coding', title: 'Saved Pair', status: 'draft',
      mode: 'driver', focus: 'medium', ta_topics: [], allow_student_reset: true,
      created_at: 't', updated_at: 't',
    };
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([SAVED]);
      if (url === '/exercises/7/test-sessions') return makeResponse([]);
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 99 });
      }
      if (url === '/exercises/99/test-sessions' && opts?.method === 'POST') {
        return makeResponse({ conv_id: 'pair-abc', seq: 1, name: 'test_session_1', created_at: 't' });
      }
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByText('Saved Pair'));

    await user.click(screen.getByRole('button', { name: /^test$/i }));

    await waitFor(() => {
      const draftCall = mockFetch.mock.calls.find(
        (a) => a[0] === '/exercises/test-draft' && (a[1] as RequestInit)?.method === 'POST',
      );
      expect(draftCall).toBeDefined();
      // Tests the SAVED row: source_exercise_id is the card's id.
      expect(JSON.parse((draftCall![1] as RequestInit).body as string)).toMatchObject({
        kind: 'pair_coding', title: 'Saved Pair', source_exercise_id: 7,
      });
    });
    await waitFor(() =>
      expect(mockNavigate).toHaveBeenCalledWith(
        'pair-coding',
        expect.objectContaining({ exerciseId: 99, convId: 'pair-abc' }),
      ),
    );
  });
});

describe('ExerciseConfigView — Draft with AI', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  const PAIR_DRAFT = {
    title: 'AI Pair Title',
    description: 'Count occurrences of each item.',
    mode: 'navigator',
    focus: 'high',
    starter_code: 'def count(items):\n    pass\n',
    starter_code_language: 'python',
    manager_prompt: 'Watch dict.get misuse.',
    completion_criteria: 'Counts are correct.',
    hidden_tests: 'assert count([]) == {}',
  };

  function installDraftBackend(draftResponse: unknown = PAIR_DRAFT) {
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises/draft' && opts?.method === 'POST') return makeResponse(draftResponse);
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
  }

  async function openPairCreateForm(user: ReturnType<typeof userEvent.setup>) {
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
  }

  it('does not offer "Draft with AI" when editing an existing exercise', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=pair_coding') {
        return makeResponse([{ id: 5, kind: 'pair_coding', title: 'Existing', status: 'draft', ta_topics: [], allow_student_reset: true, created_at: 't', updated_at: 't' }]);
      }
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText('Existing'));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
    await waitFor(() => screen.getAllByRole('button', { name: /save/i })[0]);
    expect(screen.queryByRole('button', { name: /draft with ai/i })).not.toBeInTheDocument();
  });

  it('drafts via POST /exercises/draft and populates the form', async () => {
    const user = userEvent.setup();
    installDraftBackend();
    await openPairCreateForm(user);

    await user.click(screen.getByRole('button', { name: /draft with ai/i }));
    const dialog = await screen.findByRole('dialog', { name: 'Draft exercise with AI' });
    // Select the targeted objective inside the modal's own picker.
    await user.click(await within(dialog).findByRole('button', { name: /tuples \(1\)/i }));
    await user.click(within(dialog).getByRole('checkbox', { name: /tuple mutability/i }));
    await user.type(within(dialog).getByLabelText('Subject hint'), 'bioinformatics');
    await user.click(within(dialog).getByRole('button', { name: 'Draft' }));

    // The draft request carries kind + targeted objective + subject.
    await waitFor(() => {
      const call = mockFetch.mock.calls.find(
        (a) => a[0] === '/exercises/draft' && (a[1] as RequestInit)?.method === 'POST',
      );
      expect(call).toBeDefined();
      const body = JSON.parse((call![1] as RequestInit).body as string);
      expect(body).toMatchObject({
        kind: 'pair_coding',
        objective_slugs: ['tuple-mutability'],
        subject: 'bioinformatics',
      });
    });

    // The modal closes and the form is populated from the draft.
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Draft exercise with AI' })).not.toBeInTheDocument(),
    );
    expect(screen.getByLabelText(/title/i)).toHaveValue('AI Pair Title');
    expect(screen.getByText(/Count occurrences/)).toBeInTheDocument();
  });

  it('surfaces an error and keeps the modal open when drafting fails', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises/draft' && opts?.method === 'POST') return makeResponse({}, false, 502);
      if (url === '/exercises?kind=ta_office_hours') return makeResponse([]);
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      return makeResponse([]);
    });
    await openPairCreateForm(user);
    await user.click(screen.getByRole('button', { name: /draft with ai/i }));
    const dialog = await screen.findByRole('dialog', { name: 'Draft exercise with AI' });
    await user.click(await within(dialog).findByRole('button', { name: /tuples \(1\)/i }));
    await user.click(within(dialog).getByRole('checkbox', { name: /tuple mutability/i }));
    await user.click(within(dialog).getByRole('button', { name: 'Draft' }));

    await waitFor(() => expect(within(dialog).getByText(/drafting failed \(502\)/i)).toBeInTheDocument());
    expect(screen.getByRole('dialog', { name: 'Draft exercise with AI' })).toBeInTheDocument();
  });
});

describe('ExerciseConfigView — module filter', () => {
  // Course run with two modules; exercises spread across a module and the
  // "no module" bucket so the filter has something to narrow.
  const FILTER_RUN = { id: 10, slug: 'intro-python-spring-2027', title: 'Intro Python Spring 2027' };
  const FILTER_DETAIL = {
    run: FILTER_RUN,
    sections: [{ id: 1, language: 'python' }],
    modules: [
      { id: 20, course_run_id: 10, section_id: 1, slug: 'tuples', title: 'Tuples', language: null },
      { id: 21, course_run_id: 10, section_id: 1, slug: 'lists', title: 'Lists', language: null },
    ],
    objectives: [],
  };
  const FILTER_EXERCISES = [
    { id: 1, kind: 'ta_office_hours', title: 'Tuples Exercise', ta_topics: [], status: 'available',
      module_id: 20, course_run_id: 10, objective_references: [],
      created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' },
    { id: 2, kind: 'ta_office_hours', title: 'Lists Exercise', ta_topics: [], status: 'draft',
      module_id: 21, course_run_id: 10, objective_references: [],
      created_at: '2026-01-02T00:00:00Z', updated_at: '2026-01-02T00:00:00Z' },
    { id: 3, kind: 'ta_office_hours', title: 'Orphan Exercise', ta_topics: [], status: 'draft',
      module_id: null, course_run_id: null, objective_references: [],
      created_at: '2026-01-03T00:00:00Z', updated_at: '2026-01-03T00:00:00Z' },
  ];

  function mockWithModules() {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(FILTER_EXERCISES);
      if (url === '/courses') return makeResponse([FILTER_RUN]);
      if (url === `/courses/${FILTER_RUN.slug}`) return makeResponse(FILTER_DETAIL);
      if (url === `/courses/${FILTER_RUN.slug}/coverage`) return makeResponse({ objectives: [] });
      return makeResponse([]);
    });
  }

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('hides the exercise list until a module is chosen when the course has modules', async () => {
    mockWithModules();
    await renderView();
    // The module dropdown appears once course modules load.
    await waitFor(() => expect(screen.getByLabelText(/filter by module/i)).toBeInTheDocument());
    // No exercise is shown yet; a prompt asks the manager to pick a module.
    expect(screen.queryByText('Tuples Exercise')).not.toBeInTheDocument();
    expect(screen.getByText(/select a module to see/i)).toBeInTheDocument();
  });

  it('filters the list to the exercises of the selected module', async () => {
    const user = userEvent.setup();
    mockWithModules();
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/filter by module/i)).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
    expect(screen.getByText('Tuples Exercise')).toBeInTheDocument();
    expect(screen.queryByText('Lists Exercise')).not.toBeInTheDocument();
    expect(screen.queryByText('Orphan Exercise')).not.toBeInTheDocument();
  });

  it('shows module-less exercises when "No module" is selected', async () => {
    const user = userEvent.setup();
    mockWithModules();
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/filter by module/i)).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText(/filter by module/i), 'unassigned');
    expect(screen.getByText('Orphan Exercise')).toBeInTheDocument();
    expect(screen.queryByText('Tuples Exercise')).not.toBeInTheDocument();
  });

  it('prefills the create form with the module chosen in the filter', async () => {
    const user = userEvent.setup();
    mockWithModules();
    await renderView();
    await waitFor(() => expect(screen.getByLabelText(/filter by module/i)).toBeInTheDocument());
    await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    // The form's own Module select should open pre-set to the filtered module.
    await waitFor(() => expect((screen.getByLabelText('Module') as HTMLSelectElement).value).toBe('20'));
    expect((screen.getByLabelText('Course run') as HTMLSelectElement).value).toBe('10');
  });

  it('shows all exercises with no filter when the course has no modules', async () => {
    // Only the exercises call is mocked; course loading degrades to no modules.
    mockFetch.mockReturnValueOnce(makeResponse(FILTER_EXERCISES));
    await renderView();
    await waitFor(() => expect(screen.getByText('Tuples Exercise')).toBeInTheDocument());
    expect(screen.getByText('Lists Exercise')).toBeInTheDocument();
    expect(screen.getByText('Orphan Exercise')).toBeInTheDocument();
    expect(screen.queryByLabelText(/filter by module/i)).not.toBeInTheDocument();
  });
});

describe('ExerciseConfigView — section filter', () => {
  // Two sections, each with two modules whose positions restart at 0 — the
  // shape a manager building a second section works in every day.
  const RUN = { id: 10, slug: 'intro-python-spring-2027', title: 'Intro Python Spring 2027' };
  const DETAIL = {
    run: RUN,
    sections: [
      { id: 1, slug: 'python', title: 'Python', position: 0, language: 'python' },
      { id: 2, slug: 'bash', title: 'Bash', position: 1, language: 'bash' },
    ],
    // Backend order: section-first.
    modules: [
      { id: 20, course_run_id: 10, section_id: 1, slug: 'python-1', title: 'Python 1', position: 0, language: null },
      { id: 21, course_run_id: 10, section_id: 1, slug: 'python-2', title: 'Python 2', position: 1, language: null },
      { id: 22, course_run_id: 10, section_id: 2, slug: 'bash-1', title: 'Bash 1', position: 0, language: null },
      { id: 23, course_run_id: 10, section_id: 2, slug: 'bash-2', title: 'Bash 2', position: 1, language: null },
    ],
    objectives: [],
  };
  const EXERCISES = [
    { id: 1, kind: 'ta_office_hours', title: 'Python 1 Exercise', ta_topics: [], status: 'available',
      module_id: 20, course_run_id: 10, objective_references: [],
      created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z' },
    { id: 2, kind: 'ta_office_hours', title: 'Bash 1 Exercise', ta_topics: [], status: 'available',
      module_id: 22, course_run_id: 10, objective_references: [],
      created_at: '2026-01-02T00:00:00Z', updated_at: '2026-01-02T00:00:00Z' },
  ];

  function mockCourse() {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(EXERCISES);
      if (url === '/courses') return makeResponse([RUN]);
      if (url === `/courses/${RUN.slug}`) return makeResponse(DETAIL);
      if (url === `/courses/${RUN.slug}/coverage`) return makeResponse({ objectives: [] });
      return makeResponse([]);
    });
  }

  const moduleOptions = () =>
    Array.from((screen.getByLabelText(/filter by module/i) as HTMLSelectElement).options).map(
      (o) => o.text,
    );

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('lists every section and shows all modules until a section is picked', async () => {
    mockCourse();
    await renderView();
    const sectionSelect = (await screen.findByLabelText(/filter by section/i)) as HTMLSelectElement;

    expect(Array.from(sectionSelect.options).map((o) => o.text)).toEqual([
      'All sections',
      'Python',
      'Bash',
    ]);
    expect(sectionSelect.value).toBe('all');
    expect(moduleOptions()).toEqual([
      '— Select a module —',
      'Python 1',
      'Python 2',
      'Bash 1',
      'Bash 2',
      'No module',
    ]);
  });

  it('narrows the module dropdown to the chosen section', async () => {
    const user = userEvent.setup();
    mockCourse();
    await renderView();
    await screen.findByLabelText(/filter by section/i);

    await user.selectOptions(screen.getByLabelText(/filter by section/i), '2');

    expect(moduleOptions()).toEqual(['— Select a module —', 'Bash 1', 'Bash 2', 'No module']);
  });

  it('clears a module selection that falls outside the newly chosen section', async () => {
    const user = userEvent.setup();
    mockCourse();
    await renderView();
    await screen.findByLabelText(/filter by section/i);

    await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
    expect(screen.getByText('Python 1 Exercise')).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/filter by section/i), '2');

    expect((screen.getByLabelText(/filter by module/i) as HTMLSelectElement).value).toBe('');
    expect(screen.queryByText('Python 1 Exercise')).not.toBeInTheDocument();
  });

  it('keeps a module selection that belongs to the newly chosen section', async () => {
    const user = userEvent.setup();
    mockCourse();
    await renderView();
    await screen.findByLabelText(/filter by section/i);

    await user.selectOptions(screen.getByLabelText(/filter by module/i), '22');
    await user.selectOptions(screen.getByLabelText(/filter by section/i), '2');

    expect((screen.getByLabelText(/filter by module/i) as HTMLSelectElement).value).toBe('22');
    expect(screen.getByText('Bash 1 Exercise')).toBeInTheDocument();
  });

  it('restores the section chosen on a previous visit', async () => {
    const user = userEvent.setup();
    mockCourse();
    await renderView();
    await screen.findByLabelText(/filter by section/i);
    await user.selectOptions(screen.getByLabelText(/filter by section/i), '2');

    // Remount as if the manager navigated away and came back.
    cleanup();
    mockCourse();
    await renderView();

    const sectionSelect = (await screen.findByLabelText(/filter by section/i)) as HTMLSelectElement;
    expect(sectionSelect.value).toBe('2');
    expect(moduleOptions()).toEqual(['— Select a module —', 'Bash 1', 'Bash 2', 'No module']);
  });

  it('falls back to all sections when the remembered one is gone from the run', async () => {
    localStorage.setItem(
      'mira:exercise-config-filter',
      JSON.stringify({ courseRunId: '10', moduleId: '', sectionId: '99' }),
    );
    mockCourse();
    await renderView();

    const sectionSelect = (await screen.findByLabelText(/filter by section/i)) as HTMLSelectElement;
    expect(sectionSelect.value).toBe('all');
    expect(moduleOptions()).toHaveLength(6);
  });

  it('hides the section dropdown when the run has only one section', async () => {
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(EXERCISES);
      if (url === '/courses') return makeResponse([RUN]);
      if (url === `/courses/${RUN.slug}`) {
        return makeResponse({ ...DETAIL, sections: [DETAIL.sections[0]] });
      }
      if (url === `/courses/${RUN.slug}/coverage`) return makeResponse({ objectives: [] });
      return makeResponse([]);
    });
    await renderView();

    await waitFor(() => expect(screen.getByLabelText(/filter by module/i)).toBeInTheDocument());
    expect(screen.queryByLabelText(/filter by section/i)).not.toBeInTheDocument();
  });
});

describe('ExerciseConfigView — unsaved-changes stash', () => {
  const STASH_PREFIX = 'mira:exercise-config-stash:v4';
  const entryKey = (key: string) => `${STASH_PREFIX}:entry:${key}`;
  const activeKey = `${STASH_PREFIX}:active`;

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  // A complete ta_office_hours form snapshot (editing exercise 1) with a
  // distinctive title so restore/clobber can be asserted via the Title input.
  function taSnapshot(title: string) {
    return {
      activeTab: 'ta_office_hours',
      editingId: 1,
      testDraftId: null,
      taForm: {
        title,
        ta_topics: [{ uid: 'lists', question: 'Q?', objective_references: [], expected_answers: [''] }],
        manager_prompt: 'STASHED PROMPT',
        allow_student_reset: true,
      },
      pairForm: {
        title: '', description: '', manager_prompt: '', intended_behavior: '', the_bug: '', the_fix: '',
        mode: 'driver', focus: 'medium', starter_code: '', starter_code_language: 'python',
        before_script: '', run_mem_limit_mb: '', run_timeout_s: '', allow_student_reset: true,
      },
      metaForm: {
        slug: '', course_run_id: '', module_id: '', status: 'draft', available_from: '',
        available_until: '', archived_at: '', objective_references: [], completion_criterion_uids: [],
        completion_criteria: '', hidden_tests: '',
      },
      predictionItems: [],
    };
  }

  function seedEntry(key: string, entry: { snapshot: ReturnType<typeof taSnapshot>; savedAt: string; baseUpdatedAt: string | null }) {
    localStorage.setItem(entryKey(key), JSON.stringify(entry));
  }

  function readEntry(key: string): { snapshot: ReturnType<typeof taSnapshot> } | undefined {
    const raw = localStorage.getItem(entryKey(key));
    return raw ? JSON.parse(raw) : undefined;
  }

  it('offers to restore an unsaved stash when reopening an exercise, and applies it on Restore', async () => {
    seedEntry('1', { snapshot: taSnapshot('STASHED TITLE'), savedAt: '2026-07-23T10:00:00Z', baseUpdatedAt: '2026-01-01T00:00:00Z' });
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    // No active pointer, so the form does not auto-open — open it via Edit.
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    // Banner is offered; the server copy is shown until the manager chooses.
    expect(screen.getByTestId('stash-restore')).toBeInTheDocument();
    expect((screen.getByLabelText(/title/i) as HTMLInputElement).value).toBe('Intro Python');
    // Loading the server copy must not clobber the stash it is offering.
    expect(readEntry('1')!.snapshot.taForm.title).toBe('STASHED TITLE');
    await user.click(screen.getByRole('button', { name: /restore/i }));
    expect((screen.getByLabelText(/title/i) as HTMLInputElement).value).toBe('STASHED TITLE');
    expect(screen.queryByTestId('stash-restore')).toBeNull();
  });

  it('discards the stash and keeps the server copy on Discard', async () => {
    seedEntry('1', { snapshot: taSnapshot('STASHED TITLE'), savedAt: '2026-07-23T10:00:00Z', baseUpdatedAt: '2026-01-01T00:00:00Z' });
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    await user.click(screen.getByRole('button', { name: /discard/i }));
    expect(screen.queryByTestId('stash-restore')).toBeNull();
    expect((screen.getByLabelText(/title/i) as HTMLInputElement).value).toBe('Intro Python');
    // The discarded content is gone; any stash now tracks the live server copy.
    expect(readEntry('1')?.snapshot.taForm.title ?? 'Intro Python').toBe('Intro Python');
  });

  it('auto-restores the active form on remount without showing the banner', async () => {
    seedEntry('1', { snapshot: taSnapshot('RESTORED ON MOUNT'), savedAt: '2026-07-23T10:00:00Z', baseUpdatedAt: '2026-01-01T00:00:00Z' });
    localStorage.setItem(activeKey, '1');
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => expect((screen.getByLabelText(/title/i) as HTMLInputElement).value).toBe('RESTORED ON MOUNT'));
    expect(screen.queryByTestId('stash-restore')).toBeNull();
  });

  it('does not clobber another exercise stash while editing one', async () => {
    seedEntry('2', { snapshot: { ...taSnapshot('EX2 STASH'), editingId: 2 }, savedAt: '2026-07-23T10:00:00Z', baseUpdatedAt: '2026-01-02T00:00:00Z' });
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]); // exercise 1
    const title = screen.getByLabelText(/title/i);
    await user.clear(title);
    await user.type(title, 'X');
    await waitFor(() => expect(readEntry('1')).toBeDefined());
    // Exercise 2's stash is untouched.
    expect(readEntry('2')!.snapshot.taForm.title).toBe('EX2 STASH');
  });

  it('clears the stash after a successful save', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES));
    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getAllByRole('button', { name: /edit/i })[0]);
    await user.type(screen.getByLabelText(/title/i), ' Z');
    await waitFor(() => expect(readEntry('1')).toBeDefined());
    mockFetch.mockReturnValueOnce(makeResponse({ active_count: 0 })); // session-count
    mockFetch.mockReturnValueOnce(makeResponse({ ...EXERCISES[0] })); // PUT
    mockFetch.mockReturnValueOnce(makeResponse(EXERCISES)); // refetch list
    await user.click(screen.getAllByRole('button', { name: /^save$/i })[0]);
    await waitFor(() => expect(readEntry('1')).toBeUndefined());
  });

  // The stash is the manager's protection against an idle logout or a reload
  // mid-authoring, so anything they typed has to be in it. These fields live
  // outside taForm/pairForm/metaForm and were the ones it missed.
  describe('covers every authored field', () => {
    function stubKind(kind: string, extra?: (url: string, opts?: RequestInit) => unknown) {
      mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
        const hit = extra?.(url, opts);
        if (hit) return hit;
        if (url === `/exercises?kind=${kind}`) return makeResponse([]);
        if (url === '/courses') return makeResponse([COURSE_RUN]);
        if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
        return makeResponse([]);
      });
    }

    async function openNewForm(user: ReturnType<typeof userEvent.setup>, tab: RegExp) {
      await renderView();
      await waitFor(() => screen.getByRole('button', { name: tab }));
      await user.click(screen.getByRole('button', { name: tab }));
      await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
      await user.click(screen.getByRole('button', { name: /new exercise/i }));
    }

    it('stashes the ai_assisted_dev contract, points, checks and candidate tool', async () => {
      const user = userEvent.setup();
      stubKind('ai_assisted_dev');
      await openNewForm(user, /ai-assisted dev/i);

      await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
      await user.clear(screen.getByLabelText(/submission limit/i));
      await user.type(screen.getByLabelText(/submission limit/i), '5');
      await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank lines?');
      await user.type(screen.getByLabelText(/decision point 1 hint/i), 'Look at the edges.');
      await user.type(screen.getByLabelText(/check 1 label/i), 'empty file');
      setCodeField(/check 1 code/i, 'seqstat empty.fa');
      setCodeField(/candidate tool/i, 'import sys\nprint(sys.argv[1])\n');

      await waitFor(() => {
        const snapshot = readEntry('new')!.snapshot as unknown as Record<string, unknown>;
        expect(snapshot.aidevContract).toBe('seqstat <file>');
        expect(snapshot.aidevSubmissionLimit).toBe('5');
        expect(snapshot.decisionPoints).toMatchObject([
          { text: 'Blank lines?', hint: 'Look at the edges.' },
        ]);
        expect(snapshot.hiddenChecks).toMatchObject([
          { label: 'empty file', code: 'seqstat empty.fa' },
        ]);
        expect(snapshot.aidevCandidate).toBe('import sys\nprint(sys.argv[1])\n');
      });
    });

    it('stashes the hidden-tests candidate solution', async () => {
      const user = userEvent.setup();
      stubKind('pair_coding');
      await openNewForm(user, /pair coding/i);
      setCodeField(/hidden tests/i, 'assert solve() == 42');
      setCodeField(/candidate solution/i, 'def solve():\n    return 42\n');

      await waitFor(() => {
        const snapshot = readEntry('new')!.snapshot as unknown as Record<string, unknown>;
        expect(snapshot.hiddenTestsCandidate).toBe('def solve():\n    return 42\n');
      });
    });

    // The idle-logout case: the manager comes back to a remounted view with no
    // form open, and the active stash has to bring the whole thing back — not
    // just the fields the snapshot happened to cover.
    it('restores every stashed field on remount', async () => {
      const snapshot = {
        activeTab: 'ai_assisted_dev',
        editingId: null,
        testDraftId: null,
        taForm: {
          title: '', ta_topics: [], manager_prompt: '', allow_student_reset: true,
        },
        pairForm: {
          title: 'Seq stats', description: '', manager_prompt: '', intended_behavior: '',
          the_bug: '', the_fix: '', mode: 'cli', focus: '', starter_code: '',
          starter_code_language: 'bash', before_script: '', run_mem_limit_mb: '',
          runner_image_id: '', run_timeout_s: '', allow_student_reset: true,
        },
        metaForm: {
          slug: '', course_run_id: '', module_id: '', status: 'draft', available_from: '',
          available_until: '', archived_at: '', objective_references: [],
          completion_criterion_uids: [], completion_criteria: '', hidden_tests: '',
        },
        predictionItems: [],
        aidevContract: 'seqstat <file>',
        aidevSubmissionLimit: '5',
        decisionPoints: [{ uid: 'd1', text: 'Blank lines?', hint: 'Look at the edges.' }],
        hiddenChecks: [{ uid: 'c1', label: 'empty file', code: 'seqstat empty.fa' }],
        hiddenTestsCandidate: '',
        aidevCandidate: 'import sys\nprint(sys.argv[1])\n',
      };
      localStorage.setItem(entryKey('new'), JSON.stringify({
        snapshot, savedAt: '2026-08-10T10:00:00Z', baseUpdatedAt: null,
      }));
      localStorage.setItem(activeKey, 'new');
      stubKind('ai_assisted_dev');
      await renderView();

      await waitFor(() => {
        expect((screen.getByPlaceholderText(/seqstat <file>/i) as HTMLInputElement).value)
          .toBe('seqstat <file>');
      });
      expect((screen.getByLabelText(/submission limit/i) as HTMLInputElement).value).toBe('5');
      expect((screen.getByPlaceholderText(/what happens when a line is blank/i) as HTMLInputElement).value)
        .toBe('Blank lines?');
      expect((screen.getByLabelText(/decision point 1 hint/i) as HTMLInputElement).value)
        .toBe('Look at the edges.');
      expect((screen.getByLabelText(/check 1 label/i) as HTMLInputElement).value).toBe('empty file');
      expect(readCodeField(/check 1 code/i)).toBe('seqstat empty.fa');
      expect(readCodeField(/candidate tool/i)).toBe('import sys\nprint(sys.argv[1])\n');
      expect(screen.queryByTestId('stash-restore')).toBeNull();
    });

    // The banner path (reopening an exercise with an unresolved stash) restores
    // the same fields as the remount path — they used to diverge, so a restored
    // aidev form silently kept the server's checks instead of the stashed ones.
    it('applies the stashed aidev fields when the restore banner is accepted', async () => {
      const saved = {
        id: 51,
        kind: 'ai_assisted_dev',
        title: 'Seq stats',
        description: null,
        manager_prompt: null,
        topics: null,
        ta_topics: [],
        persona_names: null,
        mode: 'cli',
        focus: null,
        starter_code: null,
        starter_code_language: 'bash',
        allow_student_reset: true,
        created_at: '2026-01-01T00:00:00Z',
        updated_at: '2026-01-01T00:00:00Z',
        slug: 'seq-stats',
        course_run_id: null,
        module_id: null,
        status: 'available',
        available_from: null,
        available_until: null,
        archived_at: null,
        objective_references: [],
        completion_criteria: null,
        invocation_contract: 'seqstat <file>',
        decision_points: [{ point_uid: 'p1', text: 'SERVER POINT', hint: '' }],
        hidden_checks: [{ check_uid: 'c1', label: 'server check', code: 'seqstat a.fa' }],
        submission_limit: 3,
        reference_solution: 'SERVER TOOL',
      };
      localStorage.setItem(entryKey('51'), JSON.stringify({
        snapshot: {
          activeTab: 'ai_assisted_dev',
          editingId: 51,
          testDraftId: null,
          taForm: { title: '', ta_topics: [], manager_prompt: '', allow_student_reset: true },
          pairForm: {
            title: 'Seq stats', description: '', manager_prompt: '', intended_behavior: '',
            the_bug: '', the_fix: '', mode: 'cli', focus: '', starter_code: '',
            starter_code_language: 'bash', before_script: '', run_mem_limit_mb: '',
            runner_image_id: '', run_timeout_s: '', allow_student_reset: true,
          },
          metaForm: {
            slug: '', course_run_id: '', module_id: '', status: 'draft', available_from: '',
            available_until: '', archived_at: '', objective_references: [],
            completion_criterion_uids: [], completion_criteria: '', hidden_tests: '',
          },
          predictionItems: [],
          aidevContract: 'seqstat <file> --min-length N',
          aidevSubmissionLimit: '0',
          decisionPoints: [{ uid: 'd1', point_uid: 'p1', text: 'STASHED POINT', hint: '' }],
          hiddenChecks: [{ uid: 'c1', check_uid: 'c1', label: 'stashed check', code: 'seqstat b.fa' }],
          hiddenTestsCandidate: '',
          aidevCandidate: 'STASHED TOOL',
        },
        savedAt: '2026-08-10T10:00:00Z',
        baseUpdatedAt: '2026-01-01T00:00:00Z',
      }));
      const user = userEvent.setup();
      stubKind('ai_assisted_dev', (url) =>
        url === '/exercises?kind=ai_assisted_dev' ? makeResponse([saved]) : undefined);
      await renderView();
      await waitFor(() => screen.getByRole('button', { name: /ai-assisted dev/i }));
      await user.click(screen.getByRole('button', { name: /ai-assisted dev/i }));
      await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
      await waitFor(() => screen.getByText('Seq stats'));
      await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);

      // The server copy is shown until the manager chooses.
      expect(screen.getByTestId('stash-restore')).toBeInTheDocument();
      expect(readCodeField(/candidate tool/i)).toBe('SERVER TOOL');
      await user.click(screen.getByRole('button', { name: /restore/i }));

      expect((screen.getByPlaceholderText(/seqstat <file>/i) as HTMLInputElement).value)
        .toBe('seqstat <file> --min-length N');
      expect((screen.getByLabelText(/submission limit/i) as HTMLInputElement).value).toBe('0');
      expect((screen.getByPlaceholderText(/what happens when a line is blank/i) as HTMLInputElement).value)
        .toBe('STASHED POINT');
      expect((screen.getByLabelText(/check 1 label/i) as HTMLInputElement).value).toBe('stashed check');
      expect(readCodeField(/check 1 code/i)).toBe('seqstat b.fa');
      expect(readCodeField(/candidate tool/i)).toBe('STASHED TOOL');
    });
  });
});

// The objectives reference panel, docked beside the exercise list. It answers
// "what shape of exercise should target this gap?" at the point the kind is
// chosen — the tab bar — which is before any form exists.
describe('ExerciseConfigView — objectives reference panel', () => {
  const PANEL_COVERAGE = {
    objectives: [
      {
        objective: TUPLE_OBJECTIVE,
        covered: false,
        practice_excluded: false,
        status: 'needs_attention',
        targeting_exercises: [],
        criteria: [
          { criterion_uid: 'crit-type', label: 'Identify tuple type', position: 0, verb: 'identifies_locates' },
          { criterion_uid: 'crit-write', label: 'Write a tuple literal', position: 1, verb: 'writes_implements' },
        ],
      },
      {
        objective: { ...TUPLE_OBJECTIVE, id: 31, module_id: 21, slug: 'list-append', label: 'List append' },
        covered: false,
        practice_excluded: false,
        status: 'needs_attention',
        targeting_exercises: [],
        criteria: [{ criterion_uid: 'crit-append', label: 'Append to a list', position: 0, verb: 'writes_implements' }],
      },
    ],
  };
  const TWO_MODULE_DETAIL = {
    ...COURSE_DETAIL,
    modules: [
      { id: 20, course_run_id: 10, slug: 'tuples', title: 'Tuples' },
      { id: 21, course_run_id: 10, slug: 'lists', title: 'Lists' },
    ],
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockFetch.mockImplementation((url: string) => {
      if (String(url).startsWith('/exercises?kind=')) return makeResponse(EXERCISES);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(TWO_MODULE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(PANEL_COVERAGE);
      return makeResponse([]);
    });
  });

  async function openPanel() {
    const user = userEvent.setup();
    await renderView();
    await waitFor(() => screen.getByLabelText(/filter by module/i));
    await user.click(screen.getByRole('button', { name: /^objectives/i }));
    return user;
  }

  it('starts collapsed to a rail and opens on click', async () => {
    const user = userEvent.setup();
    await renderView();
    await waitFor(() => screen.getByLabelText(/filter by module/i));
    expect(screen.queryByTestId('objectives-ref-summary')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^objectives/i }));
    expect(screen.getByLabelText('Objectives reference')).toBeInTheDocument();
  });

  it('asks for a module until one is selected, then shows only that module', async () => {
    const user = await openPanel();
    // Scoped to the panel: the filter dropdown has a "— Select a module —" option too.
    expect(within(screen.getByLabelText('Objectives reference')).getByText(/Select a module/))
      .toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
    await waitFor(() => expect(screen.getByText('Tuple mutability')).toBeInTheDocument());
    expect(screen.getByText('Identify tuple type')).toBeInTheDocument();
    // An objective from another module stays out of view.
    expect(screen.queryByText('List append')).not.toBeInTheDocument();
  });

  it('flags criteria the active tab cannot grade, and clears them on a tab that can', async () => {
    const user = await openPanel();
    await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
    await waitFor(() => screen.getByText('Write a tuple literal'));
    // TA office hours is talk-only, so a writes/implements criterion is unreachable.
    expect(within(screen.getByTestId('criterion-ref-crit-write')).getByText(/not gradable here/i))
      .toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Broken Code' }));
    await waitFor(() => expect(screen.queryByText(/not gradable here/i)).not.toBeInTheDocument());
  });

  it('stays open while an exercise form is showing', async () => {
    const user = await openPanel();
    await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
    await waitFor(() => screen.getByText('Tuple mutability'));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    expect(screen.getByRole('heading', { name: /new exercise/i })).toBeInTheDocument();
    expect(screen.getByText('Identify tuple type')).toBeInTheDocument();
  });

  it('remembers that the panel was left open', async () => {
    const user = await openPanel();
    expect(screen.getByLabelText('Objectives reference')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^objectives/i }));
    expect(screen.queryByTestId('objectives-ref-summary')).not.toBeInTheDocument();
    expect(localStorage.getItem('mira_objectives_panel_open')).toBe('0');
  });

  // Targeting is exactly what a save changes, so a panel that only reloads on a
  // page load misreports every objective the author has just covered — and an
  // author writing several exercises in one sitting is the case this panel is for.
  describe('refreshing targeting after a mutation', () => {
    // Coverage answers "untargeted" until the exercise is saved, "targeted" after.
    function stubCoverageFlip(mutation: (url: string, opts?: RequestInit) => boolean) {
      let saved = false;
      mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
        if (mutation(String(url), opts)) {
          saved = true;
          return makeResponse({ id: 99 });
        }
        // Module 20, so the list filter the panel follows still shows them.
        if (String(url).startsWith('/exercises?kind='))
          return makeResponse(EXERCISES.map((e) => ({ ...e, module_id: 20 })));
        if (url === '/courses') return makeResponse([COURSE_RUN]);
        if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(TWO_MODULE_DETAIL);
        if (url === `/courses/${COURSE_RUN.slug}/coverage`) {
          if (!saved) return makeResponse(PANEL_COVERAGE);
          return makeResponse({
            objectives: PANEL_COVERAGE.objectives.map((o) => ({
              ...o,
              covered: true,
              untargeted_criteria: [],
            })),
          });
        }
        return makeResponse([]);
      });
    }

    it('re-reads coverage after an exercise is saved', async () => {
      stubCoverageFlip((url, opts) => url === '/exercises' && opts?.method === 'POST');
      const user = userEvent.setup();
      await renderView();
      await waitFor(() => screen.getByLabelText(/filter by module/i));
      await user.click(screen.getByRole('button', { name: /^objectives/i }));
      await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
      await waitFor(() => screen.getByTestId('objectives-ref-summary'));
      expect(screen.getByTestId('objectives-ref-summary')).toHaveTextContent('0 of 2 criteria targeted');

      await user.click(screen.getByRole('button', { name: /new exercise/i }));
      await user.type(screen.getByLabelText(/title/i), 'Tuple drill');
      await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

      await waitFor(() =>
        expect(screen.getByTestId('objectives-ref-summary')).toHaveTextContent('2 of 2 criteria targeted'),
      );
    });

    it('re-reads coverage after an exercise is deleted', async () => {
      stubCoverageFlip((url, opts) => url === '/exercises/1' && opts?.method === 'DELETE');
      const user = userEvent.setup();
      await renderView();
      await waitFor(() => screen.getByLabelText(/filter by module/i));
      await user.click(screen.getByRole('button', { name: /^objectives/i }));
      await user.selectOptions(screen.getByLabelText(/filter by module/i), '20');
      await waitFor(() => screen.getByTestId('objectives-ref-summary'));
      expect(screen.getByTestId('objectives-ref-summary')).toHaveTextContent('0 of 2 criteria targeted');

      await user.click(screen.getAllByRole('button', { name: /delete/i })[0]);
      const dialog = screen.getByRole('dialog');
      await user.click(within(dialog).getByRole('button', { name: /^delete$/i }));

      await waitFor(() =>
        expect(screen.getByTestId('objectives-ref-summary')).toHaveTextContent('2 of 2 criteria targeted'),
      );
    });
  });
});


describe('ExerciseConfigView — AI-assisted development authoring', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  async function openNewAidevForm(user: ReturnType<typeof userEvent.setup>) {
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /ai-assisted dev/i }));
    await user.click(screen.getByRole('button', { name: /ai-assisted dev/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
  }

  function stubList(extra?: (url: string, opts?: RequestInit) => unknown) {
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      const hit = extra?.(url, opts);
      if (hit) return hit;
      if (url === '/exercises?kind=ai_assisted_dev') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      return makeResponse([]);
    });
  }

  const SAVED_AIDEV = {
    id: 51,
    kind: 'ai_assisted_dev',
    title: 'Seq stats',
    description: null,
    manager_prompt: null,
    topics: null,
    ta_topics: [],
    persona_names: null,
    mode: 'cli',
    focus: null,
    starter_code: null,
    starter_code_language: 'bash',
    allow_student_reset: true,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    slug: 'seq-stats',
    course_run_id: null,
    module_id: null,
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    objective_references: [],
    completion_criteria: null,
    invocation_contract: 'seqstat <file>',
    decision_points: [{ point_uid: 'p1', text: 'Blank lines?', hint: '' }],
    hidden_checks: [{ check_uid: 'c1', label: 'empty file', code: 'seqstat empty.fa' }],
    submission_limit: 3,
  };

  // Open the edit form for one saved ai_assisted_dev exercise.
  async function openEditAidevForm(
    user: ReturnType<typeof userEvent.setup>,
    exercise: Record<string, unknown>,
    extra?: (url: string, opts?: RequestInit) => unknown,
  ) {
    stubList((url, opts) => {
      const hit = extra?.(url, opts);
      if (hit) return hit;
      if (url === '/exercises?kind=ai_assisted_dev') return makeResponse([exercise]);
      return undefined;
    });
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /ai-assisted dev/i }));
    await user.click(screen.getByRole('button', { name: /ai-assisted dev/i }));
    // Module-less fixtures live in the "No module" bucket; the list is gated
    // until a module is chosen when the course has modules.
    await user.selectOptions(await screen.findByLabelText(/filter by module/i), 'unassigned');
    await waitFor(() => screen.getByText(exercise.title as string));
    await user.click(screen.getAllByRole('button', { name: /^edit$/i })[0]);
  }

  it('offers the contract, decision points and checks', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    expect(screen.getByPlaceholderText(/seqstat <file>/i)).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/what happens when a line is blank/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/check 1 code/i)).toBeInTheDocument();
  });

  // A check is a bash script, and it was authored in a plain textarea: no
  // auto-indent, no highlighting, a UI font. It gets the same editor as the
  // setup script and the starter probe script it has to agree with.
  it('edits check code in a code editor, not a plain textarea', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    setCodeField(/check 1 code/i, 'seqstat empty.fa\ntest $? -eq 0');
    expect(readCodeField(/check 1 code/i)).toBe('seqstat empty.fa\ntest $? -eq 0');
  });

  // Checks and the candidate tool are the only code on this form authored at
  // whole-script scale, and they were sharing half a column with the short
  // fields around them.
  it('gives the checks the form\'s full width, outside the two columns', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    const field = screen.getByLabelText(/check 1 code/i);
    expect(field.closest('.form-columns')).toBeNull();
    expect(field.closest('.form-col--full')).not.toBeNull();
  });

  // The hint is what a stuck student buys with a reveal. It has to be authored
  // beside the point it belongs to, and it must survive the save — the point's
  // own text stays private until the debrief, so the hint is the only thing
  // there is to sell mid-session.
  it('posts a hint alongside its decision point', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises' && opts?.method === 'POST'
        ? makeResponse({ id: 42, kind: 'ai_assisted_dev', title: 'Seq stats' }, true, 201)
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Seq stats');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(
      screen.getByPlaceholderText(/what happens when a line is blank/i),
      'Are lowercase bases counted?',
    );
    await user.type(screen.getByLabelText(/decision point 1 hint/i), 'Files disagree about case.');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      const body = JSON.parse((post![1] as RequestInit).body as string);
      expect(body.decision_points[0].hint).toBe('Files disagree about case.');
    });
  });

  // A decision point is a sentence-long question, and it sat in a half-column
  // input that showed about five words of it.
  it('gives the decision points the same full width', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    const field = screen.getByPlaceholderText(/what happens when a line is blank/i);
    expect(field.closest('.form-columns')).toBeNull();
    expect(field.closest('.form-col--full')).not.toBeNull();
  });

  it('does not offer AI drafting, which has no schema for this kind', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    expect(screen.queryByRole('button', { name: /draft with ai/i })).not.toBeInTheDocument();
  });

  it('posts the contract, decision points and checks', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises' && opts?.method === 'POST'
        ? makeResponse({ id: 42, kind: 'ai_assisted_dev', title: 'Seq stats' }, true, 201)
        : undefined
    );
    await openNewAidevForm(user);

    await user.type(screen.getByLabelText(/title/i), 'Seq stats');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank lines?');
    await user.type(screen.getByLabelText(/check 1 label/i), 'empty file');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(post).toBeDefined();
      const body = JSON.parse((post![1] as RequestInit).body as string);
      expect(body.kind).toBe('ai_assisted_dev');
      expect(body.invocation_contract).toBe('seqstat <file>');
      expect(body.decision_points).toEqual([{ text: 'Blank lines?', hint: '' }]);
      expect(body.hidden_checks).toEqual([{ label: 'empty file', code: 'seqstat empty.fa' }]);
      expect(body.submission_limit).toBe(3);
    });
  });

  // The candidate tool is how a check gets proved, and it lived only in the open
  // form: reopening the exercise to add a check meant pasting the whole tool back
  // in from outside MIRA. It is stored with the exercise, and — being the answer
  // — goes to neither the student nor the persona.
  it('saves the candidate tool with the exercise', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises' && opts?.method === 'POST'
        ? makeResponse({ id: 45, kind: 'ai_assisted_dev', title: 'Seq stats' }, true, 201)
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Seq stats');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank?');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    setCodeField(/candidate tool/i, 'import sys\nprint(sys.argv[1])\n');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(post).toBeDefined();
      const body = JSON.parse((post![1] as RequestInit).body as string);
      expect(body.reference_solution).toBe('import sys\nprint(sys.argv[1])\n');
    });
  });

  it('restores the saved candidate tool when the exercise is reopened', async () => {
    const user = userEvent.setup();
    await openEditAidevForm(user, {
      ...SAVED_AIDEV,
      reference_solution: 'import sys\nprint(sys.argv[1])\n',
    });
    expect(readCodeField(/candidate tool/i)).toBe('import sys\nprint(sys.argv[1])\n');
  });

  it('leaves the candidate tool empty for an exercise saved without one', async () => {
    const user = userEvent.setup();
    await openEditAidevForm(user, { ...SAVED_AIDEV, reference_solution: null });
    expect(readCodeField(/candidate tool/i)).toBe('');
  });

  // The probe editor is bash-only and the run resolves its language from the
  // exercise row, so anything but bash here is a broken exercise.
  it('pins the language to bash and offers no choice', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    const language = screen.getByLabelText(/language/i);
    expect(language).toBeDisabled();
    expect((language as HTMLSelectElement).value).toBe('bash');
  });

  it('sends bash as the language even though the control is disabled', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises' && opts?.method === 'POST'
        ? makeResponse({ id: 44, kind: 'ai_assisted_dev', title: 'Lang' }, true, 201)
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Lang');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank?');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(JSON.parse((post![1] as RequestInit).body as string).starter_code_language).toBe('bash');
    });
  });

  // Nothing reads hidden_tests for this kind: the persona is given no tools at
  // all, and completion comes from the checks.
  it('does not offer hidden tests, which this kind never runs', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    expect(screen.queryByLabelText(/hidden tests/i)).not.toBeInTheDocument();
  });

  // Ticking a completion criterion used to *replace* the checks verdict rather
  // than add to it, so the control could only do harm here.
  it('does not offer completion criteria or task framing', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    expect(screen.queryByText(/counts for completion/i)).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/task framing/i)).not.toBeInTheDocument();
    expect(screen.getByText(/completion is decided solely by the checks/i)).toBeInTheDocument();
  });

  it('sends no completion criteria for this kind', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises' && opts?.method === 'POST'
        ? makeResponse({ id: 45, kind: 'ai_assisted_dev', title: 'Comp' }, true, 201)
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Comp');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank?');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      const body = JSON.parse((post![1] as RequestInit).body as string);
      expect(body.completion_criterion_uids).toEqual([]);
      expect(body.completion_criteria).toBeNull();
      expect(body.hidden_tests).toBeNull();
    });
  });

  // The floor the backend enforces, caught before the round trip. Each message
  // must name what to fix, because a bare "Save failed (422)" is what sent the
  // author hunting through the whole form.
  it('blocks the save and says why when a check never invokes the tool', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Bad check');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank?');
    setCodeField(/check 1 code/i, 'wordcount empty.fa');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() =>
      expect(screen.getAllByText(/never invokes 'seqstat'/i)[0]).toBeInTheDocument()
    );
    expect(
      mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      )
    ).toBeUndefined();
  });

  it('blocks the save when there are no checks at all', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'No checks');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank?');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() =>
      expect(screen.getAllByText(/at least one check/i)[0]).toBeInTheDocument()
    );
  });

  it('blocks the save when no decision point is written', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'No points');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() =>
      expect(screen.getAllByText(/at least one decision point/i)[0]).toBeInTheDocument()
    );
  });

  it('test-launches into the AI-assisted dev view, not pair coding', async () => {
    const user = userEvent.setup();
    stubList((url, opts) => {
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 77 });
      }
      if (url === '/exercises/77/test-sessions' && opts?.method === 'POST') {
        return makeResponse({ conv_id: 'aidev-xyz', seq: 1, name: 'test_session_1', created_at: 't' });
      }
      return undefined;
    });
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Seq stats');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.click(screen.getAllByRole('button', { name: /test exercise/i })[0]);
    await user.click(screen.getByRole('button', { name: /start test session/i }));

    await waitFor(() => expect(mockNavigate).toHaveBeenCalled());
    const [route, state] = mockNavigate.mock.calls[mockNavigate.mock.calls.length - 1];
    expect(route).toBe('ai-assisted-dev');
    expect((state as { exercise: { kind: string } }).exercise.kind).toBe('ai_assisted_dev');
  });

  // Data files used to need a saved exercise, so a manager had to save a stub,
  // reopen it, and only then attach the files the setup script and checks were
  // written against. The first upload now mints the same test-draft row that
  // "Test exercise" uses, and the save adopts it.
  it('offers data files while creating, before any save', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    expect(screen.getByLabelText(/upload data file/i)).toBeInTheDocument();
  });

  it('mints a draft on the first upload and posts the file against it', async () => {
    const user = userEvent.setup();
    stubList((url, opts) => {
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 88 });
      }
      if (url === '/exercises/88/files' && opts?.method === 'POST') {
        return makeResponse({ id: 1, filename: 'input.fa', size_bytes: 4 }, true, 201);
      }
      if (url === '/exercises/88/files') return makeResponse([{ id: 1, filename: 'input.fa', size_bytes: 4 }]);
      return undefined;
    });
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Seq stats');

    await user.upload(
      screen.getByLabelText(/upload data file/i),
      new File(['acgt'], 'input.fa', { type: 'text/plain' }),
    );

    await waitFor(() => expect(screen.getByText('input.fa')).toBeInTheDocument());
    expect(
      mockFetch.mock.calls.some(
        (args) => args[0] === '/exercises/88/files' && (args[1] as RequestInit)?.method === 'POST'
      )
    ).toBe(true);
  });

  it('asks the save to adopt the draft holding the files', async () => {
    const user = userEvent.setup();
    stubList((url, opts) => {
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 88 });
      }
      if (url === '/exercises/88/files' && opts?.method === 'POST') {
        return makeResponse({ id: 1, filename: 'input.fa', size_bytes: 4 }, true, 201);
      }
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ id: 99, kind: 'ai_assisted_dev', title: 'Seq stats' }, true, 201);
      }
      return undefined;
    });
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Seq stats');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank?');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    await user.upload(
      screen.getByLabelText(/upload data file/i),
      new File(['acgt'], 'input.fa', { type: 'text/plain' }),
    );
    await waitFor(() => expect(mockFetch.mock.calls.some(
      (args) => args[0] === '/exercises/test-draft'
    )).toBe(true));
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(post).toBeDefined();
      expect(JSON.parse((post![1] as RequestInit).body as string).adopt_test_draft_id).toBe(88);
    });
  });

  it('discards the draft when the manager cancels instead of saving', async () => {
    const user = userEvent.setup();
    stubList((url, opts) => {
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 88 });
      }
      if (url === '/exercises/88/files' && opts?.method === 'POST') {
        return makeResponse({ id: 1, filename: 'input.fa', size_bytes: 4 }, true, 201);
      }
      return undefined;
    });
    await openNewAidevForm(user);
    await user.upload(
      screen.getByLabelText(/upload data file/i),
      new File(['acgt'], 'input.fa', { type: 'text/plain' }),
    );
    await waitFor(() => expect(mockFetch.mock.calls.some(
      (args) => args[0] === '/exercises/test-draft'
    )).toBe(true));
    await user.click(screen.getAllByRole('button', { name: /cancel/i })[0]);

    await waitFor(() => expect(mockFetch.mock.calls.some(
      (args) => args[0] === '/exercises/88' && (args[1] as RequestInit)?.method === 'DELETE'
    )).toBe(true));
  });

  it('does not mint a draft merely because the form was opened', async () => {
    const user = userEvent.setup();
    stubList();
    await openNewAidevForm(user);
    await user.type(screen.getByLabelText(/title/i), 'Nothing attached');
    expect(mockFetch.mock.calls.some((args) => args[0] === '/exercises/test-draft')).toBe(false);
  });

  // Checks are otherwise only testable by playing the exercise through to a
  // submission — which reports "n of m failed" by design and so cannot tell the
  // author which check is wrong.
  it('runs the authored checks against a pasted candidate tool', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises/debug/aidev-checks' && opts?.method === 'POST'
        ? makeResponse({
            results: [
              { check_uid: 'c1', label: 'empty file', passed: true, message: '' },
              { check_uid: 'c2', label: 'blank lines', passed: false, message: 'expected 0, got 3' },
            ],
            passed_count: 1,
            total_count: 2,
            setup_failed: false,
            resources: null,
          })
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    setCodeField(/candidate tool/i, 'print("hi")');
    await user.click(screen.getByRole('button', { name: /run checks/i }));

    await waitFor(() => expect(screen.getByLabelText(/check results/i)).toBeInTheDocument());
    expect(screen.getByText(/1 of 2 checks passed/i)).toBeInTheDocument();
    // The failing check's output is what the author needs; a student would have
    // to spend a reveal for it.
    expect(screen.getByText(/expected 0, got 3/)).toBeInTheDocument();

    const post = mockFetch.mock.calls.find((args) => args[0] === '/exercises/debug/aidev-checks');
    const body = JSON.parse((post![1] as RequestInit).body as string);
    expect(body.invocation_contract).toBe('seqstat <file>');
    expect(body.hidden_checks[0].code).toBe('seqstat empty.fa');
    expect(body.candidate_solution).toBe('print("hi")');
  });

  // `setup_failed` names the culprit; on its own it leaves the author with a
  // warning and nothing to act on, since the reason the setup died is in the
  // run's stderr.
  it('shows the setup script\'s own output when the setup failed', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises/debug/aidev-checks' && opts?.method === 'POST'
        ? makeResponse({
            results: [{ check_uid: 'c1', label: 'empty file', passed: false, message: '' }],
            passed_count: 0,
            total_count: 1,
            setup_failed: true,
            exit_code: 1,
            stdout: '',
            stderr: "mv: cannot stat '*.fna': No such file or directory",
            resources: null,
          })
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    setCodeField(/candidate tool/i, 'print("hi")');
    await user.click(screen.getByRole('button', { name: /run checks/i }));

    await waitFor(() => expect(screen.getByText(/cannot stat/)).toBeInTheDocument());
  });

  it('shows the run output even when the setup succeeded', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises/debug/aidev-checks' && opts?.method === 'POST'
        ? makeResponse({
            results: [{ check_uid: 'c1', label: 'empty file', passed: false, message: '' }],
            passed_count: 0,
            total_count: 1,
            setup_failed: false,
            exit_code: 0,
            stdout: 'syntax error near unexpected token',
            stderr: '',
            resources: null,
          })
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    setCodeField(/candidate tool/i, 'print("hi")');
    await user.click(screen.getByRole('button', { name: /run checks/i }));

    await waitFor(() =>
      expect(screen.getByText(/syntax error near unexpected token/)).toBeInTheDocument()
    );
  });

  it('sends the draft id so staged data files are mounted for the check run', async () => {
    const user = userEvent.setup();
    stubList((url, opts) => {
      if (url === '/exercises/test-draft' && opts?.method === 'POST') {
        return makeResponse({ draft_exercise_id: 88 });
      }
      if (url === '/exercises/88/files' && opts?.method === 'POST') {
        return makeResponse({ id: 1, filename: 'input.fa', size_bytes: 4 }, true, 201);
      }
      if (url === '/exercises/debug/aidev-checks' && opts?.method === 'POST') {
        return makeResponse({ results: [], passed_count: 0, total_count: 0, setup_failed: false, resources: null });
      }
      return undefined;
    });
    await openNewAidevForm(user);
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    setCodeField(/check 1 code/i, 'seqstat input.fa');
    await user.upload(
      screen.getByLabelText(/upload data file/i),
      new File(['acgt'], 'input.fa', { type: 'text/plain' }),
    );
    await waitFor(() => expect(mockFetch.mock.calls.some(
      (args) => args[0] === '/exercises/test-draft'
    )).toBe(true));
    setCodeField(/candidate tool/i, 'print("hi")');
    await user.click(screen.getByRole('button', { name: /run checks/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find((args) => args[0] === '/exercises/debug/aidev-checks');
      expect(JSON.parse((post![1] as RequestInit).body as string).exercise_id).toBe(88);
    });
  });

  it('surfaces the reason when the check run is refused', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises/debug/aidev-checks' && opts?.method === 'POST'
        ? makeResponse({ detail: "Check 1 never invokes 'seqstat'." }, false, 422)
        : undefined
    );
    await openNewAidevForm(user);
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    setCodeField(/check 1 code/i, 'wordcount empty.fa');
    setCodeField(/candidate tool/i, 'print("hi")');
    await user.click(screen.getByRole('button', { name: /run checks/i }));

    await waitFor(() =>
      expect(screen.getByText(/never invokes 'seqstat'/i)).toBeInTheDocument()
    );
  });

  it('sends submission_limit 0 as unlimited rather than dropping it', async () => {
    const user = userEvent.setup();
    stubList((url, opts) =>
      url === '/exercises' && opts?.method === 'POST'
        ? makeResponse({ id: 43, kind: 'ai_assisted_dev', title: 'Unlimited' }, true, 201)
        : undefined
    );
    await openNewAidevForm(user);

    await user.type(screen.getByLabelText(/title/i), 'Unlimited');
    await user.type(screen.getByPlaceholderText(/seqstat <file>/i), 'seqstat <file>');
    await user.type(screen.getByPlaceholderText(/what happens when a line is blank/i), 'Blank lines?');
    setCodeField(/check 1 code/i, 'seqstat empty.fa');
    const limit = screen.getByLabelText(/submission limit/i);
    await user.clear(limit);
    await user.type(limit, '0');
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        (args) => args[0] === '/exercises' && (args[1] as RequestInit).method === 'POST'
      );
      expect(JSON.parse((post![1] as RequestInit).body as string).submission_limit).toBe(0);
    });
  });
});

describe('ExerciseConfigView — promoting a mentor-authored exercise', () => {
  // A mentor-authored exercise as the custom-exercise report hands it over:
  // no slug, `available` to its one student, and carrying the whole design.
  const MENTOR_EXERCISE = {
    id: 77,
    kind: 'pair_coding',
    title: 'Invariant drill',
    description: 'Work out what holds each time round.',
    manager_prompt: 'Nudge toward the invariant; never state it.',
    topics: null,
    ta_topics: [],
    persona_names: null,
    mode: 'driver',
    focus: 'medium',
    starter_code: 'def total(xs):\n    ...\n',
    starter_code_language: 'python',
    before_script: null,
    allow_student_reset: true,
    created_at: '2026-08-01T10:00:00Z',
    updated_at: '2026-08-01T10:00:00Z',
    slug: null,
    course_run_id: COURSE_RUN.id,
    module_id: 20,
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    objective_references: [{ objective_slug: 'tuple-mutability', criterion_uids: [] }],
    completion_criteria: 'States the invariant unprompted.',
    hidden_tests: 'def test_ok():\n    assert True\n',
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises?kind=pair_coding') return makeResponse([]);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(COURSE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse(COVERAGE);
      if (url === '/exercises' && opts?.method === 'POST') {
        return makeResponse({ ...MENTOR_EXERCISE, id: 78 }, true, 201);
      }
      return makeResponse([]);
    });
  });

  async function renderPromoting() {
    vi.resetModules();
    const { ExerciseConfigView } = await import('./ExerciseConfigView');
    return render(<ExerciseConfigView routeState={{ promoteFrom: MENTOR_EXERCISE }} />);
  }

  it('opens the authoring form prefilled with the mentor’s design', async () => {
    await renderPromoting();
    expect(await screen.findByDisplayValue('Invariant drill')).toBeInTheDocument();
    expect(
      screen.getByDisplayValue('Work out what holds each time round.'),
    ).toBeInTheDocument();
    expect(
      screen.getByDisplayValue('Nudge toward the invariant; never state it.'),
    ).toBeInTheDocument();
  });

  it('lands the copy as a draft, whatever the source’s status', async () => {
    // The manager is adopting someone else's exercise; they should see it in
    // the form before a cohort does.
    await renderPromoting();
    await screen.findByDisplayValue('Invariant drill');
    const status = screen.getByLabelText(/status/i) as HTMLSelectElement;
    expect(status.value).toBe('draft');
  });

  it('creates a new exercise rather than editing the student’s own', async () => {
    const user = userEvent.setup();
    await renderPromoting();
    await screen.findByDisplayValue('Invariant drill');

    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const posted = mockFetch.mock.calls.find(
        ([url, opts]) => url === '/exercises' && opts?.method === 'POST',
      );
      expect(posted).toBeTruthy();
    });
    // Never a PUT against the source exercise.
    expect(
      mockFetch.mock.calls.some(([url]) => String(url) === '/exercises/77'),
    ).toBe(false);
  });

  it('records which mentor exercise the copy came from', async () => {
    const user = userEvent.setup();
    await renderPromoting();
    await screen.findByDisplayValue('Invariant drill');

    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => {
      const posted = mockFetch.mock.calls.find(
        ([url, opts]) => url === '/exercises' && opts?.method === 'POST',
      );
      const body = JSON.parse((posted![1] as RequestInit).body as string);
      expect(body.promoted_from_exercise_id).toBe(77);
      expect(body.status).toBe('draft');
    });
  });
});

describe('ExerciseConfigView — exporting an exercise', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('downloads a package for a manager-authored exercise', async () => {
    // Course exercises used to be refused by this endpoint: the package could
    // not carry their data files or image, so it now does both.
    const user = userEvent.setup();
    const blob = new Blob(['zip'], { type: 'application/zip' });
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(EXERCISES);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (String(url).startsWith('/exercises/package')) {
        return Promise.resolve({ ok: true, status: 200, blob: () => Promise.resolve(blob) });
      }
      return makeResponse([]);
    });
    const createObjectURL = vi.fn(() => 'blob:url');
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL: vi.fn() });

    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /export intro python/i }));

    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(([url]) =>
          String(url).startsWith('/exercises/package?exercise_ids=1'),
        ),
      ).toBe(true);
    });
    expect(createObjectURL).toHaveBeenCalled();
  });

  it('surfaces a failed export rather than silently doing nothing', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/exercises?kind=ta_office_hours') return makeResponse(EXERCISES);
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (String(url).startsWith('/exercises/package')) {
        return Promise.resolve({ ok: false, status: 500, blob: () => Promise.resolve(new Blob()) });
      }
      return makeResponse([]);
    });

    await renderView();
    await waitFor(() => screen.getByText('Intro Python'));
    await user.click(screen.getByRole('button', { name: /export intro python/i }));

    expect(await screen.findByText(/export failed \(500\)/i)).toBeInTheDocument();
  });
});

describe('ExerciseConfigView — untargeted exercises and the evidence scope', () => {
  const SCOPE_DETAIL = {
    run: COURSE_RUN,
    sections: [
      { id: 1, slug: 'python', title: 'Python', language: 'python' },
      { id: 2, slug: 'bash', title: 'Bash', language: 'bash' },
    ],
    modules: [
      { id: 20, course_run_id: 10, section_id: 1, slug: 'py-mod', title: 'Py Module', language: null },
      { id: 21, course_run_id: 10, section_id: 2, slug: 'sh-mod', title: 'Shell Module', language: null },
    ],
    objectives: [],
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  function stubCourse(onSave: (body: Record<string, unknown>) => Promise<FetchResponse>) {
    mockFetch.mockImplementation((url: string, opts?: RequestInit) => {
      if (url === '/exercises' && opts?.method === 'POST') {
        return onSave(JSON.parse(opts.body as string));
      }
      if (url === '/courses') return makeResponse([COURSE_RUN]);
      if (url === `/courses/${COURSE_RUN.slug}`) return makeResponse(SCOPE_DETAIL);
      if (url === `/courses/${COURSE_RUN.slug}/coverage`) return makeResponse({ objectives: [] });
      return makeResponse([]);
    });
  }

  async function openNewPairExercise(user: ReturnType<typeof userEvent.setup>) {
    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /pair coding/i }));
    await user.click(screen.getByRole('button', { name: /pair coding/i }));
    await waitFor(() => screen.getByRole('button', { name: /new exercise/i }));
    await user.click(screen.getByRole('button', { name: /new exercise/i }));
    await user.type(screen.getByLabelText(/title/i), 'Probe a tool');
    await user.selectOptions(screen.getByLabelText(/course run/i), '10');
    await waitFor(() => screen.getByLabelText('Whole section: Bash'));
  }

  it('sends the chosen evidence scope with the save', async () => {
    const user = userEvent.setup();
    const saves: Record<string, unknown>[] = [];
    stubCourse((body) => {
      saves.push(body);
      return makeResponse({ id: 1, ...body });
    });
    await openNewPairExercise(user);

    await user.click(screen.getByLabelText('Whole section: Bash'));
    await user.click(screen.getByLabelText('Py Module'));
    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    await waitFor(() => expect(saves).toHaveLength(1));
    expect(saves[0].evidence_scope).toEqual({ sections: ['bash'], modules: ['py-mod'] });
    expect(saves[0].confirm_untargeted).toBeUndefined();
  });

  // The server, not the form, knows when an exercise newly becomes reachable
  // while targeting nothing; the form's job is to put its words in front of the
  // manager and resend with their confirmation.
  it('asks before publishing an untargeted exercise, then resends confirmed', async () => {
    const user = userEvent.setup();
    const saves: Record<string, unknown>[] = [];
    stubCourse((body) => {
      saves.push(body);
      if (!body.confirm_untargeted) {
        return makeResponse({
          detail: {
            code: 'untargeted_confirmation_required',
            message: 'This exercise targets no objectives. Scored against the “Bash” section.',
          },
        }, false, 409);
      }
      return makeResponse({ id: 1, ...body });
    });
    await openNewPairExercise(user);

    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);

    const dialog = await screen.findByRole('dialog', { name: /targets no objectives/i });
    expect(within(dialog).getByText(/scored against the “Bash” section/i)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: /save anyway/i }));

    await waitFor(() => expect(saves).toHaveLength(2));
    expect(saves[1].confirm_untargeted).toBe(true);
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: /targets no objectives/i })).not.toBeInTheDocument()
    );
  });

  it('keeps the form unsaved when the manager backs out of the confirmation', async () => {
    const user = userEvent.setup();
    const saves: Record<string, unknown>[] = [];
    stubCourse((body) => {
      saves.push(body);
      return makeResponse({
        detail: { code: 'untargeted_confirmation_required', message: 'Targets no objectives.' },
      }, false, 409);
    });
    await openNewPairExercise(user);

    await user.click(screen.getAllByRole('button', { name: /save/i })[0]);
    const dialog = await screen.findByRole('dialog', { name: /targets no objectives/i });
    await user.click(within(dialog).getByRole('button', { name: /cancel/i }));

    expect(saves).toHaveLength(1);
    expect(screen.getByLabelText(/title/i)).toHaveValue('Probe a tool');
  });
});
