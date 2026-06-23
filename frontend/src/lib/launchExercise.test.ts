import { describe, it, expect, vi, beforeEach } from 'vitest';

const mockNavigate = vi.fn();
vi.mock('./navigate', () => ({ navigate: (route: string, state?: unknown) => mockNavigate(route, state) }));

vi.mock('./auth', () => ({ getToken: () => 'tok' }));

vi.mock('./convId', () => ({
  getOrCreateConvId: vi.fn(async () => 'broken-conv'),
  getOrCreateConvIdForPair: vi.fn(async () => 'pair-conv'),
}));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

import { launchExercise, launchExerciseById } from './launchExercise';

describe('launchExercise', () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockFetch.mockReset();
  });

  it('routes a TA office-hours exercise to the persona picker', async () => {
    await launchExercise({ id: 5, kind: 'ta_office_hours', title: 'Hours' });
    expect(mockNavigate).toHaveBeenCalledWith('persona-select', { exercise: expect.objectContaining({ id: 5 }) });
  });

  it('resolves a pair-coding conversation id and opens the pair view', async () => {
    await launchExercise({ id: 9, kind: 'pair_coding', title: 'Pair', mode: 'navigator', updated_at: 'u' });
    expect(mockNavigate).toHaveBeenCalledWith('pair-coding', expect.objectContaining({
      exerciseId: 9,
      mode: 'navigator',
      convId: 'pair-conv',
    }));
  });

  it('looks up an exercise by id from the student list and launches it', async () => {
    mockFetch.mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({
        active: [{ exercise: { id: 1, kind: 'broken_code', title: 'Bug', updated_at: 'u' } }],
        archived: [],
      }),
    });
    const launched = await launchExerciseById(1, 'broken_code');
    expect(launched).toBe(true);
    expect(mockFetch).toHaveBeenCalledWith('/exercises/student-list?kind=broken_code', expect.any(Object));
    expect(mockNavigate).toHaveBeenCalledWith('broken-code', expect.objectContaining({ exerciseId: 1, convId: 'broken-conv' }));
  });

  it('returns false when the exercise is not in the student list', async () => {
    mockFetch.mockResolvedValue({ ok: true, json: () => Promise.resolve({ active: [], archived: [] }) });
    const launched = await launchExerciseById(42, 'pair_coding');
    expect(launched).toBe(false);
    expect(mockNavigate).not.toHaveBeenCalled();
  });
});
