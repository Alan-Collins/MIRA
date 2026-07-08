import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));
vi.mock('../lib/auth', () => ({
  getToken: () => 'user-token',
  clearToken: vi.fn(),
  getUserRole: () => 'user',
  logout: vi.fn(),
  // StudentBanner fetches /banner; resolve to an empty banner so it renders nothing.
  authedFetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) } as Response),
}));

async function renderView() {
  vi.resetModules();
  const { UserHomeView } = await import('./UserHomeView');
  return render(<UserHomeView />);
}

describe('UserHomeView — dashboard shell', () => {
  beforeEach(() => {
    sessionStorage.clear();
  });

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

  it('does not render an impersonation banner even when the flag is set (the app shell owns it)', async () => {
    sessionStorage.setItem('mira:impersonating', 'true');
    await renderView();
    expect(screen.queryByText(/viewing as student/i)).not.toBeInTheDocument();
  });
});
