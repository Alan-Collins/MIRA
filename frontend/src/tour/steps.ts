import type { AppRoute } from '../lib/navigate';
import type { ParsedRoute } from '../lib/routeUrl';

// The guided tour is a declarative state machine (design §3). This file is its
// single source of truth: the full ordered `TOUR_STEPS` table (modal copy +
// highlight targets + how each step advances) plus `remapRouteForTour`, which
// App.tsx applies to navigation so the real pair-coding / mentor entry points
// land on the purpose-built, zero-network tour views instead of the raw ones.

/** How a step hands off to the next one. */
export type Advance =
  | { on: 'modal-close' }
  | { on: 'route'; route: AppRoute }
  | { on: 'playback' };

export interface TourStep {
  id: string;
  /** The route this step is anchored to; a snap-back target if the user strays. */
  route: AppRoute;
  /** Rendered as a `.modal` when present (markdown body). */
  modal?: { title: string; body: string; cta?: string };
  /** A `data-tour-id` the spotlight cuts a hole around; only this is clickable. */
  highlight?: string;
  advance: Advance;
}

/**
 * The 18-step guided-tour sequence (design §3). Modal steps advance when the
 * user dismisses the modal; highlight steps advance when the user's click drives
 * the app to the next step's route; playback steps advance when a tour session
 * view finishes animating its scripted conversation.
 */
export const TOUR_STEPS: TourStep[] = [
  {
    id: 'welcome-dashboard',
    route: 'user-home',
    modal: {
      title: 'Welcome to MIRA',
      body:
        "This is your **dashboard** — where you pick up practice and see your progress at a glance.\n\n" +
        "MIRA is a place to *practice CS concepts by talking through them* with AI characters: " +
        "explain ideas, pair-program, and get mentoring. Let's walk through the core loop together.\n\n" +
        "Only the highlighted element is clickable at each step — just follow along.",
      cta: 'Start the tour',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'goto-practice',
    route: 'user-home',
    highlight: 'nav-practice',
    advance: { on: 'route', route: 'practice' },
  },
  {
    id: 'practice-intro',
    route: 'practice',
    modal: {
      title: 'Practice',
      body:
        "**Practice** is where the learning happens. Each card is a different way to work:\n\n" +
        "- **TA Office Hours** — explain a concept to an AI student\n" +
        "- **Pair Coding** — solve a problem with an AI pair programmer\n" +
        "- **Broken Code** / **Predict & Run** — diagnose and reason about code\n" +
        "- **Mentor Chat** — reflect on your progress\n\n" +
        "Let's try **Pair Coding**.",
      cta: 'Got it',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'goto-pair',
    route: 'practice',
    highlight: 'card-pair-coding',
    advance: { on: 'route', route: 'tour-pair-coding' },
  },
  {
    id: 'exercise-brief',
    route: 'tour-pair-coding',
    modal: {
      title: 'Your pair-coding exercise',
      body:
        "You've been dropped into a real exercise with an AI **pair programmer**.\n\n" +
        "**The task:** count the mismatches between two equal-length DNA sequences — but treat " +
        "`N` (an *unknown* base) as never a mismatch.\n\n" +
        "You write all the code; your partner won't. Instead it watches, runs hidden tests, and " +
        "asks the kind of leading questions that help you *find your own bugs*.\n\n" +
        "First, a quick look at the workspace.",
      cta: 'Show me around',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'pair-ui-code',
    route: 'tour-pair-coding',
    highlight: 'pair-code',
    modal: {
      title: 'The code editor',
      body:
        "This is where **you** write your solution. You're the *driver* — all the code is yours.\n\n" +
        "When you're ready to try it, you'll run it and share it with your partner for feedback.",
      cta: 'Next',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'pair-ui-terminal',
    route: 'tour-pair-coding',
    highlight: 'pair-terminal',
    modal: {
      title: 'The output panel',
      body:
        "Run your code and its output shows up here — the same terminal you'd get running Python " +
        "yourself. It's how you (and your partner) see what your program actually does.",
      cta: 'Next',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'pair-ui-chat',
    route: 'tour-pair-coding',
    highlight: 'pair-chat',
    modal: {
      title: 'Your pair programmer',
      body:
        "Your partner talks to you here. It **watches your code**, quietly runs hidden tests, and " +
        "asks leading questions when something looks off — but it never writes the code for you.\n\n" +
        "That's the whole workspace. Now watch a session play out.",
      cta: 'Watch',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'exercise-playback',
    route: 'tour-pair-coding',
    advance: { on: 'playback' },
  },
  {
    id: 'leave-exercise',
    route: 'tour-pair-coding',
    highlight: 'topbar-leave',
    advance: { on: 'route', route: 'user-home' },
  },
  {
    id: 'assessment-explainer',
    route: 'user-home',
    modal: {
      title: 'What just happened',
      body:
        "You **finished** the exercise — and your fix for the unknown base (`N`) was correct. MIRA " +
        "doesn't leave mistakes lying around: your partner nudged you until you got it working.\n\n" +
        "Behind the scenes, an AI **silently assessed your transcript** against the objectives your " +
        "instructor defined for this topic. It noticed you *did* handle `N` — but only after a nudge — " +
        "so it recorded that skill as **shown with help**, not yet locked in. No quiz, no grade to sit " +
        "through: it just reads the conversation.\n\n" +
        "Let's see where that assessment lands.",
      cta: 'Continue',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'goto-progress',
    route: 'user-home',
    highlight: 'nav-my-progress',
    advance: { on: 'route', route: 'my-progress' },
  },
  {
    id: 'goto-skills',
    route: 'my-progress',
    highlight: 'card-my-skills',
    advance: { on: 'route', route: 'objectives' },
  },
  {
    id: 'skills-intro',
    route: 'objectives',
    highlight: 'objective-ambiguous-bases',
    modal: {
      title: 'My Skills',
      body:
        "This is your living picture of what you know. Every objective shows as **mastered**, " +
        "**in progress**, or **not yet observed** — assembled from your sessions, not a one-off test.\n\n" +
        "Look at the highlighted one — *handling ambiguous / unknown bases*. You got it working, but " +
        "because your partner's nudge got you there, it's marked **In progress — shown with help**. " +
        "Demonstrate it on your own and it locks in.\n\n" +
        "MIRA doesn't just flag that: it can point you at targeted practice, or let you **test out** of " +
        "things you already know.",
      cta: 'Next',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'goto-practice-2',
    route: 'objectives',
    highlight: 'nav-practice',
    advance: { on: 'route', route: 'practice' },
  },
  {
    id: 'mentor-intro',
    route: 'practice',
    modal: {
      title: 'Talk it through with a mentor',
      body:
        "When something isn't locked in yet, you don't have to figure out the next move alone. " +
        "**Mentor Chat** is an AI mentor that knows your history — your exercises, your objectives, " +
        "what's still *shown with help*.\n\n" +
        "Let's open it and really understand that unknown-base idea — so you can own it on your own.",
      cta: 'Open Mentor Chat',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'goto-mentor',
    route: 'practice',
    highlight: 'card-mentor-chat',
    advance: { on: 'route', route: 'tour-mentor' },
  },
  {
    id: 'mentor-playback',
    route: 'tour-mentor',
    advance: { on: 'playback' },
  },
  {
    id: 'leave-mentor',
    route: 'tour-mentor',
    highlight: 'topbar-leave',
    advance: { on: 'route', route: 'user-home' },
  },
  {
    id: 'finale',
    route: 'user-home',
    modal: {
      title: "That's the loop",
      // Default (logged-out) copy; TourController swaps in the logged-in variant
      // via `finaleBody(getToken())` when a token is present.
      body: finaleBody(false),
      cta: 'Finish',
    },
    advance: { on: 'modal-close' },
  },
];

/** The finale body, branched on whether the viewer is a logged-in student. */
export function finaleBody(hasToken: boolean): string {
  const shared =
    "You've seen the whole loop: **practice** that reads like a real conversation, an AI that " +
    "**assesses** what you demonstrate, a **skills** picture that stays current, and a **mentor** " +
    "that closes the gaps by building you targeted practice.\n\n";
  return hasToken
    ? shared + "You're all set — jump back into your dashboard whenever you're ready."
    : shared + "Ready to try it for real? **Log in or sign up** to get started.";
}

/** The route a stored step id resumes at (for App's mid-tour reload resume). */
export function routeForStep(stepId: string | null): AppRoute {
  return TOUR_STEPS.find((s) => s.id === stepId)?.route ?? 'user-home';
}

/**
 * While the tour is active, redirect the real pair-coding and mentor entry
 * points to their tour stand-ins. Every other route is returned unchanged.
 */
export function remapRouteForTour(parsed: ParsedRoute): ParsedRoute {
  if (
    parsed.route === 'exercise-list' &&
    (parsed.state as { kind?: string } | undefined)?.kind === 'pair_coding'
  ) {
    return { route: 'tour-pair-coding' };
  }
  if (parsed.route === 'mentor-standalone') {
    return { route: 'tour-mentor' };
  }
  return parsed;
}
