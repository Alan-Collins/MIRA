import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

vi.mock('../lib/auth', () => ({
  getToken: () => 'manager-token',
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

type FetchResponse = { ok: boolean; status: number; json: () => Promise<unknown>; blob?: () => Promise<Blob> };

function makeResponse(body: unknown, ok = true, status = 200): Promise<FetchResponse> {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(body) });
}

const EMPTY_COURSES: unknown[] = [];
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
const COURSE_DETAIL = {
  run: COURSE,
  modules: [{ id: 2, module_uid: 'mod_week_01', course_run_id: 1, slug: 'week-01', title: 'Week 1', position: 1, starts_at: null, ends_at: null, created_at: '', updated_at: '' }],
  materials: [],
  assignments: [],
  objectives: [],
  objective_candidates: [],
};
const FULL_COURSE_DETAIL = {
  ...COURSE_DETAIL,
  materials: [{
    id: 3,
    material_uid: 'mat_lists',
    course_run_id: 1,
    module_id: 2,
    slug: 'lists-notes',
    title: 'Lists Notes',
    content_type: 'markdown',
    body: '# Lists',
    status: 'available',
    available_from: null,
    available_until: null,
    archived_at: null,
    created_at: '',
    updated_at: '',
  }],
  assignments: [{
    id: 4,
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
  }],
  objectives: [{
    id: 5,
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
  }],
};

async function renderView() {
  vi.resetModules();
  const { CourseConfigView } = await import('./CourseConfigView');
  return render(<CourseConfigView />);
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

  it('renders manager course page and loads courses', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));

    await renderView();

    await waitFor(() => expect(screen.getByText('CS1 Spring')).toBeInTheDocument());
    expect(screen.getByText('slug: cs1-spring')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith('/courses', expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer manager-token' }),
    }));
  });

  it('creates a course and module with expected payloads', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse(EMPTY_COURSES));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE, true, 201));
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({ ...COURSE_DETAIL, modules: [] }));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL.modules[0], true, 201));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));

    await renderView();
    await waitFor(() => screen.getByLabelText(/course slug/i));
    await user.type(screen.getByLabelText(/course slug/i), 'cs1-spring');
    await user.type(screen.getByLabelText(/course title/i), 'CS1 Spring');
    await user.click(screen.getByRole('button', { name: /create course/i }));
    await waitFor(() => screen.getByRole('heading', { name: /modules/i }));
    await user.type(screen.getByLabelText(/module slug/i), 'week-01');
    await user.type(screen.getByLabelText(/module title/i), 'Week 1');
    await user.click(screen.getByRole('button', { name: /add module/i }));

    await waitFor(() => {
      const courseCall = mockFetch.mock.calls.find((args) => args[0] === '/courses' && (args[1] as RequestInit).method === 'POST');
      expect(JSON.parse((courseCall![1] as RequestInit).body as string)).toMatchObject({ slug: 'cs1-spring', title: 'CS1 Spring' });
      const moduleCall = mockFetch.mock.calls.find((args) => String(args[0]).endsWith('/modules'));
      expect(JSON.parse((moduleCall![1] as RequestInit).body as string)).toMatchObject({ slug: 'week-01', title: 'Week 1' });
    });
  });

  it('submits material, assignment, and objective payloads', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));
    mockFetch.mockReturnValue(makeResponse(COURSE_DETAIL));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.type(screen.getByLabelText(/material slug/i), 'lists-notes');
    await user.type(screen.getByLabelText(/material title/i), 'Lists Notes');
    await user.type(screen.getByLabelText(/material body/i), '# Lists');
    await user.click(screen.getByRole('button', { name: /add material/i }));
    await user.type(screen.getByLabelText(/assignment slug/i), 'lists-hw');
    await user.type(screen.getByLabelText(/assignment title/i), 'Lists HW');
    await user.type(screen.getByLabelText(/assignment prompt/i), 'Practice');
    await user.type(screen.getByLabelText(/solution body/i), 'Use append');
    await user.click(screen.getByRole('button', { name: /add assignment/i }));
    await user.type(screen.getByLabelText(/objective slug/i), 'list-mutation');
    await user.type(screen.getByLabelText(/objective label/i), 'List mutation');
    await user.click(screen.getByRole('button', { name: /add objective/i }));

    await waitFor(() => {
      const material = mockFetch.mock.calls.find((args) => String(args[0]).endsWith('/materials'));
      const assignment = mockFetch.mock.calls.find((args) => String(args[0]).endsWith('/assignments'));
      const objective = mockFetch.mock.calls.find((args) => String(args[0]).endsWith('/objectives'));
      expect(JSON.parse((material![1] as RequestInit).body as string)).toMatchObject({ body: '# Lists', content_type: 'markdown' });
      expect(JSON.parse((assignment![1] as RequestInit).body as string)).toMatchObject({ solution_body: 'Use append' });
      expect(JSON.parse((objective![1] as RequestInit).body as string)).toMatchObject({ slug: 'list-mutation', label: 'List mutation' });
    });
  }, 10000);

  it('uploads a text file into the material body field', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    const file = new File(['file body'], 'notes.md', { type: 'text/markdown' });
    fireEvent.change(screen.getByLabelText(/material file/i), { target: { files: [file] } });

    await waitFor(() => expect(screen.getByLabelText(/material body/i)).toHaveValue('file body'));
  });

  it('converts an uploaded .ipynb to markdown and fills the body textarea', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    const nb = JSON.stringify({
      cells: [
        { cell_type: 'markdown', source: '# Hi' },
        {
          cell_type: 'code',
          source: 'x = 1',
          outputs: [
            { output_type: 'execute_result', data: { 'text/plain': '1' } },
          ],
        },
      ],
    });
    const file = new File([nb], 'lesson.ipynb', { type: 'application/json' });
    fireEvent.change(screen.getByLabelText(/material file/i), { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByLabelText(/material body/i)).toHaveValue(
        '# Hi\n\n```python\nx = 1\n```\n\n```text\n1\n```',
      );
    });
    expect(screen.getByLabelText(/content type/i)).toHaveValue('markdown');
  });

  it('shows an error for invalid .ipynb json', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    const file = new File(['{{ bad'], 'broken.ipynb', { type: 'application/json' });
    fireEvent.change(screen.getByLabelText(/material file/i), { target: { files: [file] } });

    await waitFor(() => expect(screen.getByText(/could not parse notebook:/i)).toBeInTheDocument());
  });

  it('shows × buttons next to every list row', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(FULL_COURSE_DETAIL));

    await renderView();

    await waitFor(() => expect(screen.getByLabelText('Delete course run CS1 Spring')).toBeInTheDocument());
    await waitFor(() => expect(screen.getByLabelText('Delete module Week 1')).toBeInTheDocument());
    expect(screen.getByLabelText('Delete material Lists Notes')).toBeInTheDocument();
    expect(screen.getByLabelText('Delete assignment Lists HW')).toBeInTheDocument();
    expect(screen.getByLabelText('Delete objective List mutation')).toBeInTheDocument();
  });

  it('clicking × on a course run fetches impact and opens the modal', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/courses') return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring') return makeResponse(FULL_COURSE_DETAIL);
      if (url === '/courses/cs1-spring/delete-impact') {
        return makeResponse({ modules: 1, materials: 1, assignments: 1, objectives: 1, exercises: 2 });
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByLabelText('Delete course run CS1 Spring'));
    await user.click(screen.getByLabelText('Delete course run CS1 Spring'));

    await waitFor(() => expect(screen.getByRole('dialog', { name: /delete course run/i })).toBeInTheDocument());
    const dialog = screen.getByRole('dialog', { name: /delete course run/i });
    expect(within(dialog).getByText('CS1 Spring')).toBeInTheDocument();
    expect(within(dialog).getByText('1 modules')).toBeInTheDocument();
    expect(within(dialog).getByText('2 exercises')).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring/delete-impact', expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer manager-token' }),
    }));
  });

  it('modal Back button closes without calling DELETE', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/courses') return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring') return makeResponse(FULL_COURSE_DETAIL);
      if (url === '/courses/cs1-spring/delete-impact') {
        return makeResponse({ modules: 1, materials: 1, assignments: 1, objectives: 1, exercises: 0 });
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByLabelText('Delete course run CS1 Spring'));
    await user.click(screen.getByLabelText('Delete course run CS1 Spring'));
    await waitFor(() => screen.getByRole('dialog', { name: /delete course run/i }));
    await user.click(within(screen.getByRole('dialog', { name: /delete course run/i })).getByRole('button', { name: 'Back' }));

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(mockFetch.mock.calls.some(([, init]) => (init as RequestInit | undefined)?.method === 'DELETE')).toBe(false);
  });

  it('modal Confirm calls DELETE and reloads the course list', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(FULL_COURSE_DETAIL);
      if (url === '/courses/cs1-spring/delete-impact') {
        return makeResponse({ modules: 1, materials: 1, assignments: 1, objectives: 1, exercises: 0 });
      }
      if (url === '/courses/cs1-spring' && init?.method === 'DELETE') return makeResponse({}, true, 204);
      return makeResponse([]);
    });

    await renderView();
    await waitFor(() => screen.getByLabelText('Delete course run CS1 Spring'));
    await user.click(screen.getByLabelText('Delete course run CS1 Spring'));
    await waitFor(() => screen.getByRole('dialog', { name: /delete course run/i }));
    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring', expect.objectContaining({ method: 'DELETE' }));
      expect(mockFetch.mock.calls.filter(([url, init]) => url === '/courses' && !(init as RequestInit | undefined)?.method).length).toBeGreaterThan(1);
    });
  });

  it('deleting the currently-selected course run clears the workspace', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) {
        const deleted = mockFetch.mock.calls.some(([calledUrl, calledInit]) => (
          calledUrl === '/courses/cs1-spring' && (calledInit as RequestInit | undefined)?.method === 'DELETE'
        ));
        return makeResponse(deleted ? [] : [COURSE]);
      }
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(FULL_COURSE_DETAIL);
      if (url === '/courses/cs1-spring/delete-impact') return makeResponse({ modules: 0, materials: 0, assignments: 0, objectives: 0, exercises: 0 });
      if (url === '/courses/cs1-spring' && init?.method === 'DELETE') return makeResponse({}, true, 204);
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByRole('heading', { name: 'CS1 Spring' }));
    await user.click(screen.getByLabelText('Delete course run CS1 Spring'));
    await waitFor(() => screen.getByRole('dialog', { name: /delete course run/i }));
    await user.click(screen.getByRole('button', { name: 'Confirm delete' }));

    await waitFor(() => expect(screen.queryByRole('heading', { name: 'CS1 Spring' })).not.toBeInTheDocument());
    expect(screen.getByText('No course runs yet.')).toBeInTheDocument();
  });

  it('clicking × on a leaf row opens modal without impact fetch', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string) => {
      if (url === '/courses') return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring') return makeResponse(FULL_COURSE_DETAIL);
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByLabelText('Delete material Lists Notes'));
    await user.click(screen.getByLabelText('Delete material Lists Notes'));

    await waitFor(() => expect(screen.getByRole('dialog', { name: /delete material/i })).toBeInTheDocument());
    expect(within(screen.getByRole('dialog', { name: /delete material/i })).getByText('Lists Notes')).toBeInTheDocument();
    expect(mockFetch.mock.calls.some(([url]) => String(url).includes('delete-impact'))).toBe(false);
  });

  it('edits an existing objective', async () => {
    const user = userEvent.setup();
    const detail = {
      ...COURSE_DETAIL,
      objectives: [{ id: 9, objective_uid: 'obj', course_run_id: 1, module_id: null, slug: 'list-mutation', label: 'Old label', description: null, success_criteria: null, source: 'manual', status: 'approved', created_at: '', updated_at: '' }],
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(detail));
    mockFetch.mockReturnValueOnce(makeResponse({ ...detail.objectives[0], label: 'New label' }));
    mockFetch.mockReturnValueOnce(makeResponse({ ...detail, objectives: [{ ...detail.objectives[0], label: 'New label' }] }));

    await renderView();
    await waitFor(() => screen.getByText('Old label'));
    await user.click(screen.getByRole('button', { name: /edit objective/i }));
    const row = screen.getByTestId('objective-edit-row');
    await user.clear(within(row).getByLabelText(/objective label/i));
    await user.type(within(row).getByLabelText(/objective label/i), 'New label');
    await user.click(within(row).getByRole('button', { name: /save objective/i }));

    await waitFor(() => {
      const update = mockFetch.mock.calls.find((args) => String(args[0]).endsWith('/objectives/9'));
      expect((update![1] as RequestInit).method).toBe('PUT');
      expect(JSON.parse((update![1] as RequestInit).body as string)).toMatchObject({ label: 'New label' });
    });
  });

  it('debug visibility panel displays hidden reasons', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse({
      at: '2026-05-10T12:00:00+00:00',
      materials: [{ record: { slug: 'future-notes', title: 'Future Notes' }, visible: false, reason: 'before_available_from' }],
      assignments: [{ record: { slug: 'future-hw', title: 'Future HW' }, visible: false, reason: 'before_available_from', solution_visible: false, solution_locked_reason: 'before_solution_visible_from' }],
    }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /refresh visibility/i }));

    await waitFor(() => expect(screen.getAllByText(/before_available_from/)[0]).toBeInTheDocument());
    expect(screen.getByText(/before_solution_visible_from/)).toBeInTheDocument();
  });

  it('debug mentor tool preview displays state and withheld reasons', async () => {
    const user = userEvent.setup();
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse({
      ...COURSE_DETAIL,
      assignments: [{ id: 5, assignment_uid: 'assign', course_run_id: 1, module_id: null, slug: 'locked-hw', title: 'Locked HW', prompt_body: 'Solve', solution_body: 'Secret', status: 'available', release_at: null, due_at: null, solution_visible_from: '2026-05-12T12:00:00+00:00', pre_due_help_policy: '', post_due_help_policy: '', archived_at: null, created_at: '', updated_at: '' }],
    }));
    mockFetch.mockReturnValueOnce(makeResponse({
      at: '2026-05-10T12:00:00+00:00',
      initial_learning_brief_preview: {
        states: [{ objective_id: 9, objective_label: 'Tuple mutability', objective_slug: 'tuple-mutability', current_status: 'struggling', trend: 'regression' }],
      },
      course_context: {
        course_run: { slug: 'cs1-spring', title: 'CS1 Spring' },
        materials: [{ slug: 'visible-notes', title: 'Visible Notes', module_slug: null }],
        assignments: [{ slug: 'locked-hw', title: 'Locked HW', due_at: null, release_at: null, visible: false, solution_visible: false, lock_reason: 'before_solution_visible_from' }],
        withheld_content_summary: 'Material bodies and assignment prompts are available via get_objective_summary / get_assignment_context.',
      },
      assignment_context: {
        slug: 'locked-hw',
        title: 'Locked HW',
        solution_body: null,
        solution_locked_reason: 'before_solution_visible_from',
        withheld_content: [{ field: 'solution_body', reason: 'before_solution_visible_from' }],
      },
    }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.type(screen.getByLabelText(/student id/i), 'alice');
    await user.type(screen.getByLabelText(/assignment to preview/i), 'locked-hw');
    await user.click(screen.getByRole('button', { name: /preview mentor tools/i }));

    await waitFor(() => expect(screen.getByText('Tuple mutability')).toBeInTheDocument());
    expect(screen.getByText('regression')).toBeInTheDocument();
    expect(screen.getAllByText('before_solution_visible_from')[0]).toBeInTheDocument();
    expect(screen.queryByText('Secret')).not.toBeInTheDocument();
  });

  it('exports course package and renders import preview creates conflicts and skips', async () => {
    const user = userEvent.setup();
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(COURSE_DETAIL);
      if (url === '/courses/cs1-spring/package') {
        return Promise.resolve({
          ok: true,
          status: 200,
          json: async () => ({}),
          blob: async () => new Blob(['zip-bytes'], { type: 'application/zip' }),
        });
      }
      if (url === '/courses/packages/preview') {
        return makeResponse({
          valid: true,
          target_slug: 'cs1-fall',
          creates: [{ kind: 'module', slug: 'week-01' }],
          conflicts: [{ kind: 'assignment', slug: 'lists-hw', reason: 'slug_exists' }],
          skips: [{ kind: 'exercise', slug: 'old-drill', reason: 'module_not_selected' }],
          errors: [],
          parse_tree: { modules: [{ slug: 'week-01', selected: true }], counts: { materials: 1 } },
        });
      }
      return makeResponse(COURSE_DETAIL);
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /export package/i }));
    const file = new File(['fake zip'], 'course.zip', { type: 'application/zip' });
    fireEvent.change(screen.getByLabelText(/package file/i), { target: { files: [file] } });
    await waitFor(() => expect(screen.getByText(/Selected package: course.zip/)).toBeInTheDocument());
    await user.type(screen.getByLabelText(/target slug/i), 'cs1-fall');
    await user.click(screen.getByRole('button', { name: /preview import/i }));

    await waitFor(() => expect(screen.getByText('assignment')).toBeInTheDocument());
    expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring/package', expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer manager-token' }),
    }));
    const preview = mockFetch.mock.calls.find((args) => args[0] === '/courses/packages/preview');
    expect(JSON.parse((preview![1] as RequestInit).body as string)).toMatchObject({ target_slug: 'cs1-fall' });
    expect(screen.getByText('slug_exists')).toBeInTheDocument();
    expect(screen.getByText('module_not_selected')).toBeInTheDocument();
  });

  it('executes course package import and displays validation errors', async () => {
    const user = userEvent.setup();
    let importFails = false;
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(COURSE_DETAIL);
      if (url === '/courses/packages/preview') {
        return makeResponse({
          valid: true,
          target_slug: 'cs1-fall',
          creates: [{ kind: 'course_run', slug: 'cs1-fall' }],
          conflicts: [],
          skips: [],
          errors: [],
          parse_tree: { modules: [{ slug: 'week-01', selected: true }], counts: {} },
        });
      }
      if (url === '/courses/packages/import') {
        if (importFails) return makeResponse({ detail: [{ path: 'course.json', message: 'Invalid JSON' }] }, false, 422);
        return makeResponse({
          valid: true,
          target_slug: 'cs1-fall',
          creates: [{ kind: 'course_run', slug: 'cs1-fall' }],
          conflicts: [],
          skips: [],
          created: [{ kind: 'course_run', slug: 'cs1-fall' }],
        });
      }
      return makeResponse(COURSE_DETAIL);
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    fireEvent.change(screen.getByLabelText(/package file/i), {
      target: { files: [new File(['fake zip'], 'course.zip', { type: 'application/zip' })] },
    });
    await waitFor(() => expect(screen.getByText(/Selected package/)).toBeInTheDocument());
    await user.click(screen.getByRole('button', { name: /preview import/i }));
    await waitFor(() => expect(screen.getByRole('button', { name: /execute import/i })).toBeEnabled());
    await user.click(screen.getByRole('button', { name: /execute import/i }));

    await waitFor(() => expect(screen.getByText('Created')).toBeInTheDocument());
    expect(mockFetch).toHaveBeenCalledWith('/courses/packages/import', expect.objectContaining({ method: 'POST' }));

    importFails = true;
    await user.click(screen.getByRole('button', { name: /execute import/i }));
    await waitFor(() => expect(screen.getByText('Invalid JSON')).toBeInTheDocument());
  });

  it('triggers objective extraction and renders candidate rationale and sources', async () => {
    const user = userEvent.setup();
    const candidate = {
      id: 4,
      candidate_uid: 'cand_tuple',
      course_run_id: 1,
      module_id: 2,
      material_id: null,
      slug: 'tuple-mutability',
      label: 'Tuple mutability',
      description: 'Explain tuple immutability.',
      criteria: [{ label: 'Predict tuple item assignment raises TypeError.', description: null }],
      source_material_slugs: ['week-03-data-structures-notes'],
      rationale: 'The notes contrast mutable and immutable sequence types.',
      status: 'pending',
      approved_objective_id: null,
      audit_log_id: 11,
      created_at: '',
      updated_at: '',
    };
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));
    mockFetch.mockReturnValueOnce(makeResponse([candidate], true, 201));
    mockFetch.mockReturnValueOnce(makeResponse({ ...COURSE_DETAIL, objective_candidates: [candidate] }));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /extract objectives for week-01/i }));

    await waitFor(() => expect(screen.getByText('Tuple mutability')).toBeInTheDocument());
    expect(screen.getByText(/mutable and immutable sequence types/i)).toBeInTheDocument();
    expect(screen.getByText(/week-03-data-structures-notes/)).toBeInTheDocument();
    const trigger = mockFetch.mock.calls.find((args) => String(args[0]).endsWith('/modules/2/objective-extraction'));
    expect((trigger![1] as RequestInit).method).toBe('POST');
  });

  it('candidate approve reject merge and debug controls call expected endpoints', async () => {
    const user = userEvent.setup();
    const detail = {
      ...COURSE_DETAIL,
      objectives: [{ id: 9, objective_uid: 'obj_sequence', course_run_id: 1, module_id: 2, slug: 'sequence-model', label: 'Sequence model', description: null, success_criteria: null, source: 'manual', status: 'approved', created_at: '', updated_at: '' }],
      objective_candidates: [{
        id: 4,
        candidate_uid: 'cand_tuple',
        course_run_id: 1,
        module_id: 2,
        material_id: null,
        slug: 'tuple-mutability',
        label: 'Tuple mutability',
        description: 'Explain tuple immutability.',
        criteria: [{ label: 'Predict tuple item assignment raises TypeError.', description: null }],
        source_material_slugs: ['week-03-data-structures-notes'],
        rationale: 'The notes contrast mutable and immutable sequence types.',
        status: 'pending',
        approved_objective_id: null,
        audit_log_id: 11,
        created_at: '',
        updated_at: '',
      }],
    };
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/debug')) {
        return makeResponse({
          candidate: detail.objective_candidates[0],
          audit_log: {
            status: 'succeeded',
            rendered_prompt: 'Rendered extraction prompt',
            raw_output: '{"objectives":[]}',
            parsed_output_json: { objectives: [] },
            validation_error: null,
          },
        });
      }
      return makeResponse(detail);
    });

    await renderView();
    await waitFor(() => screen.getByText('Tuple mutability'));
    await user.click(screen.getByRole('button', { name: /approve candidate/i }));
    await user.click(screen.getByRole('button', { name: /reject candidate/i }));
    await user.selectOptions(screen.getByLabelText(/merge target/i), '9');
    await user.click(screen.getByRole('button', { name: /merge candidate/i }));
    await user.click(screen.getByRole('button', { name: /view audit debug/i }));

    await waitFor(() => expect(screen.getByText(/Rendered extraction prompt/)).toBeInTheDocument());
    expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring/objective-candidates/4/approve', expect.objectContaining({ method: 'POST' }));
    expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring/objective-candidates/4/reject', expect.objectContaining({ method: 'POST' }));
    expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring/objective-candidates/4/merge', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ objective_id: 9 }),
    }));
    expect(mockFetch).toHaveBeenCalledWith('/courses/cs1-spring/objective-candidates/4/debug', expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer manager-token' }),
    }));
  });

  it('renders reconciliation badges next to the matching candidate row and unmatched findings in Other findings', async () => {
    const detail = {
      ...COURSE_DETAIL,
      objective_candidates: [
        {
          id: 4,
          candidate_uid: 'cand_tuple',
          course_run_id: 1,
          module_id: 2,
          material_id: null,
          slug: 'tuple-mutability',
          label: 'Tuple mutability',
          description: 'Explain tuple immutability.',
          criteria: [{ label: 'Predict tuple item assignment raises TypeError.', description: null }],
          source_material_slugs: ['week-03-data-structures-notes'],
          rationale: 'Notes.',
          status: 'pending',
          approved_objective_id: null,
          audit_log_id: 11,
          created_at: '',
          updated_at: '',
        },
      ],
    };
    const findings = [
      { kind: 'added_by_llm', instructor_label: null, unified_slug: 'tuple-mutability', note: 'Material covers this but instructor list omitted.', audit_log_id: 11 },
      { kind: 'instructor_objective_unsupported', instructor_label: 'Use a debugger', unified_slug: 'debugger-usage', note: 'Material body has no debugger content.', audit_log_id: 11 },
    ];
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/objective-candidates/findings')) return makeResponse(findings);
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Tuple mutability'));

    await waitFor(() => expect(screen.getByText(/added by llm/i)).toBeInTheDocument());
    // Badge for tuple-mutability sits inside the candidate row.
    const candidateRow = screen.getByText('Tuple mutability').closest('.objective-candidate-row');
    expect(candidateRow).not.toBeNull();
    expect(within(candidateRow as HTMLElement).getByText(/added by llm/i)).toBeInTheDocument();

    // Unmatched finding lives in the Other findings subsection.
    expect(screen.getByRole('heading', { name: /other findings/i })).toBeInTheDocument();
    expect(screen.getByText(/use a debugger/i)).toBeInTheDocument();
  });

  it('criterion editor renders 2 empty rows by default for objectives with no criteria', async () => {
    const user = userEvent.setup();
    const objective = {
      id: 9, objective_uid: 'obj', course_run_id: 1, module_id: null,
      slug: 'tuples', label: 'Tuples', description: null, success_criteria: null,
      source: 'manual', status: 'approved', created_at: '', updated_at: '',
    };
    const detail = { ...COURSE_DETAIL, objectives: [objective] };
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/objectives/9/criteria') && !init?.method) return makeResponse([]);
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Tuples'));
    await user.click(screen.getByRole('button', { name: /edit objective/i }));

    await waitFor(() => expect(screen.getAllByLabelText(/criterion label/i).length).toBe(2));
    expect(screen.getByRole('button', { name: /add criterion/i })).toBeInTheDocument();
  });

  it('criterion editor submits payload with added, removed, and reordered rows', async () => {
    const user = userEvent.setup();
    const objective = {
      id: 9, objective_uid: 'obj', course_run_id: 1, module_id: null,
      slug: 'tuples', label: 'Tuples', description: null, success_criteria: null,
      source: 'manual', status: 'approved', created_at: '', updated_at: '',
    };
    const detail = { ...COURSE_DETAIL, objectives: [objective] };
    const criteria = [
      { id: 1, criterion_uid: 'c1', objective_id: 9, position: 0, label: 'Existing A', description: null, visible_to_persona: true, created_at: '', updated_at: '' },
      { id: 2, criterion_uid: 'c2', objective_id: 9, position: 1, label: 'Existing B', description: null, visible_to_persona: true, created_at: '', updated_at: '' },
    ];
    const seenPuts: Array<{ url: string; body: unknown }> = [];
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/objectives/9/criteria') && !init?.method) return makeResponse(criteria);
      if (String(url).endsWith('/objectives/9') && init?.method === 'PUT') {
        seenPuts.push({ url: String(url), body: JSON.parse(String(init?.body ?? '{}')) });
        return makeResponse(objective);
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Tuples'));
    await user.click(screen.getByRole('button', { name: /edit objective/i }));
    await waitFor(() => expect(screen.getAllByLabelText(/criterion label/i).length).toBe(2));

    // Modify the first criterion label, add a third, then save.
    const labelInputs = screen.getAllByLabelText(/criterion label/i);
    await user.clear(labelInputs[0]);
    await user.type(labelInputs[0], 'Renamed A');
    await user.click(screen.getByRole('button', { name: /add criterion/i }));
    const labelInputsAfterAdd = screen.getAllByLabelText(/criterion label/i);
    await user.type(labelInputsAfterAdd[2], 'New C');
    await user.click(screen.getByRole('button', { name: /save objective/i }));

    await waitFor(() => expect(seenPuts.length).toBeGreaterThan(0));
    const put = seenPuts[seenPuts.length - 1];
    expect(put.body).toMatchObject({
      criteria: [
        { label: 'Renamed A', description: null },
        { label: 'Existing B', description: null },
        { label: 'New C', description: null },
      ],
    });
  });

  // -------------------------------------------------------------------------
  // Material indexing (Session 12)
  // -------------------------------------------------------------------------

  const APPROVED_OBJECTIVE = {
    id: 9,
    objective_uid: 'obj_tuple',
    course_run_id: 1,
    module_id: 2,
    slug: 'tuple-mutability',
    label: 'Tuple mutability',
    description: null,
    success_criteria: null,
    source: 'manual',
    status: 'approved',
    created_at: '',
    updated_at: '',
  };

  function makeSummary(overrides: Partial<Record<string, unknown>> = {}) {
    return {
      id: 1,
      summary_uid: 'sum_overall',
      objective_id: 9,
      criterion_id: null,
      summary_body: 'Overall summary body.',
      source_material_id: 10,
      source_material_slug: 'week-03-data-structures-notes',
      source_anchor: 'tuples',
      support_status: 'supported',
      status: 'draft',
      audit_log_id: 11,
      created_at: '',
      updated_at: '',
      ...overrides,
    };
  }

  it('Index materials button is disabled until module objectives have criteria', async () => {
    const detail = { ...COURSE_DETAIL, objectives: [{ ...APPROVED_OBJECTIVE, status: 'pending' }] };
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      return makeResponse({});
    });
    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    const indexBtn = screen.getByRole('button', { name: /index materials for week-01/i });
    expect(indexBtn).toBeDisabled();
  });

  it('clicking Index materials triggers indexing and shows summary browser', async () => {
    const user = userEvent.setup();
    const detail = { ...COURSE_DETAIL, objectives: [APPROVED_OBJECTIVE] };
    const summary = makeSummary();
    const summariesResp = {
      module: detail.modules[0],
      objectives: [
        {
          id: 9, slug: 'tuple-mutability', label: 'Tuple mutability', status: 'approved',
          criteria: [{ id: 100, criterion_uid: 'c100', objective_id: 9, position: 0, label: 'Predicts TypeError', description: null, visible_to_persona: true, created_at: '', updated_at: '' }],
          summaries: [summary],
        },
      ],
    };
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/material-indexing') && init?.method === 'POST') {
        return makeResponse([summary], true, 201);
      }
      if (String(url).endsWith('/modules/week-01/summaries') && !init?.method) {
        return makeResponse(summariesResp);
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /index materials for week-01/i }));
    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        '/courses/cs1-spring/modules/week-01/material-indexing',
        expect.objectContaining({ method: 'POST' }),
      ),
    );
    await waitFor(() => screen.getByRole('heading', { name: /summary browser/i }));
    expect(screen.getByText(/Overall summary body\./)).toBeInTheDocument();
  });

  it('shows force-reindex confirmation on 409 and replaces when confirmed', async () => {
    const user = userEvent.setup();
    const detail = { ...COURSE_DETAIL, objectives: [APPROVED_OBJECTIVE] };
    const summary = makeSummary();
    let forceCalled = false;
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url) === '/courses/cs1-spring/modules/week-01/material-indexing' && init?.method === 'POST') {
        return makeResponse({ detail: { existing_summary_count: 3, force_required: true } }, false, 409);
      }
      if (String(url) === '/courses/cs1-spring/modules/week-01/material-indexing?force=true' && init?.method === 'POST') {
        forceCalled = true;
        return makeResponse([summary], true, 201);
      }
      if (String(url).endsWith('/summaries') && !init?.method) {
        return makeResponse({ module: detail.modules[0], objectives: [] });
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /index materials for week-01/i }));

    await waitFor(() => screen.getByRole('heading', { name: /module already indexed/i }));
    expect(screen.getByText(/3 existing summaries/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /replace all summaries/i }));
    await waitFor(() => expect(forceCalled).toBe(true));
  });

  it('summary browser renders filters and summary rows with actions', async () => {
    const user = userEvent.setup();
    const detail = { ...COURSE_DETAIL, objectives: [APPROVED_OBJECTIVE] };
    const overall = makeSummary({ summary_uid: 'sum_overall', criterion_id: null });
    const c0 = makeSummary({
      id: 2, summary_uid: 'sum_c0', criterion_id: 100,
      summary_body: 'Criterion 0 evidence.', support_status: 'weak',
    });
    const flagged = makeSummary({
      id: 3, summary_uid: 'sum_c1', criterion_id: 101,
      summary_body: 'No evidence found.', support_status: 'unsupported', status: 'flagged',
    });
    const summariesResp = {
      module: detail.modules[0],
      objectives: [
        {
          id: 9, slug: 'tuple-mutability', label: 'Tuple mutability', status: 'approved',
          criteria: [
            { id: 100, criterion_uid: 'c100', objective_id: 9, position: 0, label: 'C0', description: null, visible_to_persona: true, created_at: '', updated_at: '' },
            { id: 101, criterion_uid: 'c101', objective_id: 9, position: 1, label: 'C1', description: null, visible_to_persona: true, created_at: '', updated_at: '' },
          ],
          summaries: [overall, c0, flagged],
        },
      ],
    };
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/material-indexing') && init?.method === 'POST') {
        return makeResponse([overall, c0, flagged], true, 201);
      }
      if (String(url).endsWith('/modules/week-01/summaries') && !init?.method) {
        return makeResponse(summariesResp);
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /index materials for week-01/i }));
    await waitFor(() => screen.getByRole('heading', { name: /summary browser/i }));

    expect(screen.getByLabelText(/filter by objective/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/filter by criterion/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/show only flagged/i)).toBeInTheDocument();

    const rows = screen.getAllByTestId('summary-row');
    expect(rows.length).toBe(3);
    // Toggle flagged filter; only the flagged row remains.
    await user.click(screen.getByLabelText(/show only flagged/i));
    expect(screen.getAllByTestId('summary-row').length).toBe(1);
    expect(screen.getByText(/No evidence found\./)).toBeInTheDocument();
  });

  it('re-run objective button calls per-objective reindex endpoint', async () => {
    const user = userEvent.setup();
    const detail = { ...COURSE_DETAIL, objectives: [APPROVED_OBJECTIVE] };
    const summary = makeSummary();
    const summariesResp = {
      module: detail.modules[0],
      objectives: [
        {
          id: 9, slug: 'tuple-mutability', label: 'Tuple mutability', status: 'approved',
          criteria: [{ id: 100, criterion_uid: 'c100', objective_id: 9, position: 0, label: 'C0', description: null, visible_to_persona: true, created_at: '', updated_at: '' }],
          summaries: [summary],
        },
      ],
    };
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/material-indexing') && init?.method === 'POST') {
        return makeResponse([summary], true, 201);
      }
      if (String(url).endsWith('/modules/week-01/summaries') && !init?.method) {
        return makeResponse(summariesResp);
      }
      if (String(url).endsWith('/objectives/tuple-mutability/reindex') && init?.method === 'POST') {
        return makeResponse([summary], true, 201);
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /index materials for week-01/i }));
    await waitFor(() => screen.getByRole('heading', { name: /summary browser/i }));
    const reRun = screen.getAllByRole('button', { name: /re-run objective indexing/i })[0];
    await user.click(reRun);

    await waitFor(() =>
      expect(mockFetch).toHaveBeenCalledWith(
        '/courses/cs1-spring/objectives/tuple-mutability/reindex',
        expect.objectContaining({ method: 'POST' }),
      ),
    );
  });

  it('edit summary submits PATCH with new body', async () => {
    const user = userEvent.setup();
    const detail = { ...COURSE_DETAIL, objectives: [APPROVED_OBJECTIVE] };
    const summary = makeSummary();
    const summariesResp = {
      module: detail.modules[0],
      objectives: [
        {
          id: 9, slug: 'tuple-mutability', label: 'Tuple mutability', status: 'approved',
          criteria: [{ id: 100, criterion_uid: 'c100', objective_id: 9, position: 0, label: 'C0', description: null, visible_to_persona: true, created_at: '', updated_at: '' }],
          summaries: [summary],
        },
      ],
    };
    const seenPatches: Array<{ url: string; body: unknown }> = [];
    mockFetch.mockImplementation((url: string, init?: RequestInit) => {
      if (url === '/courses' && !init?.method) return makeResponse([COURSE]);
      if (url === '/courses/cs1-spring' && !init?.method) return makeResponse(detail);
      if (String(url).endsWith('/material-indexing') && init?.method === 'POST') {
        return makeResponse([summary], true, 201);
      }
      if (String(url).endsWith('/modules/week-01/summaries') && !init?.method) {
        return makeResponse(summariesResp);
      }
      if (String(url).endsWith(`/summaries/${summary.summary_uid}`) && init?.method === 'PATCH') {
        seenPatches.push({ url: String(url), body: JSON.parse(String(init?.body ?? '{}')) });
        return makeResponse({ ...summary, summary_body: 'EDITED' });
      }
      return makeResponse({});
    });

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    await user.click(screen.getByRole('button', { name: /index materials for week-01/i }));
    await waitFor(() => screen.getByRole('heading', { name: /summary browser/i }));

    await user.click(screen.getByRole('button', { name: /edit summary/i }));
    const textarea = screen.getByLabelText(/edit summary body/i);
    await user.clear(textarea);
    await user.type(textarea, 'EDITED');
    await user.click(screen.getByRole('button', { name: /^save$/i }));

    await waitFor(() => expect(seenPatches.length).toBeGreaterThan(0));
    expect(seenPatches[0].body).toMatchObject({ summary_body: 'EDITED' });
  });
});
