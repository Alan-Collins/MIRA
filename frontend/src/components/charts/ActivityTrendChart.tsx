import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts';

/** One day of the class's activity, from `GET /manager/stats/activity-trend`.
 *
 *  Zero-filled by the backend across the whole window, so a quiet day arrives as
 *  a zero rather than a missing date — which is why the chart draws a dot on it
 *  instead of interpolating across the gap. */
export type ActivityTrendPoint = {
  date: string;
  active_users: number;
  sessions_engaged: number;
  messages: number;
};

export type ActivitySeriesKey = 'active_users' | 'sessions_engaged' | 'messages';

const CHART_WIDTH = 720;
const CHART_HEIGHT = 160;

function formatShortDate(date: string): string {
  // ISO yyyy-mm-dd -> mm/dd, matching the spend trend beside it.
  const parts = date.split('-');
  if (parts.length !== 3) return date;
  return `${parts[1]}/${parts[2]}`;
}

/** A single count series over the same day window as the spend trend.
 *
 *  Deliberately one series per chart rather than three on shared axes: messages
 *  run an order of magnitude above active students, so a shared scale flattens
 *  the students line into the x-axis exactly when it is the one being read.
 */
export function ActivityTrendChart({
  data,
  dataKey,
  label,
  color = 'var(--accent)',
}: {
  data: ActivityTrendPoint[] | null;
  dataKey: ActivitySeriesKey;
  label: string;
  color?: string;
}) {
  if (data === null) {
    return <div className="activity-trend-empty">Loading activity…</div>;
  }
  if (data.length === 0) {
    return <div className="activity-trend-empty">No activity for the selected window.</div>;
  }
  return (
    <LineChart
      width={CHART_WIDTH}
      height={CHART_HEIGHT}
      data={data}
      margin={{ top: 12, right: 20, left: 0, bottom: 4 }}
      className="activity-trend-chart"
    >
      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
      <XAxis
        dataKey="date"
        stroke="var(--text-muted)"
        fontSize={11}
        tickFormatter={formatShortDate}
        tickLine={false}
        minTickGap={24}
      />
      <YAxis
        stroke="var(--text-muted)"
        fontSize={11}
        allowDecimals={false}
        width={48}
      />
      <Tooltip
        contentStyle={{
          background: 'var(--surface2)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          color: 'var(--text)',
          fontSize: 12,
        }}
        cursor={{ stroke: 'var(--border-hi)' }}
        formatter={(value) => [String(value), label] as [string, string]}
      />
      <Line
        type="monotone"
        dataKey={dataKey}
        stroke={color}
        strokeWidth={2}
        dot={{ r: 3, fill: color }}
        activeDot={{ r: 5 }}
        isAnimationActive={false}
      />
    </LineChart>
  );
}
