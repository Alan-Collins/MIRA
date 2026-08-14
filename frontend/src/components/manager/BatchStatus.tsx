/**
 * Deferred (batch) LLM work: how long the provider is taking, and whether any
 * session is stuck.
 *
 * Batching session summaries trades latency for cost — the provider's window is
 * contractually 24 hours even when it typically returns in minutes. This panel
 * exists so that trade is observable rather than assumed.
 *
 * Session summaries are submitted one session per batch, so a bar in the
 * histogram is a count of students and the shape is "how long a student waits
 * for their debrief" — the measurement that decides whether batching is worth
 * having on. The median/p90/max table stays alongside it because it is honest at
 * a sample size where a twelve-bin chart is not.
 */

import { useState } from 'react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';

export type TurnaroundRow = {
  kind: string;
  count: number;
  median_seconds: number;
  p90_seconds: number;
  max_seconds: number;
};

export type PendingRow = { kind: string; items: number };

export type TurnaroundBin = { label: string; count: number };

export type HistogramEntry = {
  kind: string;
  completed: number;
  failed: number;
  bins: TurnaroundBin[];
};

export type SummarisationHealth = {
  parked_failures: number;
  queued: number;
  deferred_cap: number;
};

export type BatchStatsResponse = {
  turnaround: TurnaroundRow[];
  pending_items: PendingRow[];
  histogram: HistogramEntry[];
  health: SummarisationHealth;
};

/** The provider's contractual completion window. */
const WINDOW_SECONDS = 24 * 60 * 60;
/** Fraction of the window at which p90 stops being comfortable. */
const WARN_FRACTION = 0.5;
/**
 * Completed batches needed before a twelve-bin histogram beats simply listing
 * the observations. Below it the chart is one bar and eleven gaps.
 */
const HISTOGRAM_MIN_SAMPLES = 20;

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

/**
 * The states a manager can do something about, as a sentence.
 *
 * This replaced a table of every session kind crossed with every pipeline
 * status. Most of that table was `complete` and `none` — normal states nobody
 * can act on, and `none` (sessions too short to be worth summarising) reads as a
 * backlog when it is not one — which buried the two rows that mattered.
 */
function HealthLine({ health }: { health: SummarisationHealth }) {
  const parts: string[] = [];
  if (health.parked_failures > 0) {
    parts.push(
      `${health.parked_failures} session${health.parked_failures === 1 ? '' : 's'} failed summarisation`
    );
  }
  if (health.queued > 0) parts.push(`${health.queued} queued on a batch`);
  if (health.deferred_cap > 0) parts.push(`${health.deferred_cap} paused (spend limit)`);

  if (parts.length === 0) {
    return (
      <p className="batch-status__health" data-testid="summarisation-health">
        No sessions are stuck.
      </p>
    );
  }
  return (
    <p
      className="batch-status__health batch-status__health--attention"
      data-testid="summarisation-health"
    >
      {parts.join(' · ')}
      {health.parked_failures > 0 && ' — failed sessions wait for a manual retry below.'}
    </p>
  );
}

function TurnaroundDistribution({ entry }: { entry: HistogramEntry }) {
  const [logScale, setLogScale] = useState(false);

  const outcome = (
    <p className="batch-status__outcome" data-testid="turnaround-outcome">
      <strong>{entry.completed}</strong> batches completed
      {entry.failed > 0 && (
        <>
          {' · '}
          <strong>{entry.failed}</strong> produced no results (expired or rejected; each needs
          a retry)
        </>
      )}
    </p>
  );

  if (entry.completed < HISTOGRAM_MIN_SAMPLES) {
    const observed = entry.bins.filter((b) => b.count > 0);
    return (
      <>
        {outcome}
        {observed.length > 0 && (
          <p className="batch-status__samples text-muted" data-testid="turnaround-samples">
            Too few to plot a distribution. Observed:{' '}
            {observed.map((b) => `${b.count}× ${b.label}`).join(', ')}.
          </p>
        )}
      </>
    );
  }

  return (
    <>
      {outcome}
      <label className="batch-status__scale-toggle">
        <input
          type="checkbox"
          checked={logScale}
          onChange={(e) => setLogScale(e.target.checked)}
        />
        Log scale
      </label>
      <div data-testid="turnaround-histogram" className="batch-status__histogram">
        <ResponsiveContainer width="100%" height={240}>
          <BarChart data={entry.bins} margin={{ top: 8, right: 8, bottom: 8, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
            <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0} angle={-35} textAnchor="end" height={56} />
            <YAxis
              allowDecimals={false}
              tick={{ fontSize: 11 }}
              // Log needs a positive floor: an empty bin is 0, and log(0) has no
              // place on an axis. Bars at 0 simply do not draw.
              scale={logScale ? 'log' : 'auto'}
              domain={logScale ? [0.9, 'auto'] : [0, 'auto']}
              allowDataOverflow={logScale}
            />
            <Tooltip
              formatter={(value) => [`${value} batches`, 'Count']}
              contentStyle={{ background: 'var(--surface)', border: '1px solid var(--border)' }}
            />
            <Bar dataKey="count" fill="var(--accent, #388bfd)" />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <p className="batch-status__caption text-muted">
        Provider-side turnaround. MIRA applies results on its next poll, so a student waits
        this plus up to one poll interval.
      </p>
    </>
  );
}

export function BatchStatus({ data }: { data: BatchStatsResponse }) {
  // Tolerate a partial or failed payload: a reporting panel must not blank the
  // whole page because one endpoint was unavailable.
  const turnaround = data?.turnaround ?? [];
  const pending = data?.pending_items ?? [];
  const histogram = data?.histogram ?? [];
  const health = data?.health ?? { parked_failures: 0, queued: 0, deferred_cap: 0 };
  // Any of the three is evidence that batching has run; a histogram entry alone
  // is enough (a deployment whose only batches failed has no turnaround rows).
  const nothingEverRan =
    turnaround.length === 0 && pending.length === 0 && histogram.length === 0;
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
          No deferred work has been submitted. Session summaries are running live — turn on
          “Batch session summaries” under System Configuration to defer them.
        </p>
      ) : (
        <>
          <h3>Batch turnaround</h3>
          <table className="reporting-table">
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

          {histogram.map((entry) => (
            <section key={entry.kind} className="batch-status__distribution">
              <h3>How long {prettyKind(entry.kind)} batches take</h3>
              <TurnaroundDistribution entry={entry} />
            </section>
          ))}

          {pending.length > 0 && (
            <>
              <h3>Awaiting results</h3>
              <ul className="batch-status__pending" data-testid="batch-pending">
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

      <h3>Session summarisation</h3>
      <HealthLine health={health} />
    </div>
  );
}
