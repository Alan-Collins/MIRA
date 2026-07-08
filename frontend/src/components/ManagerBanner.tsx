import { getUserRole } from '../lib/auth';
import { navigate } from '../lib/navigate';

export function ManagerBanner() {
  if (getUserRole() !== 'manager') return null;
  return (
    <div className="manager-banner">
      <span>Viewing as student</span>
      <button
        className="btn-secondary"
        onClick={() => {
          sessionStorage.removeItem('mira:impersonating');
          navigate('manager-home');
        }}
      >
        Return to Manager View
      </button>
    </div>
  );
}
