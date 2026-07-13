import { useEffect, useState, type ReactNode } from 'react';
import { getUserRole, logout } from '../lib/auth';
import { navigate, type AppRoute } from '../lib/navigate';
import { ManagerBanner } from './ManagerBanner';
import { IssueNotificationBell } from './manager/IssueNotificationBell';
import { isTourActive, startTour } from '../tour/tourState';
import { useTourHighlight } from '../tour/TourController';
import { useIsPhone } from '../hooks/useIsPhone';
import {
  MANAGER_SECTIONS,
  STUDENT_SECTIONS,
  isSectionActive,
  sectionNavLabel,
  sectionTargetRoute,
  sectionTargetState,
} from './appShellNav';

const IMPERSONATING_KEY = 'mira:impersonating';

interface AppShellProps {
  route: AppRoute;
  routeState: unknown;
  children: ReactNode;
}

/**
 * Persistent sidebar layout wrapping every non-full-screen view. Nav contents
 * depend on role and the impersonation flag; both are re-read on every render,
 * which is safe because every mutation of either is immediately followed by a
 * navigate() that re-renders the shell via the `route` prop.
 */
export function AppShell({ route, routeState, children }: AppShellProps) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const isPhone = useIsPhone();
  // A tour step that highlights a sidebar entry (`nav-*`) needs that entry
  // reachable. On phones the sidebar is a closed drawer and the hamburger that
  // opens it is inert during the tour (the linearity guard blocks every click
  // outside the highlighted target), so force the drawer open for the duration
  // of such a step. The user taps the highlighted entry to advance; every other
  // entry and the footer stay guard-blocked, so they still can't stray.
  const tourHighlight = useTourHighlight();
  const forceNavDrawer = isPhone && (tourHighlight?.startsWith('nav-') ?? false);
  const drawerVisible = drawerOpen || forceNavDrawer;
  const role = getUserRole();
  const impersonating = sessionStorage.getItem(IMPERSONATING_KEY) === 'true';
  // Treat an active tour like impersonation: a manager replaying the tour sees
  // the student sidebar, and the tour never touches auth state.
  const managerMode = role === 'manager' && !impersonating && !isTourActive();
  const sections = managerMode ? MANAGER_SECTIONS : STUDENT_SECTIONS;
  const homeRoute: AppRoute = managerMode ? 'manager-home' : 'user-home';

  // Close the phone drawer once a navigation lands.
  useEffect(() => {
    setDrawerOpen(false);
  }, [route, routeState]);

  async function handleLogout() {
    await logout();
    navigate('login');
  }

  function handleViewAsUser() {
    sessionStorage.setItem(IMPERSONATING_KEY, 'true');
    navigate('user-home');
  }

  return (
    <div className="app-shell">
      <aside className={drawerVisible ? 'sidebar sidebar--open' : 'sidebar'}>
        <button className="sidebar-brand" onClick={() => navigate(homeRoute, undefined)}>
          MIRA
        </button>
        <nav className="sidebar-nav" aria-label="Main navigation">
          {sections.map((section) => {
            const active = isSectionActive(section, route);
            return (
              <button
                key={section.id}
                className={active ? 'sidebar-link active' : 'sidebar-link'}
                data-tour-id={`nav-${section.id}`}
                aria-current={active ? 'page' : undefined}
                onClick={() => navigate(sectionTargetRoute(section), sectionTargetState(section))}
              >
                {sectionNavLabel(section)}
              </button>
            );
          })}
        </nav>
        <div className="sidebar-footer">
          {!managerMode && !isTourActive() && (
            <button className="btn-secondary" onClick={() => startTour()}>
              Replay tour
            </button>
          )}
          {managerMode && <IssueNotificationBell />}
          {managerMode && (
            <button className="btn-secondary" onClick={handleViewAsUser}>
              View as User
            </button>
          )}
          <button className="btn-secondary" onClick={() => void handleLogout()}>
            Log out
          </button>
        </div>
      </aside>
      {drawerVisible && <div className="sidebar-backdrop" onClick={() => setDrawerOpen(false)} />}
      <div className="app-shell__content">
        <div className="app-shell__mobile-bar">
          <button
            className="btn-secondary"
            aria-label="Open navigation"
            onClick={() => setDrawerOpen(true)}
          >
            ☰
          </button>
          <span className="app-shell__mobile-brand">MIRA</span>
        </div>
        {impersonating && <ManagerBanner />}
        {children}
      </div>
    </div>
  );
}
