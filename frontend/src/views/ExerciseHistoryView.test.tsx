import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockGetUserRole = vi.fn();
const mockAuthedFetch = vi.fn();

vi.mock('../lib/auth', () => ({
  authedFetch: (...args: unknown[]) => mockAuthedFetch(...args),
  getUserRole: () => mockGetUserRole(),
  getUsername: () => 'alice',
}));

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));

// Stub the heavy evidence modal so we can assert it opens with the right source.
vi.mock('../components/manager/EvidenceModal', () => ({
  EvidenceModal: (props: { convId: string; source: string }) => (
    <div data-testid="evidence-modal">{props.source}:{props.convId}</div>
  ),
}));

const STUDENT_ENTRIES = [
  { conv_id: 'c-new', kind: 'student', title: 'Recursion', exercise_id: 7, exercise_title: 'Recursion', created_at: '2026-06-02T15:00:00Z', last_message_at: null, archived: false, starred: false },
  { conv_id: 'c-arch', kind: 'pair_coder', title: null, exercise_id: 8, exercise_title: 'Lists', created_at: '2026-06-02T12:00:00Z', last_message_at: null, archived: true, starred: true },
  { conv_id: 'c-old', kind: 'student', title: 'Loops', exercise_id: 9, exercise_title: 'Loops', created_at: '2026-05-20T12:00:00Z', last_message_at: null, archived: false, starred: false },
];

const STUDENTS = [
  { id: 1, username: 'alice', preferred_name: 'Alice A', role: 'user' },
  { id: 2, username: 'bob', preferred_name: null, role: 'user' },
  { id: 9, username: 'admin', preferred_name: null, role: 'manager' },
];

const MANAGER_ENTRIES = [
  { conv_id: 'm-1', kind: 'student', title: 'Recursion', exercise_id: 7, exercise_title: 'Recursion', created_at: '2026-06-02T15:00:00Z', last_message_at: null, archived: false },
];

const RUNS = [{ slug: 'run-1', published: true, starts_at: '2026-01-01T00:00:00Z' }];
const MODULES = [
  { id: 10, title: 'Loops', starts_at: null, ends_at: null },
  { id: 11, title: 'Files', starts_at: null, ends_at: null },
];

function searchRow(over: Record<string, unknown> = {}) {
  return {
    conv_id: 's-1', kind: 'student', title: 'Recursion', exercise_id: 7,
    exercise_title: 'Recursion', module_id: 10, module_title: 'Loops',
    user_id: 1, username: 'alice', preferred_name: 'Alice A',
    created_at: '2026-06-02T15:00:00Z', last_message_at: null,
    archived: false, processed: true, is_test_run: false, ...over,
  };
}

const SEARCH_PAGE = {
  items: [searchRow(), searchRow({ conv_id: 's-2', user_id: 2, username: 'bob', preferred_name: null, title: 'Lists' })],
  total: 2,
};

/** Every `/manager/exercise-history?...` URL the view has requested, in order. */
function searchCalls(): string[] {
  return mockAuthedFetch.mock.calls
    .map((c) => String(c[0]))
    .filter((u) => u.startsWith('/manager/exercise-history'));
}

function lastSearchCall(): string {
  const calls = searchCalls();
  return calls[calls.length - 1] ?? '';
}

function jsonResponse(data: unknown, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(data) });
}

async function renderView(routeState?: { convId?: string }) {
  vi.resetModules();
  const { ExerciseHistoryView } = await import('./ExerciseHistoryView');
  return render(<ExerciseHistoryView routeState={routeState} />);
}

beforeEach(() => {
  mockGetUserRole.mockReset();
  mockAuthedFetch.mockReset();
  mockAuthedFetch.mockImplementation((url: string) => {
    if (url === '/me/exercise-history') return jsonResponse(STUDENT_ENTRIES);
    if (url === '/manager/users') return jsonResponse(STUDENTS);
    if (typeof url === 'string' && url.startsWith('/manager/students/')) return jsonResponse(MANAGER_ENTRIES);
    if (typeof url === 'string' && url.startsWith('/manager/exercise-history')) return jsonResponse(SEARCH_PAGE);
    if (url === '/courses') return jsonResponse(RUNS);
    if (url === '/courses/run-1/modules') return jsonResponse(MODULES);
    if (typeof url === 'string' && url.includes('/starred')) return jsonResponse({ conv_id: 'x', starred: true });
    return jsonResponse({});
  });
});

describe('ExerciseHistoryView — student', () => {
  beforeEach(() => mockGetUserRole.mockReturnValue('user'));

  it('renders newest day expanded, older day collapsed, with a Discarded badge', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    // Archived row in the (expanded) newest day shows the Discarded badge.
    expect(screen.getByText('Discarded')).toBeInTheDocument();
    // The older day is collapsed by default, so its entry is hidden.
    expect(screen.queryByText('Loops')).not.toBeInTheDocument();
  });

  it('toggles a star with an optimistic PUT', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'Add star' }));
    await waitFor(() =>
      expect(mockAuthedFetch).toHaveBeenCalledWith(
        '/conversations/c-new/starred',
        expect.objectContaining({ method: 'PUT' }),
      ),
    );
  });

  it('filters to starred only', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: /show only starred/i }));
    // c-arch (starred, title null -> exercise_title "Lists") stays; c-new is hidden.
    expect(screen.getByText('Lists')).toBeInTheDocument();
    expect(screen.queryByText('Recursion')).not.toBeInTheDocument();
  });

  it('opens the self evidence viewer when a row is clicked', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    await userEvent.click(screen.getByText('Recursion'));
    expect(screen.getByTestId('evidence-modal')).toHaveTextContent('self:c-new');
  });

  it('row menu "Copy session ID" writes the conv id to the clipboard', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText } });
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    const menus = screen.getAllByRole('button', { name: /session actions/i });
    await userEvent.click(menus[0]);
    await userEvent.click(screen.getByRole('menuitem', { name: /copy session id/i }));
    expect(writeText).toHaveBeenCalledWith('c-new');
  });

  it('row menu "Report a problem" posts a conversation-scoped issue report', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    const menus = screen.getAllByRole('button', { name: /session actions/i });
    await userEvent.click(menus[0]);
    await userEvent.click(screen.getByRole('menuitem', { name: /report a problem/i }));
    const dialog = await screen.findByRole('dialog', { name: /report a problem/i });
    await userEvent.type(within(dialog).getByRole('textbox', { name: /title/i }), 'Broken');
    await userEvent.click(within(dialog).getByRole('button', { name: /send/i }));
    await waitFor(() =>
      expect(mockAuthedFetch).toHaveBeenCalledWith(
        '/conversations/c-new/issue-reports',
        expect.objectContaining({ method: 'POST' }),
      ),
    );
  });
});

describe('ExerciseHistoryView — manager search', () => {
  beforeEach(() => mockGetUserRole.mockReturnValue('manager'));

  async function renderSearch() {
    await renderView();
    await waitFor(() => expect(searchCalls().length).toBeGreaterThan(0));
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
  }

  it('loads recent sessions across every student on arrival', async () => {
    await renderSearch();
    expect(lastSearchCall()).toContain('/manager/exercise-history?');
    expect(lastSearchCall()).not.toContain('user_id=');
    // Rows name their own student, since results span students.
    expect(screen.getByText('Alice A')).toBeInTheDocument();
    expect(screen.getByText('bob')).toBeInTheDocument();
    expect(screen.getByText(/2 of 2 sessions/i)).toBeInTheDocument();
    // A manager view never offers (or reflects) a student's own stars.
    expect(screen.queryByRole('button', { name: /star/i })).not.toBeInTheDocument();
  });

  it('searches free text against exercise and session titles', async () => {
    await renderSearch();
    await userEvent.type(screen.getByLabelText(/search exercise or session title/i), 'recur');
    await waitFor(() => expect(lastSearchCall()).toContain('q=recur'));
  });

  it('filters by kind and by module', async () => {
    await renderSearch();
    await userEvent.selectOptions(screen.getByLabelText('Kind'), 'pair_coder');
    await waitFor(() => expect(lastSearchCall()).toContain('kind=pair_coder'));
    await userEvent.selectOptions(screen.getByLabelText('Module'), '11');
    await waitFor(() => expect(lastSearchCall()).toContain('module_id=11'));
  });

  it('filters by student through the existing picker', async () => {
    await renderSearch();
    await userEvent.type(screen.getByLabelText('Search student'), 'ali');
    await userEvent.click(screen.getByRole('option', { name: 'Alice A' }));
    await waitFor(() => expect(lastSearchCall()).toContain('user_id=1'));
  });

  it('filters by date range and by the unprocessed toggle', async () => {
    await renderSearch();
    await userEvent.type(screen.getByLabelText('From'), '2026-06-01');
    await waitFor(() => expect(lastSearchCall()).toContain('from=2026-06-01'));
    await userEvent.click(screen.getByLabelText(/include unprocessed/i));
    await waitFor(() => expect(lastSearchCall()).toContain('include_unprocessed=true'));
  });

  it('treats a session ID as a lookup that overrides the other filters', async () => {
    await renderSearch();
    await userEvent.selectOptions(screen.getByLabelText('Kind'), 'pair_coder');
    await waitFor(() => expect(lastSearchCall()).toContain('kind=pair_coder'));

    await userEvent.type(screen.getByLabelText(/session id/i), 'office_hours-x');
    await waitFor(() => expect(lastSearchCall()).toContain('conv_id=office_hours-x'));
    // The rest of the bar is inert while an ID is present, and says nothing else applies.
    expect(lastSearchCall()).not.toContain('kind=');
    expect(screen.getByLabelText('Kind')).toBeDisabled();
    expect(screen.getByLabelText(/search exercise or session title/i)).toBeDisabled();
  });

  it('flags a session that the ordinary filters would have hidden', async () => {
    mockAuthedFetch.mockImplementation((url: string) => {
      if (typeof url === 'string' && url.startsWith('/manager/exercise-history')) {
        return jsonResponse({
          items: [searchRow({ conv_id: 's-raw', processed: false, is_test_run: true })],
          total: 1,
        });
      }
      if (url === '/manager/users') return jsonResponse(STUDENTS);
      if (url === '/courses') return jsonResponse(RUNS);
      if (url === '/courses/run-1/modules') return jsonResponse(MODULES);
      return jsonResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('Not summarised')).toBeInTheDocument());
    expect(screen.getByText('Test run')).toBeInTheDocument();
  });

  it('pages with Load more, appending rather than replacing', async () => {
    mockAuthedFetch.mockImplementation((url: string) => {
      if (typeof url === 'string' && url.startsWith('/manager/exercise-history')) {
        const more = url.includes('offset=2');
        return jsonResponse({
          items: more ? [searchRow({ conv_id: 's-3', title: 'Dictionaries' })] : SEARCH_PAGE.items,
          total: 3,
        });
      }
      if (url === '/manager/users') return jsonResponse(STUDENTS);
      if (url === '/courses') return jsonResponse(RUNS);
      if (url === '/courses/run-1/modules') return jsonResponse(MODULES);
      return jsonResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: /load more/i }));
    await waitFor(() => expect(screen.getByText('Dictionaries')).toBeInTheDocument());
    expect(screen.getByText('Recursion')).toBeInTheDocument();
  });

  it('opens the evidence viewer against the row’s own student', async () => {
    await renderSearch();
    await userEvent.click(screen.getByText('Lists'));
    expect(screen.getByTestId('evidence-modal')).toHaveTextContent('manager:s-2');
  });

  it('prefills and runs the search from a deep-linked session ID', async () => {
    await renderView({ convId: 'office_hours-deep' });
    await waitFor(() => expect(lastSearchCall()).toContain('conv_id=office_hours-deep'));
    expect(screen.getByLabelText(/session id/i)).toHaveValue('office_hours-deep');
  });

  it('reports a failed search without blanking the view', async () => {
    mockAuthedFetch.mockImplementation((url: string) => {
      if (typeof url === 'string' && url.startsWith('/manager/exercise-history')) {
        return Promise.reject(new Error('boom'));
      }
      if (url === '/manager/users') return jsonResponse(STUDENTS);
      return jsonResponse({});
    });
    await renderView();
    await waitFor(() => expect(screen.getByText(/could not load/i)).toBeInTheDocument());
  });
});

describe('buildHistoryQuery', () => {
  it('omits every unset filter', async () => {
    const { buildHistoryQuery, NO_HISTORY_FILTERS } = await import('./ExerciseHistoryView');
    expect(buildHistoryQuery(NO_HISTORY_FILTERS, 0)).toBe(
      '/manager/exercise-history?limit=50&offset=0',
    );
  });

  it('sends only conv_id when a session ID is present', async () => {
    const { buildHistoryQuery, NO_HISTORY_FILTERS } = await import('./ExerciseHistoryView');
    const url = buildHistoryQuery(
      { ...NO_HISTORY_FILTERS, convId: ' abc ', q: 'loops', kind: 'student', userId: 3 },
      0,
    );
    expect(url).toBe('/manager/exercise-history?conv_id=abc&limit=50&offset=0');
  });

  it('encodes free text and carries the offset', async () => {
    const { buildHistoryQuery, NO_HISTORY_FILTERS } = await import('./ExerciseHistoryView');
    const url = buildHistoryQuery({ ...NO_HISTORY_FILTERS, q: 'a & b' }, 50);
    expect(url).toContain('q=a+%26+b');
    expect(url).toContain('offset=50');
  });
});
