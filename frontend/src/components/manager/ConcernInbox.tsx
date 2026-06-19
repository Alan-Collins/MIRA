import type { ConcernItem } from '../../views/reporting/types';
import { displayUserName, renderEvidenceAnchor } from '../../views/reporting/shared';

export function ConcernInbox({
  concerns,
  onClear,
}: {
  concerns: ConcernItem[];
  // Mark a concern reviewed: it is removed from this inbox but stays available to the
  // manager assistant.
  onClear: (concernId: number) => void;
}) {
  return (
    <section className="reporting-section">
      <h2>Concern Inbox</h2>
      <table className="reporting-table">
        <thead>
          <tr>
            <th>Student</th>
            <th>Exercise</th>
            <th>Category</th>
            <th>Severity</th>
            <th>Concern</th>
            <th>Evidence</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {concerns.map((item) => (
            <tr key={item.id}>
              <td>{displayUserName(item)}</td>
              <td>{item.exercise_title ?? '—'}</td>
              <td>{item.topic ? `${item.category}: ${item.topic}` : item.category}</td>
              <td>{item.severity}</td>
              <td>{item.description}</td>
              <td>{renderEvidenceAnchor('Transcript', item.evidence_link)}</td>
              <td>
                <button
                  type="button"
                  className="btn-secondary reporting-clear-concern"
                  onClick={() => onClear(item.id)}
                  title="Clear from inbox (still visible to the manager assistant)"
                >
                  Clear
                </button>
              </td>
            </tr>
          ))}
          {concerns.length === 0 && (
            <tr>
              <td colSpan={7}>No evidence-backed concerns.</td>
            </tr>
          )}
        </tbody>
      </table>
    </section>
  );
}
