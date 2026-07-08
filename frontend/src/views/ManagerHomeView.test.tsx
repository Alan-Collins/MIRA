import { describe, it, expect, vi } from 'vitest';
import { render, screen } from '@testing-library/react';

vi.mock('../lib/navigate', () => ({ navigate: vi.fn() }));

async function renderView() {
  vi.resetModules();
  const { ManagerHomeView } = await import('./ManagerHomeView');
  return render(<ManagerHomeView />);
}

describe('ManagerHomeView — dashboard shell', () => {
  it('renders a Home heading', async () => {
    await renderView();
    expect(screen.getByRole('heading', { name: /^home$/i })).toBeInTheDocument();
  });

  it('no longer mirrors the sidebar with tool cards', async () => {
    await renderView();
    expect(screen.queryByText('Exercise Configuration')).not.toBeInTheDocument();
    expect(screen.queryByText('Issue Reports')).not.toBeInTheDocument();
  });

  it('does not render header chrome (bell, View as User, logout live in the app shell)', async () => {
    await renderView();
    expect(screen.queryByRole('button', { name: /notifications/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /view as user/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /log out/i })).not.toBeInTheDocument();
  });
});
