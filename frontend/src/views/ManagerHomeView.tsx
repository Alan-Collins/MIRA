import { IssueNotificationBell } from '../components/manager/IssueNotificationBell';
import { logout } from '../lib/auth';
import { navigate } from '../lib/navigate';

export function ManagerHomeView() {
  async function handleLogout() {
    await logout();
    navigate('login');
  }

  function handleViewAsUser() {
    sessionStorage.setItem('mira:impersonating', 'true');
    navigate('user-home');
  }

  return (
    <div className="manager-home-view">
      <header>
        <h1>MIRA — Mentored Interactive Roleplay Assistant (Manager)</h1>
        <div>
          <IssueNotificationBell />
          <button className="btn-secondary" onClick={handleViewAsUser}>View as User</button>
          <button className="btn-secondary" onClick={handleLogout}>Log out</button>
        </div>
      </header>
      <main>
        <h2>Manager tools</h2>
        <div className="card-grid">
          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('user-management')}
          >
            <h3>User Management</h3>
            <p>Create, view, and delete student and manager accounts.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('exercise-config')}
          >
            <h3>Exercise Configuration</h3>
            <p>Create and manage learning exercises.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('course-config')}
          >
            <h3>Course Configuration</h3>
            <p>Manage course runs, modules, materials, assignments, objectives, and visibility.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('course-packages')}
          >
            <h3>Course Import / Export</h3>
            <p>Export a course as a portable package, or import a package to clone a course run.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('reporting')}
          >
            <h3>Reporting &amp; Statistics</h3>
            <p>View student progress and usage reports.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('exercise-history')}
          >
            <h3>Exercise History</h3>
            <p>Browse a selected student's completed exercise sessions.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('issue-reports')}
          >
            <h3>Issue Reports</h3>
            <p>Review student-submitted problem reports.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('instructor-assistant')}
          >
            <h3>Instructor Assistant</h3>
            <p>Review cohort progress and collaborate on course materials, objectives, and exercise drafts.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('system-config')}
          >
            <h3>System Configuration</h3>
            <p>Configure models and token limits.</p>
          </div>

          <div
            className="card card--active"
            role="button"
            onClick={() => navigate('settings')}
          >
            <h3>Settings</h3>
            <p>Manage your account and preferences.</p>
          </div>
        </div>
      </main>
    </div>
  );
}
