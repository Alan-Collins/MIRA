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

type FetchResponse = { ok: boolean; status: number; json: () => Promise<unknown> };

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
  });

  it('uploads a text file into the material body field', async () => {
    mockFetch.mockReturnValueOnce(makeResponse([COURSE]));
    mockFetch.mockReturnValueOnce(makeResponse(COURSE_DETAIL));

    await renderView();
    await waitFor(() => screen.getByText('Week 1'));
    const file = new File(['file body'], 'notes.md', { type: 'text/markdown' });
    fireEvent.change(screen.getByLabelText(/material file/i), { target: { files: [file] } });

    await waitFor(() => expect(screen.getByLabelText(/material body/i)).toHaveValue('file body'));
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
});
