// Group timestamped items into calendar-day buckets for the Exercise History
// view. Days are bucketed in the viewer's local timezone; the newest day comes
// first, and items keep whatever order they arrive in (the backend already
// returns them newest-first).

export type DayGroup<T> = {
  key: string; // YYYY-MM-DD in local time, used for stable ordering
  label: string; // human-readable header, e.g. "Jun 23, 2026"
  entries: T[];
};

function pad(n: number): string {
  return String(n).padStart(2, '0');
}

/** Local calendar-day key (YYYY-MM-DD). Falls back to the raw string if invalid. */
export function dayKey(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Human-readable day header in the viewer's locale/timezone. */
export function dayLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return 'Unknown date';
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

export function groupByCalendarDay<T extends { created_at: string }>(
  entries: T[],
): DayGroup<T>[] {
  const groups = new Map<string, DayGroup<T>>();
  for (const entry of entries) {
    const key = dayKey(entry.created_at);
    let group = groups.get(key);
    if (!group) {
      group = { key, label: dayLabel(entry.created_at), entries: [] };
      groups.set(key, group);
    }
    group.entries.push(entry);
  }
  return [...groups.values()].sort((a, b) => (a.key < b.key ? 1 : a.key > b.key ? -1 : 0));
}
