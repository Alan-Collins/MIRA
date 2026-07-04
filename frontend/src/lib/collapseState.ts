// Small localStorage-backed helper for persisting per-section collapse state as
// a single JSON map ({ [sectionKey]: collapsed }). Shared by the exercise list
// and the My Skills view so both persist expand/collapse the same way.

export function loadCollapseState(storageKey: string): Record<string, boolean> {
  try {
    const parsed = JSON.parse(localStorage.getItem(storageKey) || '{}');
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

export function saveCollapseState(storageKey: string, state: Record<string, boolean>): void {
  try {
    localStorage.setItem(storageKey, JSON.stringify(state));
  } catch {
    // Storage may be unavailable (private mode, quota) — collapse state is a
    // nicety, so silently fall back to in-memory-only for this session.
  }
}
