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
  | { on: 'playback' }
  /**
   * The step waits on an explicit "Proceed" click on the tour's own chip (which
   * the step highlights). Used where a scene must stay uncovered for as long as
   * the visitor wants to read it — a timed hand-off would drop the next modal
   * over content still being read.
   */
  | { on: 'proceed' };

export interface TourStep {
  id: string;
  /** The route this step is anchored to; a snap-back target if the user strays. */
  route: AppRoute;
  /**
   * A floating step has no fixed anchor: its modal renders over whatever page the
   * user is already on and the controller never snaps them back. Used for the
   * generic welcome modal so the tour can begin from the login page (logged-out)
   * or wherever a logged-in student replays it, without a jarring redirect.
   */
  floating?: boolean;
  /**
   * Rendered as a `.modal` when present (markdown body). `secondaryCta`, when
   * set, adds a quieter second button that exits the tour — used by the
   * Why-use-MIRA prologue's closing modal so "continue into the tour" and
   * "stop here" are both explicit.
   */
  modal?: { title: string; body: string; cta?: string; secondaryCta?: string };
  /** A `data-tour-id` the spotlight cuts a hole around; only this is clickable. */
  highlight?: string;
  advance: Advance;
}

/** Entry step for "Take a tour" (`startTour`). */
export const TOUR_FIRST_STEP_ID = 'welcome-tour';
/** Entry step for "Why use MIRA?" (`startWhyMira`) — the prologue that chains into the tour. */
export const WHY_MIRA_FIRST_STEP_ID = 'why-intro';

/**
 * The guided-tour sequence (design §3). Modal steps advance when the user
 * dismisses the modal; highlight steps advance when the user's click drives
 * the app to the next step's route; playback steps advance when a tour session
 * view finishes animating its scripted conversation; proceed steps advance on
 * the tour's own Proceed chip.
 *
 * One ordered table, two entry points: "Why use MIRA?" enters at index 0 and
 * runs the persuasion prologue (chatbot contrast demo), whose closing modal
 * chains straight into the main tour; "Take a tour" enters at
 * `TOUR_FIRST_STEP_ID` and skips the prologue.
 */
export const TOUR_STEPS: TourStep[] = [
  {
    id: 'why-intro',
    // Floating: shows over the login page (or wherever the tour was launched);
    // `route` is only a reload fallback.
    route: 'login',
    floating: true,
    modal: {
      title: 'Why use MIRA?',
      body:
        "Students everywhere now lean on AI chatbots for coursework and researchers have begun" +
        " to measure what that does to learning.\n\n" +
        "While some studies suggest that AI use may provide short term benefit, there is evidence" +
        " linking unstructured AI help with weaker long term learning outcomes (e.g.," +
        " [Bastani, et al., 2025](https://doi.org/10.1073/pnas.2422633122)). However, structured AI" +
        " tutors show promise in improving learning over traditional course methods (e.g., " +
        "[Kestin et al., 2025](https://doi.org/10.1038/s41598-025-97652-6), " +
        "[Chung et al., 2026](https://dx.doi.org/10.2139/ssrn.6423358)).\n\n" +
        "So what does unstructured vs structured help actually look like? Let's watch a student hand a" +
        " course task to a general-purpose AI chatbot (this example used GPT-5.5).",
      cta: 'Show me',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'why-chatbot',
    route: 'tour-chatbot',
    // The scripted answer plays itself, then the scene simply sits there: the
    // visitor reads the wall of text for as long as they like and clicks
    // Proceed when they're ready for the reflection modal.
    highlight: 'tour-proceed',
    advance: { on: 'proceed' },
  },
  {
    id: 'why-reflection',
    route: 'tour-chatbot',
    modal: {
      title: 'So… did you learn?',
      body:
        "You now have a working function ready to submit.\n\n" +
        "But how effective was this exchange for learning? If the next assignment" +
        " is a variation on this one, could you write it without asking for help again?\n\n" +
        "Reading a finished answer *feels* like learning, but the feeling is misleading: the" +
        " chatbot did the thinking. It answered the question well, but it didn't require you" +
        " to think through the problem yourself.",
      cta: 'Good question',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'why-mechanism',
    route: 'tour-chatbot',
    modal: {
      title: 'What MIRA does differently',
      body:
        "MIRA uses the same kind of AI, but puts it inside exercises designed for your course:\n\n" +
        "- **You do the work.** You write the code and explain the ideas yourself; the AI is" +
        " available to support, but not give answers.\n" +
        "- **The AI asks instead of tells.** It nudges you toward the next step and probes your" +
        " reasoning rather than handing over a finished solution.\n" +
        "- **Practice targets your course.** Your work is assessed against learning objectives" +
        " your instructor set, so you can identify and focus on the gaps.\n\n" +
        "See for yourself: the tour includes a MIRA exercise on exactly the task you just watched" +
        " the chatbot answer.",
      cta: 'See the same task inside MIRA',
      secondaryCta: 'No thanks, exit',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'welcome-tour',
    // Floating: the welcome modal shows over whatever page the tour was launched
    // from. `route` is only a reload fallback, so a neutral home is fine.
    route: 'user-home',
    floating: true,
    modal: {
      title: 'Welcome to MIRA',
      body:
        "MIRA is a learning platform where you can practice coding concepts through interactive" +
        " role playing exercises. These exercises include tasks such as explaining concepts," +
        " writing code, and diagnosing bugs.\n\n" +
        "After completing an exercise, MIRA uses the transcript and any code you wrote to" +
        " assess your understanding of learning objectives set by the course manager. The results of" +
        " that assessment are used to help you to track your progress and see which topics you need" +
        " to work on. MIRA's 'Mentor' can also create custom exercises for you to target those gaps.\n\n" +
        "This tour will show you some of the key features of MIRA and give you an idea of how the system" +
        " works in practice.",
      cta: 'Start the tour',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'welcome-dashboard',
    route: 'user-home',
    modal: {
      title: 'The dashboard',
      body:
        "This is your dashboard. On this page you can check summaries of your progress and quickly reach" +
        " other parts of the application. As you complete exercises and demonstrate mastery of the course" +
        " learning objectives, your progress will be reflected here.\n\n" +
        "Now we'll see what an exercise in MIRA looks like. Close this panel and then click the highlighted" +
        " button. During the tour, most features are not available; only the highlighted elements are functional.",
      cta: 'Try an exercise',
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
      title: 'The Practice menu',
      body:
        "Practice is where you can access available exercises. There are four types:\n\n" +
        "- TA Office Hours - role play as a teaching assistant and explain concepts to an AI student\n" +
        "- Pair Coding — solve a coding problem with an AI pair programmer\n" +
        "- Broken Code - diagnose and then fix an issue with a code snippet\n" +
        "- Predict & Run — predict the output of a code snippet\n" +
        "- Mentor Chat — review exercises, discuss course concepts, and create custom exercises\n\n" +
        "Let's see an example Pair Coding exercise.",
      cta: "Yes, let's",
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
      title: 'Example pair-coding exercise',
      body:
        "This is a scripted example of how a pair coding exercise might go.\n\n" +
        "The task: count the number of mismatches between two DNA sequences of equal length.\n\n" +
        "To complete the exercise, the student must write code to complete the task and answer any" +
        " questions the AI pair coder asks.\n\n" +
        "Before we watch the exercise play out, let's go over the main interface elements.",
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
        "This is where you write code to complete the exercise. The code editor panel has many" +
        " common IDE features such as syntax highlighting and auto-indentation.\n\n" +
        "In this example, the exercise creator has added some starter code to build on. Starter code" +
        " is used to indicate function or variable names you should use so that the pair coder AI can" +
        " run hidden unit tests to check if your code does everything it needs to.\n\n" +
        "Changes made to code in this panel are only sent to the pair coding AI when you send chat messages",
      cta: 'Next',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'pair-ui-terminal',
    route: 'tour-pair-coding',
    highlight: 'pair-terminal',
    modal: {
      title: 'The terminal panel',
      body:
        "This panel is a read-only terminal that shows the output and any errors your code produces." +
        "When you send a message any outputs from running your code are shared with your pair coding" +
        " partner.",
      cta: 'Next',
    },
    advance: { on: 'modal-close' },
  },
  {
    id: 'pair-ui-chat',
    route: 'tour-pair-coding',
    highlight: 'pair-chat',
    modal: {
      title: 'The chat pannel',
      body:
        "You can talk to your pair coding AI partner here. In this exercise, the AI can't write any" +
        " code. Instead, it just asks questions and offers guidance if you need it.\n\n" +
        "The transcript of this chat panel as well as any code you write are the data that MIRA uses" +
        " to judge what you did and didn't understand.\n\n" +
        "Now let's watch an example exercise play out.",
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
        "The student finished the exercise; the hiddent tests passed and the AI partner's questions" +
        " were answered. However, the student didn't get the answer first try. The AI personas in MIRA" +
        " don't ignore mistakes. They try to guide users through to exercise completion using leading" +
        " questions.\n\n" +
        "After the exercise is complete, a different AI agent assesses the transcript against objectives" +
        " the course instructor designed for this topic. That AI agent also records any mistakes or" +
        " misconceptions. In this case, it saw that the user was able to handle the unknown base 'N'," +
        " but only after the pair coding partner explained what 'N' meant. Knowing that 'N' means an" +
        " unknown base was one of the exercise's target objectives, so that objective is marked as" +
        " having needed help.\n\n" +
        "There's no passing or failing exercises in MIRA. They are just a way for you to practice course" +
        " concepts and see which areas need more work.\n\n" +
        "Let's see what MIRA does with the information from this session.",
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
        "This is the page where you can see your progress and which topics you might want to review." +
        " You can see all the learning objectives for the course as well as what concrete thing you" +
        " need to do so that MIRA can judge that you have 'mastered' each objective. If an exercise" +
        " only suggests you might know something, but doesn't meet the specified check, that gets" +
        " scored as 'partial'. If MIRA has no evidence, that's recorded as 'not observed'.\n\n" +
        "You can also see the learning objective that needed help in the example session. The user" +
        " got the code working, but they needed explanation from the AI partner to get there so it" +
        " is marked as 'In progress' and 'shown with help'. That just means it needs to be shown again" +
        " without help next time to demonstrate the lesson has been retained.\n\n" +
        "MIRA doesn't just record your progress and passively display the data. It can also be an" +
        " active partner in learning. The 'Mentor' is how MIRA does that. Let's see how the Mentor" +
        " can be used next.",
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
      title: 'Review and build on an exercise with the Mentor',
      body:
        "The Mentor is an AI persona with a range of tools available to it to analyze MIRA data" +
        " and interact with MIRA systems to tailor the learning experience to you.\n\n" +
        "The Mentor can see course materials and assignments uploaded by the course instructor," +
        " see active learning objectives and how you are progressing on each of them, and" +
        " read the transcripts and summaries of any exercises you have completed. If it seems like" +
        " you need more practice with a topic, the Mentor can even create custom exercises for you.\n\n" +
        "Let's see an example conversation where the student reviews the issue they encountered in" +
        " the pair coding exercise.",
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
    "Now you've seen the basic MIRA workflow:\n" +
    "- Complete exercises to reinforce course concepts.\n" +
    "- MIRA assesses your exercises and identifies things you've mastered and areas that" +
    " need more work.\n" +
    "- All of the information MIRA gathers about you is shown to you so you benefit from" +
    " the insights into your progress.\n" +
    "- The Mentor can review exercises, discuss course concepts and materials, and provide" +
    " additional resources for you to build your skils.\n\n";
  return hasToken
    ? shared + "That's the end of the tour! Head back your dashboard whenever you're ready."
    : shared + "Ready to try it yourself? Log in to get started.";
}

/** The route a stored step id resumes at (for App's mid-tour reload resume). */
/**
 * Whether `stepId` comes after `anchorId` in the tour. A session view asks this about its own
 * playback step to decide whether its scripted scene should mount already finished: every step
 * past the playback shows the conversation as the visitor left it, which is what a step *back*
 * onto one of those steps must restore.
 */
export function isStepAfter(stepId: string | null, anchorId: string): boolean {
  const at = TOUR_STEPS.findIndex((s) => s.id === stepId);
  const anchor = TOUR_STEPS.findIndex((s) => s.id === anchorId);
  return at >= 0 && anchor >= 0 && at > anchor;
}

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
