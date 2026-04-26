export type AppRoute =
  | 'login'
  | 'user-home'
  | 'manager-home'
  | 'ta-office-hours'
  | 'pair-coding'
  | 'exercise-list'
  | 'persona-select'
  | 'mode-select'
  | 'exercise-config'
  | 'user-management'
  | 'settings'
  | 'supervisor-standalone'
  | 'system-config'
  | 'reporting';

export function navigate(route: AppRoute, state?: unknown): void {
  window.dispatchEvent(new CustomEvent('aibil:navigate', { detail: { route, state } }));
}
