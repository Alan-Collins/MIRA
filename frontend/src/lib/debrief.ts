import { getToken } from './auth';
import { fetchPendingShares, startReview } from './reviewQueue';

export type DebriefMaterialPointer = {
  material_slug: string;
  material_title: string;
  anchor: string | null;
};

export type DebriefFlaggedItem = {
  objective_slug: string;
  objective_label: string;
  status: 'misconception' | 'not_known' | 'unresolved';
  note: string | null;
  material_pointers: DebriefMaterialPointer[];
};

export type DebriefTopic = {
  topic_uid: string;
  topic_question: string;
  assessed: boolean;
  conv_id: string | null;
  assessed_at: string | null;
  covered_components: number;
  total_components: number;
  flagged: DebriefFlaggedItem[];
  not_independently_completed: boolean;
};

export type Debrief = {
  exercise_id: number;
  needs_review: boolean;
  latest_event_id: number;
  topics: DebriefTopic[];
};

export type DebriefLoad = { data: Debrief | null; message: string | null };

/**
 * Fetch the post-session debrief for an exercise. On 204 (no debrief yet) it
 * checks the pipeline status to choose between the "still analyzing" and the
 * "nothing yet" message. The "Review suggested" badge is server-driven
 * (`show_review_badge`); loading the debrief has no seen-state side effect.
 */
export async function loadDebrief(exerciseId: number): Promise<DebriefLoad> {
  const token = getToken();
  if (!token) return { data: null, message: 'Could not load the debrief.' };
  try {
    const resp = await fetch(`/exercises/${exerciseId}/debrief`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (resp.status === 204) {
      let running = false;
      try {
        const ps = await fetch('/auth/me/pipeline-status', {
          headers: { Authorization: `Bearer ${token}` },
        });
        running = ((await ps.json()) as { is_running?: boolean }).is_running ?? false;
      } catch {
        // Default to the no-debrief message when the status check fails.
      }
      return {
        data: null,
        message: running
          ? 'Your latest session is still being analyzed — check back shortly.'
          : 'No debrief yet — finish a session with the AI student first.',
      };
    }
    if (!resp.ok) {
      return { data: null, message: 'Could not load the debrief.' };
    }
    const data = (await resp.json()) as Debrief;
    return { data, message: null };
  } catch {
    return { data: null, message: 'Could not load the debrief.' };
  }
}

/**
 * Dismiss the "Review suggested" flag for an exercise. The server records the
 * current evidence watermark; newer evidence re-raises the badge later. Returns
 * true on success so the caller can refresh the list.
 */
export async function clearReviewFlag(exerciseId: number): Promise<boolean> {
  const token = getToken();
  if (!token) return false;
  try {
    const resp = await fetch(`/exercises/${exerciseId}/review-flag/clear`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}` },
    });
    return resp.ok;
  } catch {
    return false;
  }
}

/**
 * Share the given topics with the mentor (each as a scoped share). When `topics`
 * is empty, the whole exercise is shared once with no topic.
 *
 * A single share opens its per-exercise review immediately and returns the new
 * mentor conversation id. Multiple shares land the student in the review queue
 * to pick from and return `null` (the caller should route them to the mentor
 * chat). `share-with-mentor` returns no id, so the freshly-created share is
 * resolved from the pending queue (newest match wins).
 */
export async function shareAndStartDiscussion(
  exerciseId: number,
  topics: DebriefTopic[],
): Promise<string | null> {
  const token = getToken();
  if (!token) throw new Error('not authenticated');
  const shares: Array<DebriefTopic | null> = topics.length > 0 ? topics : [null];
  for (const topic of shares) {
    const body: Record<string, string> = {};
    if (topic) {
      body.topic_uid = topic.topic_uid;
      if (topic.conv_id) body.conv_id = topic.conv_id;
    }
    const resp = await fetch(`/exercises/${exerciseId}/share-with-mentor`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify(body),
    });
    if (!resp.ok) throw new Error('share failed');
  }
  if (shares.length !== 1) return null;
  const topicUid = shares[0] ? shares[0].topic_uid : null;
  const { items } = await fetchPendingShares();
  const match = [...items]
    .reverse()
    .find((s) => s.exercise_id === exerciseId && (s.topic_uid ?? null) === topicUid);
  if (!match) return null;
  return startReview(match.id);
}
