import { StudentBanner } from '../components/StudentBanner';

/**
 * Student home. A dashboard of progress/skills panels (added in a later phase);
 * navigation now lives entirely in the app-shell sidebar and its section landing
 * pages, so this view no longer mirrors the menu.
 */
export function UserHomeView() {
  return (
    <div className="user-home-view">
      <StudentBanner />
      <main>
        <h2>Home</h2>
        <p className="dashboard-placeholder">
          Your progress dashboard will appear here. Use the sidebar to start practicing,
          review your skills, or browse your exercise history.
        </p>
      </main>
    </div>
  );
}
