import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

const mockNavigate = vi.fn();
vi.mock('../lib/navigate', () => ({ navigate: mockNavigate }));

const mockGetOrCreate = vi.fn((id: number, mode: string) => `pair_${id}_${mode}-testid`);
vi.mock('../lib/convId', () => ({
  getOrCreateConvIdForPair: (exerciseId: number, mode: string, updatedAt: string) =>
    mockGetOrCreate(exerciseId, mode, updatedAt),
}));

const EXERCISE = {
  id: 3, kind: 'pair_coding', title: 'Linked Lists',
  description: 'Build a linked list', topics: null,
  persona_names: null, is_active: true,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

async function renderView(exercise = EXERCISE) {
  vi.resetModules();
  const { ModeSelectView } = await import('./ModeSelectView');
  return render(<ModeSelectView exercise={exercise} />);
}

describe('ModeSelectView — renders modes', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockReset();
  });

  it('shows the exercise title', async () => {
    await renderView();
    expect(screen.getByText('Linked Lists')).toBeInTheDocument();
  });

  it('shows a Driver card', async () => {
    await renderView();
    expect(screen.getByText(/driver/i)).toBeInTheDocument();
  });

  it('shows a Navigator card', async () => {
    await renderView();
    expect(screen.getByText(/navigator/i)).toBeInTheDocument();
  });
});

describe('ModeSelectView — navigation', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockGetOrCreate.mockImplementation((id: number, mode: string) => `pair_${id}_${mode}-abc`);
  });

  it('clicking Driver navigates to pair-coding with mode=driver', async () => {
    await renderView();
    await userEvent.click(screen.getByText(/^driver$/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'pair-coding',
      expect.objectContaining({ mode: 'driver', exerciseId: EXERCISE.id })
    );
  });

  it('clicking Navigator navigates to pair-coding with mode=navigator', async () => {
    await renderView();
    await userEvent.click(screen.getByText(/^navigator$/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'pair-coding',
      expect.objectContaining({ mode: 'navigator', exerciseId: EXERCISE.id })
    );
  });

  it('Driver click includes the convId from getOrCreateConvIdForPair', async () => {
    await renderView();
    await userEvent.click(screen.getByText(/^driver$/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'pair-coding',
      expect.objectContaining({ convId: `pair_${EXERCISE.id}_driver-abc` })
    );
  });

  it('Navigator click uses navigator mode in convId', async () => {
    await renderView();
    await userEvent.click(screen.getByText(/^navigator$/i).closest('[role="button"]')!);
    expect(mockNavigate).toHaveBeenCalledWith(
      'pair-coding',
      expect.objectContaining({ convId: `pair_${EXERCISE.id}_navigator-abc` })
    );
  });

  it('back button navigates to exercise-list for pair_coding', async () => {
    await renderView();
    await userEvent.click(screen.getByRole('button', { name: /back/i }));
    expect(mockNavigate).toHaveBeenCalledWith(
      'exercise-list',
      expect.objectContaining({ kind: 'pair_coding' })
    );
  });
});
