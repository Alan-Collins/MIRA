import { getToken } from './auth';

/** One pending share as returned by `GET /mentor/pending-shares`. */
export type PendingShare = {
  id: number;
  exercise_id: number;
  exercise_title: string;
  topic_uid: string | null;
  topic_question: string | null;
  conv_id: string | null;
  shared_at: string;
  has_summary: boolean;
};

export type PendingShares = { count: number; items: PendingShare[] };

/** Fetch the mentor review queue. Returns an empty queue on any failure. */
export async function fetchPendingShares(): Promise<PendingShares> {
  const token = getToken();
  if (!token) return { count: 0, items: [] };
  try {
    const resp = await fetch('/mentor/pending-shares', {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) return { count: 0, items: [] };
    const data = (await resp.json()) as Partial<PendingShares>;
    return { count: data.count ?? 0, items: data.items ?? [] };
  } catch {
    return { count: 0, items: [] };
  }
}

/**
 * Start a mentor review scoped to one shared exercise. Returns the new mentor
 * conversation id. Throws on failure so the caller can keep the queue open.
 */
export async function startReview(shareId: number): Promise<string> {
  const token = getToken();
  if (!token) throw new Error('not authenticated');
  const resp = await fetch('/mentor/start-review', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify({ id: shareId }),
  });
  if (!resp.ok) throw new Error('start-review failed');
  return ((await resp.json()) as { conv_id: string }).conv_id;
}

/** The session summary preview for a share, or null when none exists. */
export async function fetchShareSummary(shareId: number): Promise<string | null> {
  const token = getToken();
  if (!token) return null;
  try {
    const resp = await fetch(`/mentor/shares/${shareId}/summary`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) return null;
    return ((await resp.json()) as { summary: string | null }).summary ?? null;
  } catch {
    return null;
  }
}

/**
 * The student-readable transcript markdown for a shared exercise. Reuses the
 * exercise download endpoint. Returns null on failure.
 */
export async function fetchShareTranscript(exerciseId: number): Promise<string | null> {
  const token = getToken();
  if (!token) return null;
  try {
    const resp = await fetch(`/exercises/${exerciseId}/student-transcript.md`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!resp.ok) return null;
    return await resp.text();
  } catch {
    return null;
  }
}
