import { useCallback, useEffect, useState, type ReactNode } from 'react';
// ReactNode is used for both the children prop and the SectionIcon path map.
import { authedFetch, getUsername, getUserRole, logout } from '../lib/auth';
import { navigate, type AppRoute } from '../lib/navigate';
import { ManagerBanner } from './ManagerBanner';
import { IssueNotificationBell } from './manager/IssueNotificationBell';
import { PendingSummariesModal, type PendingSummary } from './PendingSummariesModal';
import { EvidenceModal } from './manager/EvidenceModal';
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
const COLLAPSED_KEY = 'mira:sidebar-collapsed';

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === 'true';
  } catch {
    return false;
  }
}

/**
 * Per-section rail icon, keyed by NavSection.id. Decorative (aria-hidden): the
 * button's aria-label carries the section name for assistive tech, so the icon
 * never contributes to the accessible name whether the rail is open or collapsed.
 */
function SectionIcon({ id }: { id: string }) {
  const paths: Record<string, ReactNode> = {
    home: (
      <>
        <path d="M3 11l9-8 9 8" />
        <path d="M5 10v10h14V10" />
      </>
    ),
    practice: (
      <>
        <path d="M22 10L12 5 2 10l10 5 10-5z" />
        <path d="M6 12v5c0 1 2.7 3 6 3s6-2 6-3v-5" />
      </>
    ),
    'my-progress': (
      <>
        <path d="M3 3v18h18" />
        <path d="M7 14l4-4 3 3 5-6" />
      </>
    ),
    content: (
      <>
        <path d="M12 2l9 5-9 5-9-5 9-5z" />
        <path d="M3 12l9 5 9-5" />
        <path d="M3 17l9 5 9-5" />
      </>
    ),
    'people-progress': (
      <>
        <circle cx="9" cy="8" r="3" />
        <path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" />
        <path d="M16 3.5a3 3 0 0 1 0 5.5" />
        <path d="M21 20c0-2.7-1.6-5-4-5.7" />
      </>
    ),
    system: (
      <>
        <path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3" />
        <path d="M1 14h6M9 8h6M17 16h6" />
      </>
    ),
    account: (
      <>
        <circle cx="12" cy="12" r="3" />
        <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" />
      </>
    ),
  };
  return (
    <svg
      className="sidebar-link__icon"
      aria-hidden="true"
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[id] ?? <circle cx="12" cy="12" r="8" />}
    </svg>
  );
}

/** Decorative icon for a footer action button (aria-hidden; the button labels it). */
function ActionIcon({ name }: { name: 'replay' | 'impersonate' | 'logout' | 'awaiting' }) {
  const paths: Record<string, ReactNode> = {
    // Clock face "awaiting summary".
    awaiting: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
    // Circular-arrow "replay".
    replay: (
      <>
        <path d="M23 4v6h-6" />
        <path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10" />
      </>
    ),
    // Eye "view as user".
    impersonate: (
      <>
        <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z" />
        <circle cx="12" cy="12" r="3" />
      </>
    ),
    // Door-with-arrow "log out".
    logout: (
      <>
        <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" />
        <path d="M16 17l5-5-5-5" />
        <path d="M21 12H9" />
      </>
    ),
  };
  return (
    <svg
      className="sidebar-footer__icon"
      aria-hidden="true"
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  );
}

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
  const [collapsed, setCollapsed] = useState(readCollapsed);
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
  // Sessions whose summary is queued on a batch. Students only: a manager is
  // not waiting on their own mentor context.
  const { pending, refresh: refreshPending } = usePendingSummaries(!managerMode);
  const [pendingOpen, setPendingOpen] = useState(false);
  const [viewerConv, setViewerConv] = useState<string | null>(null);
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

  function toggleCollapsed() {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(COLLAPSED_KEY, String(next));
      } catch {
        /* ignore quota errors */
      }
      return next;
    });
  }

  const sidebarClass = [
    'sidebar',
    drawerVisible ? 'sidebar--open' : '',
    collapsed ? 'sidebar--collapsed' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className="app-shell">
      <aside className={sidebarClass}>
        <div className="sidebar-top">
          <button
            type="button"
            className="sidebar-toggle"
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            onClick={toggleCollapsed}
          >
            ☰
          </button>
          <button className="sidebar-brand" onClick={() => navigate(homeRoute, undefined)}>
            MIRA
          </button>
        </div>
        <nav className="sidebar-nav" aria-label="Main navigation">
          {sections.map((section) => {
            const active = isSectionActive(section, route);
            const label = sectionNavLabel(section);
            return (
              <button
                key={section.id}
                className={active ? 'sidebar-link active' : 'sidebar-link'}
                data-tour-id={`nav-${section.id}`}
                aria-current={active ? 'page' : undefined}
                aria-label={label}
                title={label}
                onClick={() => navigate(sectionTargetRoute(section), sectionTargetState(section))}
              >
                <SectionIcon id={section.id} />
                <span className="sidebar-link__label">{label}</span>
              </button>
            );
          })}
        </nav>
        <div className="sidebar-footer">
          {/* Only rendered when something is actually waiting: pending summaries
              are a transient state, and a permanently-present control for a
              condition that is normally absent is standing nav clutter. */}
          {pending.length > 0 && !isTourActive() && (
            <button
              className="btn-secondary sidebar-footer__btn sidebar-footer__btn--awaiting"
              aria-label={`Awaiting summary (${pending.length})`}
              title={`${pending.length} session${pending.length === 1 ? '' : 's'} awaiting summary`}
              onClick={() => { void refreshPending(); setPendingOpen(true); }}
            >
              <ActionIcon name="awaiting" />
              <span className="sidebar-footer__label">
                Awaiting summary ({pending.length})
              </span>
            </button>
          )}
          {!managerMode && !isTourActive() && (
            <button
              className="btn-secondary sidebar-footer__btn"
              aria-label="Replay tour"
              title="Replay tour"
              onClick={() => startTour()}
            >
              <ActionIcon name="replay" />
              <span className="sidebar-footer__label">Replay tour</span>
            </button>
          )}
          {managerMode && <IssueNotificationBell />}
          {managerMode && (
            <button
              className="btn-secondary sidebar-footer__btn"
              aria-label="View as User"
              title="View as User"
              onClick={handleViewAsUser}
            >
              <ActionIcon name="impersonate" />
              <span className="sidebar-footer__label">View as User</span>
            </button>
          )}
          <button
            className="btn-secondary sidebar-footer__btn"
            aria-label="Log out"
            title="Log out"
            onClick={() => void handleLogout()}
          >
            <ActionIcon name="logout" />
            <span className="sidebar-footer__label">Log out</span>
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
      {pendingOpen && (
        <PendingSummariesModal
          items={pending}
          onOpen={(convId) => { setPendingOpen(false); setViewerConv(convId); }}
          onClose={() => setPendingOpen(false)}
        />
      )}
      {viewerConv && (
        <EvidenceModal
          convId={viewerConv}
          userId={getUsername() ?? ''}
          initialTab="transcript"
          source="self"
          onClose={() => setViewerConv(null)}
        />
      )}
    </div>
  );
}

/**
 * Poll-free fetch of the student's queued-summary sessions.
 *
 * Loaded once per shell mount and refreshed when the list is opened: a batch
 * window runs to hours, so there is nothing a tighter cadence would catch.
 */
function usePendingSummaries(enabled: boolean) {
  const [pending, setPending] = useState<PendingSummary[]>([]);

  const refresh = useCallback(async () => {
    if (!enabled) return;
    try {
      const resp = await authedFetch('/auth/me/pending-summaries');
      if (!resp.ok) return;
      const data = await resp.json();
      setPending(Array.isArray(data) ? data : []);
    } catch {
      // A missing or failing endpoint just means no marker; never break the shell.
    }
  }, [enabled]);

  useEffect(() => { void refresh(); }, [refresh]);

  return { pending, refresh };
}
