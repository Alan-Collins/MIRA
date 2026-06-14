import {
  CartesianGrid,
  Line,
  LineChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { TooltipProps } from 'recharts';

export type SpendTrendPoint = {
  date: string;
  spend_usd: number;
  effective_input_tokens: number;
  by_top_label: Record<string, number>;
};

const CHART_WIDTH = 720;
const CHART_HEIGHT = 200;

function formatUsd(value: number): string {
  return value.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
}

function formatTickUsd(value: number): string {
  // Compact $ formatting for axis ticks.
  if (value === 0) return '$0';
  if (value < 1) return `$${value.toFixed(2)}`;
  if (value < 10) return `$${value.toFixed(1)}`;
  return `$${Math.round(value)}`;
}

function formatShortDate(date: string): string {
  // ISO yyyy-mm-dd -> mm/dd
  const parts = date.split('-');
  if (parts.length !== 3) return date;
  return `${parts[1]}/${parts[2]}`;
}

type CustomTooltipProps = TooltipProps<number, string> & {
  payload?: Array<{ payload?: SpendTrendPoint }>;
  label?: string | number;
};

function CustomTooltip({ active, payload, label }: CustomTooltipProps) {
  if (!active || !payload || payload.length === 0) return null;
  const point = payload[0].payload as SpendTrendPoint | undefined;
  if (!point) return null;
  const byLabel = Object.entries(point.by_top_label).sort(
    ([, a], [, b]) => b - a,
  );
  return (
    <div className="spend-trend-tooltip">
      <div className="spend-trend-tooltip-date">{label ?? point.date}</div>
      <div className="spend-trend-tooltip-total">
        Total: <strong>{formatUsd(point.spend_usd)}</strong>
      </div>
      {byLabel.length > 0 && (
        <ul className="spend-trend-tooltip-breakdown">
          {byLabel.map(([topLabel, spend]) => (
            <li key={topLabel}>
              <span className="spend-trend-tooltip-label">{topLabel}</span>
              <span className="spend-trend-tooltip-value">{formatUsd(spend)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function SpendTrendChart({ data }: { data: SpendTrendPoint[] | null }) {
  if (data === null) {
    return <div className="spend-trend-chart-empty">Loading spend data…</div>;
  }
  if (data.length === 0) {
    return <div className="spend-trend-chart-empty">No spend data for the selected window.</div>;
  }
  return (
    <LineChart
      width={CHART_WIDTH}
      height={CHART_HEIGHT}
      data={data}
      margin={{ top: 12, right: 20, left: 0, bottom: 4 }}
      className="spend-trend-chart"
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
        tickFormatter={formatTickUsd}
        width={48}
      />
      <Tooltip content={<CustomTooltip />} cursor={{ stroke: 'var(--border-hi)' }} />
      <Line
        type="monotone"
        dataKey="spend_usd"
        stroke="var(--accent)"
        strokeWidth={2}
        dot={{ r: 3, fill: 'var(--accent)' }}
        activeDot={{ r: 5 }}
        isAnimationActive={false}
      />
    </LineChart>
  );
}
