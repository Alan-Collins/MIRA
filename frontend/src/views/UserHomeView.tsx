import { clearToken } from '../lib/auth';
import { navigate } from '../lib/navigate';

type Card = {
  title: string;
  description: string;
  route: 'ta-office-hours' | null;
  active: boolean;
};

const CARDS: Card[] = [
  { title: 'TA Office Hours', description: 'Practice explaining CS concepts with an AI teaching assistant.', route: 'ta-office-hours', active: true },
  { title: 'Pair Coding', description: 'Work through coding problems with an AI pair programmer.', route: null, active: false },
  { title: 'Supervisor Chat', description: 'Review your learning progress with an AI supervisor.', route: null, active: false },
];

export function UserHomeView() {
  function handleLogout() {
    clearToken();
    navigate('login');
  }

  return (
    <div className="user-home-view">
      <header>
        <h1>AIBiL Learn</h1>
        <button onClick={handleLogout}>Log out</button>
      </header>
      <main>
        <h2>Choose a learning tool</h2>
        <div className="card-grid">
          {CARDS.map((card) => (
            <div
              key={card.title}
              className={`card ${card.active ? 'card--active' : 'card--inactive'}`}
              onClick={() => card.active && card.route && navigate(card.route)}
              role={card.active ? 'button' : undefined}
              aria-disabled={!card.active}
            >
              <h3>{card.title}</h3>
              <p>{card.description}</p>
              {!card.active && <span className="badge">Coming soon</span>}
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
