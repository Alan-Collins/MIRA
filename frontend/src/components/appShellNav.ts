import type { AppRoute } from '../lib/navigate';
import type { ExerciseKind } from '../lib/exerciseCounts';

/** A single tool within a section — becomes a card on the section landing page. */
export interface NavItem {
  label: string;
  /** Route the card opens. Omitted on an action card (see `action`). */
  route?: AppRoute;
  /** Route state passed to navigate(), e.g. { kind } for exercise-list links. */
  state?: unknown;
  /** Card description restored on the section landing page. */
  description: string;
  /** When set, the card greys out if no exercises of this kind are available. */
  availabilityKind?: ExerciseKind;
  /**
   * An in-place action instead of navigation: the card runs it and the user
   * stays put. The tour uses this — it is an overlay over the current page, not
   * a route — so it can sit in the section config beside the real destinations.
   */
  action?: 'start-tour';
}

/**
 * A sidebar entry. Sections with 2+ items navigate to a landing page whose card
 * grid lists the items; a single-item section links straight to its one tool.
 * Both the sidebar and the landing pages are driven from this one config, so the
 * two can't drift apart.
 */
export interface NavSection {
  id: string;
  /** Sidebar + landing-page heading (used for multi-item sections). */
  label: string;
  /** Route of the section landing page (for multi-item sections). */
  landingRoute: AppRoute;
  items: NavItem[];
  /** Routes that mark this section active in the sidebar (landing + member routes). */
  memberRoutes: AppRoute[];
}

/** A single-item section links straight to its one tool (no landing page). */
export function isDirectSection(section: NavSection): boolean {
  return section.items.length === 1;
}

/** Sidebar label: the item's own label for direct sections, else the section label. */
export function sectionNavLabel(section: NavSection): string {
  return isDirectSection(section) ? section.items[0].label : section.label;
}

/** Route the sidebar entry navigates to. */
export function sectionTargetRoute(section: NavSection): AppRoute {
  return isDirectSection(section) ? (section.items[0].route ?? section.landingRoute) : section.landingRoute;
}

/** Route state the sidebar entry navigates with. */
export function sectionTargetState(section: NavSection): unknown {
  return isDirectSection(section) ? section.items[0].state : undefined;
}

/** Whether the sidebar entry should be marked active for the current route. */
export function isSectionActive(section: NavSection, route: AppRoute): boolean {
  return section.memberRoutes.includes(route);
}

/**
 * Find the section a landing route belongs to, across both role configs. Landing
 * routes are unique, so a role-agnostic lookup is unambiguous and lets the router
 * render the landing page without knowing the current role.
 */
export function findSectionByLandingRoute(route: AppRoute): NavSection | undefined {
  return [...STUDENT_SECTIONS, ...MANAGER_SECTIONS].find(
    (s) => !isDirectSection(s) && s.landingRoute === route,
  );
}

export const STUDENT_SECTIONS: NavSection[] = [
  {
    id: 'home',
    label: 'Home',
    landingRoute: 'user-home',
    memberRoutes: ['user-home'],
    items: [{ label: 'Home', route: 'user-home', description: 'Your dashboard.' }],
  },
  {
    id: 'practice',
    label: 'Practice',
    landingRoute: 'practice',
    memberRoutes: ['practice', 'exercise-list', 'persona-select'],
    items: [
      {
        label: 'TA Office Hours',
        route: 'exercise-list',
        state: { kind: 'ta_office_hours' },
        availabilityKind: 'ta_office_hours',
        description:
          'Practice explaining concepts to an AI student in an office hours role playing exercise.',
      },
      {
        label: 'Pair Coding',
        route: 'exercise-list',
        state: { kind: 'pair_coding' },
        availabilityKind: 'pair_coding',
        description: 'Work through coding problems with an AI pair programmer.',
      },
      {
        label: 'Broken Code',
        route: 'exercise-list',
        state: { kind: 'broken_code' },
        availabilityKind: 'broken_code',
        description:
          "Diagnose and fix a planted bug: state what the code should do, what's wrong, and how to fix it.",
      },
      {
        label: 'Predict & Run',
        route: 'exercise-list',
        state: { kind: 'predict_run' },
        availabilityKind: 'predict_run',
        description:
          'Predict what each code snippet does before you run it, then reconcile any surprises.',
      },
      {
        label: 'AI-Assisted Development',
        route: 'exercise-list',
        state: { kind: 'ai_assisted_dev' },
        availabilityKind: 'ai_assisted_dev',
        description:
          'Instruct an AI to build a command-line tool, then work out whether it did what you asked \u2014 without seeing its code.',
      },
      {
        label: 'Mentor Chat',
        route: 'mentor-standalone',
        description: 'Review your learning progress with an AI mentor.',
      },
    ],
  },
  {
    id: 'my-progress',
    label: 'My Progress',
    landingRoute: 'my-progress',
    memberRoutes: ['my-progress', 'objectives', 'exercise-history'],
    items: [
      {
        label: 'My Skills',
        route: 'objectives',
        description: "See what you've mastered, find practice, and test out of topics you already know.",
      },
      {
        label: 'Exercise History',
        route: 'exercise-history',
        description: "Look back over every exercise you've completed and revisit your past sessions.",
      },
    ],
  },
  {
    id: 'account',
    label: 'Account',
    landingRoute: 'account',
    memberRoutes: ['account', 'settings', 'help'],
    items: [
      { label: 'Settings', route: 'settings', description: 'Manage your account and preferences.' },
      {
        label: 'Help & Guides',
        route: 'help',
        description: 'Learn what MIRA is, how each tool works, and how to get the most out of it.',
      },
      {
        label: 'Take the Tour',
        action: 'start-tour',
        description: 'Take a guided walkthrough of MIRA and the exercises it offers.',
      },
    ],
  },
];

export const MANAGER_SECTIONS: NavSection[] = [
  {
    id: 'home',
    label: 'Home',
    landingRoute: 'manager-home',
    memberRoutes: ['manager-home'],
    items: [{ label: 'Home', route: 'manager-home', description: 'Your dashboard.' }],
  },
  {
    id: 'content',
    label: 'Content',
    landingRoute: 'content',
    memberRoutes: ['content', 'exercise-config', 'course-config', 'course-packages'],
    items: [
      {
        label: 'Exercise Configuration',
        route: 'exercise-config',
        description: 'Create and manage learning exercises.',
      },
      {
        label: 'Course Configuration',
        route: 'course-config',
        description: 'Manage course runs, modules, materials, assignments, objectives, and visibility.',
      },
      {
        label: 'Course Import / Export',
        route: 'course-packages',
        description: 'Export or import a course as a portable package, or import individual exercises into an existing run.',
      },
    ],
  },
  {
    id: 'people-progress',
    label: 'People & Progress',
    landingRoute: 'people-progress',
    memberRoutes: ['people-progress', 'user-management', 'reporting', 'exercise-history', 'issue-reports'],
    items: [
      {
        label: 'User Management',
        route: 'user-management',
        description: 'Create, view, and delete student and manager accounts.',
      },
      {
        label: 'Reporting & Statistics',
        route: 'reporting',
        description: 'View student progress and usage reports.',
      },
      {
        label: 'Exercise History',
        route: 'exercise-history',
        description: "Browse a selected student's completed exercise sessions.",
      },
      {
        label: 'Issue Reports',
        route: 'issue-reports',
        description: 'Review student-submitted problem reports.',
      },
    ],
  },
  {
    id: 'system',
    label: 'System',
    landingRoute: 'system',
    memberRoutes: ['system', 'code-playground', 'runner-images', 'system-config'],
    items: [
      {
        label: 'Code Playground',
        route: 'code-playground',
        description: 'Run code in the sandboxed container to confirm the environment works and experiment.',
      },
      {
        label: 'Runner Images',
        route: 'runner-images',
        description: 'Build and manage the sandbox environments exercises run code in.',
      },
      {
        label: 'System Configuration',
        route: 'system-config',
        description: 'Configure models and token limits.',
      },
    ],
  },
  {
    id: 'account',
    label: 'Account',
    landingRoute: 'account',
    memberRoutes: ['settings'],
    items: [{ label: 'Settings', route: 'settings', description: 'Manage your account and preferences.' }],
  },
];
