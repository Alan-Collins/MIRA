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

  it('persists to localStorage under aibil:sessions:ta_office_hours', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const id = getOrCreateConvId('ta_office_hours', EX_V1);
    const stored = JSON.parse(localStorage.getItem('aibil:sessions:ta_office_hours')!);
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

  it('uses key aibil:sessions:pair_coding', async () => {
    const { getOrCreateConvId } = await import('./convId');
    getOrCreateConvId('pair_coding', EX_V1);
    expect(localStorage.getItem('aibil:sessions:pair_coding')).not.toBeNull();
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
// getSupervisorConvId — unchanged from before
// ---------------------------------------------------------------------------

describe('getSupervisorConvId', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
  });

  it('returns a string starting with "supervisor-"', async () => {
    const { getSupervisorConvId } = await import('./convId');
    expect(getSupervisorConvId()).toMatch(/^supervisor-/);
  });

  it('is stable across repeated calls', async () => {
    const { getSupervisorConvId } = await import('./convId');
    expect(getSupervisorConvId()).toBe(getSupervisorConvId());
  });

  it('uses the key "aibil:supervisor:conv_id"', async () => {
    const { getSupervisorConvId } = await import('./convId');
    const id = getSupervisorConvId();
    expect(localStorage.getItem('aibil:supervisor:conv_id')).toBe(id);
  });
});
