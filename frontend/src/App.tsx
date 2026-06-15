import { lazy, Suspense, useEffect, useState } from 'react';
import { getToken, getUserRole } from './lib/auth';
import type { AppRoute } from './lib/navigate';
import { LoginView } from './views/LoginView';
import { UserHomeView } from './views/UserHomeView';
import { ManagerHomeView } from './views/ManagerHomeView';
import { MainView } from './views/MainView';
import { MentorView } from './views/MentorView';
import { MentorStandaloneView } from './views/MentorStandaloneView';
import { InstructorAssistantView } from './views/InstructorAssistantView';
import { ExerciseConfigView } from './views/ExerciseConfigView';
import { CourseConfigView } from './views/CourseConfigView';
import { CoursePackagesView } from './views/CoursePackagesView';
import { PairCodingView } from './views/PairCodingView';
import { BrokenCodeView } from './views/BrokenCodeView';
import { UserManagementView } from './views/UserManagementView';
import { SettingsView } from './views/SettingsView';
import { SystemConfigView } from './views/SystemConfigView';
import { ExerciseListView } from './views/ExerciseListView';
import { PersonaSelectView } from './views/PersonaSelectView';
import { IssueReportsView } from './views/IssueReportsView';
import { HelpView } from './views/HelpView';

// ReportingView pulls in Recharts (~140 KB gzipped). It's a manager-only page,
// so we lazy-load it to keep the student / login bundle small.
const ReportingView = lazy(() =>
  import('./views/ReportingView').then((m) => ({ default: m.ReportingView })),
);

function getInitialRoute(): AppRoute {
  const isPopup = new URLSearchParams(window.location.search).get('popup') === '1';
  if (isPopup) return 'ta-office-hours';
  const token = getToken();
  if (!token) return 'login';
  const role = getUserRole();
  return role === 'manager' ? 'manager-home' : 'user-home';
}

export default function App() {
  const [route, setRoute] = useState<AppRoute>(getInitialRoute);
  const [routeState, setRouteState] = useState<unknown>(undefined);
  const isPopup = new URLSearchParams(window.location.search).get('popup') === '1';

  useEffect(() => {
    function handleNavigate(e: Event) {
      const detail = (e as CustomEvent).detail as { route: AppRoute; state?: unknown };
      setRoute(detail.route);
      setRouteState(detail.state);
    }
    window.addEventListener('mira:navigate', handleNavigate);
    return () => window.removeEventListener('mira:navigate', handleNavigate);
  }, []);

  if (isPopup) return <MentorView />;

  switch (route) {
    case 'login': return <LoginView />;
    case 'user-home': return <UserHomeView />;
    case 'manager-home': return <ManagerHomeView />;
    case 'exercise-list': {
      const s = routeState as { kind: 'ta_office_hours' | 'pair_coding' };
      return <ExerciseListView kind={s?.kind ?? 'ta_office_hours'} />;
    }
    case 'persona-select': {
      const s = routeState as { exercise: Parameters<typeof PersonaSelectView>[0]['exercise'] };
      return <PersonaSelectView exercise={s.exercise} />;
    }
    case 'ta-office-hours': {
      const s = routeState as Parameters<typeof MainView>[0]['routeState'];
      return <MainView routeState={s} />;
    }
    case 'pair-coding': {
      const s = routeState as Parameters<typeof PairCodingView>[0]['routeState'];
      return <PairCodingView routeState={s} />;
    }
    case 'broken-code': {
      const s = routeState as Parameters<typeof BrokenCodeView>[0]['routeState'];
      return <BrokenCodeView routeState={s} />;
    }
    case 'exercise-config': return <ExerciseConfigView />;
    case 'course-config': return <CourseConfigView />;
    case 'course-packages': return <CoursePackagesView />;
    case 'user-management': return <UserManagementView />;
    case 'settings': return <SettingsView />;
    case 'mentor-standalone': {
      const s = routeState as { convId?: string } | undefined;
      return <MentorStandaloneView initialConvId={s?.convId} />;
    }
    case 'help': {
      const s = routeState as { section?: string } | undefined;
      return <HelpView section={s?.section} />;
    }
    case 'instructor-assistant': return <InstructorAssistantView />;
    case 'system-config': return <SystemConfigView />;
    case 'issue-reports': return <IssueReportsView />;
    case 'reporting':
      return (
        <Suspense fallback={<div className="route-loading">Loading reporting…</div>}>
          <ReportingView />
        </Suspense>
      );
    default: return <LoginView />;
  }
}
