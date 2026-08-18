import { navigate } from '../lib/navigate';
import { startTour } from '../tour/tourState';
import { useExerciseCounts, cardClass } from '../lib/exerciseCounts';
import type { NavSection } from '../components/appShellNav';
import { slugify } from '../lib/slugify';

/**
 * Generic landing page for a multi-item nav section: a card grid built from the
 * shared section config, so descriptions and (for Practice) exercise-availability
 * greying live in one place rather than being duplicated on the home view.
 */
export function SectionLandingView({ section }: { section: NavSection }) {
  const counts = useExerciseCounts();

  return (
    <div className="section-landing-view">
      <main>
        <h2>{section.label}</h2>
        <div className="card-grid">
          {section.items.map((item) => {
            const className = item.availabilityKind
              ? cardClass(counts, item.availabilityKind)
              : 'card card--active';
            return (
              <div
                key={item.label}
                className={className}
                role="button"
                data-tour-id={`card-${slugify(item.label)}`}
                onClick={() =>
                  item.action === 'start-tour'
                    ? startTour()
                    : item.route && navigate(item.route, item.state)
                }
              >
                <h3>{item.label}</h3>
                <p>{item.description}</p>
              </div>
            );
          })}
        </div>
      </main>
    </div>
  );
}
