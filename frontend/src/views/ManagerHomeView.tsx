/**
 * Manager home. A dashboard of course-context and engagement panels (added in a
 * later phase); navigation now lives entirely in the app-shell sidebar and its
 * section landing pages, so this view no longer mirrors the menu.
 */
export function ManagerHomeView() {
  return (
    <div className="manager-home-view">
      <main>
        <h2>Home</h2>
        <p className="dashboard-placeholder">
          Your course and engagement dashboard will appear here. Use the sidebar to manage
          content, review people &amp; progress, or adjust system settings.
        </p>
      </main>
    </div>
  );
}
