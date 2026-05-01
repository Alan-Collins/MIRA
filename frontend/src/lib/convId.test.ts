import { describe, it, expect, vi, beforeEach } from 'vitest';

type ExerciseRef = { id: number; updated_at: string };

const EX_V1: ExerciseRef = { id: 1, updated_at: '2026-01-01T00:00:00Z' };
const EX_V2: ExerciseRef = { id: 1, updated_at: '2026-02-01T00:00:00Z' };
const EX_OTHER: ExerciseRef = { id: 2, updated_at: '2026-01-01T00:00:00Z' };

// ---------------------------------------------------------------------------
// getOrCreateConvId
// ---------------------------------------------------------------------------

describe('getOrCreateConvId — ta_office_hours', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns a string starting with "office_hours-"', async () => {
    const { getOrCreateConvId } = await import('./convId');
    expect(getOrCreateConvId('ta_office_hours', EX_V1)).toMatch(/^office_hours-/);
  });

  it('returns the same conv_id on repeated calls for the same exercise version', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const first = getOrCreateConvId('ta_office_hours', EX_V1);
    const second = getOrCreateConvId('ta_office_hours', EX_V1);
    expect(first).toBe(second);
  });

  it('returns a different conv_id for a different updated_at of the same exercise', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const v1 = getOrCreateConvId('ta_office_hours', EX_V1);
    const v2 = getOrCreateConvId('ta_office_hours', EX_V2);
    expect(v1).not.toBe(v2);
  });

  it('returns a different conv_id for a different exercise id', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const ex1 = getOrCreateConvId('ta_office_hours', EX_V1);
    const ex2 = getOrCreateConvId('ta_office_hours', EX_OTHER);
    expect(ex1).not.toBe(ex2);
  });

  it('persists to localStorage under mira:sessions:ta_office_hours', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const id = getOrCreateConvId('ta_office_hours', EX_V1);
    const stored = JSON.parse(localStorage.getItem('mira:sessions:ta_office_hours')!);
    const key = `${EX_V1.id}_${EX_V1.updated_at}`;
    expect(stored[key]).toBe(id);
  });
});

describe('getOrCreateConvId — pair_coding', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns a string starting with "pair-"', async () => {
    const { getOrCreateConvId } = await import('./convId');
    expect(getOrCreateConvId('pair_coding', EX_V1)).toMatch(/^pair-/);
  });

  it('uses key mira:sessions:pair_coding', async () => {
    const { getOrCreateConvId } = await import('./convId');
    getOrCreateConvId('pair_coding', EX_V1);
    expect(localStorage.getItem('mira:sessions:pair_coding')).not.toBeNull();
  });
});

// ---------------------------------------------------------------------------
// freshConvId
// ---------------------------------------------------------------------------

describe('freshConvId', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('generates a new conv_id each call', async () => {
    const { freshConvId } = await import('./convId');
    const a = freshConvId('ta_office_hours', EX_V1);
    const b = freshConvId('ta_office_hours', EX_V1);
    expect(a).not.toBe(b);
  });

  it('overwrites the stored conv_id for that exercise version', async () => {
    const { getOrCreateConvId, freshConvId } = await import('./convId');
    const original = getOrCreateConvId('ta_office_hours', EX_V1);
    const fresh = freshConvId('ta_office_hours', EX_V1);
    const restored = getOrCreateConvId('ta_office_hours', EX_V1);
    expect(fresh).not.toBe(original);
    expect(restored).toBe(fresh);
  });

  it('returns a string starting with "office_hours-" for ta_office_hours', async () => {
    const { freshConvId } = await import('./convId');
    expect(freshConvId('ta_office_hours', EX_V1)).toMatch(/^office_hours-/);
  });

  it('returns a string starting with "pair-" for pair_coding', async () => {
    const { freshConvId } = await import('./convId');
    expect(freshConvId('pair_coding', EX_V1)).toMatch(/^pair-/);
  });
});

// ---------------------------------------------------------------------------
// exerciseWasUpdatedSinceLastSession
// ---------------------------------------------------------------------------

describe('exerciseWasUpdatedSinceLastSession', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns false for a brand-new exercise (no stored session)', async () => {
    const { exerciseWasUpdatedSinceLastSession } = await import('./convId');
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_V1)).toBe(false);
  });

  it('returns false when the stored session matches the current version', async () => {
    const { getOrCreateConvId, exerciseWasUpdatedSinceLastSession } = await import('./convId');
    getOrCreateConvId('ta_office_hours', EX_V1);
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_V1)).toBe(false);
  });

  it('returns true when there is a stored session for the same exercise id but a different updated_at', async () => {
    const { getOrCreateConvId, exerciseWasUpdatedSinceLastSession } = await import('./convId');
    // User had a session for v1
    getOrCreateConvId('ta_office_hours', EX_V1);
    // Manager updated the exercise → now v2 is the current version
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_V2)).toBe(true);
  });

  it('returns false for a completely different exercise id (no prior session)', async () => {
    const { getOrCreateConvId, exerciseWasUpdatedSinceLastSession } = await import('./convId');
    getOrCreateConvId('ta_office_hours', EX_V1);
    // EX_OTHER has a different id — no prior session for it
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_OTHER)).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// getOrCreateConvIdForPersona (TA per-topic sessions)
// ---------------------------------------------------------------------------

describe('getOrCreateConvIdForPersona', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns a string starting with "office_hours_"', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    expect(getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z')).toMatch(/^office_hours_/);
  });

  it('is stable on repeated calls for same exerciseId+topicIndex+updatedAt', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const a = getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const b = getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(a).toBe(b);
  });

  it('returns a different conv_id for a different topicIndex', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const t0 = getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const t1 = getOrCreateConvIdForPersona(1, 1, '2026-01-01T00:00:00Z');
    expect(t0).not.toBe(t1);
  });

  it('returns a different conv_id for a different exerciseId', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const ex1 = getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const ex2 = getOrCreateConvIdForPersona(2, 0, '2026-01-01T00:00:00Z');
    expect(ex1).not.toBe(ex2);
  });

  it('returns a different conv_id for a different updatedAt (exercise updated)', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const v1 = getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const v2 = getOrCreateConvIdForPersona(1, 0, '2026-02-01T00:00:00Z');
    expect(v1).not.toBe(v2);
  });
});

describe('freshConvIdForPersona', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('generates a new id on each call', async () => {
    const { freshConvIdForPersona } = await import('./convId');
    const a = freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const b = freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(a).not.toBe(b);
  });

  it('overwrites stored id so getOrCreateConvIdForPersona returns the fresh one', async () => {
    const { getOrCreateConvIdForPersona, freshConvIdForPersona } = await import('./convId');
    getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const fresh = freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const restored = getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(restored).toBe(fresh);
  });

  it('starts with "office_hours_"', async () => {
    const { freshConvIdForPersona } = await import('./convId');
    expect(freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z')).toMatch(/^office_hours_/);
  });
});

// ---------------------------------------------------------------------------
// getOrCreateConvIdForPair (pair coding per-mode sessions)
// ---------------------------------------------------------------------------

describe('getOrCreateConvIdForPair', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns a string starting with "pair_"', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    expect(getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z')).toMatch(/^pair_/);
  });

  it('is stable on repeated calls for same exerciseId+mode+updatedAt', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const a = getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const b = getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    expect(a).toBe(b);
  });

  it('returns a different conv_id for a different mode', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const driver = getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const nav = getOrCreateConvIdForPair(1, 'navigator', '2026-01-01T00:00:00Z');
    expect(driver).not.toBe(nav);
  });

  it('returns a different conv_id for a different exerciseId', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const ex1 = getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const ex2 = getOrCreateConvIdForPair(2, 'driver', '2026-01-01T00:00:00Z');
    expect(ex1).not.toBe(ex2);
  });

  it('returns a different conv_id when updatedAt changes', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const v1 = getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const v2 = getOrCreateConvIdForPair(1, 'driver', '2026-02-01T00:00:00Z');
    expect(v1).not.toBe(v2);
  });
});

describe('freshConvIdForPair', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('generates a new id on each call', async () => {
    const { freshConvIdForPair } = await import('./convId');
    const a = freshConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const b = freshConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    expect(a).not.toBe(b);
  });

  it('starts with "pair_"', async () => {
    const { freshConvIdForPair } = await import('./convId');
    expect(freshConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z')).toMatch(/^pair_/);
  });
});

// ---------------------------------------------------------------------------
// getMentorConvId — unchanged from before
// ---------------------------------------------------------------------------

describe('getMentorConvId', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns a string starting with "mentor-"', async () => {
    const { getMentorConvId } = await import('./convId');
    expect(getMentorConvId()).toMatch(/^mentor-/);
  });

  it('is stable across repeated calls', async () => {
    const { getMentorConvId } = await import('./convId');
    expect(getMentorConvId()).toBe(getMentorConvId());
  });

  it('uses the key "mira:mentor:conv_id"', async () => {
    const { getMentorConvId } = await import('./convId');
    const id = getMentorConvId();
    expect(localStorage.getItem('mira:mentor:conv_id')).toBe(id);
  });
});

// ---------------------------------------------------------------------------
// Cross-user isolation: different users must not share conv_ids
// ---------------------------------------------------------------------------

describe('cross-user isolation', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('two different users get independent persona conv_ids for the same exercise', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateConvIdForPersona: getA } = await import('./convId');
    const aliceId = getA(2, 0, '2026-01-01T00:00:00Z');

    vi.resetModules();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateConvIdForPersona: getB } = await import('./convId');
    const bobId = getB(2, 0, '2026-01-01T00:00:00Z');

    expect(aliceId).not.toBe(bobId);
  });

  it('bob does not reuse a conv_id stored by alice after she logs out', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateConvIdForPersona: getA } = await import('./convId');
    const aliceId = getA(2, 0, '2026-01-01T00:00:00Z');

    // Alice logs out (clearToken removes mira:username)
    localStorage.removeItem('mira:username');
    localStorage.removeItem('mira:token');

    vi.resetModules();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateConvIdForPersona: getB } = await import('./convId');
    const bobId = getB(2, 0, '2026-01-01T00:00:00Z');

    expect(bobId).not.toBe(aliceId);
  });

  it('two different users get independent pair conv_ids', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateConvIdForPair: getA } = await import('./convId');
    const aliceId = getA(1, 'driver', '2026-01-01T00:00:00Z');

    vi.resetModules();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateConvIdForPair: getB } = await import('./convId');
    const bobId = getB(1, 'driver', '2026-01-01T00:00:00Z');

    expect(aliceId).not.toBe(bobId);
  });

  it('two different users get independent mentor conv_ids', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getMentorConvId: getA } = await import('./convId');
    const aliceId = getA();

    vi.resetModules();
    localStorage.setItem('mira:username', 'bob');
    const { getMentorConvId: getB } = await import('./convId');
    const bobId = getB();

    expect(aliceId).not.toBe(bobId);
  });
});
