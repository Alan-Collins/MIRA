import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));
vi.mock('../lib/auth', () => ({
  clearToken: vi.fn(),
  getUserRole: () => 'manager',
}));

async function renderView() {
  vi.resetModules();
  const { ManagerHomeView } = await import('./ManagerHomeView');
  return render(<ManagerHomeView />);
}

describe('ManagerHomeView — Settings card', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
  });

  it('renders a Settings card', async () => {
    await renderView();
    expect(screen.getByText(/settings/i)).toBeInTheDocument();
  });

  it('navigates to settings route when Settings card is clicked', async () => {
    await renderView();

    const settingsCard = screen.getByText(/^settings$/i).closest('[role="button"]');
    await userEvent.click(settingsCard!);

    expect(mockNavigate).toHaveBeenCalledWith('settings');
  });

  it('renders an Instructor Assistant card', async () => {
    await renderView();
    expect(screen.getByText(/instructor assistant/i)).toBeInTheDocument();
  });

  it('navigates to instructor-assistant when Instructor Assistant card is clicked', async () => {
    await renderView();

    const card = screen.getByText(/^instructor assistant$/i).closest('[role="button"]');
    await userEvent.click(card!);

    expect(mockNavigate).toHaveBeenCalledWith('instructor-assistant');
  });
});
