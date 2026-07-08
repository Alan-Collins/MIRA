export type AppRoute =
  | 'login'
  | 'user-home'
  | 'manager-home'
  | 'practice'
  | 'my-progress'
  | 'account'
  | 'content'
  | 'people-progress'
  | 'system'
  | 'ta-office-hours'
  | 'pair-coding'
  | 'broken-code'
  | 'predict-run'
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
  | 'system-config'
  | 'reporting'
  | 'issue-reports'
  | 'code-playground';

export function navigate(route: AppRoute, state?: unknown): void {
  window.dispatchEvent(new CustomEvent('mira:navigate', { detail: { route, state } }));
}
