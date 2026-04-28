import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetToken = vi.fn(() => 'user-token');
vi.mock('../lib/auth', () => ({
  getToken: () => mockGetToken(),
  clearToken: vi.fn(),
  getUserRole: () => 'user',
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

function makeResponse(body: unknown, ok = true): Promise<Response> {
  return Promise.resolve({ ok, status: ok ? 200 : 401, json: () => Promise.resolve(body) } as Response);
}

async function renderView() {
  vi.resetModules();
  const { UserHomeView } = await import('./UserHomeView');
  return render(<UserHomeView />);
}

describe('UserHomeView — Settings card', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('renders a Settings card', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByText(/settings/i)).toBeInTheDocument();
  });

  it('navigates to settings route when Settings card is clicked', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();

    const settingsCard = screen.getByText(/^settings$/i).closest('[role="button"]');
    await userEvent.click(settingsCard!);

    expect(mockNavigate).toHaveBeenCalledWith('settings');
  });
});

describe('UserHomeView — card navigation', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
  });

  it('TA Office Hours card is always active (no loading or inactive state)', async () => {
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('.card');
    expect(taCard).toHaveClass('card--active');
    expect(taCard).not.toHaveClass('card--inactive');
  });

  it('Pair Coding card is always active', async () => {
    await renderView();
    const pairCard = screen.getByText('Pair Coding').closest('.card');
    expect(pairCard).toHaveClass('card--active');
    expect(pairCard).not.toHaveClass('card--inactive');
  });

  it('clicking TA Office Hours navigates to exercise-list with ta_office_hours kind', async () => {
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('[role="button"]')!;
    await userEvent.click(taCard);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'ta_office_hours' });
  });

  it('clicking Pair Coding navigates to exercise-list with pair_coding kind', async () => {
    await renderView();
    const pairCard = screen.getByText('Pair Coding').closest('[role="button"]')!;
    await userEvent.click(pairCard);
    expect(mockNavigate).toHaveBeenCalledWith('exercise-list', { kind: 'pair_coding' });
  });
});

describe('UserHomeView — new exercise badge', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    localStorage.clear();
  });

  it('shows a badge on TA Office Hours card when ta_office_hours badge is set', async () => {
    localStorage.setItem('aibil:new_exercise_badge:ta_office_hours', '1');
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('.card')!;
    expect(taCard.querySelector('.exercise-badge--new')).toBeInTheDocument();
  });

  it('shows a badge on Pair Coding card when pair_coding badge is set', async () => {
    localStorage.setItem('aibil:new_exercise_badge:pair_coding', '2');
    await renderView();
    const pcCard = screen.getByText('Pair Coding').closest('.card')!;
    expect(pcCard.querySelector('.exercise-badge--new')).toBeInTheDocument();
  });

  it('does not show TA badge when only pair_coding badge is set', async () => {
    localStorage.setItem('aibil:new_exercise_badge:pair_coding', '1');
    await renderView();
    const taCard = screen.getByText('TA Office Hours').closest('.card')!;
    expect(taCard.querySelector('.exercise-badge--new')).not.toBeInTheDocument();
  });

  it('does not show Pair Coding badge when only ta_office_hours badge is set', async () => {
    localStorage.setItem('aibil:new_exercise_badge:ta_office_hours', '1');
    await renderView();
    const pcCard = screen.getByText('Pair Coding').closest('.card')!;
    expect(pcCard.querySelector('.exercise-badge--new')).not.toBeInTheDocument();
  });

  it('does not show any badge when localStorage count is 0 or absent', async () => {
    await renderView();
    expect(document.querySelector('.exercise-badge--new')).not.toBeInTheDocument();
  });
});

describe('UserHomeView — impersonation banner', () => {
  beforeEach(() => {
    mockFetch.mockReset();
    mockNavigate.mockReset();
    sessionStorage.clear();
  });

  it('does not show impersonation banner when flag is not set', async () => {
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.queryByText(/impersonation mode/i)).not.toBeInTheDocument();
  });

  it('shows impersonation banner when sessionStorage flag is set', async () => {
    sessionStorage.setItem('aibil:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByText(/impersonation mode/i)).toBeInTheDocument();
  });

  it('shows "Return to manager view" button when impersonating', async () => {
    sessionStorage.setItem('aibil:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    expect(screen.getByRole('button', { name: /return to manager/i })).toBeInTheDocument();
  });

  it('navigates to manager-home and clears flag when Return button is clicked', async () => {
    sessionStorage.setItem('aibil:impersonating', 'true');
    mockFetch.mockReturnValue(new Promise(() => {}));
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /return to manager/i }));
    expect(mockNavigate).toHaveBeenCalledWith('manager-home');
    expect(sessionStorage.getItem('aibil:impersonating')).toBeNull();
  });
});
