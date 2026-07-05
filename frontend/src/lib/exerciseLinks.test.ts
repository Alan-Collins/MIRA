import { describe, it, expect, vi, afterEach } from 'vitest';
import { parseExerciseLinkHref, launchExerciseFromLink } from './exerciseLinks';

vi.mock('./auth', () => ({ getToken: () => 'tok' }));
const launchExercise = vi.fn();
vi.mock('./launchExercise', () => ({
  launchExercise: (ex: unknown) => launchExercise(ex),
}));

describe('parseExerciseLinkHref', () => {
  it('parses an internal exercise link to its id', () => {
    expect(parseExerciseLinkHref('#/exercise/123')).toBe(123);
    expect(parseExerciseLinkHref('  #/exercise/7  ')).toBe(7);
  });

  it('rejects external and unrelated links', () => {
    expect(parseExerciseLinkHref('https://example.com')).toBeNull();
    expect(parseExerciseLinkHref('#/exercise/')).toBeNull();
    expect(parseExerciseLinkHref('#/exercise/abc')).toBeNull();
    expect(parseExerciseLinkHref('#/exercise/12/extra')).toBeNull();
    expect(parseExerciseLinkHref('#some-heading')).toBeNull();
    expect(parseExerciseLinkHref('#/exercise/0')).toBeNull();
  });
});

describe('launchExerciseFromLink', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    launchExercise.mockReset();
  });

  it('fetches the student-view record and launches it', async () => {
    const exercise = { id: 5, kind: 'pair_coding', title: 'X' };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => exercise,
    }));
    const ok = await launchExerciseFromLink(5);
    expect(ok).toBe(true);
    expect(fetch).toHaveBeenCalledWith('/exercises/5/student-view', expect.anything());
    expect(launchExercise).toHaveBeenCalledWith(exercise);
  });

  it('returns false when the exercise is not found', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false }));
    const ok = await launchExerciseFromLink(9);
    expect(ok).toBe(false);
    expect(launchExercise).not.toHaveBeenCalled();
  });
});
