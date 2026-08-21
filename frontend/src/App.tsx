import { lazy, Suspense, useEffect, useRef, useState, type ReactElement } from 'react';
import { getToken, getUserRole, validateToken } from './lib/auth';
import { startSessionKeepalive, stopSessionKeepalive } from './lib/sessionKeepalive';
import type { AppRoute } from './lib/navigate';
import { routeToHash, parseHash, deepLinkFallback, type ParsedRoute } from './lib/routeUrl';
import { LoginView } from './views/LoginView';
import { LtiLaunchView } from './views/LtiLaunchView';
import { UserHomeView } from './views/UserHomeView';
import { ManagerHomeView } from './views/ManagerHomeView';
import { OfficeHoursView } from './views/OfficeHoursView';
import { MentorStandaloneView } from './views/MentorStandaloneView';
import { ObjectivesView } from './views/ObjectivesView';
import { ExerciseHistoryView } from './views/ExerciseHistoryView';
import { AssessorView } from './views/AssessorView';
import { ExerciseConfigView, type ExerciseConfigRouteState } from './views/ExerciseConfigView';
import { CourseConfigView } from './views/CourseConfigView';
import { CoursePackagesView } from './views/CoursePackagesView';
import { PairCodingView } from './views/PairCodingView';
import { BrokenCodeView } from './views/BrokenCodeView';
import { PredictRunView } from './views/PredictRunView';
import { AiAssistedDevView } from './views/AiAssistedDevView';
import { UserManagementView } from './views/UserManagementView';
import { SettingsView } from './views/SettingsView';
import { SystemConfigView } from './views/SystemConfigView';
import { RunnerImagesView } from './views/RunnerImagesView';
import { ExerciseListView } from './views/ExerciseListView';
import { PersonaSelectView } from './views/PersonaSelectView';
import { IssueReportsView } from './views/IssueReportsView';
import { CodePlaygroundView } from './views/CodePlaygroundView';
import { HelpView } from './views/HelpView';
import { SectionLandingView } from './views/SectionLandingView';
import { AppShell } from './components/AppShell';
import { findSectionByLandingRoute } from './components/appShellNav';
import { isTourActive, getTourStepId } from './tour/tourState';
import { remapRouteForTour, routeForStep, TOUR_STEPS } from './tour/steps';
import { TourController } from './tour/TourController';

// ReportingView pulls in Recharts (~140 KB gzipped). It's a manager-only page,
// so we lazy-load it to keep the student / login bundle small.
const ReportingView = lazy(() =>
  import('./views/ReportingView').then((m) => ({ default: m.ReportingView })),
);

// Tour session views are only reached during the guided tour, so lazy-load them
// (like ReportingView) to keep them out of the login / student bundle.
const TourPairCodingView = lazy(() =>
  import('./tour/TourPairCodingView').then((m) => ({ default: m.TourPairCodingView })),
);
const TourMentorView = lazy(() =>
  import('./tour/TourMentorView').then((m) => ({ default: m.TourMentorView })),
);
const TourChatbotView = lazy(() =>
  import('./tour/TourChatbotView').then((m) => ({ default: m.TourChatbotView })),
);

// Routes only reachable from the manager home. A student deep-linking to one
// falls back to their own home rather than loading a page they can't use.
const MANAGER_ONLY: ReadonlySet<AppRoute> = new Set<AppRoute>([
  'manager-home',
  'content',
  'people-progress',
  'system',
  'reporting',
  'user-management',
  'system-config',
  'runner-images',
  'exercise-config',
  'course-config',
  'course-packages',
  'issue-reports',
  'code-playground',
]);

// Immersive routes rendered full-screen, without the sidebar app shell:
// login plus the live WebSocket sessions (exercises, test-out, mentor chat
// with its own conversation sidebar, and the sandbox playground). They keep
// their TopBar Home/Leave-Session affordances as the way back.
const FULL_SCREEN: ReadonlySet<AppRoute> = new Set<AppRoute>([
  'login',
  'lti-launch',
  'ta-office-hours',
  'pair-coding',
  'broken-code',
  'predict-run',
  'ai-assisted-dev',
  'testout',
  'mentor-standalone',
  'code-playground',
  'tour-pair-coding',
  'tour-mentor',
  'tour-chatbot',
]);

/**
 * Resolve a parsed hash into the route we should actually show for `role`,
 * applying cold-deep-link fallbacks, the manager-only guard, and home
 * normalization (login/home hashes always land on the role's real home).
 */
function resolveTarget(parsed: ParsedRoute | null, role: 'user' | 'manager' | null): ParsedRoute {
  const home: AppRoute = role === 'manager' ? 'manager-home' : 'user-home';
  if (!parsed) return { route: home };
  const t = deepLinkFallback(parsed);
  if (t.route === 'login' || t.route === 'user-home' || t.route === 'manager-home') {
    return { route: home };
  }
  if (MANAGER_ONLY.has(t.route) && role !== 'manager') return { route: home };
  return t;
}

function renderRoute(route: AppRoute, routeState: unknown): ReactElement {
  switch (route) {
    case 'login': return <LoginView />;
    case 'lti-launch': return <LtiLaunchView />;
    case 'user-home': return <UserHomeView />;
    case 'manager-home': return <ManagerHomeView />;
    case 'practice':
    case 'my-progress':
    case 'account':
    case 'content':
    case 'people-progress':
    case 'system': {
      const section = findSectionByLandingRoute(route);
      // A landing route always maps to a section; fall back home if not.
      return section ? <SectionLandingView section={section} /> : <UserHomeView />;
    }
    case 'exercise-list': {
      const s = routeState as { kind: 'ta_office_hours' | 'pair_coding' | 'broken_code' | 'predict_run' };
      return <ExerciseListView kind={s?.kind ?? 'ta_office_hours'} />;
    }
    case 'persona-select': {
      const s = routeState as { exercise: Parameters<typeof PersonaSelectView>[0]['exercise'] };
      return <PersonaSelectView exercise={s.exercise} />;
    }
    case 'ta-office-hours': {
      const s = routeState as Parameters<typeof OfficeHoursView>[0]['routeState'];
      return <OfficeHoursView routeState={s} />;
    }
    case 'pair-coding': {
      const s = routeState as Parameters<typeof PairCodingView>[0]['routeState'];
      return <PairCodingView routeState={s} />;
    }
    case 'broken-code': {
      const s = routeState as Parameters<typeof BrokenCodeView>[0]['routeState'];
      return <BrokenCodeView routeState={s} />;
    }
    case 'predict-run': {
      const s = routeState as Parameters<typeof PredictRunView>[0]['routeState'];
      return <PredictRunView routeState={s} />;
    }
    case 'ai-assisted-dev': {
      const s = routeState as Parameters<typeof AiAssistedDevView>[0]['routeState'];
      return <AiAssistedDevView routeState={s} />;
    }
    case 'exercise-config': {
      const s = routeState as ExerciseConfigRouteState | undefined;
      return <ExerciseConfigView routeState={s} />;
    }
    case 'course-config': return <CourseConfigView />;
    case 'course-packages': return <CoursePackagesView />;
    case 'user-management': return <UserManagementView />;
    case 'settings': return <SettingsView />;
    case 'mentor-standalone': {
      const s = routeState as { convId?: string } | undefined;
      return <MentorStandaloneView initialConvId={s?.convId} />;
    }
    case 'objectives': return <ObjectivesView />;
    case 'exercise-history': {
      const s = routeState as { convId?: string } | undefined;
      return <ExerciseHistoryView routeState={s} />;
    }
    case 'testout': {
      const s = routeState as { convId?: string; objectiveLabel?: string; language?: string | null } | undefined;
      return <AssessorView convId={s?.convId} objectiveLabel={s?.objectiveLabel} language={s?.language ?? null} />;
    }
    case 'help': {
      const s = routeState as { section?: string } | undefined;
      return <HelpView section={s?.section} />;
    }
    case 'system-config': return <SystemConfigView />;
    case 'runner-images': return <RunnerImagesView />;
    case 'issue-reports': return <IssueReportsView />;
    case 'code-playground': return <CodePlaygroundView />;
    case 'reporting':
      return (
        <Suspense fallback={<div className="route-loading">Loading reporting…</div>}>
          <ReportingView />
        </Suspense>
      );
    case 'tour-pair-coding':
      return (
        <Suspense fallback={<div className="route-loading">Loading…</div>}>
          <TourPairCodingView />
        </Suspense>
      );
    case 'tour-mentor':
      return (
        <Suspense fallback={<div className="route-loading">Loading…</div>}>
          <TourMentorView />
        </Suspense>
      );
    case 'tour-chatbot':
      return (
        <Suspense fallback={<div className="route-loading">Loading…</div>}>
          <TourChatbotView />
        </Suspense>
      );
    default: return <LoginView />;
  }
}

interface Startup extends ParsedRoute {
  /** Intended deep-link hash to resume after login, or null. */
  pendingHash: string | null;
}

function getStartup(): Startup {
  const parsed = parseHash(window.location.hash);
  const intendedHash = parsed ? window.location.hash : null;
  // A Canvas LTI launch lands here with a one-time ticket but no token yet, so it
  // must not be gated by the normal auth check (which would bounce it to login
  // before LtiLaunchView can exchange the ticket). Render the landing route as-is.
  if (parsed?.route === 'lti-launch') {
    return { route: 'lti-launch', state: undefined, pendingHash: null };
  }
  // A mid-tour reload (with or without a token) must resume the tour rather than
  // bounce to login, so the tour flag wins over the normal auth-gated startup.
  // Resume at the stored step's anchor route (playback steps restart their
  // script on reload, which is acceptable — design §3).
  if (isTourActive()) {
    // A floating first step has no fixed anchor, so resume it on whatever page
    // the URL still points at (that's where the tour was launched); other steps
    // resume at their own anchor route.
    const stepId = getTourStepId();
    const step = TOUR_STEPS.find((s) => s.id === stepId);
    const route = step?.floating ? (parsed?.route ?? 'user-home') : routeForStep(stepId);
    return { route, state: undefined, pendingHash: null };
  }
  const token = getToken();
  if (!token) return { route: 'login', state: undefined, pendingHash: intendedHash };
  const t = resolveTarget(parsed, getUserRole());
  return { route: t.route, state: t.state, pendingHash: intendedHash };
}

export default function App() {
  const [startup] = useState(getStartup);
  const [route, setRoute] = useState<AppRoute>(startup.route);
  const [routeState, setRouteState] = useState<unknown>(startup.state);
  // Intended deep-link hash captured on mount. Consulted when a login completes
  // (unauthenticated or invalid-token deep-link) so the user resumes where they
  // were headed. Cleared once a valid session is confirmed.
  const pendingHashRef = useRef<string | null>(startup.pendingHash);
  // A token in localStorage proves nothing about its validity, so when one is
  // present we block the initial render on a backend check (`/auth/me`) rather
  // than dropping the user into a page where every request 401s.
  // Skip the token-validation gate while the tour is active: a tour resume must
  // not depend on (or wait for) a backend `/auth/me` check, and it must work
  // with no token at all (design §7).
  // Skip the token-validation gate on the LTI landing route: a stale token in
  // localStorage must not trigger an /auth/me check that races (and could bounce to
  // login) while LtiLaunchView is exchanging its ticket for the fresh session.
  const [validating, setValidating] = useState(
    () => getToken() !== null && !isTourActive() && startup.route !== 'lti-launch',
  );
  // Whether the tour overlay is mounted. Kept in state (not read straight from
  // isTourActive() at render) so that starting the tour re-renders App even when
  // the first step is anchored to the route we're already on (login) — a plain
  // navigate() to the current route is a no-op and wouldn't trigger a re-render.
  const [tourActive, setTourActive] = useState(isTourActive);

  useEffect(() => {
    // Seed the current history entry so Back/Forward restore MIRA routes instead
    // of leaving the app on the first Back press, and normalize the address-bar
    // hash so the seeded entry is itself a shareable URL.
    window.history.replaceState(
      { miraRoute: route, miraState: routeState ?? null },
      '',
      routeToHash(route, routeState),
    );

    function handleNavigate(e: Event) {
      const detail = (e as CustomEvent).detail as { route: AppRoute; state?: unknown };
      let next: ParsedRoute = { route: detail.route, state: detail.state };
      // A login just completed: resume the intended deep link instead of the
      // plain home route LoginView navigates to.
      if (
        pendingHashRef.current &&
        (detail.route === 'user-home' || detail.route === 'manager-home')
      ) {
        next = resolveTarget(parseHash(pendingHashRef.current), getUserRole());
        pendingHashRef.current = null;
      }
      // During the tour, real exercise/mentor entry points are redirected to the
      // purpose-built, zero-network tour views instead of the raw ones.
      if (isTourActive()) next = remapRouteForTour(next);
      window.history.pushState(
        { miraRoute: next.route, miraState: next.state ?? null },
        '',
        routeToHash(next.route, next.state),
      );
      setRoute(next.route);
      setRouteState(next.state);
      // Sync the overlay to the flag: startTour/endTour both route through here,
      // and this re-renders App even when next.route matches the current route.
      setTourActive(isTourActive());
    }
    function handlePopState(e: PopStateEvent) {
      const st = e.state as { miraRoute?: AppRoute; miraState?: unknown } | null;
      if (st && st.miraRoute) {
        // Rich in-memory state is the source of truth for restored entries.
        setRoute(st.miraRoute);
        setRouteState(st.miraState ?? undefined);
        return;
      }
      // A stateless entry (e.g. a hand-edited URL): reconstruct from the hash.
      const parsed = parseHash(window.location.hash);
      if (!parsed) return;
      const target = resolveTarget(parsed, getUserRole());
      setRoute(target.route);
      setRouteState(target.state);
    }
    window.addEventListener('mira:navigate', handleNavigate);
    window.addEventListener('popstate', handlePopState);
    return () => {
      window.removeEventListener('mira:navigate', handleNavigate);
      window.removeEventListener('popstate', handlePopState);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Slide the session forward while the app is open and the user is active, so a
  // long authoring session isn't cut off by the idle-window expiry mid-task.
  useEffect(() => {
    startSessionKeepalive();
    return () => stopSessionKeepalive();
  }, []);

  useEffect(() => {
    if (!validating) return;
    let cancelled = false;
    validateToken().then((valid) => {
      if (cancelled) return;
      if (valid) {
        // Session confirmed — we're already at the resolved deep link.
        pendingHashRef.current = null;
      } else {
        setRoute('login');
        setRouteState(undefined);
        window.history.replaceState({ miraRoute: 'login', miraState: null }, '', routeToHash('login'));
      }
      setValidating(false);
    });
    return () => {
      cancelled = true;
    };
    // Runs once on mount; `validating` only ever transitions true -> false.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  if (validating) return <div className="route-loading">Loading…</div>;

  const view = renderRoute(route, routeState);
  const shell = FULL_SCREEN.has(route) ? (
    view
  ) : (
    <AppShell route={route} routeState={routeState}>
      {view}
    </AppShell>
  );
  // While the tour is active, wrap the (canned-data) view in the tour overlay,
  // which layers on the step's modal / spotlight and watches `route` to advance.
  if (tourActive) {
    return <TourController route={route}>{shell}</TourController>;
  }
  return shell;
}
