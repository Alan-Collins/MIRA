import { clearToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

const CARDS = [
  { title: 'System Configuration', description: 'Configure system-wide settings and defaults.' },
  { title: 'Exercise Configuration', description: 'Create and manage learning exercises.' },
  { title: 'Reporting & Statistics', description: 'View student progress and usage reports.' },
];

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
          <button onClick={() => navigate('user-home')}>View as User</button>
          <button onClick={handleLogout}>Log out</button>
        </div>
      </header>
      <main>
        <h2>Manager tools</h2>
        <div className="card-grid">
          {CARDS.map((card) => (
            <div key={card.title} className="card card--inactive" aria-disabled="true">
              <h3>{card.title}</h3>
              <p>{card.description}</p>
              <span className="badge">Coming soon</span>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
