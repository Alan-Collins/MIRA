/**
 * Deferred (batch) LLM work: how long the provider is taking, and what is still
 * outstanding.
 *
 * Batching session summaries trades latency for cost — the provider's window is
 * contractually 24 hours even when it typically returns in minutes. This panel
 * exists so that trade is observable rather than assumed: p90 is the number that
 * shows degradation while the median still looks fine.
 */

export type TurnaroundRow = {
  kind: string;
  count: number;
  median_seconds: number;
  p90_seconds: number;
  max_seconds: number;
};

export type PendingRow = { kind: string; items: number };

export type SummarisationRow = {
  session_kind: string;
  status: string;
  sessions: number;
};

export type BatchStatsResponse = {
  turnaround: TurnaroundRow[];
  pending_items: PendingRow[];
  summarisation: SummarisationRow[];
};

/** The provider's contractual completion window. */
const WINDOW_SECONDS = 24 * 60 * 60;
/** Fraction of the window at which p90 stops being comfortable. */
const WARN_FRACTION = 0.5;

/** Statuses a manager can actually act on, highlighted in the backlog table. */
const ACTIONABLE = new Set(['queued', 'failed', 'deferred_cap']);

export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  if (seconds < 3600) {
    const m = Math.floor(seconds / 60);
    const s = seconds % 60;
    return s === 0 ? `${m}m` : `${m}m ${s}s`;
  }
  const h = Math.floor(seconds / 3600);
  const m = Math.round((seconds % 3600) / 60);
  return m === 0 ? `${h}h` : `${h}h ${m}m`;
}

function prettyKind(kind: string): string {
  return kind.replace(/_/g, ' ');
}

export function BatchStatus({ data }: { data: BatchStatsResponse }) {
  // Tolerate a partial or failed payload: a reporting panel must not blank the
  // whole page because one endpoint was unavailable.
  const turnaround = data?.turnaround ?? [];
  const pending = data?.pending_items ?? [];
  const summarisation = data?.summarisation ?? [];
  const nothingEverRan = turnaround.length === 0 && pending.length === 0;
  const strained = turnaround.filter((r) => r.p90_seconds >= WINDOW_SECONDS * WARN_FRACTION);

  return (
    <div className="batch-status">
      {strained.length > 0 && (
        <p role="status" className="alert alert--warning">
          Batch turnaround is approaching the provider's 24h completion window
          {strained.map((r) => ` (${prettyKind(r.kind)} p90 ${formatDuration(r.p90_seconds)})`).join(', ')}.
          Sessions stay unsummarised until their batch returns.
        </p>
      )}

      {nothingEverRan ? (
        <p className="batch-status__empty">
          No deferred work has been submitted. Session summaries are running
          live; enable <code>batch_session_summaries</code> to defer them.
        </p>
      ) : (
        <>
          <h3>Batch turnaround</h3>
          <table className="data-table">
            <thead>
              <tr>
                <th>Pipeline</th>
                <th>Completed</th>
                <th>Median</th>
                <th>p90</th>
                <th>Max</th>
              </tr>
            </thead>
            <tbody>
              {turnaround.length === 0 ? (
                <tr>
                  <td colSpan={5}>No batches have completed yet.</td>
                </tr>
              ) : (
                turnaround.map((row) => (
                  <tr key={row.kind}>
                    <td>{prettyKind(row.kind)}</td>
                    <td>{row.count}</td>
                    <td>{formatDuration(row.median_seconds)}</td>
                    <td>{formatDuration(row.p90_seconds)}</td>
                    <td>{formatDuration(row.max_seconds)}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>

          {pending.length > 0 && (
            <>
              <h3>Awaiting results</h3>
              <ul className="batch-status__pending">
                {pending.map((row) => (
                  <li key={row.kind}>
                    <strong>{row.items}</strong> {prettyKind(row.kind)} item
                    {row.items === 1 ? '' : 's'} still in flight
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}

      {summarisation.length > 0 && (
        <>
          <h3>Summarisation by session type</h3>
          <table className="data-table">
            <thead>
              <tr>
                <th>Session type</th>
                <th>Status</th>
                <th>Sessions</th>
              </tr>
            </thead>
            <tbody>
              {summarisation.map((row) => (
                <tr
                  key={`${row.session_kind}:${row.status}`}
                  className={ACTIONABLE.has(row.status) ? 'batch-status__row--actionable' : undefined}
                >
                  <td>{row.session_kind}</td>
                  <td>{row.status}</td>
                  <td>{row.sessions}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
