import { describe, it, expect, vi, beforeEach } from 'vitest';

type ExerciseRef = { id: number; updated_at: string };

const EX_V1: ExerciseRef = { id: 1, updated_at: '2026-01-01T00:00:00Z' };
const EX_V2: ExerciseRef = { id: 1, updated_at: '2026-02-01T00:00:00Z' };
const EX_OTHER: ExerciseRef = { id: 2, updated_at: '2026-01-01T00:00:00Z' };

// ---------------------------------------------------------------------------
// Shared fetch mock: returns a unique server-generated conv_id per call.
// Uses Math.random() so ids are unique across test runs without fragile counters.
// ---------------------------------------------------------------------------

function mockFetch() {
  vi.stubGlobal('fetch', vi.fn(async (_url: string, _opts: unknown) => {
    // Parse the prefix from the request body to generate a realistic conv_id.
    const body = JSON.parse((_opts as { body: string }).body ?? '{}') as { kind: string };
    const prefixMap: Record<string, string> = {
      ta_office_hours: 'office_hours',
      pair_coding: 'pair',
      mentor_standalone: 'mentor-standalone',
      mentor: 'mentor',
    };
    const prefix = prefixMap[body.kind] ?? 'conv';
    const conv_id = `${prefix}-${Math.random().toString(36).slice(2)}`;
    return {
      ok: true,
      json: async () => ({ conv_id }),
    };
  }));
}

function mockFetchConvIds(...convIds: string[]) {
  const queue = [...convIds];
  vi.stubGlobal('fetch', vi.fn(async () => ({
    ok: true,
    json: async () => ({ conv_id: queue.shift() ?? 'mentor-extra' }),
  })));
}

// ---------------------------------------------------------------------------
// getOrCreateConvId
// ---------------------------------------------------------------------------

describe('getOrCreateConvId — ta_office_hours', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('calls POST /conversations and returns a server conv_id starting with "office_hours-"', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const id = await getOrCreateConvId('ta_office_hours', EX_V1);
    expect(id).toMatch(/^office_hours-/);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it('returns the cached conv_id on repeated calls without a network request', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const first = await getOrCreateConvId('ta_office_hours', EX_V1);
    const second = await getOrCreateConvId('ta_office_hours', EX_V1);
    expect(first).toBe(second);
    expect(fetch).toHaveBeenCalledOnce(); // cache hit on second call
  });

  it('calls the server again for a different exercise version', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const v1 = await getOrCreateConvId('ta_office_hours', EX_V1);
    const v2 = await getOrCreateConvId('ta_office_hours', EX_V2);
    expect(v1).not.toBe(v2);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('calls the server again for a different exercise id', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const ex1 = await getOrCreateConvId('ta_office_hours', EX_V1);
    const ex2 = await getOrCreateConvId('ta_office_hours', EX_OTHER);
    expect(ex1).not.toBe(ex2);
  });

  it('persists to localStorage under mira:sessions:ta_office_hours', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const id = await getOrCreateConvId('ta_office_hours', EX_V1);
    const stored = JSON.parse(localStorage.getItem('mira:sessions:ta_office_hours')!);
    const key = `${EX_V1.id}_${EX_V1.updated_at}`;
    expect(stored[key]).toBe(id);
  });
});

describe('peekConvId', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('returns null when no conversation has been created yet', async () => {
    const { peekConvId } = await import('./convId');
    expect(peekConvId('broken_code', EX_V1)).toBeNull();
  });

  it('returns the stored conv_id without making a network request', async () => {
    const { getOrCreateConvId, peekConvId } = await import('./convId');
    const created = await getOrCreateConvId('broken_code', EX_V1);
    (fetch as ReturnType<typeof vi.fn>).mockClear();
    expect(peekConvId('broken_code', EX_V1)).toBe(created);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('returns null for a different exercise version than the stored one', async () => {
    const { getOrCreateConvId, peekConvId } = await import('./convId');
    await getOrCreateConvId('broken_code', EX_V1);
    expect(peekConvId('broken_code', EX_V2)).toBeNull();
  });
});

describe('getOrCreateConvId — pair_coding', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('returns a server-generated conv_id starting with "pair-"', async () => {
    const { getOrCreateConvId } = await import('./convId');
    const id = await getOrCreateConvId('pair_coding', EX_V1);
    expect(id).toMatch(/^pair-/);
  });

  it('persists under mira:sessions:pair_coding', async () => {
    const { getOrCreateConvId } = await import('./convId');
    await getOrCreateConvId('pair_coding', EX_V1);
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
    mockFetch();
  });

  it('always calls the server (no cache hit)', async () => {
    const { freshConvId } = await import('./convId');
    const a = await freshConvId('ta_office_hours', EX_V1);
    const b = await freshConvId('ta_office_hours', EX_V1);
    expect(a).not.toBe(b);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('overwrites the stored conv_id so getOrCreateConvId returns the fresh one', async () => {
    const { getOrCreateConvId, freshConvId } = await import('./convId');
    await getOrCreateConvId('ta_office_hours', EX_V1);
    const fresh = await freshConvId('ta_office_hours', EX_V1);
    const restored = await getOrCreateConvId('ta_office_hours', EX_V1);
    expect(restored).toBe(fresh);
  });
});

// ---------------------------------------------------------------------------
// exerciseWasUpdatedSinceLastSession  (synchronous, no fetch needed)
// ---------------------------------------------------------------------------

describe('exerciseWasUpdatedSinceLastSession', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('returns false for a brand-new exercise (no stored session)', async () => {
    const { exerciseWasUpdatedSinceLastSession } = await import('./convId');
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_V1)).toBe(false);
  });

  it('returns false when the stored session matches the current version', async () => {
    const { getOrCreateConvId, exerciseWasUpdatedSinceLastSession } = await import('./convId');
    await getOrCreateConvId('ta_office_hours', EX_V1);
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_V1)).toBe(false);
  });

  it('returns true when the exercise has a newer version than the stored session', async () => {
    const { getOrCreateConvId, exerciseWasUpdatedSinceLastSession } = await import('./convId');
    await getOrCreateConvId('ta_office_hours', EX_V1);
    expect(exerciseWasUpdatedSinceLastSession('ta_office_hours', EX_V2)).toBe(true);
  });

  it('returns false for a completely different exercise id (no prior session)', async () => {
    const { getOrCreateConvId, exerciseWasUpdatedSinceLastSession } = await import('./convId');
    await getOrCreateConvId('ta_office_hours', EX_V1);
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
    mockFetch();
  });

  it('returns a server conv_id on first call starting with "office_hours-"', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const id = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(id).toMatch(/^office_hours-/);
  });

  it('is stable on repeated calls for same exerciseId+topicIndex+updatedAt', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const a = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const b = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(a).toBe(b);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it('returns a different conv_id for a different topicIndex', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const t0 = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const t1 = await getOrCreateConvIdForPersona(1, 1, '2026-01-01T00:00:00Z');
    expect(t0).not.toBe(t1);
  });

  it('returns a different conv_id for a different exerciseId', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const ex1 = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const ex2 = await getOrCreateConvIdForPersona(2, 0, '2026-01-01T00:00:00Z');
    expect(ex1).not.toBe(ex2);
  });

  it('returns a different conv_id for a different updatedAt (exercise updated)', async () => {
    const { getOrCreateConvIdForPersona } = await import('./convId');
    const v1 = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const v2 = await getOrCreateConvIdForPersona(1, 0, '2026-02-01T00:00:00Z');
    expect(v1).not.toBe(v2);
  });
});

describe('freshConvIdForPersona', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('always calls the server (generates a new id each call)', async () => {
    const { freshConvIdForPersona } = await import('./convId');
    const a = await freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const b = await freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(a).not.toBe(b);
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it('overwrites stored id so getOrCreateConvIdForPersona returns the fresh one', async () => {
    const { getOrCreateConvIdForPersona, freshConvIdForPersona } = await import('./convId');
    await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const fresh = await freshConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    const restored = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    expect(restored).toBe(fresh);
  });
});

describe('peekConvIdForPersona', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('returns null without calling the server when no id is stored', async () => {
    const { peekConvIdForPersona } = await import('./convId');
    expect(peekConvIdForPersona(1, 0, '2026-01-01T00:00:00Z')).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('returns the stored persona conv_id without creating one', async () => {
    const { getOrCreateConvIdForPersona, peekConvIdForPersona } = await import('./convId');
    const id = await getOrCreateConvIdForPersona(1, 0, '2026-01-01T00:00:00Z');
    vi.mocked(fetch).mockClear();

    expect(peekConvIdForPersona(1, 0, '2026-01-01T00:00:00Z')).toBe(id);
    expect(fetch).not.toHaveBeenCalled();
  });
});

// ---------------------------------------------------------------------------
// getOrCreateConvIdForPair (pair coding per-mode sessions)
// ---------------------------------------------------------------------------

describe('getOrCreateConvIdForPair', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('returns a server conv_id on first call starting with "pair-"', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const id = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    expect(id).toMatch(/^pair-/);
  });

  it('is stable on repeated calls for same exerciseId+mode+updatedAt', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const a = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const b = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    expect(a).toBe(b);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it('returns a different conv_id for a different mode', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const driver = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const nav = await getOrCreateConvIdForPair(1, 'navigator', '2026-01-01T00:00:00Z');
    expect(driver).not.toBe(nav);
  });

  it('returns a different conv_id for a different exerciseId', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const ex1 = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const ex2 = await getOrCreateConvIdForPair(2, 'driver', '2026-01-01T00:00:00Z');
    expect(ex1).not.toBe(ex2);
  });

  it('returns a different conv_id when updatedAt changes', async () => {
    const { getOrCreateConvIdForPair } = await import('./convId');
    const v1 = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const v2 = await getOrCreateConvIdForPair(1, 'driver', '2026-02-01T00:00:00Z');
    expect(v1).not.toBe(v2);
  });
});

describe('freshConvIdForPair', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('always calls the server (generates a new id each call)', async () => {
    const { freshConvIdForPair } = await import('./convId');
    const a = await freshConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    const b = await freshConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    expect(a).not.toBe(b);
    expect(fetch).toHaveBeenCalledTimes(2);
  });
});

describe('peekConvIdForPair', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('returns null without calling the server when no id is stored', async () => {
    const { peekConvIdForPair } = await import('./convId');
    expect(peekConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z')).toBeNull();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('returns the stored pair conv_id without creating one', async () => {
    const { getOrCreateConvIdForPair, peekConvIdForPair } = await import('./convId');
    const id = await getOrCreateConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z');
    vi.mocked(fetch).mockClear();

    expect(peekConvIdForPair(1, 'driver', '2026-01-01T00:00:00Z')).toBe(id);
    expect(fetch).not.toHaveBeenCalled();
  });
});

// ---------------------------------------------------------------------------
// getOrCreateMentorConvIdForParent
// ---------------------------------------------------------------------------

describe('getOrCreateMentorConvIdForParent', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    localStorage.setItem('mira:username', 'alice');
    mockFetchConvIds();
  });

  it('creates a new popup conv_id for a parent on first call', async () => {
    mockFetchConvIds('mentor-new-1');
    const { getOrCreateMentorConvIdForParent } = await import('./convId');
    const id = await getOrCreateMentorConvIdForParent('office_hours-x');
    expect(id).toBe('mentor-new-1');

    const raw = localStorage.getItem('mira:sessions:mentor_popup:alice');
    const map = JSON.parse(raw!);
    expect(map.entries).toEqual([
      { parentConvId: 'office_hours-x', popupConvId: 'mentor-new-1' },
    ]);
  });

  it('passes the parent conv_id when creating the popup conversation', async () => {
    mockFetchConvIds('mentor-new-1');
    const { getOrCreateMentorConvIdForParent } = await import('./convId');
    await getOrCreateMentorConvIdForParent('office_hours-x');

    const request = (fetch as ReturnType<typeof vi.fn>).mock.calls[0][1] as { body: string };
    expect(JSON.parse(request.body)).toEqual({
      kind: 'mentor',
      parent_conv_id: 'office_hours-x',
    });
  });

  it('returns the same popup conv_id for repeated calls with the same parent', async () => {
    mockFetchConvIds('mentor-new-1');
    const { getOrCreateMentorConvIdForParent } = await import('./convId');
    const a = await getOrCreateMentorConvIdForParent('office_hours-x');
    const b = await getOrCreateMentorConvIdForParent('office_hours-x');
    expect(a).toBe(b);
    expect(fetch).toHaveBeenCalledOnce();
  });

  it('different parents map to different popup conv_ids', async () => {
    mockFetchConvIds('mentor-1', 'mentor-2');
    const { getOrCreateMentorConvIdForParent } = await import('./convId');
    const a = await getOrCreateMentorConvIdForParent('office_hours-a');
    const b = await getOrCreateMentorConvIdForParent('office_hours-b');
    expect(a).not.toBe(b);
  });

  it('removes the legacy mira:mentor:conv_id key on first call', async () => {
    mockFetchConvIds('mentor-new-1');
    localStorage.setItem('mira:mentor:conv_id:alice', 'leftover-conv');
    const { getOrCreateMentorConvIdForParent } = await import('./convId');
    await getOrCreateMentorConvIdForParent('office_hours-x');
    expect(localStorage.getItem('mira:mentor:conv_id:alice')).toBeNull();
  });

  it('caps the map at 50 entries, evicting oldest', async () => {
    mockFetchConvIds(...Array.from({ length: 55 }, (_, i) => `mentor-${i}`));
    const { getOrCreateMentorConvIdForParent } = await import('./convId');

    for (let i = 0; i < 55; i += 1) {
      await getOrCreateMentorConvIdForParent(`office_hours-${i}`);
    }

    const raw = localStorage.getItem('mira:sessions:mentor_popup:alice');
    const map = JSON.parse(raw!);
    expect(map.entries.length).toBe(50);
    expect(map.entries[0].parentConvId).toBe('office_hours-5');
    expect(map.entries.at(-1)!.parentConvId).toBe('office_hours-54');
  });

  it('promotes a re-accessed entry to most-recently-used', async () => {
    mockFetchConvIds('mentor-A', 'mentor-B');
    const { getOrCreateMentorConvIdForParent } = await import('./convId');
    await getOrCreateMentorConvIdForParent('office_hours-a');
    await getOrCreateMentorConvIdForParent('office_hours-b');
    await getOrCreateMentorConvIdForParent('office_hours-a');

    const map = JSON.parse(localStorage.getItem('mira:sessions:mentor_popup:alice')!);
    expect(map.entries.at(-1)!.parentConvId).toBe('office_hours-a');
  });
});

// ---------------------------------------------------------------------------
// Cross-user isolation: different users must not share conv_ids
// ---------------------------------------------------------------------------

describe('cross-user isolation', () => {
  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    mockFetch();
  });

  it('two different users get independent persona conv_ids for the same exercise', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateConvIdForPersona: getA } = await import('./convId');
    const aliceId = await getA(2, 0, '2026-01-01T00:00:00Z');

    vi.resetModules();
    mockFetch();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateConvIdForPersona: getB } = await import('./convId');
    const bobId = await getB(2, 0, '2026-01-01T00:00:00Z');

    expect(aliceId).not.toBe(bobId);
  });

  it('bob does not reuse a conv_id stored by alice after she logs out', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateConvIdForPersona: getA } = await import('./convId');
    const aliceId = await getA(2, 0, '2026-01-01T00:00:00Z');

    localStorage.removeItem('mira:username');
    localStorage.removeItem('mira:token');

    vi.resetModules();
    mockFetch();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateConvIdForPersona: getB } = await import('./convId');
    const bobId = await getB(2, 0, '2026-01-01T00:00:00Z');

    expect(bobId).not.toBe(aliceId);
  });

  it('two different users get independent pair conv_ids', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateConvIdForPair: getA } = await import('./convId');
    const aliceId = await getA(1, 'driver', '2026-01-01T00:00:00Z');

    vi.resetModules();
    mockFetch();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateConvIdForPair: getB } = await import('./convId');
    const bobId = await getB(1, 'driver', '2026-01-01T00:00:00Z');

    expect(aliceId).not.toBe(bobId);
  });

  it('two different users get independent mentor popup conv_ids for the same parent', async () => {
    localStorage.setItem('mira:username', 'alice');
    const { getOrCreateMentorConvIdForParent: getA } = await import('./convId');
    const aliceId = await getA('office_hours-x');

    vi.resetModules();
    mockFetch();
    localStorage.setItem('mira:username', 'bob');
    const { getOrCreateMentorConvIdForParent: getB } = await import('./convId');
    const bobId = await getB('office_hours-x');

    expect(aliceId).not.toBe(bobId);
  });
});
