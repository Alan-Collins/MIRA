import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { AppRoute } from '../lib/navigate';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetUserRole = vi.fn();
const mockLogout = vi.fn(() => Promise.resolve());
vi.mock('../lib/auth', () => ({
  getUserRole: () => mockGetUserRole(),
  getToken: () => 'test-token',
  logout: () => mockLogout(),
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

async function renderShell(route: AppRoute = 'user-home', routeState: unknown = undefined) {
  const { AppShell } = await import('./AppShell');
  return render(
    <AppShell route={route} routeState={routeState}>
      <div data-testid="page-content">content</div>
    </AppShell>,
  );
}

beforeEach(() => {
  mockNavigate.mockReset();
  mockLogout.mockClear();
  mockFetch.mockReset();
  mockFetch.mockReturnValue(makeResponse({ unread_count: 0 }));
  sessionStorage.clear();
});

describe('AppShell — student navigation', () => {
  beforeEach(() => {
    mockGetUserRole.mockReturnValue('user');
  });

  it('renders the student nav groups and links', async () => {
    await renderShell();
    expect(screen.getByText(/practice/i)).toBeInTheDocument();
    expect(screen.getByText(/my progress/i)).toBeInTheDocument();
    expect(screen.getByText(/account/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /ta office hours/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /my skills/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /help & guides/i })).toBeInTheDocument();
  });

  it('does not render manager links or the notification bell', async () => {
    await renderShell();
    expect(screen.queryByRole('button', { name: /user management/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /notifications/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /view as user/i })).not.toBeInTheDocument();
  });

  it('renders the page content', async () => {
    await renderShell();
    expect(screen.getByTestId('page-content')).toBeInTheDocument();
  });

  it('navigates with kind state when an exercise-type link is clicked', async () => {
    await renderShell();
    await userEvent.click(screen.getByRole('button', { name: /pair coding/i }));
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'pair_coding' });
  });

  it('navigates home when the brand is clicked', async () => {
    await renderShell('settings');
    await userEvent.click(screen.getByRole('button', { name: /^mira$/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home', undefined);
  });

  it('marks only the matching exercise-type link active', async () => {
    await renderShell('exercise-list', { kind: 'pair_coding' });
    expect(screen.getByRole('button', { name: /pair coding/i })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: /ta office hours/i })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('button', { name: /broken code/i })).not.toHaveAttribute('aria-current');
  });

  it('marks TA Office Hours active on the persona-select route', async () => {
    await renderShell('persona-select', { exercise: {} });
    expect(screen.getByRole('button', { name: /ta office hours/i })).toHaveAttribute('aria-current', 'page');
  });

  it('marks a plain route link active by route equality', async () => {
    await renderShell('objectives');
    expect(screen.getByRole('button', { name: /my skills/i })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: /exercise history/i })).not.toHaveAttribute('aria-current');
  });

  it('logs out and navigates to login', async () => {
    await renderShell();
    await userEvent.click(screen.getByRole('button', { name: /log out/i }));
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('login'));
    expect(mockLogout).toHaveBeenCalled();
  });
});

describe('AppShell — manager navigation', () => {
  beforeEach(() => {
    mockGetUserRole.mockReturnValue('manager');
  });

  it('renders the manager nav groups and links', async () => {
    await renderShell('manager-home');
    expect(screen.getByText('Content')).toBeInTheDocument();
    expect(screen.getByText('People & Progress')).toBeInTheDocument();
    expect(screen.getByText('System')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /exercise configuration/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /user management/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /code playground/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^settings$/i })).toBeInTheDocument();
  });

  it('renders the notification bell, View as User, and Log out in the footer', async () => {
    await renderShell('manager-home');
    expect(await screen.findByRole('button', { name: /notifications/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /view as user/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /log out/i })).toBeInTheDocument();
  });

  it('View as User sets the impersonation flag and navigates to the student home', async () => {
    await renderShell('manager-home');
    await userEvent.click(screen.getByRole('button', { name: /view as user/i }));
    expect(sessionStorage.getItem('mira:impersonating')).toBe('true');
    expect(mockNavigate).toHaveBeenCalledWith('user-home');
  });

  it('does not render the impersonation banner when not impersonating', async () => {
    await renderShell('manager-home');
    expect(screen.queryByText(/viewing as student/i)).not.toBeInTheDocument();
  });

  it('shows student nav and the impersonation banner while impersonating', async () => {
    sessionStorage.setItem('mira:impersonating', 'true');
    await renderShell('user-home');
    expect(screen.getByRole('button', { name: /ta office hours/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /exercise configuration/i })).not.toBeInTheDocument();
    expect(screen.getByText(/viewing as student/i)).toBeInTheDocument();
  });
});

describe('AppShell — mobile drawer', () => {
  beforeEach(() => {
    mockGetUserRole.mockReturnValue('user');
  });

  it('opens the drawer from the hamburger and closes it via the backdrop', async () => {
    const { container } = await renderShell();
    const sidebar = container.querySelector('.sidebar')!;
    expect(sidebar.classList.contains('sidebar--open')).toBe(false);

    await userEvent.click(screen.getByRole('button', { name: /open navigation/i }));
    expect(sidebar.classList.contains('sidebar--open')).toBe(true);

    await userEvent.click(container.querySelector('.sidebar-backdrop')!);
    expect(sidebar.classList.contains('sidebar--open')).toBe(false);
  });
});
