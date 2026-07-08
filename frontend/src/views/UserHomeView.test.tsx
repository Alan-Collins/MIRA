import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

// Route authedFetch by URL: /me/stats returns the seeded stats, everything else
// (e.g. StudentBanner's /banner) returns an empty object.
const statsBody = { exercises: { completed: 3, total: 8 }, objectives: { mastered: 2, total: 5 } };
let statsResponse: unknown = statsBody;
vi.mock('../lib/auth', () => ({
  getToken: () => 'user-token',
  clearToken: vi.fn(),
  getUserRole: () => 'user',
  logout: vi.fn(),
  authedFetch: (url: string) =>
    Promise.resolve({
      ok: true,
      json: () => Promise.resolve(url === '/me/stats' ? statsResponse : {}),
    } as Response),
}));

async function renderView() {
  vi.resetModules();
  const { UserHomeView } = await import('./UserHomeView');
  return render(<UserHomeView />);
}

beforeEach(() => {
  mockNavigate.mockReset();
  statsResponse = statsBody;
  sessionStorage.clear();
});

describe('UserHomeView — dashboard shell', () => {
  it('renders a Home heading', async () => {
    await renderView();
    expect(screen.getByRole('heading', { name: /^home$/i })).toBeInTheDocument();
  });

  it('no longer mirrors the sidebar with tool cards', async () => {
    await renderView();
    expect(screen.queryByText('TA Office Hours')).not.toBeInTheDocument();
    expect(screen.queryByText(/help & guides/i)).not.toBeInTheDocument();
  });

  it('does not render its own logout button (the app shell owns it)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: /log out/i })).not.toBeInTheDocument();
  });
});

describe('UserHomeView — dashboard panels', () => {
  it('shows completed-of-total exercises from /me/stats', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/of 8/i)).toBeInTheDocument());
    expect(screen.getByText('3')).toBeInTheDocument();
    const meter = screen.getByRole('progressbar', { name: /exercises completed/i });
    expect(meter).toHaveAttribute('aria-valuenow', '38'); // round(3/8*100)
  });

  it('shows mastered-of-total skills from /me/stats', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/of 5/i)).toBeInTheDocument());
    const meter = screen.getByRole('progressbar', { name: /skills mastered/i });
    expect(meter).toHaveAttribute('aria-valuenow', '40'); // round(2/5*100)
  });

  it('navigates to the Practice landing when the progress panel is clicked', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/of 8/i)).toBeInTheDocument());
    await userEvent.click(screen.getByText(/exercises completed/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith('practice');
  });

  it('navigates to My Skills when the skills panel is clicked', async () => {
    await renderView();
    await waitFor(() => expect(screen.getByText(/of 5/i)).toBeInTheDocument());
    await userEvent.click(screen.getByText(/skills mastered/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith('objectives');
  });

  it('renders placeholder metrics before stats load', async () => {
    // Never-resolving stats: metrics stay as the em-dash placeholder.
    statsResponse = new Promise(() => {});
    await renderView();
    expect(screen.getAllByText('—').length).toBeGreaterThan(0);
  });
});
