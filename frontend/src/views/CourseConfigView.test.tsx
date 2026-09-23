import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

vi.mock('../lib/auth', () => ({
  getToken: () => 'manager-token',
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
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

const SECTION = {
  id: 5,
  section_uid: 'sec_unit_1',
  course_run_id: 1,
  slug: 'unit-1',
  title: 'Unit 1',
  position: 0,
  created_at: '',
  updated_at: '',
  runner_image_id: null,
};

const MODULE_1 = {
  id: 2,
  module_uid: 'mod_week_01',
  course_run_id: 1,
  section_id: 5,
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
  section_id: 5,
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
  synopsis: 'Practise list mutation',
  aliases: [],
};

const OBJECTIVE = {
  id: 31,
  objective_uid: 'obj_lists',
  course_run_id: 1,
  module_id: 2,
  slug: 'list-mutation',
  label: 'List mutation',
  description: null,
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
  criteria: [{ label: 'predicts append result' }],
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
  sections: [SECTION],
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
    // The view's first request is the selectable runner-image list (used by the
    // section image pickers). Answer it here so each test's own queued
    // responses line up with the course fetches it cares about.
    mockFetch.mockReturnValueOnce(
      makeResponse({ images: [], builds_allowed: true, max_images: 10 })
    );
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

  it('scopes the module list to the selected section', async () => {
    const SECTION_2 = { ...SECTION, id: 6, section_uid: 'sec_unit_2', slug: 'unit-2', title: 'Unit 2', position: 1 };
    const MODULE_3 = { ...MODULE_2, id: 4, module_uid: 'mod_week_03', section_id: 6, slug: 'week-03', title: 'Week 3', position: 3 };
    const DETAIL = { ...FULL_DETAIL, sections: [SECTION, SECTION_2], modules: [MODULE_1, MODULE_2, MODULE_3] };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    const sidebar = await screen.findByLabelText(/module list/i);
    // All modules across both sections show before any section is selected.
    expect(within(sidebar).getByText('Week 1')).toBeInTheDocument();
    expect(within(sidebar).getByText('Week 2')).toBeInTheDocument();
    expect(within(sidebar).getByText('Week 3')).toBeInTheDocument();

    // Select the second section: only its module remains.
    await userEvent.click(within(sidebar).getByRole('button', { name: 'Unit 2' }));
    expect(within(sidebar).queryByText('Week 1')).not.toBeInTheDocument();
    expect(within(sidebar).queryByText('Week 2')).not.toBeInTheDocument();
    expect(within(sidebar).getByText('Week 3')).toBeInTheDocument();

    // "Show all sections" clears the scope.
    await userEvent.click(within(sidebar).getByRole('button', { name: /show all sections/i }));
    expect(within(sidebar).getByText('Week 1')).toBeInTheDocument();
    expect(within(sidebar).getByText('Week 3')).toBeInTheDocument();
  });

  // Two sections whose module positions both restart at 0 — the shape that used
  // to render interleaved ("Bash 1", "Python 1", "Bash 2", "Python 2") because
  // the flat list was sorted by position alone.
  const PY_SECTION = { ...SECTION, id: 7, section_uid: 'sec_py', slug: 'python', title: 'Python', position: 0 };
  const SH_SECTION = { ...SECTION, id: 8, section_uid: 'sec_sh', slug: 'bash', title: 'Bash', position: 1 };
  const TWO_SECTION_DETAIL = {
    ...FULL_DETAIL,
    sections: [PY_SECTION, SH_SECTION],
    modules: [
      { ...MODULE_1, id: 30, module_uid: 'mod_bash_1', section_id: 8, slug: 'bash-1', title: 'Bash 1', position: 0 },
      { ...MODULE_1, id: 31, module_uid: 'mod_py_1', section_id: 7, slug: 'python-1', title: 'Python 1', position: 0 },
      { ...MODULE_1, id: 32, module_uid: 'mod_bash_2', section_id: 8, slug: 'bash-2', title: 'Bash 2', position: 1 },
      { ...MODULE_1, id: 33, module_uid: 'mod_py_2', section_id: 7, slug: 'python-2', title: 'Python 2', position: 1 },
    ],
    materials: [],
    assignments: [],
    objectives: [],
    objective_candidates: [],
  };

  function moduleTitlesIn(sidebar: HTMLElement): string[] {
    return Array.from(sidebar.querySelectorAll('.module-row__select strong')).map(
      (el) => el.textContent ?? '',
    );
  }

  it('lists modules grouped by section order rather than interleaving them', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(TWO_SECTION_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    const sidebar = await screen.findByLabelText(/module list/i);
    await waitFor(() => expect(within(sidebar).getByText('Bash 1')).toBeInTheDocument());

    // Python leads because its *section* is first, not because of any name.
    expect(moduleTitlesIn(sidebar)).toEqual(['Python 1', 'Python 2', 'Bash 1', 'Bash 2']);
  });

  it('keeps module reordering within the module\'s own section', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(TWO_SECTION_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    const sidebar = await screen.findByLabelText(/module list/i);
    await waitFor(() => expect(within(sidebar).getByText('Bash 1')).toBeInTheDocument());

    // Last of the Python section: no "down" into the Bash section.
    expect(screen.getByRole('button', { name: /move module python 2 down/i })).toBeDisabled();
    // First of the Bash section: no "up" into the Python section.
    expect(screen.getByRole('button', { name: /move module bash 1 up/i })).toBeDisabled();
    // Within a section the moves stay live.
    expect(screen.getByRole('button', { name: /move module python 2 up/i })).toBeEnabled();
    expect(screen.getByRole('button', { name: /move module bash 1 down/i })).toBeEnabled();
  });

  it('swaps positions with the section neighbour when a module is moved', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(TWO_SECTION_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValue(makeResponse(TWO_SECTION_DETAIL));

    await renderView();
    const sidebar = await screen.findByLabelText(/module list/i);
    await waitFor(() => expect(within(sidebar).getByText('Bash 1')).toBeInTheDocument());

    await userEvent.click(screen.getByRole('button', { name: /move module bash 1 down/i }));

    await waitFor(() => {
      const puts = mockFetch.mock.calls.filter(
        ([, opts]) => (opts as RequestInit)?.method === 'PUT',
      );
      // Bash 1 (id 30) and Bash 2 (id 32) trade positions; no Python module is touched.
      expect(puts.map(([url]) => String(url))).toEqual([
        '/courses/cs1-spring/modules/30',
        '/courses/cs1-spring/modules/32',
      ]);
      const bodies = puts.map(([, opts]) => JSON.parse(String((opts as RequestInit).body)));
      expect(bodies.map((b) => b.position)).toEqual([1, 0]);
    });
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

  it('shows an advisory warning badge on a flagged criterion and toggles its messages', async () => {
    const flaggedCandidate = {
      ...CANDIDATE,
      criteria: [
        { label: 'predicts append result' },
        { label: 'Student understands lists.' },
      ],
      criterion_warnings: [
        [],
        [{ code: 'internal_state_verb', message: 'Leads with the internal-state verb "understands".' }],
      ],
    };
    const detail = { ...FULL_DETAIL, objective_candidates: [flaggedCandidate] };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    // The clean criterion has no badge; the flagged one does, with messages hidden until expanded.
    const badge = screen.getByRole('button', {
      name: /1 criterion suggestion for criterion 2/i,
    });
    expect(screen.queryByText(/internal-state verb/i)).not.toBeInTheDocument();

    await userEvent.click(badge);
    expect(screen.getByText(/internal-state verb/i)).toBeInTheDocument();

    await userEvent.click(badge);
    expect(screen.queryByText(/internal-state verb/i)).not.toBeInTheDocument();
  });

  it('shows module-scoped publish readiness in its own tab as a read-only view', async () => {
    // Both objectives belong to module 2 (Week 2).
    const coverage = {
      objectives: [
        {
          objective: { ...OBJECTIVE, id: 31, slug: 'covered', label: 'Covered', module_id: 2 },
          covered: true,
          practice_excluded: false,
          status: 'covered' as const,
          targeting_exercises: [{ id: 5, title: 'Lists Drill', kind: 'pair_coding' }],
        },
        {
          objective: { ...OBJECTIVE, id: 32, slug: 'gap', label: 'Gap', module_id: 2 },
          covered: false,
          practice_excluded: false,
          status: 'needs_attention' as const,
          targeting_exercises: [],
        },
      ],
      ready: false,
      published: false,
      published_at: null,
    };
    const detail = { ...FULL_DETAIL, coverage };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 2'));

    // The readiness pane is no longer always visible — it lives behind a tab.
    expect(screen.queryByTestId('publish-readiness')).not.toBeInTheDocument();

    // Publish button (top-left, next to More…) is disabled, and its tooltip names the
    // modules holding it up rather than stating the rule abstractly.
    const publishBtn = screen.getByRole('button', { name: /^publish$/i });
    expect(publishBtn).toBeDisabled();
    fireEvent.mouseEnter(publishBtn.closest('.tooltip-wrapper')!);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(/Week 1/);

    // Select the module that owns the objectives (module_id 2 = Week 1), then open
    // the readiness tab.
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /publish readiness/i }));

    // Status chips per objective, scoped to the selected module.
    expect(within(screen.getByTestId('coverage-covered')).getByText(/Covered — Lists Drill/)).toBeInTheDocument();
    expect(within(screen.getByTestId('coverage-gap')).getByText(/No exercises/)).toBeInTheDocument();

    // Read-only: objectives are changed in the Approved objectives tab, not here.
    expect(
      within(screen.getByTestId('publish-readiness')).queryByRole('button', { name: /exclude/i }),
    ).not.toBeInTheDocument();
  });

  it('scopes the readiness header badge to the selected module, not the whole course', async () => {
    // Week 1 (module 2) is clean; Week 2 (module 3) holds the course back.
    const coverage = {
      objectives: [
        {
          objective: { ...OBJECTIVE, id: 31, slug: 'covered', label: 'Covered', module_id: 2 },
          covered: true,
          practice_excluded: false,
          status: 'covered' as const,
          targeting_exercises: [{ id: 5, title: 'Lists Drill', kind: 'pair_coding' }],
        },
        {
          objective: { ...OBJECTIVE, id: 32, slug: 'gap', label: 'Gap', module_id: 3 },
          covered: false,
          practice_excluded: false,
          status: 'needs_attention' as const,
          targeting_exercises: [],
        },
      ],
      ready: false,
      published: false,
      published_at: null,
    };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, coverage }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 2'));

    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /publish readiness/i }));
    const panel = screen.getByTestId('publish-readiness');
    // The course is not ready, but this module is — the badge must say so.
    expect(within(panel).getByTestId('module-readiness-badge')).toHaveTextContent(/Module ready/i);

    await userEvent.click(screen.getByRole('button', { name: /^Week 2/ }));
    expect(within(panel).getByTestId('module-readiness-badge')).toHaveTextContent(/Module not ready/i);
  });

  it('blocks publishing when a covered objective has criteria no exercise targets', async () => {
    const coverage = {
      objectives: [
        {
          objective: { ...OBJECTIVE, id: 41, slug: 'covered', label: 'Covered', module_id: 2 },
          covered: true,
          practice_excluded: false,
          status: 'partly_covered' as const,
          targeting_exercises: [{ id: 7, title: 'Lists Drill', kind: 'pair_coding' }],
          untargeted_criteria: [{ criterion_uid: 'crit_b', label: 'Predict TypeError' }],
        },
      ],
      ready: false,
      criteria_gap_count: 1,
      published: false,
      published_at: null,
    };
    const detail = { ...FULL_DETAIL, coverage };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 2'));

    // Summary count sits near the publish action even before opening the tab.
    expect(screen.getByTestId('criteria-gap-summary')).toHaveTextContent(/1/);
    expect(screen.getByRole('button', { name: /^publish$/i })).toBeDisabled();

    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /publish readiness/i }));

    // The row reads "Partly covered" — an unmasterable criterion is a blocker, so the
    // label must not claim the objective is covered.
    const row = screen.getByTestId('coverage-covered');
    expect(within(row).getByText(/Partly covered — Lists Drill/)).toBeInTheDocument();
    expect(within(row).getByTestId('criteria-gap-warning')).toHaveTextContent(
      /No exercise targets:\s*Predict TypeError/,
    );
  });

  it('Approved Objectives excludes an objective from practice and un-excludes it', async () => {
    const coverage = {
      objectives: [
        {
          objective: OBJECTIVE,
          covered: false,
          practice_excluded: false,
          status: 'needs_attention' as const,
          targeting_exercises: [],
        },
      ],
      ready: false,
      published: false,
      published_at: null,
    };
    const detail = { ...FULL_DETAIL, coverage };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    const row = screen.getByTestId('objective-row-31');
    expect(within(row).getByRole('button', { name: /^Edit$/ })).toBeInTheDocument();

    // Excluding reloads the course; coverage comes back with the objective excluded.
    const excludedDetail = {
      ...detail,
      coverage: {
        ...coverage,
        ready: true,
        objectives: [
          { ...coverage.objectives[0], practice_excluded: true, status: 'excluded' as const },
        ],
      },
    };
    mockFetch.mockReturnValueOnce(makeResponse({}, true, 200)); // PUT objective
    mockFetch.mockReturnValueOnce(makeResponse(excludedDetail)); // reload detail
    mockFetch.mockReturnValueOnce(makeResponse([])); // reload findings

    await userEvent.click(within(row).getByRole('button', { name: /^Exclude$/ }));

    const putCall = expectFetch(/\/courses\/cs1-spring\/objectives\/31$/, { method: 'PUT' });
    expect(fetchBody(putCall)).toEqual({ practice_excluded: true });

    // The button flips to the reverse action once the objective is excluded.
    const excludeToggle = await within(screen.getByTestId('objective-row-31')).findByRole(
      'button',
      { name: /^Un-exclude$/ },
    );

    mockFetch.mockReturnValueOnce(makeResponse({}, true, 200));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await userEvent.click(excludeToggle);
    expect(fetchBody(mockFetch.mock.calls.at(-3))).toEqual({ practice_excluded: false });
  });

  it('Approved Objectives Edit and Exclude buttons explain themselves on hover', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    const row = screen.getByTestId('objective-row-31');
    const editWrapper = within(row).getByRole('button', { name: /^Edit$/ }).closest('.tooltip-wrapper')!;
    fireEvent.mouseEnter(editWrapper);
    expect(await screen.findByRole('tooltip')).toHaveTextContent('make changes to the objective');
    fireEvent.mouseLeave(editWrapper);

    const excludeWrapper = within(row)
      .getByRole('button', { name: /^Exclude$/ })
      .closest('.tooltip-wrapper')!;
    fireEvent.mouseEnter(excludeWrapper);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(
      'mark the objective as not planned for exercises',
    );
  });

  it('marks each criterion in the approved-objectives panel by its own targeting status', async () => {
    const coverage = {
      objectives: [
        {
          objective: OBJECTIVE,
          covered: true,
          practice_excluded: false,
          status: 'covered' as const,
          targeting_exercises: [{ id: 7, title: 'Lists Drill', kind: 'pair_coding' }],
          untargeted_criteria: [{ criterion_uid: 'crit_b', label: 'Predict TypeError' }],
        },
      ],
      ready: true,
      criteria_gap_count: 1,
      published: false,
      published_at: null,
    };
    const criteria = [
      {
        id: 1, criterion_uid: 'crit_a', objective_id: 31, position: 0,
        label: 'Append to a list', verb: 'writes', created_at: '', updated_at: '',
      },
      {
        id: 2, criterion_uid: 'crit_b', objective_id: 31, position: 1,
        label: 'Predict TypeError', verb: 'predicts', created_at: '', updated_at: '',
      },
    ];

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, coverage }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(criteria));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^List mutation \(/ }));

    const targeted = (await screen.findByText('Append to a list')).closest('[data-targeting]')!;
    expect(targeted).toHaveAttribute('data-targeting', 'targeted');
    expect(targeted).toHaveAttribute('title', 'targeted by an exercise');
    expect(within(targeted as HTMLElement).getByText('●')).toBeInTheDocument();

    const untargeted = screen.getByText('Predict TypeError').closest('[data-targeting]')!;
    expect(untargeted).toHaveAttribute('data-targeting', 'untargeted');
    expect(untargeted).toHaveAttribute('title', 'not targeted by any exercises');
    expect(within(untargeted as HTMLElement).getByText('○')).toBeInTheDocument();

    // The objective itself rolls up to "partial" — one of its two criteria has
    // no exercise, which the old all-or-nothing colouring hid entirely.
    const objective = screen.getByText('List mutation').closest('[data-targeting]')!;
    expect(objective).toHaveAttribute('data-targeting', 'partial');
    expect(within(objective as HTMLElement).getByText('◐')).toBeInTheDocument();
  });

  it('flags a module with unresolved objectives with a readiness indicator in the sidebar', async () => {
    const coverage = {
      objectives: [
        {
          objective: { ...OBJECTIVE, id: 32, slug: 'gap', label: 'Gap', module_id: 2 },
          covered: false,
          practice_excluded: false,
          status: 'needs_attention' as const,
          targeting_exercises: [],
        },
      ],
      ready: false,
      published: false,
      published_at: null,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, coverage }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    // Week 1 (module_id 2) owns the needy objective → its row carries the dot;
    // Week 2 (module_id 3) does not.
    const week1Btn = screen.getByRole('button', { name: /^Week 1/ });
    const week2Btn = screen.getByRole('button', { name: /^Week 2/ });
    expect(within(week1Btn).getByLabelText(/needing attention/i)).toBeInTheDocument();
    expect(within(week2Btn).queryByLabelText(/needing attention/i)).not.toBeInTheDocument();
  });

  it('surfaces module-less objectives under a synthetic Unassigned group', async () => {
    const coverage = {
      objectives: [
        {
          objective: { ...OBJECTIVE, id: 41, slug: 'orphan', label: 'Orphan', module_id: null },
          covered: false,
          practice_excluded: false,
          status: 'needs_attention' as const,
          targeting_exercises: [],
        },
      ],
      ready: false,
      published: false,
      published_at: null,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, coverage }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 2'));

    // The Unassigned group appears in the Modules pane; selecting it lists the orphan.
    await userEvent.click(screen.getByRole('button', { name: /unassigned objectives/i }));
    expect(within(screen.getByTestId('coverage-orphan')).getByText(/No exercises/)).toBeInTheDocument();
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
    // The derived slug is an internal identifier — never shown to the manager.
    expect(screen.queryByText(/url slug:/i)).not.toBeInTheDocument();
    expect(screen.queryByText('week-1')).not.toBeInTheDocument();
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

  it('adds a section via the Sections panel and POSTs its derived slug', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // Create section POST
    mockFetch.mockReturnValueOnce(makeResponse(SECTION, true, 201));
    // Reload detail
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByLabelText(/new section title/i));

    await userEvent.type(screen.getByLabelText(/new section title/i), 'Python');
    await userEvent.click(screen.getByRole('button', { name: /\+ add section/i }));

    await waitFor(() => {
      const createCall = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u).endsWith('/courses/cs1-spring/sections') && (opts as RequestInit)?.method === 'POST',
      );
      expect(createCall, 'expected POST /courses/cs1-spring/sections').toBeTruthy();
      const body = JSON.parse(((createCall![1] as RequestInit).body) as string);
      expect(body).toMatchObject({ slug: 'python', title: 'Python' });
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

  it('lays out the module row actions as edit/up over delete/down', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    const actions = screen
      .getByRole('button', { name: /edit module week 1/i })
      .closest('.module-row__actions');
    expect(actions).toBeTruthy();
    const labels = Array.from(actions!.querySelectorAll('button')).map((b) =>
      b.getAttribute('aria-label'),
    );
    expect(labels).toEqual([
      'Edit module Week 1',
      'Move module Week 1 up',
      'Delete module Week 1',
      'Move module Week 1 down',
    ]);
  });

  it('edits a module title and slug via the ✎ button, issuing a PUT', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // Edit module PUT
    mockFetch.mockReturnValueOnce(makeResponse({ ...MODULE_1, slug: 'intro-tuples', title: 'Intro to Tuples' }));
    // Reload detail
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    await userEvent.click(screen.getByRole('button', { name: /edit module week 1/i }));
    const dialog = screen.getByRole('dialog', { name: /edit module/i });
    const slugInput = within(dialog).getByLabelText(/url slug/i);
    await userEvent.clear(slugInput);
    await userEvent.type(slugInput, 'intro-tuples');
    await userEvent.click(within(dialog).getByRole('button', { name: /save changes/i }));

    await waitFor(() => {
      const putCall = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u).endsWith('/courses/cs1-spring/modules/2') && (opts as RequestInit)?.method === 'PUT',
      );
      expect(putCall, 'expected PUT /courses/cs1-spring/modules/2').toBeTruthy();
      expect(JSON.parse(String((putCall![1] as RequestInit).body))).toMatchObject({
        slug: 'intro-tuples',
        title: 'Week 1',
      });
    });
    await waitFor(() => {
      expect(screen.queryByRole('dialog', { name: /edit module/i })).not.toBeInTheDocument();
    });
  });

  it('surfaces the server detail message when editing a module to a duplicate slug', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'Module slug already exists. Rename to a unique slug.' }, false, 409),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    await userEvent.click(screen.getByRole('button', { name: /edit module week 1/i }));
    const dialog = screen.getByRole('dialog', { name: /edit module/i });
    const slugInput = within(dialog).getByLabelText(/url slug/i);
    await userEvent.clear(slugInput);
    await userEvent.type(slugInput, 'week-02');
    await userEvent.click(within(dialog).getByRole('button', { name: /save changes/i }));

    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(
        'Module slug already exists. Rename to a unique slug.',
      ),
    );
  });

  it('shows the module date window as one compact line in the course timezone', async () => {
    // 16:00 UTC == 12:00 EDT (America/New_York, May → DST).
    const datedModule = {
      ...MODULE_1,
      starts_at: '2026-05-10T16:00:00+00:00',
      ends_at: '2026-06-21T16:00:00+00:00',
    };
    const detail = { ...FULL_DETAIL, modules: [datedModule, MODULE_2] };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    expect(screen.getByText('May 10 → Jun 21 26')).toBeInTheDocument();
    // The full timestamps stay reachable on hover.
    expect(screen.getByText('May 10 → Jun 21 26')).toHaveAttribute(
      'title',
      expect.stringContaining('Starts'),
    );
  });

  it('surfaces an unset end date as "not set" on the module card', async () => {
    const datedModule = { ...MODULE_1, starts_at: '2026-05-10T16:00:00+00:00', ends_at: null };
    const detail = { ...FULL_DETAIL, modules: [datedModule, MODULE_2] };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    expect(screen.getByText('May 10 26 → not set')).toBeInTheDocument();
  });

  it('pre-fills the edit modal date pickers and PUTs offset-bearing ISO dates', async () => {
    const datedModule = { ...MODULE_1, starts_at: '2026-05-10T16:00:00+00:00', ends_at: null };
    const detail = { ...FULL_DETAIL, modules: [datedModule, MODULE_2] };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(datedModule)); // PUT
    mockFetch.mockReturnValueOnce(makeResponse(detail)); // reload detail
    mockFetch.mockReturnValueOnce(makeResponse([])); // reload findings

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    await userEvent.click(screen.getByRole('button', { name: /edit module week 1/i }));
    const dialog = screen.getByRole('dialog', { name: /edit module/i });
    // The stored UTC instant renders as the course-local wall clock in the picker.
    expect(within(dialog).getByLabelText(/starts at/i)).toHaveValue('2026-05-10T12:00');
    await userEvent.click(within(dialog).getByRole('button', { name: /save changes/i }));

    await waitFor(() => {
      const putCall = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u).endsWith('/courses/cs1-spring/modules/2') && (opts as RequestInit)?.method === 'PUT',
      );
      expect(putCall).toBeTruthy();
      expect(fetchBody(putCall)).toMatchObject({
        starts_at: '2026-05-10T12:00:00-04:00',
        ends_at: null,
      });
    });
  });

  it('converts add-module date picker values to offset-bearing ISO on create', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...MODULE_1, id: 99 }, true, 201)); // POST
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL)); // reload detail
    mockFetch.mockReturnValueOnce(makeResponse([])); // reload findings

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));

    await userEvent.click(screen.getByRole('button', { name: /\+ add module/i }));
    const dialog = screen.getByRole('dialog', { name: /add module/i });
    await userEvent.type(within(dialog).getByLabelText(/module title/i), 'Week 3');
    fireEvent.change(within(dialog).getByLabelText(/starts at/i), {
      target: { value: '2026-05-10T12:00' },
    });
    await userEvent.click(within(dialog).getByRole('button', { name: /create module/i }));

    await waitFor(() => {
      const postCall = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u).endsWith('/courses/cs1-spring/modules') && (opts as RequestInit)?.method === 'POST',
      );
      expect(postCall).toBeTruthy();
      expect(fetchBody(postCall)).toMatchObject({
        slug: 'week-3',
        starts_at: '2026-05-10T12:00:00-04:00',
        ends_at: null,
      });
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
    // The slug is derived on submit, never shown.
    expect(screen.queryByText('lists-notes')).not.toBeInTheDocument();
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
    await userEvent.type(screen.getByLabelText(/^synopsis/i), 'Loops over lists');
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

  it('Approved Objectives are rendered in ascending ID order', async () => {
    const obj_a = { ...OBJECTIVE, id: 99, slug: 'second', label: 'Z Second' };
    const obj_b = { ...OBJECTIVE, id: 5, slug: 'first', label: 'A First' };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objectives: [obj_a, obj_b] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    const rendered = screen.getAllByText(/^(A First|Z Second)$/).map((n) => n.textContent);
    expect(rendered).toEqual(['A First', 'Z Second']);
  });

  it('Approved Objectives Edit objective shows a Cancel button that reverts unsaved changes', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // criteria fetch for beginEditObjective
    mockFetch.mockReturnValueOnce(makeResponse([{ id: 1, criterion_uid: 'c', objective_id: OBJECTIVE.id, position: 0, label: 'Existing criterion' }]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const labelInput = await screen.findByDisplayValue('List mutation');
    await userEvent.clear(labelInput);
    await userEvent.type(labelInput, 'Mutated Label');
    expect(screen.getByDisplayValue('Mutated Label')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /cancel/i }));

    // Edit row gone, original label preserved.
    expect(screen.queryByDisplayValue('Mutated Label')).toBeNull();
    expect(screen.getByText('List mutation')).toBeInTheDocument();
    // No PUT issued.
    expect(
      mockFetch.mock.calls.some(
        ([url, opts]) =>
          String(url) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}` &&
          (opts as RequestInit | undefined)?.method === 'PUT',
      ),
    ).toBe(false);
  });

  it('Approved Objectives expands completion criteria when an objective is clicked', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // criteria fetch triggered by expanding the row (not by Edit)
    mockFetch.mockReturnValueOnce(
      makeResponse([
        { id: 1, criterion_uid: 'c', objective_id: OBJECTIVE.id, position: 0, label: 'Predicts append result' },
      ]),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    // Criteria not visible until the objective row is clicked.
    expect(screen.queryByText('Predicts append result')).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: /^List mutation \(/ }));

    expect(await screen.findByText('Predicts append result')).toBeInTheDocument();
    // It used the criteria endpoint, and no edit row was opened.
    expect(
      mockFetch.mock.calls.some(
        ([url]) => String(url) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}/criteria`,
      ),
    ).toBe(true);
    expect(screen.queryByTestId('objective-edit-row')).toBeNull();

    // Clicking again collapses it.
    await userEvent.click(screen.getByRole('button', { name: /^List mutation \(/ }));
    expect(screen.queryByText('Predicts append result')).toBeNull();
  });

  it('Approved Objectives row leads with Edit and shows no slug', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    const row = await screen.findByTestId(`objective-row-${OBJECTIVE.id}`);
    // The two edit actions come first so they line up in one column down the list.
    const buttons = within(row).getAllByRole('button');
    expect(buttons[0]).toHaveAccessibleName(/^Edit$/);
    expect(buttons[1]).toHaveAccessibleName(/^Exclude$/);
    expect(buttons[2]).toHaveAccessibleName(/list mutation/i);
    // The slug is an internal identifier and is not shown.
    expect(row.textContent).not.toContain(OBJECTIVE.slug);

    // The caret must keep its own class. The width/font-size rule that styles it
    // was once a bare `.record-row__expand > span` selector, which also matched
    // the targeting indicator's wrapper span sitting beside it and pinned the
    // objective name to 1ch wide — hence the class to target instead.
    expect(row.querySelector('.record-row__expand > .record-row__caret')).not.toBeNull();
    expect(row.querySelector('.record-row__expand > .criterion-target')).not.toBeNull();
  });

  it('Approved Objectives marks a practice-excluded objective excluded, not untargeted', async () => {
    const coverage = {
      objectives: [
        {
          objective: { ...OBJECTIVE, module_id: MODULE_1.id },
          covered: false,
          practice_excluded: true,
          status: 'excluded' as const,
          targeting_exercises: [],
        },
      ],
      ready: true,
      published: false,
      published_at: null,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, coverage }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    const row = await screen.findByTestId(`objective-row-${OBJECTIVE.id}`);
    const indicator = row.querySelector('.criterion-target') as HTMLElement;
    // Nothing is meant to target it, so it must not read as a coverage gap.
    expect(indicator.className).toContain('criterion-target--excluded');
    expect(indicator.className).not.toContain('criterion-target--untargeted');
    expect(indicator.textContent).toContain('—');
    expect(indicator.title).toMatch(/excluded from practice/i);
  });

  it('Approved Objectives Edit row uses a stacked layout class', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const editRow = await screen.findByTestId('objective-edit-row');
    expect(editRow.className).toContain('record-row--edit-stacked');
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
    // An objective requires at least one mastery criterion to save.
    await userEvent.type(screen.getByLabelText(/^criterion$/i), 'Predicts append result');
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

  it('Approved Objectives create form submits mastery criteria with the objective', async () => {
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

    await userEvent.type(screen.getByLabelText(/objective label/i), 'List Mutation');
    // The create form exposes the mastery-criteria editor. A criterion is a single
    // self-contained sentence in the label — there is no separate description field.
    await userEvent.type(screen.getByLabelText(/^criterion$/i), 'Predicts append result');
    await userEvent.click(screen.getByRole('button', { name: /add objective/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/objectives' && (opts as RequestInit)?.method === 'POST',
      );
      expect(post).toBeTruthy();
      const body = JSON.parse(String((post![1] as RequestInit).body));
      expect(body.criteria).toEqual([
        { label: 'Predicts append result', verb: 'predicts_traces' },
      ]);
    });
  });

  it('Approved Objectives create form blocks saving with no mastery criterion', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));

    // Fill the label but leave the criterion blank, then try to save.
    await userEvent.type(screen.getByLabelText(/objective label/i), 'List Mutation');
    await userEvent.click(screen.getByRole('button', { name: /add objective/i }));

    // No POST is made; an inline error explains the rubric requirement.
    expect(
      mockFetch.mock.calls.some(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/objectives' && (opts as RequestInit)?.method === 'POST',
      ),
    ).toBe(false);
    expect(screen.getByText(/at least one mastery criterion/i)).toBeInTheDocument();
  });

  it('Approved Objectives Edit objective edits the description and saves it', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // criteria fetch for beginEditObjective
    mockFetch.mockReturnValueOnce(makeResponse([{ id: 1, criterion_uid: 'c', objective_id: OBJECTIVE.id, position: 0, label: 'Existing criterion' }]));
    mockFetch.mockReturnValueOnce(makeResponse(OBJECTIVE));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const editRow = await screen.findByTestId('objective-edit-row');
    await userEvent.type(within(editRow).getByLabelText('Description'), 'How lists mutate in place');
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}` &&
          (opts as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeTruthy();
      const body = JSON.parse(String((put![1] as RequestInit).body));
      expect(body.description).toBe('How lists mutate in place');
    });
  });

  it('Approved Objectives Edit objective re-infers the verb when the criterion verb is rewritten', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // criteria fetch for beginEditObjective — a stored verb that label inference
    // would never have produced, as the extraction pipeline often yields.
    mockFetch.mockReturnValueOnce(makeResponse([{
      id: 1, criterion_uid: 'c', objective_id: OBJECTIVE.id, position: 0,
      label: 'Termination of append is stated', verb: 'states_defines',
    }]));
    mockFetch.mockReturnValueOnce(makeResponse(OBJECTIVE));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const editRow = await screen.findByTestId('objective-edit-row');
    const verbSelect = within(editRow).getByLabelText('Verb') as HTMLSelectElement;
    expect(verbSelect.value).toBe('states_defines');

    const criterionInput = within(editRow).getByLabelText(/^criterion$/i);
    await userEvent.clear(criterionInput);
    await userEvent.type(criterionInput, 'Predicts the result of append');

    // The verb select follows the rewritten main verb, and the save sends it.
    expect(verbSelect.value).toBe('predicts_traces');
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}` &&
          (opts as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeTruthy();
      const body = JSON.parse(String((put![1] as RequestInit).body));
      expect(body.criteria).toEqual([
        { criterion_uid: 'c', label: 'Predicts the result of append', verb: 'predicts_traces' },
      ]);
    });
  });

  it('Approved Objectives Edit objective sends each criterion back with its uid', async () => {
    // The uid is the criterion's identity everywhere else in MIRA (exercises target
    // criteria by uid). Dropping it on save makes the backend fall back to matching on
    // label, which re-mints the uid of every criterion whenever one is reworded — and
    // silently unlinks the untouched ones from the exercises that target them.
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse([
      { id: 1, criterion_uid: 'crit_aaa', objective_id: OBJECTIVE.id, position: 0,
        label: 'Writes an if check', verb: 'literal' },
      { id: 2, criterion_uid: 'crit_bbb', objective_id: OBJECTIVE.id, position: 1,
        label: 'Writes if/elif/else', verb: 'literal' },
    ]));
    mockFetch.mockReturnValueOnce(makeResponse(OBJECTIVE));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const editRow = await screen.findByTestId('objective-edit-row');
    const inputs = within(editRow).getAllByLabelText(/^criterion$/i);
    await userEvent.clear(inputs[1]);
    await userEvent.type(inputs[1], 'Writes any well-formed if check');
    // A criterion added in this edit has no uid yet — the backend creates it.
    await userEvent.click(within(editRow).getByRole('button', { name: /add criterion/i }));
    const withNew = within(editRow).getAllByLabelText(/^criterion$/i);
    await userEvent.type(withNew[2], 'Explains truthiness');
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}` &&
          (opts as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeTruthy();
      const body = JSON.parse(String((put![1] as RequestInit).body));
      expect(body.criteria).toEqual([
        { criterion_uid: 'crit_aaa', label: 'Writes an if check', verb: 'literal' },
        // The verb follows the rewritten label, as it does for any criterion edit —
        // but the uid rides along unchanged, which is the point.
        { criterion_uid: 'crit_bbb', label: 'Writes any well-formed if check', verb: 'writes_implements' },
        { label: 'Explains truthiness', verb: 'explains_justifies' },
      ]);
    });
  });

  it('warns when deleting a criterion left an exercise targeting nothing', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse([
      { id: 1, criterion_uid: 'crit_aaa', objective_id: OBJECTIVE.id, position: 0,
        label: 'Writes an if check', verb: 'literal' },
      { id: 2, criterion_uid: 'crit_bbb', objective_id: OBJECTIVE.id, position: 1,
        label: 'Writes if/elif/else', verb: 'literal' },
    ]));
    // Deleting a criterion is confirmed first; this test is about what it reports after.
    mockFetch.mockReturnValueOnce(makeResponse({
      students: 0, exercises: 2, unlinked_exercises: 1,
      unlinked_exercise_titles: ['Branching drill'],
    }));
    mockFetch.mockReturnValueOnce(makeResponse({
      ...OBJECTIVE,
      pruned_exercises: [
        { id: 12, title: 'Branching drill', unlinked_objective_slugs: ['list-mutation'] },
        { id: 19, title: 'Quiz 3', unlinked_objective_slugs: [] },
      ],
    }));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const editRow = await screen.findByTestId('objective-edit-row');
    await userEvent.click(within(editRow).getAllByRole('button', { name: /remove criterion/i })[1]);
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));
    await userEvent.click(await screen.findByRole('button', { name: /confirm delete/i }));

    const notice = await screen.findByTestId('criterion-prune-notice');
    // The exercise that lost its last targeted criterion is named, because that is the
    // consequence a manager would not predict from "I deleted a criterion".
    expect(notice).toHaveTextContent(/Branching drill/);
    expect(notice).toHaveTextContent(/no longer targets/i);
    // The one that merely had a uid pruned is counted, not alarmed about.
    expect(notice).toHaveTextContent(/2 exercises/);
  });

  it('says nothing when an objective edit pruned no exercise', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse([
      { id: 1, criterion_uid: 'crit_aaa', objective_id: OBJECTIVE.id, position: 0,
        label: 'Writes an if check', verb: 'literal' },
    ]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...OBJECTIVE, pruned_exercises: [] }));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));

    const editRow = await screen.findByTestId('objective-edit-row');
    const input = within(editRow).getByLabelText(/^criterion$/i);
    await userEvent.clear(input);
    await userEvent.type(input, 'Writes any if check');
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));

    await waitFor(() => expect(screen.queryByTestId('objective-edit-row')).toBeNull());
    expect(screen.queryByTestId('criterion-prune-notice')).toBeNull();
  });

  function mockObjectiveEditWithTwoCriteria() {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse([
      { id: 1, criterion_uid: 'crit_aaa', objective_id: OBJECTIVE.id, position: 0,
        label: 'Writes an if check', verb: 'literal' },
      { id: 2, criterion_uid: 'crit_bbb', objective_id: OBJECTIVE.id, position: 1,
        label: 'Writes if/elif/else', verb: 'literal' },
    ]));
  }

  async function openEditAndRemoveSecondCriterion() {
    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));
    const editRow = await screen.findByTestId('objective-edit-row');
    await userEvent.click(within(editRow).getAllByRole('button', { name: /remove criterion/i })[1]);
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));
    return editRow;
  }

  const IMPACT = {
    students: 3,
    exercises: 2,
    unlinked_exercises: 1,
    unlinked_exercise_titles: ['Branching drill'],
  };

  it('asks before a save that would delete a criterion, showing the impact', async () => {
    mockObjectiveEditWithTwoCriteria();
    mockFetch.mockReturnValueOnce(makeResponse(IMPACT));

    await openEditAndRemoveSecondCriterion();

    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent(/Writes if\/elif\/else/);
    expect(dialog).toHaveTextContent(/3 students/);
    expect(dialog).toHaveTextContent(/Branching drill/);
    // Nothing has been written yet — the PUT waits on the manager.
    expect(
      mockFetch.mock.calls.some(([, opts]) => (opts as RequestInit)?.method === 'PUT'),
    ).toBe(false);
    // And the impact was fetched for exactly the criterion being dropped.
    const impactCall = mockFetch.mock.calls.find(([u]) =>
      String(u).includes('criteria-delete-impact'),
    );
    expect(String(impactCall![0])).toContain('criterion_uids=crit_bbb');
    expect(String(impactCall![0])).not.toContain('crit_aaa');
  });

  it('saves once the criterion deletion is confirmed', async () => {
    mockObjectiveEditWithTwoCriteria();
    mockFetch.mockReturnValueOnce(makeResponse(IMPACT));
    mockFetch.mockReturnValueOnce(makeResponse({ ...OBJECTIVE, resettled_students: 3 }));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await openEditAndRemoveSecondCriterion();
    await userEvent.click(await screen.findByRole('button', { name: /confirm delete/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}` &&
          (opts as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeTruthy();
      const body = JSON.parse(String((put![1] as RequestInit).body));
      expect(body.criteria).toEqual([
        { criterion_uid: 'crit_aaa', label: 'Writes an if check', verb: 'literal' },
      ]);
    });
    expect(await screen.findByTestId('criterion-prune-notice')).toHaveTextContent(
      /3 students/,
    );
  });

  it('backing out saves nothing and puts the removed criterion back', async () => {
    // "Back" has to be a real undo: re-typing the label would mint a *new* criterion,
    // so without this the manager has no way to revert once they have seen the cost.
    mockObjectiveEditWithTwoCriteria();
    mockFetch.mockReturnValueOnce(makeResponse(IMPACT));

    const editRow = await openEditAndRemoveSecondCriterion();
    await userEvent.click(await screen.findByRole('button', { name: /keep criterion/i }));

    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(
      mockFetch.mock.calls.some(([, opts]) => (opts as RequestInit)?.method === 'PUT'),
    ).toBe(false);
    const inputs = within(editRow).getAllByLabelText(/^criterion$/i) as HTMLInputElement[];
    expect(inputs.map((i) => i.value)).toEqual([
      'Writes an if check',
      'Writes if/elif/else',
    ]);
  });

  it('a restored criterion keeps its uid, so re-saving deletes nothing', async () => {
    mockObjectiveEditWithTwoCriteria();
    mockFetch.mockReturnValueOnce(makeResponse(IMPACT));
    mockFetch.mockReturnValueOnce(makeResponse(OBJECTIVE));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    const editRow = await openEditAndRemoveSecondCriterion();
    await userEvent.click(await screen.findByRole('button', { name: /keep criterion/i }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === `/courses/cs1-spring/objectives/${OBJECTIVE.id}` &&
          (opts as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeTruthy();
      const body = JSON.parse(String((put![1] as RequestInit).body));
      // Both uids present ⇒ the backend updates in place and deletes nothing.
      expect(body.criteria).toEqual([
        { criterion_uid: 'crit_aaa', label: 'Writes an if check', verb: 'literal' },
        { criterion_uid: 'crit_bbb', label: 'Writes if/elif/else', verb: 'literal' },
      ]);
    });
    // The save went straight through — no second confirmation, nothing to confirm.
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('does not ask when the edit deletes no criterion', async () => {
    mockObjectiveEditWithTwoCriteria();
    mockFetch.mockReturnValueOnce(makeResponse(OBJECTIVE));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /^Edit$/ }));
    const editRow = await screen.findByTestId('objective-edit-row');
    const inputs = within(editRow).getAllByLabelText(/^criterion$/i);
    await userEvent.clear(inputs[1]);
    await userEvent.type(inputs[1], 'Writes any if check');
    await userEvent.click(within(editRow).getByRole('button', { name: /save objective/i }));

    await waitFor(() => {
      expect(
        mockFetch.mock.calls.some(([, opts]) => (opts as RequestInit)?.method === 'PUT'),
      ).toBe(true);
    });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(
      mockFetch.mock.calls.some(([u]) => String(u).includes('criteria-delete-impact')),
    ).toBe(false);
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

  it('renders Candidate Objectives with approve / reject / debug controls', async () => {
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
    expect(screen.getByText('Material covers mutation')).toBeInTheDocument();
    // No merge control is offered anymore.
    expect(screen.queryByRole('button', { name: /merge candidate/i })).toBeNull();
    await userEvent.click(screen.getByRole('button', { name: /approve candidate/i }));

    expectFetch('/courses/cs1-spring/objective-candidates/41/approve', { method: 'POST' });
  });

  it('audit debug panel: closes, hides the prompt, pretty-prints JSON, and toggles to markdown', async () => {
    const auditLog = {
      status: 'succeeded',
      rendered_prompt: 'SENSITIVE PROMPT TEXT should not render',
      input_json: {},
      output_config_json: {},
      raw_output: '{"objectives":[]}',
      parsed_output_json: {
        objectives: [
          {
            slug: 'list-mutability',
            label: 'List mutability',
            description: 'How lists mutate in place',
            criteria: [{ label: 'predicts append result', verb: 'predicts_traces' }],
          },
        ],
        reconciliation: [],
      },
      validation_error: null,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // viewCandidateDebug fetch
    mockFetch.mockReturnValueOnce(makeResponse({ candidate: CANDIDATE, audit_log: auditLog }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /view audit debug/i }));

    // Opens as a dialog over the page, not inline under a long candidate list;
    // the prompt is never shown.
    const panel = await screen.findByRole('dialog', { name: /audit debug/i });
    expect(within(panel).queryByText(/SENSITIVE PROMPT TEXT/)).toBeNull();

    // JSON is pretty-printed (indented, multi-line), not a single compact line.
    const pre = panel.querySelector('pre') as HTMLElement;
    expect(pre.textContent).toContain('\n  "objectives"');

    // Toggle to markdown → rendered document, no raw braces.
    await userEvent.click(within(panel).getByRole('button', { name: /^markdown$/i }));
    expect(within(panel).getByRole('heading', { name: /extracted objectives/i })).toBeInTheDocument();
    expect(panel.querySelector('pre')).toBeNull();

    // Close button dismisses the dialog.
    await userEvent.click(within(panel).getByRole('button', { name: /^close$/i }));
    expect(screen.queryByRole('dialog', { name: /audit debug/i })).toBeNull();
  });

  it('surfaces the server detail message when approve returns 409', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // candidateAction → approve fails with a 409 carrying guidance
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'Objective slug already exists. Rename to a unique slug.' }, false, 409),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));
    await userEvent.click(screen.getByRole('button', { name: /approve candidate/i }));

    await waitFor(() =>
      expect(screen.getByRole('alert')).toHaveTextContent(
        'Objective slug already exists. Rename to a unique slug.',
      ),
    );
  });

  it('filters out non-pending candidates from the Candidate Objectives view', async () => {
    const approved = { ...CANDIDATE, id: 42, label: 'Approved candidate', status: 'approved' };
    const rejected = { ...CANDIDATE, id: 43, label: 'Rejected candidate', status: 'rejected' };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [CANDIDATE, approved, rejected] }),
    );
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    expect(screen.getByText('List mutability')).toBeInTheDocument();
    expect(screen.queryByText('Approved candidate')).toBeNull();
    expect(screen.queryByText('Rejected candidate')).toBeNull();
  });

  it('scopes "Other findings" to the selected module and collapses them by default', async () => {
    // Each module's candidates carry their own extraction audit log; findings are
    // attributed to a module through that audit log id.
    const week1Candidate = { ...CANDIDATE, audit_log_id: 900 };
    const week2Candidate = {
      ...CANDIDATE,
      id: 42,
      candidate_uid: 'cand_week2',
      module_id: 3,
      slug: 'week-2-candidate',
      label: 'Week 2 candidate',
      audit_log_id: 901,
    };
    const findings = [
      {
        kind: 'instructor_objective_unsupported',
        instructor_label: 'Week 1 instructor objective',
        unified_slug: null,
        note: 'week one orphan note',
        audit_log_id: 900,
      },
      {
        kind: 'instructor_objective_unsupported',
        instructor_label: 'Week 2 instructor objective',
        unified_slug: null,
        note: 'week two orphan note',
        audit_log_id: 901,
      },
    ];
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [week1Candidate, week2Candidate] }),
    );
    mockFetch.mockReturnValueOnce(makeResponse(findings));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    const details = screen
      .getByText(/other findings/i)
      .closest('details') as HTMLDetailsElement;
    expect(details.open).toBe(false);

    expect(screen.getByText('week one orphan note')).toBeInTheDocument();
    expect(screen.queryByText('week two orphan note')).toBeNull();

    await userEvent.click(screen.getByRole('button', { name: /^Week 2/ }));
    expect(screen.getByText('week two orphan note')).toBeInTheDocument();
    expect(screen.queryByText('week one orphan note')).toBeNull();
  });

  it('hides "Other findings" when the selected module has none', async () => {
    const week2Candidate = {
      ...CANDIDATE,
      id: 42,
      candidate_uid: 'cand_week2',
      module_id: 3,
      slug: 'week-2-candidate',
      label: 'Week 2 candidate',
      audit_log_id: 901,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [CANDIDATE, week2Candidate] }),
    );
    mockFetch.mockReturnValueOnce(
      makeResponse([
        {
          kind: 'instructor_objective_unsupported',
          instructor_label: 'Week 2 instructor objective',
          unified_slug: null,
          note: 'week two orphan note',
          audit_log_id: 901,
        },
      ]),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    expect(screen.queryByText(/other findings/i)).toBeNull();
  });

  it('Reject candidate opens a confirmation modal; cancel issues no POST', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /reject candidate/i }));
    expect(screen.getByRole('dialog', { name: /reject candidate/i })).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole('dialog', { name: /reject candidate/i })).getByRole('button', { name: /^cancel$/i }));

    expect(
      mockFetch.mock.calls.some(
        ([url, opts]) =>
          String(url) === `/courses/cs1-spring/objective-candidates/${CANDIDATE.id}/reject` &&
          (opts as RequestInit | undefined)?.method === 'POST',
      ),
    ).toBe(false);
  });

  it('Reject candidate confirm dispatches the reject POST', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({}));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [{ ...CANDIDATE, status: 'rejected' }] }),
    );
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /reject candidate/i }));
    await userEvent.click(within(screen.getByRole('dialog', { name: /reject candidate/i })).getByRole('button', { name: /reject candidate/i }));

    expectFetch(`/courses/cs1-spring/objective-candidates/${CANDIDATE.id}/reject`, { method: 'POST' });
    await waitFor(() => expect(screen.queryByText('List mutability')).toBeNull());
  });

  it('Approve all fires approve for each visible candidate after confirmation', async () => {
    const cand2 = { ...CANDIDATE, id: 42, slug: 'tuples', label: 'Tuple immutability' };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [CANDIDATE, cand2] }),
    );
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // Two approve POSTs
    mockFetch.mockReturnValueOnce(makeResponse({}));
    mockFetch.mockReturnValueOnce(makeResponse({}));
    // Detail reload
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /^approve all/i }));
    const dialog = await screen.findByRole('dialog', { name: /approve all candidates/i });
    expect(within(dialog).getByText(/2/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: /approve all/i }));

    await waitFor(() => {
      const approves = mockFetch.mock.calls.filter(
        ([url, opts]) =>
          /\/objective-candidates\/\d+\/approve$/.test(String(url)) &&
          (opts as RequestInit | undefined)?.method === 'POST',
      );
      expect(approves).toHaveLength(2);
    });
  });

  it('Reject all fires reject for each visible candidate after confirmation', async () => {
    const cand2 = { ...CANDIDATE, id: 42, slug: 'tuples', label: 'Tuple immutability' };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [CANDIDATE, cand2] }),
    );
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({}));
    mockFetch.mockReturnValueOnce(makeResponse({}));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    await userEvent.click(screen.getByRole('button', { name: /^reject all/i }));
    const dialog = await screen.findByRole('dialog', { name: /reject all candidates/i });
    await userEvent.click(within(dialog).getByRole('button', { name: /reject all/i }));

    await waitFor(() => {
      const rejects = mockFetch.mock.calls.filter(
        ([url, opts]) =>
          /\/objective-candidates\/\d+\/reject$/.test(String(url)) &&
          (opts as RequestInit | undefined)?.method === 'POST',
      );
      expect(rejects).toHaveLength(2);
    });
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
      { label: 'predict append mutation', verb: 'predicts_traces' },
    ];
    const addedCriteria = [
      { label: 'create list literal', verb: 'writes_implements' },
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
    await userEvent.click(screen.getByRole('button', { name: /save criterion 1/i }));

    calls = mockFetch.mock.calls.filter(([url, opts]) =>
      url === '/courses/cs1-spring/objective-candidates/41' && (opts as RequestInit).method === 'PUT',
    );
    expect(fetchBody(calls[2])).toEqual({ criteria: addedCriteria });
    await waitFor(() => expect(screen.getByText('create list literal')).toBeInTheDocument());
  });

  it('Summary Browser tab shows a spinner and disables Index materials while pending; repeat clicks are ignored', async () => {
    const indexing = deferred<FetchResponse>();
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // SummaryBrowserTab mounts and loads summaries
    mockFetch.mockReturnValueOnce(makeResponse({ module: MODULE_1, objectives: [] }));
    // Index materials POST
    mockFetch.mockReturnValueOnce(indexing.promise);

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    const indexBtn = await screen.findByRole('button', { name: /index materials for week-01/i });
    expect(indexBtn).toBeEnabled();
    await userEvent.click(indexBtn);

    const pending = screen.getByRole('button', { name: /indexing materials/i });
    expect(pending).toBeDisabled();

    await userEvent.click(pending);
    const postCalls = mockFetch.mock.calls.filter(
      ([url, opts]) =>
        String(url) === '/courses/cs1-spring/modules/week-01/material-indexing' &&
        (opts as RequestInit | undefined)?.method === 'POST',
    );
    expect(postCalls).toHaveLength(1);

    indexing.resolve({ ok: true, status: 201, json: () => Promise.resolve([]) });
    // Allow finally to run
    await waitFor(() => expect(screen.queryByRole('button', { name: /indexing materials/i })).toBeNull());
  });

  it('Summary Browser tab opens the already-running modal on 409 already_running', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ module: MODULE_1, objectives: [] }));
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: { already_running: true, message: 'busy' } }, false, 409),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    const indexBtn = await screen.findByRole('button', { name: /index materials for week-01/i });
    await userEvent.click(indexBtn);

    expect(
      await screen.findByRole('dialog', { name: /material indexing already running/i }),
    ).toBeInTheDocument();
  });

  it('Summary Browser tab still opens the force-rerun panel on 409 force_required', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ module: MODULE_1, objectives: [] }));
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: { force_required: true, existing_summary_count: 3 } }, false, 409),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    const indexBtn = await screen.findByRole('button', { name: /index materials for week-01/i });
    await userEvent.click(indexBtn);

    expect(
      await screen.findByRole('dialog', { name: /force re-index confirmation/i }),
    ).toBeInTheDocument();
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

  it('Summary Browser tab Approve all bulk-approves visible non-approved summaries', async () => {
    const objWithCriteria = { ...OBJECTIVE };
    const criterion = { id: 100, criterion_uid: 'c1', objective_id: OBJECTIVE.id, position: 0, label: 'Crit A' };
    const summary_draft = {
      id: 1, summary_uid: 'sum_1', objective_id: OBJECTIVE.id, criterion_id: null,
      summary_body: 'Overall summary', source_material_id: MATERIAL.id,
      source_material_slug: MATERIAL.slug, source_anchor: 'top',
      support_status: 'supported', status: 'draft', audit_log_id: null,
      created_at: '', updated_at: '',
    };
    const summary_approved = { ...summary_draft, id: 2, summary_uid: 'sum_2', status: 'approved', summary_body: 'Other summary' };
    const moduleSummaries = {
      module: MODULE_1,
      objectives: [{ id: OBJECTIVE.id, slug: OBJECTIVE.slug, label: OBJECTIVE.label, status: 'approved', criteria: [criterion], summaries: [summary_draft, summary_approved] }],
    };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objectives: [objWithCriteria] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummaries));
    // patch summary
    mockFetch.mockReturnValueOnce(makeResponse({}));
    // refresh moduleSummaries
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummaries));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    await screen.findByText('Overall summary');
    await userEvent.click(screen.getByRole('button', { name: /^approve all/i }));
    const dialog = await screen.findByRole('dialog', { name: /approve all summaries/i });
    expect(within(dialog).getByText(/1/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: /approve all/i }));

    await waitFor(() => {
      const patch = mockFetch.mock.calls.find(
        ([url, opts]) =>
          String(url) === '/courses/cs1-spring/summaries/sum_1' &&
          (opts as RequestInit | undefined)?.method === 'PATCH',
      );
      expect(patch).toBeTruthy();
      const body = JSON.parse(String((patch![1] as RequestInit).body));
      expect(body).toEqual({ status: 'approved' });
    });
  });

  it('Summary Browser tab Delete unapproved deletes non-approved visible summaries', async () => {
    const objWithCriteria = { ...OBJECTIVE };
    const criterion = { id: 100, criterion_uid: 'c1', objective_id: OBJECTIVE.id, position: 0, label: 'Crit A' };
    const summary_draft = {
      id: 1, summary_uid: 'sum_1', objective_id: OBJECTIVE.id, criterion_id: null,
      summary_body: 'Overall summary', source_material_id: MATERIAL.id,
      source_material_slug: MATERIAL.slug, source_anchor: 'top',
      support_status: 'supported', status: 'draft', audit_log_id: null,
      created_at: '', updated_at: '',
    };
    const summary_approved = { ...summary_draft, id: 2, summary_uid: 'sum_2', status: 'approved', summary_body: 'Other summary' };
    const moduleSummaries = {
      module: MODULE_1,
      objectives: [{ id: OBJECTIVE.id, slug: OBJECTIVE.slug, label: OBJECTIVE.label, status: 'approved', criteria: [criterion], summaries: [summary_draft, summary_approved] }],
    };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objectives: [objWithCriteria] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummaries));
    mockFetch.mockReturnValueOnce(makeResponse({}, true, 204));
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummaries));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    await screen.findByText('Overall summary');
    await userEvent.click(screen.getByRole('button', { name: /delete unapproved/i }));
    const dialog = await screen.findByRole('dialog', { name: /delete unapproved summaries/i });
    await userEvent.click(within(dialog).getByRole('button', { name: /delete unapproved/i }));

    await waitFor(() => {
      const deletes = mockFetch.mock.calls.filter(
        ([url, opts]) =>
          /\/summaries\/sum_\d+$/.test(String(url)) &&
          (opts as RequestInit | undefined)?.method === 'DELETE',
      );
      expect(deletes).toHaveLength(1);
      expect(String(deletes[0][0])).toContain('sum_1');
    });
  });

  it('Summary Browser tab View details opens a modal showing extra fields', async () => {
    const objWithCriteria = { ...OBJECTIVE };
    const criterion = { id: 100, criterion_uid: 'c1', objective_id: OBJECTIVE.id, position: 0, label: 'Crit A' };
    const summary_full = {
      id: 1, summary_uid: 'sum_xyz', objective_id: OBJECTIVE.id, criterion_id: 100,
      summary_body: 'detail body', source_material_id: MATERIAL.id,
      source_material_slug: 'lists-notes', source_anchor: 'anchor-1',
      support_status: 'supported', status: 'draft', audit_log_id: 77,
      created_at: '2026-05-10T10:00:00+00:00',
      updated_at: '2026-05-11T10:00:00+00:00',
    };
    const moduleSummaries = {
      module: MODULE_1,
      objectives: [{ id: OBJECTIVE.id, slug: OBJECTIVE.slug, label: OBJECTIVE.label, status: 'approved', criteria: [criterion], summaries: [summary_full] }],
    };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objectives: [objWithCriteria] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummaries));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    await screen.findByText('detail body');
    await userEvent.click(screen.getByRole('button', { name: /view details/i }));

    const dialog = await screen.findByRole('dialog', { name: /summary details/i });
    expect(within(dialog).getByText(/sum_xyz/)).toBeInTheDocument();
    expect(within(dialog).getByText(/anchor-1/)).toBeInTheDocument();
    expect(within(dialog).getByText(/77/)).toBeInTheDocument();
    expect(within(dialog).getByText(/2026-05-10/)).toBeInTheDocument();
    // The objective and its source material are named, not slugged.
    expect(within(dialog).getByText('List mutation')).toBeInTheDocument();
    expect(within(dialog).getByText(/Lists Notes/)).toBeInTheDocument();
    expect(dialog.textContent).not.toContain('lists-notes');
    expect(dialog.textContent).not.toContain('list-mutation');
  });

  it('Summary detail modal shows indexed spans and deletes one on demand', async () => {
    const objWithCriteria = { ...OBJECTIVE };
    const criterion = { id: 100, criterion_uid: 'c1', objective_id: OBJECTIVE.id, position: 0, label: 'Crit A' };
    const summary_full = {
      id: 1, summary_uid: 'sum_xyz', objective_id: OBJECTIVE.id, criterion_id: null,
      summary_body: 'detail body', source_material_id: MATERIAL.id,
      source_material_slug: 'lists-notes', source_anchor: 'anchor-1',
      support_status: 'supported', status: 'draft', audit_log_id: null,
      spans: [
        {
          span_uid: 'span_aaa', source_material_slug: 'lists-notes',
          start_quote: 'Tuples cannot', end_quote: 'assignment',
          span_start: 0, span_end: 44, method: 'exact', score: 1.0,
          excerpt: 'Tuples cannot be modified by item assignment',
        },
      ],
      created_at: '2026-05-10T10:00:00+00:00', updated_at: '2026-05-11T10:00:00+00:00',
    };
    const moduleSummaries = {
      module: MODULE_1,
      objectives: [{ id: OBJECTIVE.id, slug: OBJECTIVE.slug, label: OBJECTIVE.label, status: 'approved', criteria: [criterion], summaries: [summary_full] }],
    };
    const moduleSummariesAfter = {
      module: MODULE_1,
      objectives: [{ id: OBJECTIVE.id, slug: OBJECTIVE.slug, label: OBJECTIVE.label, status: 'approved', criteria: [criterion], summaries: [{ ...summary_full, spans: [] }] }],
    };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, objectives: [objWithCriteria] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummaries));
    mockFetch.mockReturnValueOnce(makeResponse({}, true, 204)); // DELETE span
    mockFetch.mockReturnValueOnce(makeResponse(moduleSummariesAfter)); // refresh

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /summary browser/i }));

    await screen.findByText('detail body');
    await userEvent.click(screen.getByRole('button', { name: /view details/i }));

    const dialog = await screen.findByRole('dialog', { name: /summary details/i });
    expect(within(dialog).getByText(/Tuples cannot be modified by item assignment/)).toBeInTheDocument();
    expect(within(dialog).getByText(/exact · 1\.00/)).toBeInTheDocument();

    await userEvent.click(within(dialog).getByRole('button', { name: /^delete$/i }));

    await waitFor(() => {
      const del = mockFetch.mock.calls.find(
        ([url, opts]) =>
          String(url) === '/courses/cs1-spring/summaries/sum_xyz/spans/span_aaa' &&
          (opts as RequestInit | undefined)?.method === 'DELETE',
      );
      expect(del).toBeTruthy();
    });
    expect(within(dialog).queryByText(/Tuples cannot be modified/)).not.toBeInTheDocument();
  });

  it('Assignments tab indexes an assignment and renders its digest sections', async () => {
    const assignment = {
      id: 7, assignment_uid: 'asg7', course_run_id: 1, module_id: MODULE_1.id,
      slug: 'ispcr', title: 'In-silico PCR', prompt_body: 'Background... Task: do it.',
      solution_body: null, status: 'available', release_at: null, due_at: null,
      solution_visible_from: null, pre_due_help_policy: '', post_due_help_policy: '',
      archived_at: null, created_at: '', updated_at: '',
    };
    const digests = [
      {
        digest_uid: 'digest_p', assignment_id: 7, target: 'prompt',
        overview: 'Overview: in-silico PCR task.', assessed_objective_slugs: [OBJECTIVE.slug],
        sections: [
          { heading: 'Background', treatment: 'summarize', content: 'PCR topics named.' },
          { heading: 'Task', treatment: 'verbatim', content: 'Implement isPCR with BLASTN.' },
        ],
        status: 'draft', audit_log_id: 1, created_at: '', updated_at: '',
      },
    ];
    const detailBefore = { ...FULL_DETAIL, assignments: [assignment], assignment_digests: {} };
    const detailAfter = { ...FULL_DETAIL, assignments: [assignment], assignment_digests: { ispcr: digests } };

    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detailBefore));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse(digests, true, 201)); // POST index
    mockFetch.mockReturnValueOnce(makeResponse(detailAfter)); // loadDetail refresh

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));

    await screen.findByText('In-silico PCR');
    expect(screen.getByText(/Not yet indexed/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /index for mentor/i }));

    await screen.findByText('Overview: in-silico PCR task.');
    expect(screen.getByText('PCR topics named.')).toBeInTheDocument();
    expect(screen.getByText('Implement isPCR with BLASTN.')).toBeInTheDocument();
    // Assessed objectives are named by label, not by their internal slug.
    expect(screen.getByText(/assesses: List mutation/)).toBeInTheDocument();
    expect(screen.queryByText(/assesses: list-mutation/)).toBeNull();

    const indexCall = mockFetch.mock.calls.find(
      ([url, opts]) =>
        String(url) === '/courses/cs1-spring/assignments/ispcr/index' &&
        (opts as RequestInit | undefined)?.method === 'POST',
    );
    expect(indexCall).toBeTruthy();
  });

  it('Assignments tab sends picker dates as ISO in the course timezone', async () => {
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

    const due = screen.getByLabelText(/^due at/i);
    expect(due).toHaveAttribute('type', 'datetime-local');
    await userEvent.type(screen.getByLabelText(/assignment title/i), 'Homework 4');
    await userEvent.type(screen.getByLabelText(/^synopsis/i), 'Find genes containing HK domains');
    await userEvent.type(screen.getByLabelText(/also known as/i), 'Exercise 4, HW4, ');
    await userEvent.type(screen.getByLabelText(/assignment prompt/i), 'Do the thing');
    fireEvent.change(due, { target: { value: '2026-09-28T23:59' } });
    await userEvent.click(screen.getByRole('button', { name: /add assignment/i }));

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/assignments' && (opts as RequestInit)?.method === 'POST',
      );
      expect(post).toBeTruthy();
      const body = JSON.parse(String((post![1] as RequestInit).body));
      expect(body.due_at).toBe('2026-09-28T23:59:00-04:00');
      expect(body.release_at).toBeNull();
      expect(body.synopsis).toBe('Find genes containing HK domains');
      expect(body.aliases).toEqual(['Exercise 4', 'HW4']);
    });
  });

  it('Assignments tab edits an assignment and offers a re-index when the text changed', async () => {
    const assignment = { ...ASSIGNMENT, due_at: '2026-09-28T23:59:00-04:00' };
    const detail = { ...FULL_DETAIL, assignments: [assignment] };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...assignment, prompt_body: 'Practice more', index_stale: true }));
    mockFetch.mockReturnValueOnce(makeResponse(detail)); // refresh after save
    mockFetch.mockReturnValueOnce(makeResponse([], true, 201)); // POST index
    mockFetch.mockReturnValueOnce(makeResponse(detail)); // refresh after index

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));
    await userEvent.click(screen.getByRole('button', { name: /edit assignment lists hw/i }));

    const dialog = screen.getByRole('dialog', { name: /edit assignment/i });
    expect(within(dialog).getByLabelText(/^due at/i)).toHaveValue('2026-09-28T23:59');
    const prompt = within(dialog).getByLabelText(/assignment prompt/i);
    await userEvent.clear(prompt);
    await userEvent.type(prompt, 'Practice more');
    await userEvent.click(within(dialog).getByRole('button', { name: /save changes/i }));

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([u, opts]) =>
          String(u) === '/courses/cs1-spring/assignments/21' && (opts as RequestInit)?.method === 'PUT',
      );
      expect(put).toBeTruthy();
      const body = JSON.parse(String((put![1] as RequestInit).body));
      expect(body.prompt_body).toBe('Practice more');
      expect(body.due_at).toBe('2026-09-28T23:59:00-04:00');
    });
    const reindex = await screen.findByRole('dialog', { name: /re-index/i });
    expect(within(reindex).getByText(/only needed for substantial changes/i)).toBeInTheDocument();
    await userEvent.click(within(reindex).getByRole('button', { name: /re-index now/i }));

    await waitFor(() => expectFetch('/courses/cs1-spring/assignments/lists-hw/index', { method: 'POST' }));
  });

  it('Assignments tab does not offer a re-index when the index is still current', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...ASSIGNMENT, index_stale: false }));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));
    await userEvent.click(screen.getByRole('button', { name: /edit assignment lists hw/i }));
    await userEvent.click(screen.getByRole('button', { name: /save changes/i }));

    await waitFor(() => expect(screen.queryByRole('dialog', { name: /edit assignment/i })).toBeNull());
    expect(screen.queryByRole('dialog', { name: /re-index/i })).toBeNull();
  });

  it('Assignments tab shows why a save was rejected', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ detail: 'due_at: expected an ISO date-time such as 2026-09-28T23:59' }, false, 422),
    );

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));
    await userEvent.click(screen.getByRole('button', { name: /edit assignment lists hw/i }));
    await userEvent.click(screen.getByRole('button', { name: /save changes/i }));

    expect(await screen.findByText(/expected an ISO date-time/)).toBeInTheDocument();
  });

  it('Assignments tab warns about a stored date it cannot read', async () => {
    const assignment = { ...ASSIGNMENT, release_at: '9/23/2026 06:00' };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, assignments: [assignment] }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));
    await userEvent.click(screen.getByRole('button', { name: /edit assignment lists hw/i }));

    const dialog = screen.getByRole('dialog', { name: /edit assignment/i });
    expect(within(dialog).getByText(/9\/23\/2026 06:00/)).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/^release at/i)).toHaveValue('');
  });

  it('Assignments tab pre-fills a missing synopsis from the index overview', async () => {
    const assignment = { ...ASSIGNMENT, synopsis: '', aliases: [] };
    const digest = {
      digest_uid: 'digest_p', assignment_id: 21, target: 'prompt', overview: 'Practise list mutation.',
      assessed_objective_slugs: [], sections: [], status: 'draft', audit_log_id: 1,
      created_at: '', updated_at: '', stale: false,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({
      ...FULL_DETAIL, assignments: [assignment], assignment_digests: { 'lists-hw': [digest] },
    }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));
    await userEvent.click(screen.getByRole('button', { name: /edit assignment lists hw/i }));

    const dialog = screen.getByRole('dialog', { name: /edit assignment/i });
    expect(within(dialog).getByLabelText(/^synopsis/i)).toHaveValue('Practise list mutation.');
  });

  it('Assignments tab marks an out-of-date index', async () => {
    const digest = {
      digest_uid: 'digest_p', assignment_id: 21, target: 'prompt', overview: 'Old overview',
      assessed_objective_slugs: [], sections: [], status: 'draft', audit_log_id: 1,
      created_at: '', updated_at: '', stale: true,
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, assignment_digests: { 'lists-hw': [digest] } }));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /assignments/i }));

    expect(await screen.findByText(/built from earlier text/i)).toBeInTheDocument();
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
    // The slug is derived on submit, never shown.
    expect(screen.queryByText('cs1-spring')).not.toBeInTheDocument();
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

  it('lazily loads and saves must-cover seeds from the candidates tab', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    // Expanding the seed panel triggers the GET (nothing is fetched on tab open).
    mockFetch.mockReturnValueOnce(
      makeResponse({
        objectives: [
          {
            label: 'String immutability',
            description: null,
            criteria: [{ label: 'predicts s[0]=x raises TypeError' }],
          },
        ],
        criteria: [{ label: 'predicts 6/2 is a float' }],
      }),
    );
    const details = screen.getByText(/must-cover seeds/i).closest('details') as HTMLDetailsElement;
    details.open = true;
    fireEvent(details, new Event('toggle'));

    await waitFor(() =>
      expect(screen.getByLabelText(/seed objective 1 label/i)).toHaveValue('String immutability'),
    );
    expect(screen.getByLabelText(/^criterion 1$/i)).toHaveValue('predicts s[0]=x raises TypeError');
    expect(screen.getByLabelText(/^unparented criterion 1$/i)).toHaveValue('predicts 6/2 is a float');

    const objInput = screen.getByLabelText(/seed objective 1 label/i);
    await userEvent.clear(objInput);
    await userEvent.type(objInput, 'String immutability edited');
    mockFetch.mockReturnValueOnce(makeResponse({ objectives: [], criteria: [] }));
    await userEvent.click(screen.getByRole('button', { name: /save seeds/i }));

    const call = expectFetch(/\/courses\/cs1-spring\/modules\/2\/objective-seeds$/, {
      method: 'PUT',
    });
    expect(fetchBody(call)).toEqual({
      objectives: [
        {
          label: 'String immutability edited',
          description: null,
          criteria: ['predicts s[0]=x raises TypeError'],
        },
      ],
      criteria: ['predicts 6/2 is a float'],
    });
    await waitFor(() => expect(screen.getByText('Seeds saved.')).toBeInTheDocument());
  });

  it('shows seed provenance and reverts a rewritten criterion to the manager wording', async () => {
    const seededCandidate = {
      ...CANDIDATE,
      id: 55,
      label: 'String immutability',
      seed_origin: {
        seed_id: 'seed_obj_1',
        original_label: 'String immutability',
        rewritten: false,
        reason: null,
      },
      criteria: [
        {
          label: 'Student predicts that `s[0] = "b"` raises a TypeError.',
          seed_origin: {
            seed_id: 'seed_obj_1_c1',
            original_label: 'predicts s[0]=b raises TypeError',
            rewritten: true,
            reason: 'Added backtick formatting.',
          },
        },
      ],
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(
      makeResponse({ ...FULL_DETAIL, objective_candidates: [seededCandidate] }),
    );
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /candidate objectives/i }));

    // Objective chip (unedited) and criterion chip (edited) both render.
    expect(screen.getByRole('button', { name: 'Seeded' })).toBeInTheDocument();
    const editedChip = screen.getByRole('button', { name: /edited from your wording/i });
    await userEvent.click(editedChip);
    expect(screen.getByText('predicts s[0]=b raises TypeError')).toBeInTheDocument();
    expect(screen.getByText('Added backtick formatting.')).toBeInTheDocument();

    mockFetch.mockReturnValueOnce(
      makeResponse({
        ...seededCandidate,
        criteria: [{ ...seededCandidate.criteria[0], label: 'predicts s[0]=b raises TypeError' }],
      }),
    );
    await userEvent.click(screen.getByRole('button', { name: /revert to my wording/i }));

    const call = expectFetch('/courses/cs1-spring/objective-candidates/55', { method: 'PUT' });
    expect(fetchBody(call).criteria[0].label).toBe('predicts s[0]=b raises TypeError');
  });
});

// The clipboard is the escape hatch for taking a module's objectives somewhere
// MIRA cannot follow — a design doc, a colleague, an LLM chat.
describe('CourseConfigView — copy objectives as markdown', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    // The view's first request is the selectable runner-image list; answer it
    // so the course fetches below line up (see the top-level beforeEach).
    mockFetch.mockReturnValueOnce(
      makeResponse({ images: [], builds_allowed: true, max_images: 10 })
    );
    // Note: no vi.unstubAllGlobals() — it would also drop the file-level
    // `fetch` stub these tests depend on.
    vi.stubGlobal('navigator', { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
  });

  const coverage = {
    objectives: [
      {
        objective: OBJECTIVE,
        covered: false,
        practice_excluded: false,
        status: 'needs_attention' as const,
        targeting_exercises: [],
        criteria: [
          { criterion_uid: 'c-append', label: 'Append to a list', position: 0, verb: 'writes_implements' },
        ],
      },
    ],
    ready: false,
    published: false,
    published_at: null,
  };

  async function openObjectivesTab() {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...FULL_DETAIL, coverage }));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await userEvent.click(screen.getByRole('button', { name: /^Week 1/ }));
    await userEvent.click(screen.getByRole('tab', { name: /approved objectives/i }));
  }

  it('copies the module heading, criteria, verbs and targeting to the clipboard', async () => {
    const writeText = navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
    await openObjectivesTab();

    await userEvent.click(screen.getByRole('button', { name: /copy as markdown/i }));
    expect(writeText).toHaveBeenCalledOnce();
    const md = writeText.mock.calls[0][0] as string;
    expect(md).toContain('# Week 1');
    expect(md).toContain('## ○ List mutation');
    expect(md).toContain('* ○ (writes / implements) Append to a list');
  });

  it('confirms the copy on the button', async () => {
    await openObjectivesTab();

    await userEvent.click(screen.getByRole('button', { name: /copy as markdown/i }));
    await waitFor(() => expect(screen.getByRole('button', { name: /copied/i })).toBeInTheDocument());
  });
});


// Sandbox images follow the same copy-down rule as `language`: a section names a
// default, and exercises authored beneath it inherit that at save time.
describe('CourseConfigView — section runner image', () => {
  const IMAGES = {
    images: [
      {
        id: 1, slug: 'default', title: 'Default (Python 3.12 + Bash)', description: '',
        packages: [], tag: 'mira-runner:1', status: 'ready', default_mem_limit_mb: null,
        is_builtin: true, built_at: null, size_bytes: null,
      },
      {
        id: 2, slug: 'pandas-lab', title: 'Pandas Lab', description: 'pandas',
        packages: ['pandas'], tag: 'mira-runner-pandas-lab:1', status: 'ready',
        default_mem_limit_mb: 512, is_builtin: false, built_at: null, size_bytes: null,
      },
    ],
    builds_allowed: true,
    max_images: 10,
  };

  beforeEach(() => {
    mockFetch.mockReset();
    mockFetch.mockReturnValueOnce(makeResponse(IMAGES));
  });

  it('offers the deployment images for a section', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();

    const picker = await screen.findByLabelText(/image for section Unit 1/i);
    expect(within(picker).getByRole('option', { name: /Pandas Lab/ })).toBeInTheDocument();
  });

  it('omits the built-in image, which is what "Default" already means', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();

    const picker = await screen.findByLabelText(/image for section Unit 1/i);
    expect(within(picker).queryByRole('option', { name: /Python 3.12 \+ Bash/ })).toBeNull();
    expect(within(picker).getByRole('option', { name: /Default image/ })).toBeInTheDocument();
  });

  it('saves the selected image against the section', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValue(makeResponse(FULL_DETAIL));

    await renderView();
    const picker = await screen.findByLabelText(/image for section Unit 1/i);
    await userEvent.selectOptions(picker, '2');

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([url, init]) => init?.method === 'PUT' && String(url).includes('/sections/5')
      );
      expect(put).toBeTruthy();
      expect(fetchBody(put)).toEqual({ runner_image_id: 2 });
    });
  });

  it('sends an explicit null when a section goes back to the default image', async () => {
    // Not an omitted key: the section is being set *back* to the deployment
    // default, which an absent field would not express.
    const withImage = {
      ...FULL_DETAIL,
      sections: [{ ...SECTION, runner_image_id: 2 }],
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(withImage));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValue(makeResponse(withImage));

    await renderView();
    const picker = await screen.findByLabelText(/image for section Unit 1/i);
    expect(picker).toHaveValue('2');

    await userEvent.selectOptions(picker, '');

    await waitFor(() => {
      const put = mockFetch.mock.calls.find(
        ([url, init]) => init?.method === 'PUT' && String(url).includes('/sections/5')
      );
      expect(fetchBody(put)).toEqual({ runner_image_id: null });
    });
  });

  it('still renders the sections when the image list cannot be loaded', async () => {
    mockFetch.mockReset();
    mockFetch.mockReturnValueOnce(makeResponse({}, false, 500));
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();

    expect(await screen.findByLabelText(/image for section Unit 1/i)).toBeInTheDocument();
  });
});

describe('CourseConfigView — deleting a course run', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    mockFetch.mockReturnValueOnce(makeResponse([]));
  });

  it('shows the run-wide impact and requires the slug typed before deleting', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    // delete-impact
    mockFetch.mockReturnValueOnce(
      makeResponse({ modules: 2, materials: 1, assignments: 1, objectives: 1, exercises: 4 }),
    );
    // DELETE, then the reload of the (now empty) course list
    mockFetch.mockReturnValueOnce(makeResponse({}, true, 204));
    mockFetch.mockReturnValueOnce(makeResponse([]));

    await renderView();
    await waitFor(() => screen.getByText('CS1 Spring'));

    await userEvent.click(screen.getByRole('button', { name: /delete course run/i }));

    await waitFor(() => screen.getByRole('dialog', { name: /delete course run/i }));
    expect(screen.getByText('4 exercises')).toBeInTheDocument();

    // Deleting a run destroys a whole term of student work, so the confirm
    // button stays inert until the manager has typed the run's own slug.
    const confirm = screen.getByRole('button', { name: /confirm delete/i });
    expect(confirm).toBeDisabled();

    await userEvent.type(screen.getByLabelText(/type .* to confirm/i), 'cs1-spring');
    expect(confirm).toBeEnabled();
    await userEvent.click(confirm);

    await waitFor(() => {
      expectFetch('/courses/cs1-spring', { method: 'DELETE' });
    });
  });

  it('does not delete when the typed slug does not match', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([]));
    mockFetch.mockReturnValueOnce(makeResponse({ modules: 2, exercises: 4 }));

    await renderView();
    await waitFor(() => screen.getByText('CS1 Spring'));
    await userEvent.click(screen.getByRole('button', { name: /delete course run/i }));
    await waitFor(() => screen.getByRole('dialog', { name: /delete course run/i }));

    await userEvent.type(screen.getByLabelText(/type .* to confirm/i), 'cs1-sprin');
    expect(screen.getByRole('button', { name: /confirm delete/i })).toBeDisabled();

    expect(
      mockFetch.mock.calls.some(
        ([u, opts]) => String(u) === '/courses/cs1-spring' && (opts as RequestInit)?.method === 'DELETE',
      ),
    ).toBe(false);
  });
});
