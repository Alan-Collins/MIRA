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
  const isPopup = new URLSearchParams(window.location.search).get('popup') === '1';

  useEffect(() => {
    function handleNavigate(e: Event) {
      setRoute((e as CustomEvent<AppRoute>).detail);
    }
    window.addEventListener('aibil:navigate', handleNavigate);
    return () => window.removeEventListener('aibil:navigate', handleNavigate);
  }, []);

  if (isPopup) return <SupervisorView />;

  switch (route) {
    case 'login': return <LoginView />;
    case 'user-home': return <UserHomeView />;
    case 'manager-home': return <ManagerHomeView />;
    case 'ta-office-hours': return <MainView />;
    case 'pair-coding': return <PairCodingView />;
    case 'exercise-config': return <ExerciseConfigView />;
    case 'user-management': return <UserManagementView />;
    case 'settings': return <SettingsView />;
    case 'supervisor-standalone': return <SupervisorStandaloneView />;
    case 'system-config': return <SystemConfigView />;
    case 'reporting': return <ReportingView />;
    default: return <LoginView />;
  }
}
