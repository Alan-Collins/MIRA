/**
 * Whether the class is moving.
 *
 * Every other learning report is a snapshot of now. Spend had a trend chart and
 * a 7/30/90-day selector; mastery had nothing, so a manager mid-semester could
 * read the shape of the cohort but not its direction.
 *
 * Two frames rather than one, because the measures do not share a scale and a
 * second y-axis would let the reader compare two things that are not
 * comparable. The top frame is the cumulative total against everything there is
 * to master; the bottom is what happened on each day, where both series are
 * per-day counts and so belong on one axis.
 */

import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

export type MasteryTrendPoint = {
  date: string;
  /** Distinct (student, criterion) pairs first mastered unassisted by this date. */
  mastered_total: number;
  newly_mastered: number;
  misconceptions_raised: number;
};

export type MasteryTrend = {
  points: MasteryTrendPoint[];
  /** Students who use MIRA × criteria — the ceiling the cumulative line climbs toward. */
  possible_pairs: number;
};

const WIDTH = 720;
const CUMULATIVE_HEIGHT = 180;
const DAILY_HEIGHT = 120;

// Blue and amber rather than the green/amber a "good vs bad" reading suggests:
// green↔amber separate by ΔE 5.1 under protanopia, which is below the floor at
// which colour alone can carry identity. The legend and table below cover the
// rest.
const MASTERED = 'var(--accent)';
const MISCONCEPTION = 'var(--warning)';

function shortDate(date: string): string {
  const parts = date.split('-');
  return parts.length === 3 ? `${parts[1]}/${parts[2]}` : date;
}

export function MasteryTrendChart({ trend }: { trend: MasteryTrend | null }) {
  if (trend === null) {
    return <div className="spend-trend-chart-empty">Loading the mastery trend…</div>;
  }
  if (trend.points.length === 0) {
    return <div className="spend-trend-chart-empty">No mastery recorded yet.</div>;
  }

  const latest = trend.points[trend.points.length - 1];

  return (
    <div className="mastery-trend">
      <p className="mastery-trend__headline">
        <strong>
          {latest.mastered_total} of {trend.possible_pairs}
        </strong>{' '}
        <span className="text-muted">student–criterion pairs mastered</span>
      </p>

      <LineChart
        width={WIDTH}
        height={CUMULATIVE_HEIGHT}
        data={trend.points}
        margin={{ top: 8, right: 20, left: 0, bottom: 0 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
        <XAxis
          dataKey="date"
          stroke="var(--text-muted)"
          fontSize={11}
          tickFormatter={shortDate}
          tickLine={false}
          minTickGap={24}
        />
        <YAxis
          stroke="var(--text-muted)"
          fontSize={11}
          width={40}
          domain={[0, Math.max(trend.possible_pairs, latest.mastered_total)]}
        />
        <Tooltip
          cursor={{ stroke: 'var(--border-hi)' }}
          formatter={(value) => [`${value} pairs`, 'Mastered']}
        />
        {trend.possible_pairs > 0 && (
          <ReferenceLine
            y={trend.possible_pairs}
            stroke="var(--border-hi)"
            strokeDasharray="4 4"
            label={{
              value: 'everything on offer',
              position: 'insideTopRight',
              fill: 'var(--text-muted)',
              fontSize: 11,
            }}
          />
        )}
        <Line
          type="monotone"
          dataKey="mastered_total"
          stroke={MASTERED}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 5 }}
          isAnimationActive={false}
        />
      </LineChart>

      <ul className="mastery-trend__legend" aria-label="Series">
        <li>
          <span className="mastery-trend__swatch" style={{ background: MASTERED }} />
          Newly mastered
        </li>
        <li>
          <span className="mastery-trend__swatch" style={{ background: MISCONCEPTION }} />
          Misconceptions raised
        </li>
      </ul>

      <BarChart
        width={WIDTH}
        height={DAILY_HEIGHT}
        data={trend.points}
        margin={{ top: 4, right: 20, left: 0, bottom: 4 }}
      >
        <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
        <XAxis
          dataKey="date"
          stroke="var(--text-muted)"
          fontSize={11}
          tickFormatter={shortDate}
          tickLine={false}
          minTickGap={24}
        />
        <YAxis stroke="var(--text-muted)" fontSize={11} width={40} allowDecimals={false} />
        <Tooltip cursor={{ fill: 'var(--surface2)' }} />
        <Bar dataKey="newly_mastered" name="Newly mastered" fill={MASTERED} isAnimationActive={false} />
        <Bar
          dataKey="misconceptions_raised"
          name="Misconceptions raised"
          fill={MISCONCEPTION}
          isAnimationActive={false}
        />
      </BarChart>

      {/* The amber sits below 3:1 against a light surface, so the same numbers
          are readable as text rather than only as colour. */}
      <details className="mastery-trend__table">
        <summary>Show as a table</summary>
        <table className="reporting-table" aria-label="Mastery over time">
          <thead>
            <tr>
              <th>Date</th>
              <th className="report-cell-numeric">Mastered (total)</th>
              <th className="report-cell-numeric">Newly mastered</th>
              <th className="report-cell-numeric">Misconceptions raised</th>
            </tr>
          </thead>
          <tbody>
            {trend.points.map((point) => (
              <tr key={point.date}>
                <td>{point.date}</td>
                <td className="report-cell-numeric">{point.mastered_total}</td>
                <td className="report-cell-numeric">{point.newly_mastered}</td>
                <td className="report-cell-numeric">{point.misconceptions_raised}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
