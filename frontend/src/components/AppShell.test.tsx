import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { AppRoute } from '../lib/navigate';

/** Activate the tour flag directly (sessionStorage), avoiding a static tourState import. */
function activateTour() {
  sessionStorage.setItem('mira:tour', JSON.stringify({ stepId: 'welcome-dashboard' }));
}

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetUserRole = vi.fn();
const mockLogout = vi.fn(() => Promise.resolve());
vi.mock('../lib/auth', () => ({
  getUserRole: () => mockGetUserRole(),
  getToken: () => 'test-token',
  logout: () => mockLogout(),
  authedFetch: (input: RequestInfo | URL, init?: RequestInit) => fetch(input, init),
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

  it('renders the student section entries (not individual tools)', async () => {
    await renderShell();
    expect(screen.getByRole('button', { name: /^home$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^practice$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^my progress$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^account$/i })).toBeInTheDocument();
    // Leaf tools no longer appear directly in the sidebar.
    expect(screen.queryByRole('button', { name: /ta office hours/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /my skills/i })).not.toBeInTheDocument();
  });

  it('does not render manager sections or the notification bell', async () => {
    await renderShell();
    expect(screen.queryByRole('button', { name: /^content$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /notifications/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /view as user/i })).not.toBeInTheDocument();
  });

  it('renders the page content', async () => {
    await renderShell();
    expect(screen.getByTestId('page-content')).toBeInTheDocument();
  });

  it('navigates to the Practice landing (no state) when Practice is clicked', async () => {
    await renderShell();
    await userEvent.click(screen.getByRole('button', { name: /^practice$/i }));
    expect(mockNavigate).toHaveBeenCalledWith('practice', undefined);
  });

  it('navigates home when the brand is clicked', async () => {
    await renderShell('settings');
    await userEvent.click(screen.getByRole('button', { name: /^mira$/i }));
    expect(mockNavigate).toHaveBeenCalledWith('user-home', undefined);
  });

  it('marks Practice active on any exercise-list route', async () => {
    await renderShell('exercise-list', { kind: 'pair_coding' });
    expect(screen.getByRole('button', { name: /^practice$/i })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: /^my progress$/i })).not.toHaveAttribute('aria-current');
  });

  it('marks Practice active on the persona-select route', async () => {
    await renderShell('persona-select', { exercise: {} });
    expect(screen.getByRole('button', { name: /^practice$/i })).toHaveAttribute('aria-current', 'page');
  });

  it('marks My Progress active on a member route (objectives)', async () => {
    await renderShell('objectives');
    expect(screen.getByRole('button', { name: /^my progress$/i })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: /^account$/i })).not.toHaveAttribute('aria-current');
  });

  it('logs out and navigates to login', async () => {
    await renderShell();
    await userEvent.click(screen.getByRole('button', { name: /log out/i }));
    await waitFor(() => expect(mockNavigate).toHaveBeenCalledWith('login'));
    expect(mockLogout).toHaveBeenCalled();
  });

  it('tags each sidebar section button with a nav-<id> data-tour-id', async () => {
    await renderShell();
    expect(screen.getByRole('button', { name: /^practice$/i })).toHaveAttribute(
      'data-tour-id',
      'nav-practice',
    );
    expect(screen.getByRole('button', { name: /^my progress$/i })).toHaveAttribute(
      'data-tour-id',
      'nav-my-progress',
    );
  });
});

describe('AppShell — tour replay', () => {
  it('shows a "Replay tour" button for a student who is not touring', async () => {
    mockGetUserRole.mockReturnValue('user');
    await renderShell();
    expect(screen.getByRole('button', { name: /replay tour/i })).toBeInTheDocument();
  });

  it('starts the tour on the current page when Replay tour is clicked', async () => {
    // A logged-in student replaying the tour should stay on their current page
    // (the welcome modal floats over it) rather than being bounced to login.
    mockGetUserRole.mockReturnValue('user');
    window.history.replaceState(null, '', '#/my-progress');
    await renderShell('my-progress');
    await userEvent.click(screen.getByRole('button', { name: /replay tour/i }));
    expect(mockNavigate).toHaveBeenCalledWith('my-progress', undefined);
    window.history.replaceState(null, '', '/');
  });

  it('hides the Replay tour button while the tour is already active', async () => {
    mockGetUserRole.mockReturnValue('user');
    activateTour();
    await renderShell();
    expect(screen.queryByRole('button', { name: /replay tour/i })).not.toBeInTheDocument();
  });

  it('does not show Replay tour for a manager', async () => {
    mockGetUserRole.mockReturnValue('manager');
    await renderShell('manager-home');
    expect(screen.queryByRole('button', { name: /replay tour/i })).not.toBeInTheDocument();
  });

  it('renders the student sidebar for a manager replaying the tour', async () => {
    mockGetUserRole.mockReturnValue('manager');
    activateTour();
    await renderShell('user-home');
    expect(screen.getByRole('button', { name: /^practice$/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^content$/i })).not.toBeInTheDocument();
  });
});

describe('AppShell — manager navigation', () => {
  beforeEach(() => {
    mockGetUserRole.mockReturnValue('manager');
  });

  it('renders the manager section entries', async () => {
    await renderShell('manager-home');
    expect(screen.getByRole('button', { name: /^content$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^people & progress$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^system$/i })).toBeInTheDocument();
    // Leaf tools live on the landing pages, not the sidebar.
    expect(screen.queryByRole('button', { name: /exercise configuration/i })).not.toBeInTheDocument();
  });

  it('renders the single-item Account section as a direct Settings link', async () => {
    await renderShell('manager-home');
    const settings = screen.getByRole('button', { name: /^settings$/i });
    await userEvent.click(settings);
    expect(mockNavigate).toHaveBeenCalledWith('settings', undefined);
  });

  it('navigates to the Content landing when Content is clicked', async () => {
    await renderShell('manager-home');
    await userEvent.click(screen.getByRole('button', { name: /^content$/i }));
    expect(mockNavigate).toHaveBeenCalledWith('content', undefined);
  });

  it('marks Content active on a member route (exercise-config)', async () => {
    await renderShell('exercise-config');
    expect(screen.getByRole('button', { name: /^content$/i })).toHaveAttribute('aria-current', 'page');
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

  it('shows student sections and the impersonation banner while impersonating', async () => {
    sessionStorage.setItem('mira:impersonating', 'true');
    await renderShell('user-home');
    expect(screen.getByRole('button', { name: /^practice$/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^content$/i })).not.toBeInTheDocument();
    expect(screen.getByText(/viewing as student/i)).toBeInTheDocument();
  });
});

describe('AppShell — desktop collapse', () => {
  beforeEach(() => {
    mockGetUserRole.mockReturnValue('user');
    localStorage.clear();
  });

  it('collapses and expands the sidebar via the toggle, persisting the choice', async () => {
    const { container } = await renderShell();
    const sidebar = container.querySelector('.sidebar')!;
    expect(sidebar.classList.contains('sidebar--collapsed')).toBe(false);

    await userEvent.click(screen.getByRole('button', { name: /collapse sidebar/i }));
    expect(sidebar.classList.contains('sidebar--collapsed')).toBe(true);
    expect(localStorage.getItem('mira:sidebar-collapsed')).toBe('true');

    // The same control now expands it back.
    await userEvent.click(screen.getByRole('button', { name: /expand sidebar/i }));
    expect(sidebar.classList.contains('sidebar--collapsed')).toBe(false);
    expect(localStorage.getItem('mira:sidebar-collapsed')).toBe('false');
  });

  it('starts collapsed when the persisted state says so', async () => {
    localStorage.setItem('mira:sidebar-collapsed', 'true');
    const { container } = await renderShell();
    expect(container.querySelector('.sidebar')!.classList.contains('sidebar--collapsed')).toBe(true);
  });

  it('keeps an accessible label on section buttons when collapsed', async () => {
    await renderShell();
    await userEvent.click(screen.getByRole('button', { name: /collapse sidebar/i }));
    // Labels are visually hidden in the rail but the accessible name survives.
    expect(screen.getByRole('button', { name: /^practice$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /^my progress$/i })).toBeInTheDocument();
  });

  it('keeps footer actions reachable with accessible labels when collapsed', async () => {
    mockGetUserRole.mockReturnValue('manager');
    await renderShell('manager-home');
    await userEvent.click(screen.getByRole('button', { name: /collapse sidebar/i }));
    // Footer icon buttons stay in the rail (unlike section labels, they aren't
    // removed); their names come from aria-label.
    expect(await screen.findByRole('button', { name: /notifications/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /view as user/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /log out/i })).toBeInTheDocument();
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

describe('AppShell — tour nav drawer on phone', () => {
  const originalMatchMedia = window.matchMedia;
  beforeEach(() => {
    mockGetUserRole.mockReturnValue('user');
    window.matchMedia = vi.fn().mockReturnValue({
      matches: true, // phone
      media: '(max-width: 700px)',
      addEventListener: () => {},
      removeEventListener: () => {},
    }) as unknown as typeof window.matchMedia;
  });
  afterEach(() => {
    window.matchMedia = originalMatchMedia;
  });

  async function renderWithTour(highlight: string | null) {
    const { AppShell } = await import('./AppShell');
    const { TourContext } = await import('../tour/TourController');
    return render(
      <TourContext.Provider
        value={{ stepId: 'x', highlight, advance: vi.fn(), exitTour: vi.fn() }}
      >
        <AppShell route="user-home" routeState={undefined}>
          <div>content</div>
        </AppShell>
      </TourContext.Provider>,
    );
  }

  it('force-opens the drawer while a nav-* step is highlighted so the entry is reachable', async () => {
    const { container } = await renderWithTour('nav-practice');
    expect(container.querySelector('.sidebar')!.classList.contains('sidebar--open')).toBe(true);
    // The backdrop is present so the drawer reads as a modal overlay.
    expect(container.querySelector('.sidebar-backdrop')).toBeInTheDocument();
  });

  it('leaves the drawer closed on a modal-only (non-highlight) tour step', async () => {
    const { container } = await renderWithTour(null);
    expect(container.querySelector('.sidebar')!.classList.contains('sidebar--open')).toBe(false);
  });

  it('leaves the drawer closed when a non-nav element is highlighted', async () => {
    const { container } = await renderWithTour('card-pair-coding');
    expect(container.querySelector('.sidebar')!.classList.contains('sidebar--open')).toBe(false);
  });
});

function mockPendingSummaries(items: unknown[]) {
  mockFetch.mockImplementation((url: string) =>
    String(url).includes('pending-summaries')
      ? makeResponse(items)
      : makeResponse({ unread_count: 0 })
  );
}

describe('AppShell — awaiting-summary button', () => {
  it('is absent when nothing is awaiting summary', async () => {
    mockPendingSummaries([]);
    await renderShell();
    await waitFor(() => expect(screen.getByLabelText(/replay tour/i)).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: /awaiting summary/i })).toBeNull();
  });

  it('appears above Replay tour once sessions are queued', async () => {
    mockPendingSummaries([
      { conv_id: 'office_hours-1', kind: 'student', exercise_title: 'PCR', ended_at: null },
    ]);
    await renderShell();
    const btn = await screen.findByRole('button', { name: /awaiting summary/i });
    expect(btn).toBeInTheDocument();

    // Order matters: it sits above the replay-tour control.
    const replay = screen.getByLabelText(/replay tour/i);
    expect(btn.compareDocumentPosition(replay) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it('opens the pending-summaries list when clicked', async () => {
    mockPendingSummaries([
      { conv_id: 'office_hours-1', kind: 'student', exercise_title: 'PCR', ended_at: null },
    ]);
    await renderShell();
    await userEvent.click(await screen.findByRole('button', { name: /awaiting summary/i }));
    expect(await screen.findByRole('dialog', { name: /awaiting summary/i })).toBeInTheDocument();
  });
});
