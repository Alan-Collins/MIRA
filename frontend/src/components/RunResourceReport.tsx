/**
 * What an authoring test run cost, against the limits it will be judged by.
 *
 * The sandbox's memory cap and timeout are invisible until they bite, and when
 * they do it happens in a student's session, not the author's. The backend
 * measures the real run (see execution/resource_report.py) and names the
 * setting to raise; this renders that verdict beside the run's output.
 *
 * Rows are `<div><dt>/<dd>` pairs so this drops into the existing
 * `debug-details` definition lists without wrapping them in anything.
 */
export type RunResources = {
  peak_mem_mb: number | null;
  mem_limit_mb: number;
  mem_pct: number | null;
  duration_ms: number | null;
  timeout_s: number;
  time_pct: number | null;
  oom_killed: boolean;
  warnings: string[];
};

function formatMemory(r: RunResources): string {
  if (r.peak_mem_mb === null) return `Not measured (limit ${r.mem_limit_mb} MB)`;
  return `${r.peak_mem_mb} MB of ${r.mem_limit_mb} MB (${r.mem_pct}%)`;
}

function formatRuntime(r: RunResources): string {
  if (r.duration_ms === null) return `Not measured (limit ${r.timeout_s} s)`;
  // Seconds throughout: the limit it is compared against is in seconds, and a
  // four-digit millisecond count reads as precision the number doesn't have.
  const seconds = (r.duration_ms / 1000).toFixed(1).replace(/\.0$/, '');
  return `${seconds} s of ${r.timeout_s} s (${r.time_pct}%)`;
}

export function RunResourceReport({ resources }: { resources: RunResources }) {
  return (
    <>
      <div><dt>Memory</dt><dd>{formatMemory(resources)}</dd></div>
      <div><dt>Runtime</dt><dd>{formatRuntime(resources)}</dd></div>
      {/* The warning class sits on the grid item (the wrapper), not the dd, so
          the advice can span the full width of the details grid. */}
      {resources.warnings.length > 0 && (
        <div className="resource-warning">
          <dt>Limits</dt>
          <dd role="alert">
            {resources.warnings.map((warning) => <p key={warning}>{warning}</p>)}
          </dd>
        </div>
      )}
    </>
  );
}
