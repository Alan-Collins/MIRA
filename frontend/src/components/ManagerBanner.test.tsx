import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockGetUserRole = vi.fn();
vi.mock('../lib/auth', () => ({
  getUserRole: () => mockGetUserRole(),
}));

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

async function renderBanner() {
  vi.resetModules();
  const { ManagerBanner } = await import('./ManagerBanner');
  return render(<ManagerBanner />);
}

describe('ManagerBanner', () => {
  it('renders return button when role is manager', async () => {
    mockGetUserRole.mockReturnValue('manager');
    await renderBanner();
    expect(screen.getByRole('button', { name: /return to manager view/i })).toBeInTheDocument();
  });

  it('renders nothing when role is user', async () => {
    mockGetUserRole.mockReturnValue('user');
    const { container } = await renderBanner();
    expect(container.firstChild).toBeNull();
  });

  it('return button navigates to manager-home', async () => {
    const user = userEvent.setup();
    mockGetUserRole.mockReturnValue('manager');
    await renderBanner();
    await user.click(screen.getByRole('button', { name: /return to manager view/i }));
    expect(mockNavigate).toHaveBeenCalledWith('manager-home');
  });

  it('return button clears the impersonation flag', async () => {
    const user = userEvent.setup();
    mockGetUserRole.mockReturnValue('manager');
    sessionStorage.setItem('mira:impersonating', 'true');
    await renderBanner();
    await user.click(screen.getByRole('button', { name: /return to manager view/i }));
    expect(sessionStorage.getItem('mira:impersonating')).toBeNull();
  });
});
