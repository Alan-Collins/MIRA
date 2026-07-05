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

function jsonResponse(data: unknown, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(data) });
}

async function renderView() {
  vi.resetModules();
  const { ExerciseHistoryView } = await import('./ExerciseHistoryView');
  return render(<ExerciseHistoryView />);
}

beforeEach(() => {
  mockGetUserRole.mockReset();
  mockAuthedFetch.mockReset();
  mockAuthedFetch.mockImplementation((url: string) => {
    if (url === '/me/exercise-history') return jsonResponse(STUDENT_ENTRIES);
    if (url === '/manager/users') return jsonResponse(STUDENTS);
    if (typeof url === 'string' && url.startsWith('/manager/students/')) return jsonResponse(MANAGER_ENTRIES);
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

describe('ExerciseHistoryView — manager', () => {
  beforeEach(() => mockGetUserRole.mockReturnValue('manager'));

  it('shows no history until a student is selected, then loads theirs with no star buttons', async () => {
    await renderView();
    await waitFor(() => expect(mockAuthedFetch).toHaveBeenCalledWith('/manager/users'));
    expect(screen.getByText(/search for a student/i)).toBeInTheDocument();
    expect(screen.queryByText('Recursion')).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText('Search student'), 'ali');
    await userEvent.click(screen.getByRole('option', { name: 'Alice A' }));

    await waitFor(() =>
      expect(mockAuthedFetch).toHaveBeenCalledWith('/manager/students/1/exercise-history'),
    );
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /star/i })).not.toBeInTheDocument();
  });

  it('opens the manager evidence viewer when a row is clicked', async () => {
    await renderView();
    await waitFor(() => expect(mockAuthedFetch).toHaveBeenCalledWith('/manager/users'));
    await userEvent.type(screen.getByLabelText('Search student'), 'ali');
    await userEvent.click(screen.getByRole('option', { name: 'Alice A' }));
    await waitFor(() => expect(screen.getByText('Recursion')).toBeInTheDocument());
    await userEvent.click(screen.getByText('Recursion'));
    expect(screen.getByTestId('evidence-modal')).toHaveTextContent('manager:m-1');
  });
});
