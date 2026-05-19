import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

vi.mock('../lib/auth', () => ({
  getToken: () => 'manager-token',
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = {
  ok: boolean;
  status: number;
  json: () => Promise<unknown>;
  blob?: () => Promise<Blob>;
};

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

const COURSE = {
  id: 1,
  run_uid: 'run_cs1',
  template_id: null,
  slug: 'cs1-spring',
  title: 'CS1 Spring',
  starts_at: null,
  ends_at: null,
  timezone: 'America/New_York',
  created_at: '2026-05-10T00:00:00+00:00',
  updated_at: '2026-05-10T00:00:00+00:00',
};

const MODULE_1 = {
  id: 2,
  module_uid: 'mod_week_01',
  course_run_id: 1,
  slug: 'week-01',
  title: 'Week 1',
  position: 1,
  starts_at: null,
  ends_at: null,
  created_at: '',
  updated_at: '',
};

const MODULE_2 = {
  id: 3,
  module_uid: 'mod_week_02',
  course_run_id: 1,
  slug: 'week-02',
  title: 'Week 2',
  position: 2,
  starts_at: null,
  ends_at: null,
  created_at: '',
  updated_at: '',
};

const MATERIAL = {
  id: 11,
  material_uid: 'mat_lists',
  course_run_id: 1,
  module_id: 2,
  slug: 'lists-notes',
  title: 'Lists Notes',
  content_type: 'markdown' as const,
  body: '# Lists',
  status: 'available',
  available_from: null,
  available_until: null,
  archived_at: null,
  created_at: '',
  updated_at: '',
};

const ASSIGNMENT = {
  id: 21,
  assignment_uid: 'asn_lists',
  course_run_id: 1,
  module_id: 2,
  slug: 'lists-hw',
  title: 'Lists HW',
  prompt_body: 'Practice',
  solution_body: null,
  status: 'available',
  release_at: null,
  due_at: null,
  solution_visible_from: null,
  pre_due_help_policy: '',
  post_due_help_policy: '',
  archived_at: null,
  created_at: '',
  updated_at: '',
};

const OBJECTIVE = {
  id: 31,
  objective_uid: 'obj_lists',
  course_run_id: 1,
  module_id: 2,
  slug: 'list-mutation',
  label: 'List mutation',
  description: null,
  success_criteria: null,
  source: 'manual',
  status: 'approved',
  created_at: '',
  updated_at: '',
};

const CANDIDATE = {
  id: 41,
  candidate_uid: 'cand_lists',
  course_run_id: 1,
  module_id: 2,
  material_id: null,
  slug: 'list-mutability',
  label: 'List mutability',
  description: 'How lists mutate in place',
  criteria: [{ label: 'predicts append result', description: 'Explains append mutates the existing list.' }],
  source_material_slugs: ['lists-notes'],
  rationale: 'Material covers mutation',
  status: 'pending',
  approved_objective_id: null,
  audit_log_id: null,
  created_at: '',
  updated_at: '',
};

const FULL_DETAIL = {
  run: COURSE,
  modules: [MODULE_1, MODULE_2],
  materials: [MATERIAL],
  assignments: [ASSIGNMENT],
  objectives: [OBJECTIVE],
  objective_candidates: [CANDIDATE],
};

async function renderView() {
  vi.resetModules();
  const { CourseConfigView } = await import('./CourseConfigView');
  return render(<CourseConfigView />);
}

function expectFetch(url: string | RegExp, init?: Partial<RequestInit>) {
  const match = mockFetch.mock.calls.find(([u, opts]) => {
    const urlMatches = typeof url === 'string' ? u === url : url.test(String(u));
    if (!urlMatches) return false;
    if (!init) return true;
    if (init.method && (opts as RequestInit | undefined)?.method !== init.method) return false;
    return true;
  });
  expect(match, `expected fetch to ${url}${init?.method ? ` (${init.method})` : ''}`).toBeTruthy();
  return match;
}

function fetchBody(call: unknown[] | undefined) {
  expect(call).toBeTruthy();
  return JSON.parse(String((call?.[1] as RequestInit).body));
}

describe('CourseConfigView', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    vi.stubGlobal('URL', {
      createObjectURL: vi.fn(() => 'blob:course-package'),
      revokeObjectURL: vi.fn(),
    });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  });

  it('auto-selects the first course and renders the modules sidebar + tabs', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();

    await waitFor(() => expect(screen.getByText('CS1 Spring')).toBeInTheDocument());
    expect(screen.getByRole('tab', { name: /materials/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /assignments/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /approved objectives/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /candidate objectives/i })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: /summary browser/i })).toBeInTheDocument();

    const sidebar = screen.getByLabelText(/module list/i);
    expect(within(sidebar).getByText('Week 1')).toBeInTheDocument();
    expect(within(sidebar).getByText('Week 2')).toBeInTheDocument();
  });

  it('shows empty state when no module is selected, and tab content after selecting one', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    expect(screen.getByText(/select or create a module/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    expect(await screen.findByRole('heading', { name: /Materials — Week 1/i })).toBeInTheDocument();
    expect(screen.getByText('Lists Notes')).toBeInTheDocument();
  });

  it('switching tabs renders the matching panel without re-fetching the course detail', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));
    expect(screen.getByRole('heading', { name: /Assignments — Week 1/i })).toBeInTheDocument();
    expect(screen.getByText('Lists HW')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    expect(screen.getByRole('heading', { name: /Approved objectives — Week 1/i })).toBeInTheDocument();
    expect(screen.getByText('List mutation')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));
    expect(screen.getByRole('heading', { name: /Candidate objectives — Week 1/i })).toBeInTheDocument();
    expect(screen.getByText('List mutability')).toBeInTheDocument();
  });

  it('opens the Add Module modal, derives slug from title, submits, and selects the created module', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, modules: [] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // Create module POST
    mockFetch.mockReturnValueOnce(makeResponse(MODULE_1, true, 201));
    // Reload detail
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByRole('button', { name: /\+ Add Module/ }));

    await userEvent.click(screen.getByRole('button', { name: /\+ Add Module/ }));
    expect(screen.getByRole('dialog', { name: /add module/i })).toBeInTheDocument();
    // No slug input — should be auto-derived from title.
    expect(screen.queryByLabelText(/module slug/i)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/module title/i), 'Week 1');
    // Preview shows the derived slug.
    expect(screen.getByText(/url slug:/i)).toBeInTheDocument();
    expect(screen.getByText('week-1')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /create module/i }));

    await waitFor(() => {
      const createCall = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u).endsWith('/courses/cs1-spring/modules') && (opts as RequestInit)?.method === 'POST',
      );
      expect(createCall, 'expected POST /courses/cs1-spring/modules').toBeTruthy();
      const body = JSON.parse(((createCall![1] as RequestInit).body) as string);
      expect(body).toMatchObject({ slug: 'week-1', title: 'Week 1' });
    });

    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /add module/i })).not.toBeInTheDocument();
    });
  });

  it('reorders modules with ▲ / ▼ by issuing two PUTs swapping positions', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // Two PUTs for swap
    mockFetch.mockReturnValueOnce(makeResponse({}));
    mockFetch.mockReturnValueOnce(makeResponse({}));
    // Reload detail
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    await userEvent.click(screen.getByRole('button', { name: /move module week 1 down/i }));

    await waitFor(() => {
      const puts = mockFetch.mock.calls.filter(
        ([, opts]) => (opts as RequestInit)?.method === 'PUT',
      );
      expect(puts.length).toBeGreaterThanOrEqual(2);
      const bodies = puts.map(([, opts]) =>
        JSON.parse(String((opts as RequestInit).body)),
      );
      // The two PUTs should set the two modules to each other's positions.
      const positions = bodies.map((b) => b.position).sort();
      expect(positions).toEqual([1, 2]);
    });
  });

  it('Materials tab Extract objectives button posts to the module endpoint', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objective_candidates: [] }));
    mockFetch.mockReturnValueOnce(makeResponse([CANDIDATE], true, 201));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    await userEvent.click(screen.getByRole('button', { name: /extract objectives for this module/i }));

    expectFetch('/courses/cs1-spring/modules/2/objective-extraction', { method: 'POST' });
  });

  it('Materials tab shows extraction progress and ignores repeat clicks while pending', async () => {
    const extraction = deferred<FetchResponse>();
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objective_candidates: [] }));
    mockFetch.mockReturnValueOnce(extraction.promise);
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    await userEvent.click(screen.getByRole('button', { name: /extract objectives for this module/i }));

    const pendingButton = screen.getByRole('button', { name: /extracting objectives/i });
    expect(pendingButton).toBeDisabled();

    await userEvent.click(pendingButton);
    const postCalls = mockFetch.mock.calls.filter(
      ([url, opts]) =>
        String(url) === '/courses/cs1-spring/modules/2/objective-extraction' &&
        (opts as RequestInit | undefined)?.method === 'POST',
    );
    expect(postCalls).toHaveLength(1);

    extraction.resolve({ ok: true, status: 201, json: () => Promise.resolve([CANDIDATE]) });
    await waitFor(() =>
      expect(screen.getByRole('tab', { name: /candidate objectives/i })).toHaveAttribute(
        'aria-selected',
        'true',
      ),
    );
  });

  it('Materials tab confirms before rerunning extraction when module already has candidates', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse([CANDIDATE], true, 201));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    await userEvent.click(screen.getByRole('button', { name: /extract objectives for this module/i }));

    expect(screen.getByRole('dialog', { name: /re-run objective extraction/i })).toBeInTheDocument();
    expect(
      mockFetch.mock.calls.some(
        ([url, opts]) =>
          String(url) === '/courses/cs1-spring/modules/2/objective-extraction' &&
          (opts as RequestInit | undefined)?.method === 'POST',
      ),
    ).toBe(false);

    await userEvent.click(screen.getByRole('button', { name: /cancel/i }));
    expect(screen.queryByRole('dialog', { name: /re-run objective extraction/i })).toBeNull();

    await userEvent.click(screen.getByRole('button', { name: /extract objectives for this module/i }));
    await userEvent.click(screen.getByRole('button', { name: /re-run extraction/i }));

    expectFetch('/courses/cs1-spring/modules/2/objective-extraction', { method: 'POST' });
  });

  it('Materials tab derives slug from title and posts add-material with module_id set', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(MATERIAL, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    // No slug input.
    expect(screen.queryByLabelText(/material slug/i)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/material title/i), 'Lists Notes');
    expect(screen.getByText('lists-notes')).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/material body/i), '# Lists');
    await userEvent.click(screen.getByRole('button', { name: /add material/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/materials' && (opts as RequestInit)?.method === 'POST',
      );
      expect(post).toBeTruthy();
      const body = JSON.parse(String((post![1] as RequestInit).body));
      expect(body.module_id).toBe(2);
      expect(body.slug).toBe('lists-notes');
      expect(body.title).toBe('Lists Notes');
    });
  });

  it('Assignments tab derives slug from title on submit', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(ASSIGNMENT, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));

    expect(screen.queryByLabelText(/assignment slug/i)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/assignment title/i), 'Homework 2');
    await userEvent.type(screen.getByLabelText(/assignment prompt/i), 'Do the thing');
    await userEvent.click(screen.getByRole('button', { name: /add assignment/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/assignments' && (opts as RequestInit)?.method === 'POST',
      );
      expect(post).toBeTruthy();
      const body = JSON.parse(String((post![1] as RequestInit).body));
      expect(body.slug).toBe('homework-2');
      expect(body.module_id).toBe(2);
    });
  });

  it('Approved Objectives tab derives slug from label on submit', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(OBJECTIVE, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    expect(screen.queryByLabelText(/objective slug/i)).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/objective label/i), 'List Mutation');
    await userEvent.click(screen.getByRole('button', { name: /add objective/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/objectives' && (opts as RequestInit)?.method === 'POST',
      );
      expect(post).toBeTruthy();
      const body = JSON.parse(String((post![1] as RequestInit).body));
      expect(body.slug).toBe('list-mutation');
      expect(body.module_id).toBe(2);
    });
  });

  it('deletes a module via the × button after a delete-impact preview', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // Delete impact
    mockFetch.mockReturnValueOnce(makeResponse({ materials: 1, assignments: 1, objectives: 1 }));
    // DELETE
    mockFetch.mockReturnValueOnce(makeResponse({}, true, 204));
    // Reload detail
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, modules: [MODULE_2] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    await userEvent.click(screen.getByRole('button', { name: /delete module week 1/i }));

    await waitFor(() => screen.getByRole('button', { name: /confirm/i }));
    await userEvent.click(screen.getByRole('button', { name: /confirm/i }));

    await waitFor(() => {
      expectFetch('/courses/cs1-spring/modules/2', { method: 'DELETE' });
    });
  });

  it('exposes course-level debug only behind the More… toggle', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('CS1 Spring'));

    expect(screen.queryByRole('region', { name: /course-level debug/i })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /toggle course debug panel/i }));
    expect(screen.getByLabelText(/course-level debug/i)).toBeInTheDocument();
  });

  it('renders Candidate Objectives with approve / reject / merge / debug controls', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // candidateAction → approve
    mockFetch.mockReturnValueOnce(makeResponse({}));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    expect(screen.getByText('List mutability')).toBeInTheDocument();
    expect(screen.getByText('How lists mutate in place')).toBeInTheDocument();
    expect(screen.getByText('predicts append result')).toBeInTheDocument();
    expect(screen.getByText('Explains append mutates the existing list.')).toBeInTheDocument();
    expect(screen.getByText('Material covers mutation')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /approve candidate/i }));

    expectFetch('/courses/cs1-spring/objective-candidates/41/approve', { method: 'POST' });
  });

  it('edits a candidate field and updates the displayed row', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...CANDIDATE, label: 'Edited list mutability' }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /edit candidate label/i }));
    const labelInput = screen.getByRole('textbox', { name: /candidate label/i });
    await userEvent.clear(labelInput);
    await userEvent.type(labelInput, 'Edited list mutability');
    await userEvent.click(screen.getByRole('button', { name: /save candidate label/i }));

    const call = expectFetch('/courses/cs1-spring/objective-candidates/41', { method: 'PUT' });
    expect(fetchBody(call)).toEqual({ label: 'Edited list mutability' });
    await waitFor(() => expect(screen.getByText('Edited list mutability')).toBeInTheDocument());
  });

  it('edits, deletes, and adds candidate criteria', async () => {
    const editedCriteria = [
      { label: 'predict append mutation', description: 'Describe the mutated list after append.' },
    ];
    const addedCriteria = [
      { label: 'create list literal', description: 'Student writes a list literal.' },
    ];
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...CANDIDATE, criteria: editedCriteria }));
    mockFetch.mockReturnValueOnce(makeResponse({ ...CANDIDATE, criteria: [] }));
    mockFetch.mockReturnValueOnce(makeResponse({ ...CANDIDATE, criteria: addedCriteria }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /edit criterion 1/i }));
    await userEvent.clear(screen.getByLabelText(/criterion 1 label/i));
    await userEvent.type(screen.getByLabelText(/criterion 1 label/i), 'predict append mutation');
    await userEvent.clear(screen.getByLabelText(/criterion 1 description/i));
    await userEvent.type(screen.getByLabelText(/criterion 1 description/i), 'Describe the mutated list after append.');
    await userEvent.click(screen.getByRole('button', { name: /save criterion 1/i }));

    let calls = mockFetch.mock.calls.filter(([url, opts]) =>
      url === '/courses/cs1-spring/objective-candidates/41' && (opts as RequestInit).method === 'PUT',
    );
    expect(fetchBody(calls[0])).toEqual({ criteria: editedCriteria });
    await waitFor(() => expect(screen.getByText('predict append mutation')).toBeInTheDocument());

    await userEvent.click(screen.getByRole('button', { name: /delete criterion 1/i }));
    calls = mockFetch.mock.calls.filter(([url, opts]) =>
      url === '/courses/cs1-spring/objective-candidates/41' && (opts as RequestInit).method === 'PUT',
    );
    expect(fetchBody(calls[1])).toEqual({ criteria: [] });
    await waitFor(() => expect(screen.queryByText('predict append mutation')).not.toBeInTheDocument());

    await userEvent.click(screen.getByRole('button', { name: /add criterion/i }));
    await userEvent.type(screen.getByLabelText(/criterion 1 label/i), 'create list literal');
    await userEvent.type(screen.getByLabelText(/criterion 1 description/i), 'Student writes a list literal.');
    await userEvent.click(screen.getByRole('button', { name: /save criterion 1/i }));

    calls = mockFetch.mock.calls.filter(([url, opts]) =>
      url === '/courses/cs1-spring/objective-candidates/41' && (opts as RequestInit).method === 'PUT',
    );
    expect(fetchBody(calls[2])).toEqual({ criteria: addedCriteria });
    await waitFor(() => expect(screen.getByText('create list literal')).toBeInTheDocument());
  });

  it('Summary Browser tab disables Index button until module objectives have criteria', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objectives: [] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // SummaryBrowserTab mounts and calls loadModuleSummaries
    mockFetch.mockReturnValueOnce(makeResponse({ module: MODULE_1, objectives: [] }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    const indexBtn = await screen.findByRole('button', { name: /index materials for week-01/i });
    expect(indexBtn).toBeDisabled();
  });

  it('empty state offers a Create button and an Import link', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();

    expect(await screen.findByText(/no courses yet/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /create a new course/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /import a course package/i }));
    expect(mockNavigate).toHaveBeenCalledWith('course-packages');
  });

  it('Create a new course modal derives slug from title, POSTs /courses, and selects the new course', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([])); // initial empty
    mockFetch.mockReturnValueOnce(makeResponse(COURSE, true, 201)); // POST /courses
    mockFetch.mockReturnValueOnce(makeResponse([COURSE])); // reload courses
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, modules: [], materials: [], assignments: [], objectives: [], objective_candidates: [] })); // GET detail
    mockFetch.mockReturnValueOnce(makeResponse([])); // findings

    await renderView();
    await waitFor(() => screen.getByText(/no courses yet/i));

    await userEvent.click(screen.getByRole('button', { name: /create a new course/i }));
    expect(screen.getByRole('dialog', { name: /add course/i })).toBeInTheDocument();
    // No slug input — auto-derived from title.
    expect(screen.queryByLabelText(/course slug/i)).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/course title/i), 'CS1 Spring');
    // Preview shows derived slug.
    expect(screen.getByText('cs1-spring')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /^create course$/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, opts]) => String(u) === '/courses' && (opts as RequestInit)?.method === 'POST',
      );
      expect(post).toBeTruthy();
      const body = JSON.parse(String((post![1] as RequestInit).body));
      expect(body).toMatchObject({ slug: 'cs1-spring', title: 'CS1 Spring' });
      // Timezone is whatever the local Intl default is; just confirm it's sent.
      expect(typeof body.timezone).toBe('string');
      expect(body.timezone.length).toBeGreaterThan(0);
    });

    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /add course/i })).not.toBeInTheDocument();
    });
  });

  it('uploads an .ipynb material file and converts it to markdown', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    const notebookJson = JSON.stringify({
      cells: [{ cell_type: 'markdown', source: ['# Lists\n'] }],
      metadata: { kernelspec: { language: 'python' } },
      nbformat: 4,
      nbformat_minor: 0,
    });
    const file = new File([notebookJson], 'lists.ipynb', { type: 'application/x-ipynb+json' });

    const input = screen.getByLabelText(/material file/i) as HTMLInputElement;
    await userEvent.upload(input, file);

    const bodyTextarea = await screen.findByLabelText(/material body/i) as HTMLTextAreaElement;
    await waitFor(() => expect(bodyTextarea.value).toContain('# Lists'));
  });

  it('accepts dropped material files on the materials panel and derives title from filename', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    const file = new File(['# Linked Lists'], 'linked-lists.md', { type: 'text/markdown' });
    fireEvent.drop(screen.getByRole('region', { name: /materials upload area/i }), {
      dataTransfer: { files: [file] },
    });

    const titleInput = screen.getByLabelText(/material title/i) as HTMLInputElement;
    const bodyTextarea = screen.getByLabelText(/material body/i) as HTMLTextAreaElement;
    await waitFor(() => expect(bodyTextarea.value).toBe('# Linked Lists'));
    expect(titleInput.value).toBe('linked-lists');
    expect(screen.getByText('linked-lists')).toBeInTheDocument();
  });

  it('does not replace an existing material title when a file is dropped', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.type(screen.getByLabelText(/material title/i), 'Custom Title');

    const file = new File(['plain notes'], 'plain-notes.txt', { type: 'text/plain' });
    fireEvent.drop(screen.getByRole('region', { name: /materials upload area/i }), {
      dataTransfer: { files: [file] },
    });

    const titleInput = screen.getByLabelText(/material title/i) as HTMLInputElement;
    const bodyTextarea = screen.getByLabelText(/material body/i) as HTMLTextAreaElement;
    await waitFor(() => expect(bodyTextarea.value).toBe('plain notes'));
    expect(titleInput.value).toBe('Custom Title');
  });

  it('shows an error banner when an unsupported material file is dropped', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));

    const file = new File(['%PDF-1.4'], 'syllabus.pdf', { type: 'application/pdf' });
    fireEvent.drop(screen.getByRole('region', { name: /materials upload area/i }), {
      dataTransfer: { files: [file] },
    });

    expect(await screen.findByRole('alert')).toHaveTextContent(/unsupported material file type/i);
    expect(screen.getByLabelText(/material body/i)).toHaveValue('');
  });
});
