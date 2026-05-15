import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from 'recharts';

interface HourlyStat {
  hour: number;
  unique_users: number;
}

const CHART_WIDTH = 540;
const CHART_HEIGHT = 140;

function formatHourTick(hour: number): string {
  return hour % 6 === 0 ? `${String(hour).padStart(2, '0')}h` : '';
}

export function HourlyActiveBar({ data }: { data: HourlyStat[] }) {
  return (
    <BarChart
      width={CHART_WIDTH}
      height={CHART_HEIGHT}
      data={data}
      margin={{ top: 10, right: 10, left: 0, bottom: 4 }}
      className="hourly-bar-chart"
    >
      <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
      <XAxis
        dataKey="hour"
        stroke="var(--text-muted)"
        fontSize={11}
        tickFormatter={formatHourTick}
        interval={0}
        tickLine={false}
      />
      <YAxis
        stroke="var(--text-muted)"
        fontSize={11}
        allowDecimals={false}
        width={32}
      />
      <Tooltip
        contentStyle={{
          background: 'var(--surface2)',
          border: '1px solid var(--border)',
          borderRadius: 'var(--radius)',
          color: 'var(--text)',
          fontSize: 12,
        }}
        labelFormatter={(hour) => `${String(hour).padStart(2, '0')}:00`}
        formatter={(value) => [String(value), 'Active users'] as [string, string]}
      />
      <Bar dataKey="unique_users" fill="var(--accent)" radius={[2, 2, 0, 0]} />
    </BarChart>
  );
}
