import { clearToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

export function ManagerHomeView() {
  function handleLogout() {
    clearToken();
    navigate('login');
  }

  return (
    <div className="manager-home-view">
      <header>
        <h1>AIBiL Learn — Manager</h1>
        <div>
          <button className="btn-secondary" onClick={() => navigate('user-home')}>View as User</button>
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

          <div className="card card--inactive" aria-disabled="true">
            <h3>Reporting &amp; Statistics</h3>
            <p>View student progress and usage reports.</p>
            <span className="badge">Coming soon</span>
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
