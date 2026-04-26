import { getOrCreateConvIdForPair } from '../lib/convId';
import { navigate } from '../lib/navigate';
import '../styles/mode-select.css';

type Exercise = {
  id: number;
  kind: string;
  title: string;
  updated_at: string;
  [key: string]: unknown;
};

type Props = {
  exercise: Exercise;
};

export function ModeSelectView({ exercise }: Props) {
  function handleModeClick(mode: 'driver' | 'navigator') {
    const convId = getOrCreateConvIdForPair(exercise.id, mode, exercise.updated_at);
    navigate('pair-coding', {
      exerciseId: exercise.id,
      mode,
      convId,
      exercise,
    });
  }

  return (
    <div className="mode-select-view">
      <header className="mode-select-view__header">
        <button
          className="btn-secondary btn-sm"
          onClick={() => navigate('exercise-list', { kind: 'pair_coding' })}
        >
          Back
        </button>
        <h2>{exercise.title}</h2>
      </header>
      <main className="mode-select-view__main">
        <div className="card-grid">
          <div
            className="card card--active"
            role="button"
            onClick={() => handleModeClick('driver')}
          >
            <p className="mode-card__title">Driver</p>
            <p className="mode-card__desc">
              You write the code. The AI pair partner guides and reviews your work.
            </p>
          </div>
          <div
            className="card card--active"
            role="button"
            onClick={() => handleModeClick('navigator')}
          >
            <p className="mode-card__title">Navigator</p>
            <p className="mode-card__desc">
              The AI writes the code. You guide, review, and direct the implementation.
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
