export type ModuleWindow = {
  id: number;
  title: string;
  starts_at: string | null;
  ends_at: string | null;
};

function startMs(m: ModuleWindow): number {
  return m.starts_at ? new Date(m.starts_at).getTime() : -Infinity;
}

function endMs(m: ModuleWindow): number {
  return m.ends_at ? new Date(m.ends_at).getTime() : Infinity;
}

/**
 * Pick the "currently active" module: one whose [starts_at, ends_at] window contains
 * `now` (a null bound is treated as open-ended). When several are active, tie-break by
 * later start date, then later end date, then alphabetical title. Returns null when no
 * module is active.
 */
export function activeModuleId(modules: ModuleWindow[], now: Date = new Date()): number | null {
  const t = now.getTime();
  const active = modules.filter((m) => startMs(m) <= t && t <= endMs(m));
  if (active.length === 0) return null;
  active.sort((a, b) => {
    if (startMs(a) !== startMs(b)) return startMs(b) - startMs(a);
    if (endMs(a) !== endMs(b)) return endMs(b) - endMs(a);
    return a.title.localeCompare(b.title);
  });
  return active[0].id;
}
