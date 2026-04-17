import { MainView } from './views/MainView';
import { SupervisorView } from './views/SupervisorView';

export default function App() {
  const isPopup = new URLSearchParams(window.location.search).get('popup') === '1';
  return isPopup ? <SupervisorView /> : <MainView />;
}
