export type AppRoute = 'login' | 'user-home' | 'manager-home' | 'ta-office-hours' | 'pair-coding' | 'exercise-config' | 'user-management' | 'settings' | 'supervisor-standalone' | 'system-config' | 'reporting';

export function navigate(route: AppRoute): void {
  window.dispatchEvent(new CustomEvent('aibil:navigate', { detail: route }));
}
