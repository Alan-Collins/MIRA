/**
 * Is the deployment keeping up, and is anyone waiting on it.
 *
 * Three things that used to be scattered or absent: latency counters (new),
 * the reply-delay histogram (previously a CSV you had to plot yourself), and
 * pipeline failures (recorded since forever, read by nothing). Batch turnaround
 * and Summarisation failures move here from Spend & usage, where they only ever
 * sat because batching happens to be a cost feature.
 *
 * Percentiles are deliberately absent from the latency tables. The counters are
 * pre-bucketed, so the raw values no longer exist — mean and max are exact, the
 * bins give the shape, and a "p90" interpolated inside a bar would be a number
 * that never happened.
 */

import { ReportSection } from '../../components/manager/ReportSection';
import { formatPercent } from './shared';
import type {
  LatencyEventRow,
  LatencyRow,
  ReplyDelays,
  Responsiveness,
  SystemHealth,
} from './types';

const METRIC_LABEL: Record<string, string> = {
  llm_ttft: 'AI reply — first token',
  llm_total: 'AI reply — complete',
  run_queue_wait: 'Code run — queue wait',
  run_container: 'Code run — sandbox overhead',
  run_exec: 'Code run — the code itself',
  run_total: 'Code run — total wait',
};

const EVENT_LABEL: Record<string, string> = {
  runner_busy: 'Turned away, runner busy',
  run_timeout: 'Killed by the timeout',
  run_oom: 'Killed by the memory cap',
};

function label(map: Record<string, string>, key: string): string {
  return map[key] ?? key.replaceAll('_', ' ');
}

function formatMs(ms: number | null): string {
  if (ms === null) return '—';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)}s`;
}

/** Roll every date and dimension of one metric into a single ladder. */
function combine(rows: LatencyRow[]): Map<string, LatencyRow> {
  const merged = new Map<string, LatencyRow>();
  for (const row of rows) {
    const existing = merged.get(row.metric);
    if (!existing) {
      merged.set(row.metric, { ...row, bins: row.bins.map((b) => ({ ...b })) });
      continue;
    }
    existing.count += row.count;
    existing.total_ms += row.total_ms;
    existing.max_ms = Math.max(existing.max_ms, row.max_ms);
    existing.mean_ms = existing.count ? Math.round(existing.total_ms / existing.count) : null;
    row.bins.forEach((bin, i) => {
      existing.bins[i].count += bin.count;
    });
  }
  return merged;
}

function Histogram({ bins, total }: { bins: { label: string; count: number }[]; total: number }) {
  const peak = Math.max(1, ...bins.map((b) => b.count));
  return (
    <div className="latency-bins">
      {bins.map((bin) => (
        <div className="latency-bin" key={bin.label}>
          <span className="latency-bin__label">{bin.label}</span>
          <span className="latency-bin__track">
            <span
              className="latency-bin__fill"
              style={{ width: `${(bin.count / peak) * 100}%` }}
            />
          </span>
          <span className="latency-bin__count">
            {bin.count}
            {total > 0 && bin.count > 0 && (
              <span className="latency-bin__pct"> ({Math.round((bin.count / total) * 100)}%)</span>
            )}
          </span>
        </div>
      ))}
    </div>
  );
}

type Props = {
  responsiveness: Responsiveness | undefined;
  replyDelays: ReplyDelays | undefined;
  health: SystemHealth | undefined;
  hideEmpty: boolean;
};

export function SystemHealthPanel({ responsiveness, replyDelays, health, hideEmpty }: Props) {
  const measurements = combine(responsiveness?.measurements ?? []);
  const events: LatencyEventRow[] = responsiveness?.events ?? [];
  const eventTotals = new Map<string, number>();
  for (const event of events) {
    eventTotals.set(event.metric, (eventTotals.get(event.metric) ?? 0) + event.count);
  }
  const latencyRows = [...measurements.values()];

  return (
    <>
      <ReportSection
        id="responsiveness"
        exportable={false}
        title="Responsiveness"
        count={latencyRows.length}
        hideWhenEmpty={hideEmpty}
        defaultOpen
      >
        <p className="report-section-note">
          Queue wait is the number that moves first when the host is saturated: it is zero on
          an idle box and climbs as soon as concurrent demand exceeds the runner's slot count.
          Sandbox overhead is the daemon's own cost, separate from the student's code.
        </p>
        {latencyRows.length === 0 ? (
          <p className="text-muted">
            No measurements recorded yet. Counters start filling from the next session.
          </p>
        ) : (
          <>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Measurement</th>
                  <th className="report-cell-numeric">Samples</th>
                  <th className="report-cell-numeric">Mean</th>
                  <th className="report-cell-numeric">Worst</th>
                </tr>
              </thead>
              <tbody>
                {latencyRows.map((row) => (
                  <tr key={row.metric}>
                    <td>{label(METRIC_LABEL, row.metric)}</td>
                    <td className="report-cell-numeric">{row.count}</td>
                    <td className="report-cell-numeric">{formatMs(row.mean_ms)}</td>
                    <td className="report-cell-numeric">{formatMs(row.max_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {latencyRows.map((row) => (
              <div className="latency-chart" key={`${row.metric}-chart`}>
                <h4>{label(METRIC_LABEL, row.metric)}</h4>
                <Histogram bins={row.bins} total={row.count} />
              </div>
            ))}
          </>
        )}

        {eventTotals.size > 0 && (
          <table className="reporting-table latency-events">
            <thead>
              <tr>
                <th>Failed runs</th>
                <th className="report-cell-numeric">Count</th>
              </tr>
            </thead>
            <tbody>
              {[...eventTotals.entries()].map(([metric, count]) => (
                <tr key={metric}>
                  <td>{label(EVENT_LABEL, metric)}</td>
                  <td className="report-cell-numeric">{count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </ReportSection>

      <ReportSection
        id="reply-delays"
        exportable={false}
        title={
          replyDelays && replyDelays.within_cache_window_pct !== null
            ? `Reply delays — ${replyDelays.within_cache_window_pct}% inside the cache window`
            : 'Reply delays'
        }
        count={replyDelays?.total ?? 0}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          How long students take to answer. A reply landing after the cache window pays full
          price for the whole prompt prefix, so this percentage is what decides whether prompt
          caching is earning its keep.
        </p>
        {!replyDelays || replyDelays.total === 0 ? (
          <p className="text-muted">No replies recorded yet.</p>
        ) : (
          <>
            <Histogram bins={replyDelays.bins} total={replyDelays.total} />
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Session kind</th>
                  <th className="report-cell-numeric">Replies</th>
                  <th className="report-cell-numeric">Inside window</th>
                </tr>
              </thead>
              <tbody>
                {replyDelays.by_kind.map((row) => (
                  <tr key={row.kind}>
                    <td>{row.kind.replaceAll('_', ' ')}</td>
                    <td className="report-cell-numeric">{row.total}</td>
                    <td className="report-cell-numeric">
                      {formatPercent(row.total ? row.within_cache_window / row.total : null)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="report-section-note">
              <a href="/manager/stats/response-delays.csv">Download the raw gaps as CSV</a> for a
              cut this chart does not offer.
            </p>
          </>
        )}
      </ReportSection>

      <ReportSection
        id="pipeline-health"
        exportable={false}
        title="Pipeline health"
        count={health?.pipelines.length ?? 0}
        hideWhenEmpty={hideEmpty}
      >
        <p className="report-section-note">
          Duration covers <em>timed</em> runs only. A batched summary stamps the moment it was
          submitted, not the moment it ran, so those rows carry no duration — Batch turnaround
          below is the honest answer for the deferred path.
        </p>
        <table className="reporting-table">
          <thead>
            <tr>
              <th>Pipeline</th>
              <th className="report-cell-numeric">Runs</th>
              <th className="report-cell-numeric">Failed</th>
              <th className="report-cell-numeric">Failure rate</th>
              <th className="report-cell-numeric">Timed</th>
              <th className="report-cell-numeric">Median</th>
              <th className="report-cell-numeric">Worst</th>
            </tr>
          </thead>
          <tbody>
            {(health?.pipelines ?? []).map((row) => (
              <tr key={row.pipeline_name}>
                <td>{row.pipeline_name.replaceAll('_', ' ')}</td>
                <td className="report-cell-numeric">{row.total}</td>
                <td className="report-cell-numeric">{row.failed}</td>
                <td className="report-cell-numeric">{formatPercent(row.failure_rate)}</td>
                <td className="report-cell-numeric">{row.timed_count}</td>
                <td className="report-cell-numeric">{formatMs(row.median_ms)}</td>
                <td className="report-cell-numeric">{formatMs(row.max_ms)}</td>
              </tr>
            ))}
            {(health?.pipelines.length ?? 0) === 0 && (
              <tr>
                <td colSpan={7}>No pipeline runs recorded yet.</td>
              </tr>
            )}
          </tbody>
        </table>

        {(health?.failures.length ?? 0) > 0 && (
          <>
            <h4>Why they failed</h4>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th>Error</th>
                  <th className="report-cell-numeric">Count</th>
                </tr>
              </thead>
              <tbody>
                {health?.failures.map((row) => (
                  <tr key={row.error}>
                    <td className="report-cell-error">{row.error}</td>
                    <td className="report-cell-numeric">{row.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}

        {(health?.retry_burden.length ?? 0) > 0 && (
          <>
            <h4>Retry burden</h4>
            <p className="report-section-note">
              What retrying has actually cost, and whether it ever worked — the question the
              parked-failure queue asks you to answer.
            </p>
            <table className="reporting-table">
              <thead>
                <tr>
                  <th className="report-cell-numeric">Attempts</th>
                  <th>Outcome</th>
                  <th className="report-cell-numeric">Sessions</th>
                </tr>
              </thead>
              <tbody>
                {health?.retry_burden.map((row) => (
                  <tr key={`${row.attempts}-${row.pipeline_status ?? 'none'}`}>
                    <td className="report-cell-numeric">{row.attempts}</td>
                    <td>{row.pipeline_status?.replaceAll('_', ' ') ?? 'pending'}</td>
                    <td className="report-cell-numeric">{row.session_count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </ReportSection>
    </>
  );
}
