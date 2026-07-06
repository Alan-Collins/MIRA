import { getToken } from './auth';

/** A manager "test exercise" session, as returned by the backend. */
export type TestSessionItem = {
  conv_id: string;
  seq: number;
  name: string;
  created_at: string;
};

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

/**
 * Turn a failed response into a human-readable message that includes the
 * backend's error cause so managers see it in the popup without opening
 * devtools. Handles both FastAPI shapes: a `detail` string (HTTPException) and
 * a `detail` list of Pydantic validation errors. Falls back to the status code
 * when the body is missing or unparseable.
 */
async function errorMessage(resp: Response, fallback: string): Promise<string> {
  let detail: unknown;
  try {
    detail = ((await resp.json()) as { detail?: unknown })?.detail;
  } catch {
    detail = undefined;
  }
  let cause = '';
  if (typeof detail === 'string') {
    cause = detail;
  } else if (Array.isArray(detail)) {
    cause = detail
      .map((e) => {
        const err = e as { loc?: unknown[]; msg?: string };
        const field = Array.isArray(err.loc) ? err.loc.filter((p) => p !== 'body').join('.') : '';
        return field ? `${field}: ${err.msg ?? 'invalid'}` : (err.msg ?? 'invalid');
      })
      .filter(Boolean)
      .join('; ');
  }
  return cause ? `${fallback}: ${cause}` : `${fallback} (${resp.status})`;
}

/**
 * Persist the manager's in-progress exercise config as a reusable test-draft row
 * and return its id. `sourceExerciseId` is the saved exercise being edited (omit
 * for a brand-new exercise); `draftExerciseId` is a previously created draft to
 * overwrite in place so repeated tests don't accumulate rows.
 */
export async function createTestDraft(
  payload: Record<string, unknown>,
  opts: { sourceExerciseId?: number | null; draftExerciseId?: number | null } = {},
): Promise<number> {
  const resp = await fetch('/exercises/test-draft', {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({
      ...payload,
      source_exercise_id: opts.sourceExerciseId ?? null,
      draft_exercise_id: opts.draftExerciseId ?? null,
    }),
  });
  if (!resp.ok) throw new Error(await errorMessage(resp, 'Could not prepare test draft'));
  const data = (await resp.json()) as { draft_exercise_id: number };
  return data.draft_exercise_id;
}

/** Create a numbered test session bound to a test-draft exercise. */
export async function createTestSession(
  draftExerciseId: number,
  topicIndex?: number,
): Promise<TestSessionItem> {
  const resp = await fetch(`/exercises/${draftExerciseId}/test-sessions`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ topic_index: topicIndex ?? null }),
  });
  if (!resp.ok) throw new Error(await errorMessage(resp, 'Could not start test session'));
  return resp.json();
}

/** List the test sessions associated with an exercise (resolves draft clones). */
export async function listTestSessions(exerciseId: number): Promise<TestSessionItem[]> {
  const resp = await fetch(`/exercises/${exerciseId}/test-sessions`, { headers: authHeaders() });
  if (!resp?.ok) return [];
  return resp.json();
}

/** Permanently delete a test session. */
export async function deleteTestSession(convId: string): Promise<boolean> {
  const resp = await fetch(`/exercises/test-sessions/${encodeURIComponent(convId)}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  return Boolean(resp?.ok);
}
