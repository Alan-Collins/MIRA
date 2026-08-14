/**
 * Sessions whose summarisation failed and is now parked awaiting a decision.
 *
 * Nothing here retries on its own, and that is the point. The sweep used to
 * re-fire a failed session every 30 seconds off its watermark, so a session that
 * failed deterministically re-ran forever — billing the student each time the
 * failure came after a response the provider had already charged for, until it
 * exhausted their spend limit and locked them out. The provider SDKs already
 * retry transport failures internally, so a failure that gets this far has had
 * its retries; the next attempt is a judgement call, and this is where it is
 * made. The attempt count is the record of whether retrying ever works.
 */

import { useCallback, useEffect, useState } from 'react';
import { authedFetch, getToken } from '../../lib/auth';

export type SummarisationFailure = {
  conv_id: string;
  kind: string;
  username: string | null;
  exercise_title: string | null;
  ended_at: string | null;
  attempts: number;
  error: string;
};

const KIND_DISPLAY: Record<string, string> = {
  student: 'TA office hours',
  pair_coder: 'pair coding',
  broken_code: 'broken code',
  predict_run: 'predict & run',
  ai_assisted_dev: 'AI-assisted dev',
  testout: 'test-out quiz',
  mentor: 'mentor (popup)',
  mentor_standalone: 'mentor standalone',
};

function kindDisplay(kind: string): string {
  return KIND_DISPLAY[kind] ?? kind.replace(/_/g, ' ');
}

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString();
}

function authHeaders(): Record<string, string> {
  return { 'Content-Type': 'application/json', Authorization: `Bearer ${getToken()}` };
}

export function SummarisationFailures() {
  const [failures, setFailures] = useState<SummarisationFailure[]>([]);
  const [retrying, setRetrying] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const resp = await authedFetch('/manager/stats/summarisation-failures', {
        headers: authHeaders(),
      });
      const body = await resp.json();
      setFailures(body?.failures ?? []);
    } catch {
      // A panel that cannot load its own queue must not blank the page around it.
      setFailures([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRetry(convId: string) {
    setRetrying(convId);
    setError(null);
    try {
      const resp = await authedFetch(
        `/manager/stats/summarisation-failures/${convId}/retry`,
        { method: 'POST', headers: authHeaders() }
      );
      if (!resp.ok) {
        setError('Could not queue that session for another attempt.');
        return;
      }
      await load();
    } catch {
      setError('Could not queue that session for another attempt.');
    } finally {
      setRetrying(null);
    }
  }

  // Nothing parked is the normal state; a heading over an empty table would be
  // permanent furniture reporting that all is well.
  if (failures.length === 0) return null;

  return (
    <section className="reporting-section">
      <h2>Summarisation failures</h2>
      <p className="text-muted">
        These sessions have no learning evidence extracted, so the students' mastery records
        are incomplete. They will not be retried automatically — an attempt costs a real
        summariser call, and a failure that repeats will repeat at your expense.
      </p>

      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}

      <table className="reporting-table">
        <thead>
          <tr>
            <th>Student</th>
            <th>Session</th>
            <th>Exercise</th>
            <th>Last activity</th>
            <th>Attempts</th>
            <th>Reason</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {failures.map((row) => (
            <tr key={row.conv_id}>
              <td>{row.username ?? '—'}</td>
              <td>{kindDisplay(row.kind)}</td>
              <td>{row.exercise_title ?? '—'}</td>
              <td>{formatDate(row.ended_at)}</td>
              <td>{row.attempts}</td>
              <td>
                <code className="summarisation-failure-reason">{row.error}</code>
              </td>
              <td>
                <button
                  className="btn-secondary"
                  onClick={() => void handleRetry(row.conv_id)}
                  disabled={retrying === row.conv_id}
                >
                  {retrying === row.conv_id ? 'Retrying…' : 'Retry'}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
