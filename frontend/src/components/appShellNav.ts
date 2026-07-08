import type { AppRoute } from '../lib/navigate';

export interface NavLink {
  label: string;
  route: AppRoute;
  /** Route state passed to navigate(), e.g. { kind } for exercise-list links. */
  state?: unknown;
  /** Custom active-route match; defaults to route equality. */
  isActive?: (route: AppRoute, state: unknown) => boolean;
}

export interface NavGroup {
  /** Group heading, or null for the ungrouped top links. */
  label: string | null;
  links: NavLink[];
}

type ExerciseKind = 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run';

function exerciseKindMatch(kind: ExerciseKind) {
  return (route: AppRoute, state: unknown) =>
    route === 'exercise-list' && (state as { kind?: string } | undefined)?.kind === kind;
}

export const STUDENT_NAV: NavGroup[] = [
  { label: null, links: [{ label: 'Home', route: 'user-home' }] },
  {
    label: 'Practice',
    links: [
      {
        label: 'TA Office Hours',
        route: 'exercise-list',
        state: { kind: 'ta_office_hours' },
        // persona-select only exists in the TA flow, so keep this link lit there.
        isActive: (route, state) =>
          route === 'persona-select' || exerciseKindMatch('ta_office_hours')(route, state),
      },
      {
        label: 'Pair Coding',
        route: 'exercise-list',
        state: { kind: 'pair_coding' },
        isActive: exerciseKindMatch('pair_coding'),
      },
      {
        label: 'Broken Code',
        route: 'exercise-list',
        state: { kind: 'broken_code' },
        isActive: exerciseKindMatch('broken_code'),
      },
      {
        label: 'Predict & Run',
        route: 'exercise-list',
        state: { kind: 'predict_run' },
        isActive: exerciseKindMatch('predict_run'),
      },
      { label: 'Mentor Chat', route: 'mentor-standalone' },
    ],
  },
  {
    label: 'My Progress',
    links: [
      { label: 'My Skills', route: 'objectives' },
      { label: 'Exercise History', route: 'exercise-history' },
    ],
  },
  {
    label: 'Account',
    links: [
      { label: 'Settings', route: 'settings' },
      { label: 'Help & Guides', route: 'help' },
    ],
  },
];

export const MANAGER_NAV: NavGroup[] = [
  { label: null, links: [{ label: 'Home', route: 'manager-home' }] },
  {
    label: 'Content',
    links: [
      { label: 'Exercise Configuration', route: 'exercise-config' },
      { label: 'Course Configuration', route: 'course-config' },
      { label: 'Course Import / Export', route: 'course-packages' },
    ],
  },
  {
    label: 'People & Progress',
    links: [
      { label: 'User Management', route: 'user-management' },
      { label: 'Reporting & Statistics', route: 'reporting' },
      { label: 'Exercise History', route: 'exercise-history' },
      { label: 'Issue Reports', route: 'issue-reports' },
    ],
  },
  {
    label: 'System',
    links: [
      { label: 'Code Playground', route: 'code-playground' },
      { label: 'System Configuration', route: 'system-config' },
    ],
  },
  { label: 'Account', links: [{ label: 'Settings', route: 'settings' }] },
];
