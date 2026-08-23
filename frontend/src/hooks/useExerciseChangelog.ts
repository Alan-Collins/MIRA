import { useCallback, useState } from 'react';
import { getToken } from '../lib/auth';
import type { ChangelogEntry } from '../components/ChangelogModal';

type StudentChangelog = {
  timezone: string;
  entries: ChangelogEntry[];
  unread_ids: number[];
};

const EMPTY: StudentChangelog = { timezone: 'UTC', entries: [], unread_ids: [] };

/**
 * The in-session half of the changelog: what a live view needs to answer
 * "your manager changed this — here is what".
 *
 * Shared by every exercise view because all five face the same two frames
 * (`exercise_reset`, `exercise_updated`) and owe the student the same reply.
 * Fetching lazily, on open, keeps it off the join path: nothing here is needed
 * until the student asks.
 */
export function useExerciseChangelog(exerciseId: number | null | undefined) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<StudentChangelog>(EMPTY);

  const openChangelog = useCallback(async () => {
    setOpen(true);
    const token = getToken();
    if (!token || exerciseId == null) return;
    try {
      const resp = await fetch(`/exercises/${exerciseId}/changelog/student`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!resp.ok) return;
      const body = (await resp.json()) as Partial<StudentChangelog>;
      setData({
        timezone: body.timezone ?? 'UTC',
        entries: Array.isArray(body.entries) ? body.entries : [],
        unread_ids: Array.isArray(body.unread_ids) ? body.unread_ids : [],
      });
      // Marking read on open, not on close, matches the kind-intro flag: a
      // student who reads it and reloads should not be badged again.
      await fetch(`/exercises/${exerciseId}/changelog/mark-read`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({}),
      });
    } catch {
      // An empty modal beats breaking the session the student is in.
    }
  }, [exerciseId]);

  return {
    changelogOpen: open,
    changelog: data,
    openChangelog,
    closeChangelog: useCallback(() => setOpen(false), []),
  };
}
