import { useEffect, useState } from 'react';
import { getToken, getUserRole } from './lib/auth';
import type { AppRoute } from './lib/navigate';
import { LoginView } from './views/LoginView';
import { UserHomeView } from './views/UserHomeView';
import { ManagerHomeView } from './views/ManagerHomeView';
import { MainView } from './views/MainView';
import { SupervisorView } from './views/SupervisorView';
import { SupervisorStandaloneView } from './views/SupervisorStandaloneView';
import { ExerciseConfigView } from './views/ExerciseConfigView';
import { PairCodingView } from './views/PairCodingView';
import { UserManagementView } from './views/UserManagementView';
import { SettingsView } from './views/SettingsView';
import { SystemConfigView } from './views/SystemConfigView';
import { ReportingView } from './views/ReportingView';
import { ExerciseListView } from './views/ExerciseListView';
import { PersonaSelectView } from './views/PersonaSelectView';
import { ModeSelectView } from './views/ModeSelectView';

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
    window.addEventListener('aibil:navigate', handleNavigate);
    return () => window.removeEventListener('aibil:navigate', handleNavigate);
  }, []);

  if (isPopup) return <SupervisorView />;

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
    case 'mode-select': {
      const s = routeState as { exercise: Parameters<typeof ModeSelectView>[0]['exercise'] };
      return <ModeSelectView exercise={s.exercise} />;
    }
    case 'ta-office-hours': {
      const s = routeState as { exerciseId?: number; topicIndex?: number; convId?: string; exercise?: unknown } | undefined;
      return <MainView routeState={s} />;
    }
    case 'pair-coding': {
      const s = routeState as { exerciseId?: number; mode?: string; convId?: string; exercise?: unknown } | undefined;
      return <PairCodingView routeState={s} />;
    }
    case 'exercise-config': return <ExerciseConfigView />;
    case 'user-management': return <UserManagementView />;
    case 'settings': return <SettingsView />;
    case 'supervisor-standalone': return <SupervisorStandaloneView />;
    case 'system-config': return <SystemConfigView />;
    case 'reporting': return <ReportingView />;
    default: return <LoginView />;
  }
}
