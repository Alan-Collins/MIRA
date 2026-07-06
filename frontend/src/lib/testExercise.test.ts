import { describe, it, expect, vi, beforeEach } from 'vitest';

vi.mock('./auth', () => ({ getToken: () => 'tok' }));

const mockFetch = vi.fn();
vi.stubGlobal('fetch', mockFetch);

import {
  createTestDraft,
  createTestSession,
  listTestSessions,
  deleteTestSession,
} from './testExercise';

function jsonOk(body: unknown) {
  return { ok: true, status: 200, json: () => Promise.resolve(body) };
}

describe('testExercise', () => {
  beforeEach(() => mockFetch.mockReset());

  it('posts the form payload plus source/draft ids and returns the draft id', async () => {
    mockFetch.mockResolvedValue(jsonOk({ draft_exercise_id: 7 }));
    const id = await createTestDraft({ kind: 'pair_coding', title: 'X' }, {
      sourceExerciseId: 3,
      draftExerciseId: 5,
    });
    expect(id).toBe(7);
    const [url, opts] = mockFetch.mock.calls[0];
    expect(url).toBe('/exercises/test-draft');
    expect(JSON.parse(opts.body)).toMatchObject({
      kind: 'pair_coding',
      title: 'X',
      source_exercise_id: 3,
      draft_exercise_id: 5,
    });
  });

  it('defaults source/draft ids to null for a brand-new exercise', async () => {
    mockFetch.mockResolvedValue(jsonOk({ draft_exercise_id: 1 }));
    await createTestDraft({ kind: 'pair_coding', title: 'X' });
    const body = JSON.parse(mockFetch.mock.calls[0][1].body);
    expect(body.source_exercise_id).toBeNull();
    expect(body.draft_exercise_id).toBeNull();
  });

  it('creates a test session with an optional topic index', async () => {
    mockFetch.mockResolvedValue(jsonOk({ conv_id: 'pair-1', seq: 1, name: 'test_session_1', created_at: 't' }));
    const session = await createTestSession(9, 2);
    expect(session.name).toBe('test_session_1');
    const [url, opts] = mockFetch.mock.calls[0];
    expect(url).toBe('/exercises/9/test-sessions');
    expect(JSON.parse(opts.body)).toEqual({ topic_index: 2 });
  });

  it('surfaces the backend detail string when preparing a draft fails', async () => {
    mockFetch.mockResolvedValue({
      ok: false,
      status: 422,
      json: () => Promise.resolve({ detail: 'TA topic q1 requires at least one expected component' }),
    });
    await expect(createTestDraft({ kind: 'ta_office_hours', title: 'X' })).rejects.toThrow(
      'TA topic q1 requires at least one expected component',
    );
  });

  it('surfaces pydantic validation detail (list form) when preparing a draft fails', async () => {
    mockFetch.mockResolvedValue({
      ok: false,
      status: 422,
      json: () => Promise.resolve({
        detail: [{ loc: ['body', 'title'], msg: 'Field required', type: 'missing' }],
      }),
    });
    await expect(createTestDraft({ kind: 'pair_coding' } as Record<string, unknown>)).rejects.toThrow(
      /title.*Field required/,
    );
  });

  it('falls back to the status code when the error body has no detail', async () => {
    mockFetch.mockResolvedValue({ ok: false, status: 500, json: () => Promise.reject(new Error('no body')) });
    await expect(createTestDraft({ kind: 'pair_coding', title: 'X' })).rejects.toThrow('500');
  });

  it('throws when starting a session fails', async () => {
    mockFetch.mockResolvedValue({ ok: false, status: 500, json: () => Promise.reject(new Error('no body')) });
    await expect(createTestSession(9)).rejects.toThrow();
  });

  it('surfaces the backend detail when starting a session fails', async () => {
    mockFetch.mockResolvedValue({
      ok: false,
      status: 409,
      json: () => Promise.resolve({ detail: 'Draft exercise not found' }),
    });
    await expect(createTestSession(9)).rejects.toThrow('Draft exercise not found');
  });

  it('lists test sessions, returning [] on error', async () => {
    mockFetch.mockResolvedValue(jsonOk([{ conv_id: 'a', seq: 1, name: 'test_session_1', created_at: 't' }]));
    expect(await listTestSessions(4)).toHaveLength(1);
    mockFetch.mockResolvedValue({ ok: false, status: 404 });
    expect(await listTestSessions(4)).toEqual([]);
  });

  it('deletes a test session and reports success', async () => {
    mockFetch.mockResolvedValue({ ok: true, status: 204 });
    expect(await deleteTestSession('pair-1')).toBe(true);
    expect(mockFetch).toHaveBeenCalledWith('/exercises/test-sessions/pair-1', expect.objectContaining({ method: 'DELETE' }));
    mockFetch.mockResolvedValue({ ok: false, status: 404 });
    expect(await deleteTestSession('pair-1')).toBe(false);
  });
});
