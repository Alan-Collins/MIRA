import { getToken } from './auth';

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
};

export type Debrief = {
  exercise_id: number;
  needs_review: boolean;
  latest_event_id: number;
  topics: DebriefTopic[];
};

export type DebriefLoad = { data: Debrief | null; message: string | null };

function debriefSeenKey(exerciseId: number): string {
  return `mira:debrief-seen:${exerciseId}`;
}

/**
 * Fetch the post-session debrief for an exercise. On 204 (no debrief yet) it
 * checks the pipeline status to choose between the "still analyzing" and the
 * "nothing yet" message. Records the latest event id as seen on success so the
 * "Review suggested" badge clears.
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
    localStorage.setItem(debriefSeenKey(exerciseId), String(data.latest_event_id));
    return { data, message: null };
  } catch {
    return { data: null, message: 'Could not load the debrief.' };
  }
}

/**
 * Share the given topics with the mentor (each as a scoped share) and start a
 * single bundled mentor discussion. When `topics` is empty, the whole exercise
 * is shared once with no topic. Returns the new mentor conversation id.
 */
export async function shareAndStartDiscussion(
  exerciseId: number,
  topics: DebriefTopic[],
): Promise<string> {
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
  const start = await fetch('/mentor/start-shared-discussion', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!start.ok) throw new Error('start failed');
  return ((await start.json()) as { conv_id: string }).conv_id;
}
