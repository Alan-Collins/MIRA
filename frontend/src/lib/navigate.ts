export type AppRoute =
  | 'login'
  | 'user-home'
  | 'manager-home'
  | 'ta-office-hours'
  | 'pair-coding'
  | 'broken-code'
  | 'exercise-list'
  | 'persona-select'
  | 'exercise-config'
  | 'course-config'
  | 'course-packages'
  | 'user-management'
  | 'settings'
  | 'mentor-standalone'
  | 'objectives'
  | 'exercise-history'
  | 'testout'
  | 'help'
  | 'instructor-assistant'
  | 'system-config'
  | 'reporting'
  | 'issue-reports';

export function navigate(route: AppRoute, state?: unknown): void {
  window.dispatchEvent(new CustomEvent('mira:navigate', { detail: { route, state } }));
}
